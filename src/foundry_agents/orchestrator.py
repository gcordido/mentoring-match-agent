"""
Mentoring Orchestrator using Azure AI Foundry Agent Service.

This module sets up the multi-agent system using the connected agents pattern.
The orchestrator delegates to specialized agents for intake, profile building, and matching.

Uses the stable ``azure-ai-agents`` SDK (AgentsClient).
"""

import asyncio
import json
import os
import time
from typing import Optional

from azure.identity import ClientSecretCredential, DefaultAzureCredential
from azure.ai.agents import AgentsClient
from azure.ai.agents.models import (
    AgentThread,
    ConnectedAgentDetails,
    ConnectedAgentToolDefinition,
    FunctionToolDefinition,
    ToolOutput,
)

from .prompts import (
    ORCHESTRATOR_PROMPT,
    INTAKE_AGENT_PROMPT,
    PROFILE_BUILDER_PROMPT,
    MATCHING_AGENT_PROMPT,
)
from .tools import MentorTools, TOOL_DEFINITIONS


def _parse_connection_string(conn_str: str) -> str:
    """Convert a legacy connection string to an endpoint URL for AgentsClient."""
    parts = conn_str.split(";")
    if len(parts) == 4:
        base_url = parts[0] if parts[0].startswith("https://") else f"https://{parts[0]}"
        subscription_id = parts[1]
        resource_group = parts[2]
        project_name = parts[3]
        return (
            f"{base_url}/agents/v1.0/subscriptions/{subscription_id}"
            f"/resourceGroups/{resource_group}/providers"
            f"/Microsoft.MachineLearningServices/workspaces/{project_name}"
        )
    return conn_str  # Already a full URL


def _run_async(coro):
    """Run an async coroutine from synchronous code.

    Handles the case where an event loop may or may not already be running.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    # If called from within a running loop, spin up a worker thread.
    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class MentoringOrchestrator:
    """
    Multi-agent orchestrator for the mentoring matching system.

    Uses Azure AI Foundry Agent Service with the connected agents pattern:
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
        self.orchestrator_agent = None
        self.intake_agent = None
        self.profile_builder_agent = None
        self.matching_agent = None

        # Thread management
        self.threads: dict[str, AgentThread] = {}

        self._client: Optional[AgentsClient] = None

    @property
    def client(self) -> AgentsClient:
        """Lazy initialization of the AgentsClient."""
        if self._client is None:
            if not self.connection_string:
                raise ValueError(
                    "Azure AI Foundry project connection string is required. "
                    "Set AZURE_AI_PROJECT_CONNECTION_STRING environment variable."
                )
            # Prefer explicit ClientSecretCredential when env vars are set
            # (SWA managed functions doesn't support managed identity)
            # Note: AZURE_TENANT_ID is reserved by SWA, so we use APP_TENANT_ID
            tenant_id = os.getenv("AZURE_TENANT_ID") or os.getenv("APP_TENANT_ID")
            client_id = os.getenv("AZURE_CLIENT_ID")
            client_secret = os.getenv("AZURE_CLIENT_SECRET")
            if tenant_id and client_id and client_secret:
                credential = ClientSecretCredential(tenant_id, client_id, client_secret)
            else:
                credential = DefaultAzureCredential()
            endpoint = _parse_connection_string(self.connection_string)
            self._client = AgentsClient(
                endpoint=endpoint,
                credential=credential,
            )
        return self._client

    # ------------------------------------------------------------------
    # Helper to convert dict-based tool definitions to model objects
    # ------------------------------------------------------------------
    @staticmethod
    def _to_function_tool_definitions(
        tool_dicts: list[dict],
    ) -> list[FunctionToolDefinition]:
        """Convert TOOL_DEFINITIONS dicts to FunctionToolDefinition objects."""
        return [
            FunctionToolDefinition(function=t["function"])
            for t in tool_dicts
        ]

    # ------------------------------------------------------------------
    # Agent lifecycle
    # ------------------------------------------------------------------

    # Agent names used for lookup / creation
    _AGENT_NAMES = {
        "intake": "intake_agent",
        "profile_builder": "profile_builder",
        "matching": "matching_agent",
        "orchestrator": "mentoring_orchestrator",
    }

    def _find_existing_agents(self) -> dict[str, object]:
        """Look up already-created agents by name. Returns {name: Agent}."""
        found: dict[str, object] = {}
        for agent in self.client.list_agents():
            if agent.name in self._AGENT_NAMES.values():
                found[agent.name] = agent
        return found

    def setup_agents(self):
        """
        Ensure all agents exist in the Foundry Agent Service.

        Looks up existing agents by name first. Only creates agents that
        don't already exist — avoids duplicates on every cold start.
        """
        existing = self._find_existing_agents()

        # 1. Intake Agent (no tools)
        if self._AGENT_NAMES["intake"] in existing:
            self.intake_agent = existing[self._AGENT_NAMES["intake"]]
            print(f"Found existing Intake Agent: {self.intake_agent.id}")
        else:
            self.intake_agent = self.client.create_agent(
                model=self.model_deployment,
                name=self._AGENT_NAMES["intake"],
                instructions=INTAKE_AGENT_PROMPT,
            )
            print(f"Created Intake Agent: {self.intake_agent.id}")

        # 2. Profile Builder Agent (with save tool)
        if self._AGENT_NAMES["profile_builder"] in existing:
            self.profile_builder_agent = existing[self._AGENT_NAMES["profile_builder"]]
            print(f"Found existing Profile Builder Agent: {self.profile_builder_agent.id}")
        else:
            profile_tool_dicts = [
                t for t in TOOL_DEFINITIONS
                if t["function"]["name"] == "save_mentee_profile"
            ]
            self.profile_builder_agent = self.client.create_agent(
                model=self.model_deployment,
                name=self._AGENT_NAMES["profile_builder"],
                instructions=PROFILE_BUILDER_PROMPT,
                tools=self._to_function_tool_definitions(profile_tool_dicts),
            )
            print(f"Created Profile Builder Agent: {self.profile_builder_agent.id}")

        # 3. Matching Agent (with mentor tools)
        if self._AGENT_NAMES["matching"] in existing:
            self.matching_agent = existing[self._AGENT_NAMES["matching"]]
            print(f"Found existing Matching Agent: {self.matching_agent.id}")
        else:
            matching_tool_dicts = [
                t for t in TOOL_DEFINITIONS
                if t["function"]["name"] in {
                    "get_available_mentors", "create_match", "get_mentor_details"
                }
            ]
            self.matching_agent = self.client.create_agent(
                model=self.model_deployment,
                name=self._AGENT_NAMES["matching"],
                instructions=MATCHING_AGENT_PROMPT,
                tools=self._to_function_tool_definitions(matching_tool_dicts),
            )
            print(f"Created Matching Agent: {self.matching_agent.id}")

        # 4. Orchestrator with connected agents
        if self._AGENT_NAMES["orchestrator"] in existing:
            self.orchestrator_agent = existing[self._AGENT_NAMES["orchestrator"]]
            print(f"Found existing Orchestrator Agent: {self.orchestrator_agent.id}")
        else:
            connected_agent_tools = [
                ConnectedAgentToolDefinition(
                    connected_agent=ConnectedAgentDetails(
                        id=self.intake_agent.id,
                        name=self._AGENT_NAMES["intake"],
                        description="Welcomes new mentees and collects consent for the mentoring program.",
                    ),
                ),
                ConnectedAgentToolDefinition(
                    connected_agent=ConnectedAgentDetails(
                        id=self.profile_builder_agent.id,
                        name=self._AGENT_NAMES["profile_builder"],
                        description="Gathers mentee information through conversation and saves their profile.",
                    ),
                ),
                ConnectedAgentToolDefinition(
                    connected_agent=ConnectedAgentDetails(
                        id=self.matching_agent.id,
                        name=self._AGENT_NAMES["matching"],
                        description="Analyzes mentee profile and finds the best mentor match from available mentors.",
                    ),
                ),
            ]

            self.orchestrator_agent = self.client.create_agent(
                model=self.model_deployment,
                name=self._AGENT_NAMES["orchestrator"],
                instructions=ORCHESTRATOR_PROMPT,
                tools=connected_agent_tools,
            )
            print(f"Created Orchestrator Agent: {self.orchestrator_agent.id}")

    # ------------------------------------------------------------------
    # Thread management
    # ------------------------------------------------------------------
    def get_or_create_thread(self, user_id: str) -> AgentThread:
        """Get existing thread for user or create a new one."""
        if user_id not in self.threads:
            thread = self.client.threads.create()
            self.threads[user_id] = thread
        return self.threads[user_id]

    def reset_thread(self, user_id: str):
        """Reset a user's conversation thread."""
        if user_id in self.threads:
            del self.threads[user_id]

    # ------------------------------------------------------------------
    # Message processing
    # ------------------------------------------------------------------
    def process_message(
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
            self.setup_agents()

        thread = self.get_or_create_thread(user_id)

        # Add context as system-like prefix on the first interaction
        context_prefix = ""
        if not message:
            context_prefix = f"[Context: user_name={user_name}, user_email={user_email}]\n"
            message = "Hello, I'd like to join the mentoring program."

        # Add user message to thread
        self.client.messages.create(
            thread_id=thread.id,
            role="user",
            content=context_prefix + message,
        )

        # Run the orchestrator agent
        run = self.client.runs.create(
            thread_id=thread.id,
            agent_id=self.orchestrator_agent.id,
        )

        # Poll for completion, handling tool calls along the way
        while run.status in ("queued", "in_progress", "requires_action"):
            if run.status == "requires_action":
                tool_outputs = self._handle_tool_calls(run)
                run = self.client.runs.submit_tool_outputs(
                    thread_id=thread.id,
                    run_id=run.id,
                    tool_outputs=tool_outputs,
                )
            else:
                time.sleep(0.5)
                run = self.client.runs.get(thread_id=thread.id, run_id=run.id)

        if run.status == "failed":
            return "I'm sorry, something went wrong. Please try again or type 'restart' to start over."

        # Retrieve the latest assistant message
        last = self.client.messages.get_last_message_text_by_role(
            thread_id=thread.id,
            role="assistant",
        )
        if last:
            return last.text.value

        return "I'm sorry, I didn't get a response. Please try again."

    # ------------------------------------------------------------------
    # Tool-call handling
    # ------------------------------------------------------------------
    def _handle_tool_calls(self, run) -> list[ToolOutput]:
        """Handle tool calls from the agent."""
        tool_outputs: list[ToolOutput] = []

        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
            function_name = tool_call.function.name
            arguments = tool_call.function.arguments
            args = json.loads(arguments) if arguments else {}

            # Route to appropriate tool (methods are async, call via helper)
            if function_name == "get_available_mentors":
                result = _run_async(self.tools.get_available_mentors())
            elif function_name == "save_mentee_profile":
                result = _run_async(self.tools.save_mentee_profile(**args))
            elif function_name == "create_match":
                result = _run_async(self.tools.create_match(**args))
            elif function_name == "get_mentor_details":
                result = _run_async(self.tools.get_mentor_details(**args))
            else:
                result = json.dumps({"error": f"Unknown tool: {function_name}"})

            tool_outputs.append(
                ToolOutput(tool_call_id=tool_call.id, output=result)
            )

        return tool_outputs

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def cleanup(self):
        """Delete all created agents (for cleanup/testing)."""
        if self._client:
            for agent in [
                self.orchestrator_agent,
                self.matching_agent,
                self.profile_builder_agent,
                self.intake_agent,
            ]:
                if agent:
                    try:
                        self._client.delete_agent(agent.id)
                        print(f"Deleted agent: {agent.id}")
                    except Exception as e:
                        print(f"Error deleting agent {agent.id}: {e}")
