"""
Azure Functions API layer for the Mentoring Match Agent.

This is the SWA Managed API — a thin HTTP shim over the Foundry orchestrator.
"""

import base64
import json
import logging
import azure.functions as func

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
logger = logging.getLogger(__name__)

ALLOWED_DOMAIN = "microsoft.com"
MAX_MESSAGE_LENGTH = 2000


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
    """Return a 500 with the actual exception for debugging."""
    import traceback
    tb = traceback.format_exception(type(exc), exc, exc.__traceback__)
    detail = "".join(tb[-3:])  # Last 3 frames
    logger.exception("Failed to initialize orchestrator: %s", exc)
    return func.HttpResponse(
        json.dumps({"error": f"API initialization failure", "detail": str(exc), "trace": detail}),
        status_code=500,
        mimetype="application/json",
    )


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
        import traceback
        tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)[-3:])
        logger.exception("Error processing message: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "An error occurred processing your message", "detail": str(exc), "trace": tb}),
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
