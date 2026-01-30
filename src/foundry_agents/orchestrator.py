"""
Mentoring Orchestrator using Azure AI Foundry Agent Service.

This module sets up the multi-agent system using the connected agents pattern.
The orchestrator delegates to specialized agents for intake, profile building, and matching.
"""

import os
from typing import Optional
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import Agent, AgentThread, ThreadMessage

from .prompts import (
    ORCHESTRATOR_PROMPT,
    INTAKE_AGENT_PROMPT,
    PROFILE_BUILDER_PROMPT,
    MATCHING_AGENT_PROMPT,
)
from .tools import MentorTools, TOOL_DEFINITIONS


class MentoringOrchestrator:
    """
    Multi-agent orchestrator for the mentoring matching system.
    
    Uses Azure AI Foundry Agent Service with connected agents pattern:
    - Orchestrator (primary) coordinates the flow
    - Intake Agent (connected) handles welcome/consent
    - Profile Builder (connected) gathers mentee information
    - Matching Agent (connected) finds best mentor match
    """

    def __init__(
        self,
        project_connection_string: Optional[str] = None,
        model_deployment: str = "gpt-4o",
    ):
        """
        Initialize the orchestrator.
        
        Args:
            project_connection_string: Azure AI Foundry project connection string.
                                      Falls back to AZURE_AI_PROJECT_CONNECTION_STRING env var.
            model_deployment: Name of the model deployment to use.
        """
        self.connection_string = project_connection_string or os.getenv(
            "AZURE_AI_PROJECT_CONNECTION_STRING"
        )
        self.model_deployment = model_deployment
        self.tools = MentorTools()
        
        # Agent references (created on setup)
        self.orchestrator_agent: Optional[Agent] = None
        self.intake_agent: Optional[Agent] = None
        self.profile_builder_agent: Optional[Agent] = None
        self.matching_agent: Optional[Agent] = None
        
        # Thread management
        self.threads: dict[str, AgentThread] = {}
        
        self._client: Optional[AIProjectClient] = None

    @property
    def client(self) -> AIProjectClient:
        """Lazy initialization of the AI Project client."""
        if self._client is None:
            if not self.connection_string:
                raise ValueError(
                    "Azure AI Foundry project connection string is required. "
                    "Set AZURE_AI_PROJECT_CONNECTION_STRING environment variable."
                )
            credential = DefaultAzureCredential()
            self._client = AIProjectClient.from_connection_string(
                conn_str=self.connection_string,
                credential=credential,
            )
        return self._client

    async def setup_agents(self):
        """
        Create all agents in the Foundry Agent Service.
        
        This sets up:
        1. Intake Agent (no tools, just conversation)
        2. Profile Builder Agent (with save_mentee_profile tool)
        3. Matching Agent (with mentor query/match tools)
        4. Orchestrator Agent (with connected agents as tools)
        """
        agents_client = self.client.agents

        # 1. Create Intake Agent (no tools)
        self.intake_agent = await agents_client.create_agent(
            model=self.model_deployment,
            name="intake_agent",
            instructions=INTAKE_AGENT_PROMPT,
        )
        print(f"Created Intake Agent: {self.intake_agent.id}")

        # 2. Create Profile Builder Agent (with save tool)
        profile_tools = [t for t in TOOL_DEFINITIONS if t["function"]["name"] == "save_mentee_profile"]
        self.profile_builder_agent = await agents_client.create_agent(
            model=self.model_deployment,
            name="profile_builder",
            instructions=PROFILE_BUILDER_PROMPT,
            tools=profile_tools,
        )
        print(f"Created Profile Builder Agent: {self.profile_builder_agent.id}")

        # 3. Create Matching Agent (with mentor tools)
        matching_tools = [t for t in TOOL_DEFINITIONS if t["function"]["name"] in [
            "get_available_mentors", "create_match", "get_mentor_details"
        ]]
        self.matching_agent = await agents_client.create_agent(
            model=self.model_deployment,
            name="matching_agent",
            instructions=MATCHING_AGENT_PROMPT,
            tools=matching_tools,
        )
        print(f"Created Matching Agent: {self.matching_agent.id}")

        # 4. Create Orchestrator with connected agents
        connected_agent_tools = [
            {
                "type": "connected_agent",
                "connected_agent": {
                    "id": self.intake_agent.id,
                    "name": "intake_agent",
                    "description": "Welcomes new mentees and collects consent for the mentoring program.",
                },
            },
            {
                "type": "connected_agent",
                "connected_agent": {
                    "id": self.profile_builder_agent.id,
                    "name": "profile_builder",
                    "description": "Gathers mentee information through conversation and saves their profile.",
                },
            },
            {
                "type": "connected_agent",
                "connected_agent": {
                    "id": self.matching_agent.id,
                    "name": "matching_agent",
                    "description": "Analyzes mentee profile and finds the best mentor match from available mentors.",
                },
            },
        ]

        self.orchestrator_agent = await agents_client.create_agent(
            model=self.model_deployment,
            name="mentoring_orchestrator",
            instructions=ORCHESTRATOR_PROMPT,
            tools=connected_agent_tools,
        )
        print(f"Created Orchestrator Agent: {self.orchestrator_agent.id}")

    async def get_or_create_thread(self, user_id: str) -> AgentThread:
        """Get existing thread for user or create a new one."""
        if user_id not in self.threads:
            thread = await self.client.agents.create_thread()
            self.threads[user_id] = thread
        return self.threads[user_id]

    async def process_message(
        self,
        user_id: str,
        user_name: str,
        user_email: str,
        message: str,
    ) -> str:
        """
        Process a message from the user through the orchestrator.
        
        Args:
            user_id: Unique identifier for the user
            user_name: User's display name
            user_email: User's email address
            message: The user's message
            
        Returns:
            The agent's response text
        """
        if not self.orchestrator_agent:
            await self.setup_agents()

        thread = await self.get_or_create_thread(user_id)
        agents_client = self.client.agents

        # Add context as system-like prefix if this is first message in thread
        context_prefix = ""
        if not message:  # First interaction
            context_prefix = f"[Context: user_name={user_name}, user_email={user_email}]\n"
            message = "Hello, I'd like to join the mentoring program."

        # Add user message to thread
        await agents_client.create_message(
            thread_id=thread.id,
            role="user",
            content=context_prefix + message,
        )

        # Run the orchestrator agent
        run = await agents_client.create_run(
            thread_id=thread.id,
            assistant_id=self.orchestrator_agent.id,
        )

        # Wait for completion and handle tool calls
        while run.status in ["queued", "in_progress", "requires_action"]:
            if run.status == "requires_action":
                # Handle tool calls
                tool_outputs = await self._handle_tool_calls(run)
                run = await agents_client.submit_tool_outputs(
                    thread_id=thread.id,
                    run_id=run.id,
                    tool_outputs=tool_outputs,
                )
            else:
                import asyncio
                await asyncio.sleep(0.5)
                run = await agents_client.get_run(thread_id=thread.id, run_id=run.id)

        if run.status == "failed":
            return "I'm sorry, something went wrong. Please try again or type 'restart' to start over."

        # Get the latest assistant message
        messages = await agents_client.list_messages(thread_id=thread.id)
        for msg in messages.data:
            if msg.role == "assistant":
                return msg.content[0].text.value

        return "I'm sorry, I didn't get a response. Please try again."

    async def _handle_tool_calls(self, run) -> list[dict]:
        """Handle tool calls from the agent."""
        tool_outputs = []

        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
            function_name = tool_call.function.name
            arguments = tool_call.function.arguments

            import json
            args = json.loads(arguments) if arguments else {}

            # Route to appropriate tool
            if function_name == "get_available_mentors":
                result = await self.tools.get_available_mentors()
            elif function_name == "save_mentee_profile":
                result = await self.tools.save_mentee_profile(**args)
            elif function_name == "create_match":
                result = await self.tools.create_match(**args)
            elif function_name == "get_mentor_details":
                result = await self.tools.get_mentor_details(**args)
            else:
                result = json.dumps({"error": f"Unknown tool: {function_name}"})

            tool_outputs.append({
                "tool_call_id": tool_call.id,
                "output": result,
            })

        return tool_outputs

    async def reset_thread(self, user_id: str):
        """Reset a user's conversation thread."""
        if user_id in self.threads:
            del self.threads[user_id]

    async def cleanup(self):
        """Delete all created agents (for cleanup/testing)."""
        if self._client:
            agents_client = self._client.agents
            for agent in [self.orchestrator_agent, self.matching_agent, 
                         self.profile_builder_agent, self.intake_agent]:
                if agent:
                    try:
                        await agents_client.delete_agent(agent.id)
                        print(f"Deleted agent: {agent.id}")
                    except Exception as e:
                        print(f"Error deleting agent {agent.id}: {e}")
