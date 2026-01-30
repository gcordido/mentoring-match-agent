"""Bot Framework bot implementation - Thin adapter for Teams integration."""

from botbuilder.core import ActivityHandler, TurnContext
from botbuilder.schema import ChannelAccount

from ..foundry_agents import MentoringOrchestrator


class MentoringMatchBot(ActivityHandler):
    """
    Thin Bot Framework adapter for Microsoft Teams.
    
    Routes messages to Azure AI Foundry Agent Service.
    All orchestration logic is handled by the Foundry agents.
    """

    def __init__(self, orchestrator: MentoringOrchestrator = None):
        self.orchestrator = orchestrator or MentoringOrchestrator()

    async def on_members_added_activity(
        self, members_added: list[ChannelAccount], turn_context: TurnContext
    ):
        """Handle new members joining the conversation."""
        for member in members_added:
            if member.id != turn_context.activity.recipient.id:
                user_name = member.name or "there"
                user_id = member.id
                user_email = ""

                # Try to get email from Teams context
                if turn_context.activity.channel_id == "msteams":
                    try:
                        user_email = member.aad_object_id or ""
                    except Exception:
                        pass

                # Send welcome via orchestrator
                response = await self.orchestrator.process_message(
                    user_id=user_id,
                    user_name=user_name,
                    user_email=user_email,
                    message="",  # Empty triggers welcome flow
                )
                await turn_context.send_activity(response)

    async def on_message_activity(self, turn_context: TurnContext):
        """Handle incoming messages - route to Foundry Agent Service."""
        user_id = turn_context.activity.from_property.id
        user_name = turn_context.activity.from_property.name or "there"
        user_email = ""

        if turn_context.activity.channel_id == "msteams":
            try:
                user_email = turn_context.activity.from_property.aad_object_id or ""
            except Exception:
                pass

        message = turn_context.activity.text or ""

        # Handle reset command
        if message.lower().strip() in ["reset", "start over", "restart"]:
            await self.orchestrator.reset_thread(user_id)
            await turn_context.send_activity("Session reset. Let's start fresh!")
            response = await self.orchestrator.process_message(
                user_id=user_id,
                user_name=user_name,
                user_email=user_email,
                message="",
            )
            await turn_context.send_activity(response)
            return

        # Route to Foundry Agent Service
        response = await self.orchestrator.process_message(
            user_id=user_id,
            user_name=user_name,
            user_email=user_email,
            message=message,
        )

        await turn_context.send_activity(response)
