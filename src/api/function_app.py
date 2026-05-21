"""
Azure Functions API layer for the Mentoring Match Agent.

This is the SWA Managed API — a thin HTTP shim over the Foundry orchestrator.
"""

import base64
import json
import logging
import os
import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
logger = logging.getLogger(__name__)

ALLOWED_DOMAIN = "microsoft.com"
MAX_MESSAGE_LENGTH = 2000
ADMIN_EMAILS = set(
    e.strip().lower()
    for e in os.environ.get("ADMIN_EMAILS", "").split(",")
    if e.strip()
)


def _get_user_email_from_principal(req: func.HttpRequest) -> str:
    """Extract user email from SWA's X-MS-CLIENT-PRINCIPAL header."""
    principal_b64 = req.headers.get("X-MS-CLIENT-PRINCIPAL", "")
    if not principal_b64:
        return ""
    try:
        principal = json.loads(base64.b64decode(principal_b64))
        for claim in principal.get("claims", []):
            if claim.get("typ") in (
                "preferred_username",
                "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
                "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name",
            ):
                return claim.get("val", "")
        # Fallback: SWA often puts the email/username in userDetails
        return principal.get("userDetails", "")
    except Exception:
        pass
    return ""


def _check_domain(req: func.HttpRequest) -> func.HttpResponse | None:
    """Return a 403 response if the user's email is not from the allowed domain."""
    email = _get_user_email_from_principal(req)
    if not email or not email.lower().endswith(f"@{ALLOWED_DOMAIN}"):
        return func.HttpResponse(
            json.dumps({"error": f"Access restricted to @{ALLOWED_DOMAIN} accounts"}),
            status_code=403,
            mimetype="application/json",
        )
    return None


def _require_auth(req: func.HttpRequest) -> tuple[str | None, func.HttpResponse | None]:
    """Extract user_id from auth header or return 401."""
    user_id = req.headers.get("X-MS-CLIENT-PRINCIPAL-ID")
    if not user_id:
        return None, func.HttpResponse(
            json.dumps({"error": "Authentication required"}),
            status_code=401,
            mimetype="application/json",
        )
    return user_id, None


def _load_orchestrator():
    from orchestrator_factory import get_orchestrator

    return get_orchestrator()


def _init_error_response(exc: Exception) -> func.HttpResponse:
    """Return a generic 500 response; full traceback is logged server-side only."""
    logger.exception("Failed to initialize orchestrator: %s", exc)
    return func.HttpResponse(
        json.dumps({"error": "An internal error occurred. Please try again later."}),
        status_code=500,
        mimetype="application/json",
    )


def _require_admin(req: func.HttpRequest) -> func.HttpResponse | None:
    """Return a 403 if the user is not an admin. Returns None if authorized."""
    email = _get_user_email_from_principal(req).lower()
    if not ADMIN_EMAILS:
        return func.HttpResponse(
            json.dumps({"error": "Admin access is not configured"}),
            status_code=403,
            mimetype="application/json",
        )
    if email not in ADMIN_EMAILS:
        return func.HttpResponse(
            json.dumps({"error": "Admin access required"}),
            status_code=403,
            mimetype="application/json",
        )
    return None


def _load_repository():
    """Lazy-load the Cosmos DB repository."""
    try:
        from data.repository import CosmosRepository
    except ImportError:
        from src.data.repository import CosmosRepository
    return CosmosRepository()


def _json_default(obj):
    """Handle datetime serialization."""
    from datetime import datetime
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


@app.route(route="chat", methods=["POST"])
def chat(req: func.HttpRequest) -> func.HttpResponse:
    """
    POST /api/chat
    Body: { "message": "...", "userName": "...", "userEmail": "..." }
    Headers: X-MS-CLIENT-PRINCIPAL-ID (injected by SWA auth)

    Returns: { "reply": "..." }
    """
    denied = _check_domain(req)
    if denied:
        return denied

    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON body"}),
            status_code=400,
            mimetype="application/json",
        )

    user_id, auth_error = _require_auth(req)
    if auth_error:
        return auth_error

    user_name = body.get("userName", "User")
    auth_email = _get_user_email_from_principal(req)
    user_email = auth_email or body.get("userEmail", "")
    message = body.get("message", "")

    if len(message) > MAX_MESSAGE_LENGTH:
        return func.HttpResponse(
            json.dumps({"error": f"Message exceeds maximum length of {MAX_MESSAGE_LENGTH} characters"}),
            status_code=400,
            mimetype="application/json",
        )

    try:
        orchestrator = _load_orchestrator()
    except Exception as exc:
        return _init_error_response(exc)

    try:
        response = orchestrator.process_message(user_id, user_name, user_email, message)
    except Exception as exc:
        logger.exception("Error processing message for user %s: %s", user_id, exc)
        return func.HttpResponse(
            json.dumps({"error": "An error occurred processing your message. Please try again."}),
            status_code=500,
            mimetype="application/json",
        )

    return func.HttpResponse(
        json.dumps({"reply": response}),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="reset", methods=["POST"])
def reset(req: func.HttpRequest) -> func.HttpResponse:
    """
    POST /api/reset
    Clears the user's conversation thread and returns a welcome message.
    """
    denied = _check_domain(req)
    if denied:
        return denied

    user_id, auth_error = _require_auth(req)
    if auth_error:
        return auth_error

    try:
        body = req.get_json()
    except ValueError:
        body = {}

    user_name = body.get("userName", "User")
    auth_email = _get_user_email_from_principal(req)
    user_email = auth_email or body.get("userEmail", "")

    try:
        orchestrator = _load_orchestrator()
    except Exception as exc:
        return _init_error_response(exc)

    try:
        orchestrator.reset_thread(user_id)
        response = orchestrator.process_message(user_id, user_name, user_email, "")
    except Exception as exc:
        logger.exception("Error processing reset: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "An error occurred processing your request"}),
            status_code=500,
            mimetype="application/json",
        )

    return func.HttpResponse(
        json.dumps({"reply": response}),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="health", methods=["GET"])
def health(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/health — simple liveness check."""
    return func.HttpResponse(
        json.dumps({"status": "ok"}),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="whoami", methods=["GET"])
def whoami(req: func.HttpRequest) -> func.HttpResponse:
    """
    GET /api/whoami — TEMPORARY single-segment principal probe.
    Used to diagnose whether SWA Managed Functions can register
    multi-segment routes like /api/admin/*.
    **Remove before going public.**
    """
    principal_b64 = req.headers.get("X-MS-CLIENT-PRINCIPAL", "")
    info: dict = {
        "route": "whoami (single segment)",
        "has_principal_header": bool(principal_b64),
        "principal_id_header": req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", ""),
        "extracted_email": _get_user_email_from_principal(req),
        "admin_emails_configured": sorted(ADMIN_EMAILS),
    }
    if principal_b64:
        try:
            principal = json.loads(base64.b64decode(principal_b64))
            info["principal"] = {
                "userId": principal.get("userId"),
                "userDetails": principal.get("userDetails"),
                "identityProvider": principal.get("identityProvider"),
                "userRoles": principal.get("userRoles"),
                "claim_types": [c.get("typ") for c in principal.get("claims", [])],
            }
        except Exception as exc:
            info["principal_parse_error"] = repr(exc)
    info["domain_check_passes"] = bool(
        info["extracted_email"]
        and info["extracted_email"].lower().endswith(f"@{ALLOWED_DOMAIN}")
    )
    info["admin_check_passes"] = (
        info["extracted_email"].lower() in ADMIN_EMAILS if info["extracted_email"] else False
    )
    return func.HttpResponse(
        json.dumps(info, indent=2, default=str),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="admin/whoami", methods=["GET"])
def admin_whoami(req: func.HttpRequest) -> func.HttpResponse:
    """
    GET /api/admin/whoami — TEMPORARY: shows what the function sees about the
    authenticated user. Behind SWA auth (authenticated role required) but
    bypasses _check_domain and _require_admin so we can diagnose why admin
    calls are failing. **Remove before going public.**
    """
    principal_b64 = req.headers.get("X-MS-CLIENT-PRINCIPAL", "")
    info: dict = {
        "has_principal_header": bool(principal_b64),
        "principal_id_header": req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", ""),
        "extracted_email": _get_user_email_from_principal(req),
        "admin_emails_configured": sorted(ADMIN_EMAILS),
    }
    if principal_b64:
        try:
            principal = json.loads(base64.b64decode(principal_b64))
            info["principal"] = {
                "userId": principal.get("userId"),
                "userDetails": principal.get("userDetails"),
                "identityProvider": principal.get("identityProvider"),
                "userRoles": principal.get("userRoles"),
                "claim_types": [c.get("typ") for c in principal.get("claims", [])],
                "first_few_claim_values": {
                    c.get("typ", ""): c.get("val", "")
                    for c in principal.get("claims", [])[:15]
                    if c.get("typ", "").endswith(("name", "username", "emailaddress", "upn"))
                },
            }
        except Exception as exc:
            info["principal_parse_error"] = repr(exc)
    info["domain_check_passes"] = bool(
        info["extracted_email"]
        and info["extracted_email"].lower().endswith(f"@{ALLOWED_DOMAIN}")
    )
    info["admin_check_passes"] = (
        info["extracted_email"].lower() in ADMIN_EMAILS if info["extracted_email"] else False
    )
    return func.HttpResponse(
        json.dumps(info, indent=2, default=str),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="diag", methods=["GET"])
def diag(req: func.HttpRequest) -> func.HttpResponse:
    """
    GET /api/diag — TEMPORARY diagnostic endpoint.

    Returns details of any failure when initializing the orchestrator and
    listing the Foundry agents. Reveals env-var presence (but not values),
    the auth credential type that DefaultAzureCredential resolved to, and
    full stack traces for any exception. **Remove before going public.**
    """
    import traceback

    info: dict = {
        "env_present": {
            "AZURE_AI_PROJECT_CONNECTION_STRING": bool(
                os.environ.get("AZURE_AI_PROJECT_CONNECTION_STRING")
            ),
            "AZURE_AI_SP_CLIENT_ID": bool(os.environ.get("AZURE_AI_SP_CLIENT_ID")),
            "AZURE_CLIENT_ID": bool(os.environ.get("AZURE_CLIENT_ID")),
            "AZURE_CLIENT_SECRET": bool(os.environ.get("AZURE_CLIENT_SECRET")),
            "COSMOS_ENDPOINT": bool(os.environ.get("COSMOS_ENDPOINT")),
            "MSI_ENDPOINT": bool(os.environ.get("MSI_ENDPOINT")),
            "IDENTITY_ENDPOINT": bool(os.environ.get("IDENTITY_ENDPOINT")),
            "WEBSITE_INSTANCE_ID": bool(os.environ.get("WEBSITE_INSTANCE_ID")),
            "ADMIN_EMAILS_count": len(ADMIN_EMAILS),
        },
    }
    try:
        orchestrator = _load_orchestrator()
        info["orchestrator_init"] = "ok"
        try:
            agents = list(orchestrator.client.list_agents())
            info["agents"] = [{"name": a.name, "id": a.id} for a in agents]
        except Exception as exc:
            info["list_agents_error"] = repr(exc)
            info["list_agents_trace"] = traceback.format_exc()
    except Exception as exc:
        info["orchestrator_init_error"] = repr(exc)
        info["orchestrator_init_trace"] = traceback.format_exc()

    # Exercise admin data path
    try:
        import asyncio
        repo = _load_repository()
        info["repo_init"] = "ok"
        try:
            mentors = asyncio.run(repo.get_all_mentors())
            info["mentors_count"] = len(mentors)
            if mentors:
                info["mentors_sample_dump"] = mentors[0].model_dump(mode="json")
        except Exception as exc:
            info["mentors_error"] = repr(exc)
            info["mentors_trace"] = traceback.format_exc()
        try:
            mentees = asyncio.run(repo.get_all_mentees())
            info["mentees_count"] = len(mentees)
        except Exception as exc:
            info["mentees_error"] = repr(exc)
            info["mentees_trace"] = traceback.format_exc()
        try:
            matches = asyncio.run(repo.get_all_matches())
            info["matches_count"] = len(matches)
        except Exception as exc:
            info["matches_error"] = repr(exc)
            info["matches_trace"] = traceback.format_exc()
    except Exception as exc:
        info["repo_init_error"] = repr(exc)
        info["repo_init_trace"] = traceback.format_exc()

    return func.HttpResponse(
        json.dumps(info, indent=2, default=str),
        status_code=200,
        mimetype="application/json",
    )


# ---------------------------------------------------------------------------
# Admin endpoints
# ---------------------------------------------------------------------------

@app.route(route="admin/mentors", methods=["GET", "POST"])
def admin_mentors(req: func.HttpRequest) -> func.HttpResponse:
    """
    GET  /api/admin/mentors — list all mentors.
    POST /api/admin/mentors — add or update a mentor.

    Both methods share a route because the Python v2 Functions worker
    does not reliably dispatch when two separate functions register the
    same route with different methods.
    """
    denied = _check_domain(req)
    if denied:
        return denied
    _, auth_error = _require_auth(req)
    if auth_error:
        return auth_error
    admin_error = _require_admin(req)
    if admin_error:
        return admin_error

    if req.method == "GET":
        try:
            import asyncio
            repo = _load_repository()
            mentors = asyncio.run(repo.get_all_mentors())
            data = [m.model_dump(mode="json") for m in mentors]
            return func.HttpResponse(
                json.dumps({"mentors": data, "count": len(data)}, default=_json_default),
                status_code=200,
                mimetype="application/json",
            )
        except Exception as exc:
            logger.exception("Error listing mentors: %s", exc)
            return func.HttpResponse(
                json.dumps({"error": "Failed to retrieve mentors"}),
                status_code=500,
                mimetype="application/json",
            )

    # POST
    try:
        body = req.get_json()
    except ValueError:
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON body"}),
            status_code=400,
            mimetype="application/json",
        )

    required = ["name", "email"]
    missing = [f for f in required if not body.get(f)]
    if missing:
        return func.HttpResponse(
            json.dumps({"error": f"Missing required fields: {', '.join(missing)}"}),
            status_code=400,
            mimetype="application/json",
        )

    try:
        import asyncio
        from data.models import MentorProfile
    except ImportError:
        import asyncio
        from src.data.models import MentorProfile

    try:
        repo = _load_repository()
        mentor = MentorProfile(
            name=body["name"],
            email=body["email"],
            alias=body.get("alias", ""),
            location=body.get("location", ""),
            open_to_in_person=body.get("open_to_in_person", False),
            business_function=body.get("business_function", ""),
            education_level=body.get("education_level", ""),
            team=body.get("team", ""),
            current_work_summary=body.get("current_work_summary", ""),
            hobbies=body.get("hobbies", []),
            mentoring_areas=body.get("mentoring_areas", []),
            erg_affiliation=body.get("erg_affiliation", []),
            interesting_fact=body.get("interesting_fact", ""),
            max_mentees=body.get("max_mentees", 3),
        )
        asyncio.run(repo.create_mentor(mentor))
        return func.HttpResponse(
            json.dumps({"success": True, "mentor_id": mentor.id, "name": mentor.name}, default=_json_default),
            status_code=201,
            mimetype="application/json",
        )
    except Exception as exc:
        logger.exception("Error creating mentor: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to create mentor"}),
            status_code=500,
            mimetype="application/json",
        )


@app.route(route="admin/mentees", methods=["GET"])
def admin_list_mentees(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/admin/mentees — list all mentees."""
    denied = _check_domain(req)
    if denied:
        return denied
    _, auth_error = _require_auth(req)
    if auth_error:
        return auth_error
    admin_error = _require_admin(req)
    if admin_error:
        return admin_error

    try:
        import asyncio
        repo = _load_repository()
        mentees = asyncio.run(repo.get_all_mentees())
        data = [m.model_dump(mode="json") for m in mentees]
        return func.HttpResponse(
            json.dumps({"mentees": data, "count": len(data)}, default=_json_default),
            status_code=200,
            mimetype="application/json",
        )
    except Exception as exc:
        logger.exception("Error listing mentees: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to retrieve mentees"}),
            status_code=500,
            mimetype="application/json",
        )


@app.route(route="admin/matches", methods=["GET"])
def admin_list_matches(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/admin/matches — list all matches."""
    denied = _check_domain(req)
    if denied:
        return denied
    _, auth_error = _require_auth(req)
    if auth_error:
        return auth_error
    admin_error = _require_admin(req)
    if admin_error:
        return admin_error

    try:
        import asyncio
        repo = _load_repository()
        matches = asyncio.run(repo.get_all_matches())
        data = [m.model_dump(mode="json") for m in matches]
        return func.HttpResponse(
            json.dumps({"matches": data, "count": len(data)}, default=_json_default),
            status_code=200,
            mimetype="application/json",
        )
    except Exception as exc:
        logger.exception("Error listing matches: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to retrieve matches"}),
            status_code=500,
            mimetype="application/json",
        )


@app.route(route="admin/matches/{match_id}", methods=["DELETE"])
def admin_delete_match(req: func.HttpRequest) -> func.HttpResponse:
    """DELETE /api/admin/matches/{match_id} — delete a match."""
    denied = _check_domain(req)
    if denied:
        return denied
    _, auth_error = _require_auth(req)
    if auth_error:
        return auth_error
    admin_error = _require_admin(req)
    if admin_error:
        return admin_error

    match_id = req.route_params.get("match_id")
    if not match_id:
        return func.HttpResponse(
            json.dumps({"error": "match_id is required"}),
            status_code=400,
            mimetype="application/json",
        )

    try:
        import asyncio
        repo = _load_repository()
        deleted = asyncio.run(repo.delete_match(match_id))
        if deleted:
            return func.HttpResponse(
                json.dumps({"success": True, "match_id": match_id}),
                status_code=200,
                mimetype="application/json",
            )
        else:
            return func.HttpResponse(
                json.dumps({"error": "Match not found"}),
                status_code=404,
                mimetype="application/json",
            )
    except Exception as exc:
        logger.exception("Error deleting match %s: %s", match_id, exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to delete match"}),
            status_code=500,
            mimetype="application/json",
        )


@app.route(route="admin/stats", methods=["GET"])
def admin_stats(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/admin/stats — dashboard statistics."""
    denied = _check_domain(req)
    if denied:
        return denied
    _, auth_error = _require_auth(req)
    if auth_error:
        return auth_error
    admin_error = _require_admin(req)
    if admin_error:
        return admin_error

    try:
        import asyncio
        repo = _load_repository()
        mentors = asyncio.run(repo.get_all_mentors())
        mentees = asyncio.run(repo.get_all_mentees())
        matches = asyncio.run(repo.get_all_matches())

        total_capacity = sum(m.max_mentees for m in mentors)
        used_capacity = sum(m.current_mentees for m in mentors)
        matched_mentees = sum(1 for m in mentees if m.matched_mentor_id)

        return func.HttpResponse(
            json.dumps({
                "mentors": len(mentors),
                "mentees": len(mentees),
                "matches": len(matches),
                "matched_mentees": matched_mentees,
                "unmatched_mentees": len(mentees) - matched_mentees,
                "total_capacity": total_capacity,
                "remaining_capacity": total_capacity - used_capacity,
            }),
            status_code=200,
            mimetype="application/json",
        )
    except Exception as exc:
        logger.exception("Error computing stats: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "Failed to compute statistics"}),
            status_code=500,
            mimetype="application/json",
        )
