"""
Azure Functions API layer for the Mentoring Match Agent.

This is the SWA Managed API — a thin HTTP shim over the Foundry orchestrator.
"""

import json
import logging
import azure.functions as func

from .orchestrator_factory import get_orchestrator

app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)
logger = logging.getLogger(__name__)


@app.route(route="chat", methods=["POST"])
async def chat(req: func.HttpRequest) -> func.HttpResponse:
    """
    POST /api/chat
    Body: { "message": "...", "userName": "...", "userEmail": "..." }
    Headers: X-MS-CLIENT-PRINCIPAL-ID (injected by SWA auth)

    Returns: { "reply": "..." }
    """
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

    orchestrator = await get_orchestrator()
    response = await orchestrator.process_message(user_id, user_name, user_email, message)

    return func.HttpResponse(
        json.dumps({"reply": response}),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="reset", methods=["POST"])
async def reset(req: func.HttpRequest) -> func.HttpResponse:
    """
    POST /api/reset
    Clears the user's conversation thread and returns a welcome message.
    """
    user_id = req.headers.get("X-MS-CLIENT-PRINCIPAL-ID", "anonymous")

    try:
        body = req.get_json()
    except ValueError:
        body = {}

    user_name = body.get("userName", "User")
    user_email = body.get("userEmail", "")

    orchestrator = await get_orchestrator()
    await orchestrator.reset_thread(user_id)
    response = await orchestrator.process_message(user_id, user_name, user_email, "")

    return func.HttpResponse(
        json.dumps({"reply": response}),
        status_code=200,
        mimetype="application/json",
    )


@app.route(route="health", methods=["GET"])
async def health(req: func.HttpRequest) -> func.HttpResponse:
    """GET /api/health — simple liveness check."""
    return func.HttpResponse(
        json.dumps({"status": "ok"}),
        status_code=200,
        mimetype="application/json",
    )
