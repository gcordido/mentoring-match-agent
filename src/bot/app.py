"""Main entry point for the bot application."""

import os
import sys
from aiohttp import web
from aiohttp.web import Request, Response
from botbuilder.core import BotFrameworkAdapterSettings, BotFrameworkAdapter
from botbuilder.schema import Activity
from dotenv import load_dotenv

# Add src to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from bot.bot import MentoringMatchBot
from foundry_agents import MentoringOrchestrator

# Load environment variables
load_dotenv()

# Bot configuration
SETTINGS = BotFrameworkAdapterSettings(
    app_id=os.getenv("MICROSOFT_APP_ID", ""),
    app_password=os.getenv("MICROSOFT_APP_PASSWORD", ""),
)
ADAPTER = BotFrameworkAdapter(SETTINGS)


# Error handler
async def on_error(context, error):
    """Handle errors during bot processing."""
    print(f"[on_error] unhandled error: {error}", file=sys.stderr)
    await context.send_activity("Sorry, something went wrong. Please try again.")


ADAPTER.on_turn_error = on_error

# Initialize Foundry orchestrator and bot
ORCHESTRATOR = MentoringOrchestrator()
BOT = MentoringMatchBot(orchestrator=ORCHESTRATOR)


async def messages(req: Request) -> Response:
    """Handle incoming messages from Bot Framework."""
    if "application/json" in req.headers.get("Content-Type", ""):
        body = await req.json()
    else:
        return Response(status=415)

    activity = Activity().deserialize(body)
    auth_header = req.headers.get("Authorization", "")

    response = await ADAPTER.process_activity(activity, auth_header, BOT.on_turn)
    if response:
        return Response(
            status=response.status,
            body=response.body,
            content_type="application/json",
        )
    return Response(status=201)


async def health(req: Request) -> Response:
    """Health check endpoint."""
    return Response(text="OK", status=200)


async def on_startup(app):
    """Setup agents on application startup."""
    print("Setting up Foundry agents...")
    try:
        await ORCHESTRATOR.setup_agents()
        print("Foundry agents ready!")
    except Exception as e:
        print(f"Warning: Could not setup Foundry agents: {e}")
        print("Bot will attempt setup on first message.")


async def on_cleanup(app):
    """Cleanup agents on application shutdown."""
    print("Cleaning up Foundry agents...")
    await ORCHESTRATOR.cleanup()


def init_app():
    """Initialize the aiohttp application."""
    app = web.Application()
    app.router.add_post("/api/messages", messages)
    app.router.add_get("/health", health)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app


if __name__ == "__main__":
    app = init_app()
    port = int(os.getenv("PORT", 3978))
    print(f"Starting bot on port {port}...")
    web.run_app(app, host="0.0.0.0", port=port)
