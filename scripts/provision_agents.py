#!/usr/bin/env python3
"""Provision AI Foundry agents for the mentoring match program.

Run this script once during setup or after changing agent prompts/tools.
The runtime orchestrator will look up agents by name — it does NOT create them.

Usage:
    python scripts/provision_agents.py              # Create agents if they don't exist
    python scripts/provision_agents.py --recreate   # Delete and recreate all agents
    python scripts/provision_agents.py --delete     # Delete all agents
    python scripts/provision_agents.py --list       # List existing agents

Content Safety:
    Content filtering is applied at the Azure OpenAI deployment level, not per-agent.
    Ensure the GPT-5.1 deployment in Azure AI Foundry has content filters enabled
    (they are ON by default). To customize thresholds, go to:
    Azure AI Foundry → Project → Deployments → gpt-5.1 → Content filters.
    Additional input validation is enforced in the API layer (function_app.py).
"""

import argparse
import sys
import os

# Add src/ to path so we can import project modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from dotenv import load_dotenv
load_dotenv()

from azure.identity import ClientSecretCredential, DefaultAzureCredential
from azure.ai.agents import AgentsClient
from azure.ai.agents.models import (
    ConnectedAgentDetails,
    ConnectedAgentToolDefinition,
    FunctionToolDefinition,
)

from foundry_agents.prompts import (
    ORCHESTRATOR_PROMPT,
    INTAKE_AGENT_PROMPT,
    PROFILE_BUILDER_PROMPT,
    MATCHING_AGENT_PROMPT,
)
from foundry_agents.tools import TOOL_DEFINITIONS


# Agent names — must match what the orchestrator looks up
AGENT_NAMES = {
    "intake": "intake_agent",
    "profile_builder": "profile_builder",
    "matching": "matching_agent",
    "orchestrator": "mentoring_orchestrator",
}

MODEL = "gpt-5.1"


def get_client() -> AgentsClient:
    """Create an AgentsClient using the same auth as the orchestrator."""
    conn_str = os.getenv("AZURE_AI_PROJECT_CONNECTION_STRING")
    if not conn_str:
        print("ERROR: AZURE_AI_PROJECT_CONNECTION_STRING not set")
        sys.exit(1)

    # Parse connection string to endpoint URL
    parts = conn_str.split(";")
    if len(parts) == 4:
        base_url = parts[0] if parts[0].startswith("https://") else f"https://{parts[0]}"
        endpoint = (
            f"{base_url}/agents/v1.0/subscriptions/{parts[1]}"
            f"/resourceGroups/{parts[2]}/providers"
            f"/Microsoft.MachineLearningServices/workspaces/{parts[3]}"
        )
    else:
        endpoint = conn_str

    # Use ClientSecretCredential if available, else DefaultAzureCredential
    tenant_id = os.getenv("AZURE_TENANT_ID") or os.getenv("APP_TENANT_ID")
    client_id = os.getenv("AZURE_CLIENT_ID")
    client_secret = os.getenv("AZURE_CLIENT_SECRET")
    if tenant_id and client_id and client_secret:
        credential = ClientSecretCredential(tenant_id, client_id, client_secret)
    else:
        credential = DefaultAzureCredential()

    return AgentsClient(endpoint=endpoint, credential=credential)


def find_existing(client: AgentsClient) -> dict[str, object]:
    """Find agents by name. Returns {name: Agent}."""
    found = {}
    for agent in client.list_agents():
        if agent.name in AGENT_NAMES.values():
            found[agent.name] = agent
    return found


def to_function_tools(tool_dicts: list[dict]) -> list[FunctionToolDefinition]:
    """Convert TOOL_DEFINITIONS dicts to FunctionToolDefinition objects."""
    return [FunctionToolDefinition(function=t["function"]) for t in tool_dicts]


def create_agents(client: AgentsClient) -> dict[str, object]:
    """Create all 4 agents. Returns {name: Agent}."""
    agents = {}

    # 1. Intake Agent (no tools)
    agents["intake"] = client.create_agent(
        model=MODEL,
        name=AGENT_NAMES["intake"],
        instructions=INTAKE_AGENT_PROMPT,
    )
    print(f"  Created: {AGENT_NAMES['intake']} ({agents['intake'].id})")

    # 2. Profile Builder Agent
    profile_tools = to_function_tools([
        t for t in TOOL_DEFINITIONS if t["function"]["name"] == "save_mentee_profile"
    ])
    agents["profile_builder"] = client.create_agent(
        model=MODEL,
        name=AGENT_NAMES["profile_builder"],
        instructions=PROFILE_BUILDER_PROMPT,
        tools=profile_tools,
    )
    print(f"  Created: {AGENT_NAMES['profile_builder']} ({agents['profile_builder'].id})")

    # 3. Matching Agent
    matching_tools = to_function_tools([
        t for t in TOOL_DEFINITIONS
        if t["function"]["name"] in {"get_available_mentors", "create_match", "get_mentor_details"}
    ])
    agents["matching"] = client.create_agent(
        model=MODEL,
        name=AGENT_NAMES["matching"],
        instructions=MATCHING_AGENT_PROMPT,
        tools=matching_tools,
    )
    print(f"  Created: {AGENT_NAMES['matching']} ({agents['matching'].id})")

    # 4. Orchestrator with connected agents
    connected_tools = [
        ConnectedAgentToolDefinition(
            connected_agent=ConnectedAgentDetails(
                id=agents["intake"].id,
                name=AGENT_NAMES["intake"],
                description="Welcomes new mentees and collects consent for the mentoring program.",
            ),
        ),
        ConnectedAgentToolDefinition(
            connected_agent=ConnectedAgentDetails(
                id=agents["profile_builder"].id,
                name=AGENT_NAMES["profile_builder"],
                description="Gathers mentee information through conversation and saves their profile.",
            ),
        ),
        ConnectedAgentToolDefinition(
            connected_agent=ConnectedAgentDetails(
                id=agents["matching"].id,
                name=AGENT_NAMES["matching"],
                description="Analyzes mentee profile and finds the best mentor match from available mentors.",
            ),
        ),
    ]
    agents["orchestrator"] = client.create_agent(
        model=MODEL,
        name=AGENT_NAMES["orchestrator"],
        instructions=ORCHESTRATOR_PROMPT,
        tools=connected_tools,
    )
    print(f"  Created: {AGENT_NAMES['orchestrator']} ({agents['orchestrator'].id})")

    return agents


def delete_agents(client: AgentsClient, existing: dict[str, object]):
    """Delete all known agents."""
    for name, agent in existing.items():
        try:
            client.delete_agent(agent.id)
            print(f"  Deleted: {name} ({agent.id})")
        except Exception as e:
            print(f"  Error deleting {name}: {e}")


def cmd_list(client: AgentsClient):
    """List existing agents."""
    existing = find_existing(client)
    if not existing:
        print("No mentoring agents found.")
        return
    print(f"Found {len(existing)} agent(s):")
    for name, agent in existing.items():
        print(f"  {name}: {agent.id}")
    # Check for missing
    missing = set(AGENT_NAMES.values()) - set(existing.keys())
    if missing:
        print(f"\nMissing agents: {', '.join(missing)}")
    else:
        print("\nAll 4 agents present ✓")


def cmd_create(client: AgentsClient):
    """Create agents (skip if they already exist)."""
    existing = find_existing(client)
    all_names = set(AGENT_NAMES.values())
    existing_names = set(existing.keys())

    if all_names == existing_names:
        print("All 4 agents already exist:")
        for name, agent in existing.items():
            print(f"  {name}: {agent.id}")
        print("\nUse --recreate to delete and recreate them.")
        return

    if existing:
        print(f"Found {len(existing)} existing agent(s), creating missing ones...")
        # Delete existing first to avoid orphaned agents with stale connected-agent refs
        print("Deleting existing agents first (connected agents need fresh IDs)...")
        delete_agents(client, existing)

    print("Creating agents...")
    create_agents(client)
    print("\nAll agents provisioned ✓")


def cmd_recreate(client: AgentsClient):
    """Delete all agents and recreate them."""
    existing = find_existing(client)
    if existing:
        print(f"Deleting {len(existing)} existing agent(s)...")
        delete_agents(client, existing)

    print("Creating agents...")
    create_agents(client)
    print("\nAll agents recreated ✓")


def cmd_delete(client: AgentsClient):
    """Delete all agents."""
    existing = find_existing(client)
    if not existing:
        print("No mentoring agents found.")
        return
    print(f"Deleting {len(existing)} agent(s)...")
    delete_agents(client, existing)
    print("Done ✓")


def main():
    parser = argparse.ArgumentParser(description="Provision AI Foundry agents")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true", help="List existing agents")
    group.add_argument("--recreate", action="store_true", help="Delete and recreate all agents")
    group.add_argument("--delete", action="store_true", help="Delete all agents")
    args = parser.parse_args()

    client = get_client()

    if args.list:
        cmd_list(client)
    elif args.recreate:
        cmd_recreate(client)
    elif args.delete:
        cmd_delete(client)
    else:
        cmd_create(client)


if __name__ == "__main__":
    main()
