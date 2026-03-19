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


def _load_orchestrator():
    from orchestrator_factory import get_orchestrator

    return get_orchestrator()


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

    user_id = req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", "anonymous")
    user_name = body.get("userName", "User")
    user_email = body.get("userEmail", "")
    message = body.get("message", "")

    try:
        orchestrator = _load_orchestrator()
    except Exception as exc:
        logger.exception("Failed to initialize orchestrator: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "API initialization failure"}),
            status_code=500,
            mimetype="application/json",
        )

    try:
        response = orchestrator.process_message(user_id, user_name, user_email, message)
    except Exception as exc:
        logger.exception("Error processing message: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "An error occurred processing your message"}),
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

    user_id = req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", "anonymous")

    try:
        body = req.get_json()
    except ValueError:
        body = {}

    user_name = body.get("userName", "User")
    user_email = body.get("userEmail", "")

    try:
        orchestrator = _load_orchestrator()
    except Exception as exc:
        logger.exception("Failed to initialize orchestrator: %s", exc)
        return func.HttpResponse(
            json.dumps({"error": "API initialization failure"}),
            status_code=500,
            mimetype="application/json",
        )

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


@app.route(route="debug-auth", methods=["GET"])
def debug_auth(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/debug-auth — temporary endpoint to inspect SWA auth headers."""
    principal_b64 = req.headers.get("X-MS-CLIENT-PRINCIPAL", "")
    principal_id = req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", "")
    principal_name = req.headers.get("X-MS-CLIENT-PRINCIPAL-NAME", "")
    principal_idp = req.headers.get("X-MS-CLIENT-PRINCIPAL-IDP", "")

    decoded = None
    if principal_b64:
        try:
            decoded = json.loads(base64.b64decode(principal_b64))
        except Exception as e:
            decoded = {"decode_error": str(e)}

    email = _get_user_email_from_principal(req)

    # Check which credential env vars are available
    import os
    env_check = {
        "AZURE_TENANT_ID": bool(os.getenv("AZURE_TENANT_ID")),
        "APP_TENANT_ID": bool(os.getenv("APP_TENANT_ID")),
        "AZURE_CLIENT_ID": bool(os.getenv("AZURE_CLIENT_ID")),
        "AZURE_CLIENT_SECRET": bool(os.getenv("AZURE_CLIENT_SECRET")),
        "AZURE_AI_PROJECT_CONNECTION_STRING": bool(os.getenv("AZURE_AI_PROJECT_CONNECTION_STRING")),
        "COSMOS_ENDPOINT": bool(os.getenv("COSMOS_ENDPOINT")),
        "COSMOS_KEY": bool(os.getenv("COSMOS_KEY")),
    }

    return func.HttpResponse(
        json.dumps({
            "principal_id": principal_id,
            "principal_name": principal_name,
            "principal_idp": principal_idp,
            "extracted_email": email,
            "domain_check_pass": bool(email and email.lower().endswith(f"@{ALLOWED_DOMAIN}")),
            "decoded_principal": decoded,
            "env_vars_set": env_check,
        }, indent=2),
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
