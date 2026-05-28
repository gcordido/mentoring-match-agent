#!/usr/bin/env python3
"""Provision Foundry V2 agents for the mentoring match program.

Targets the **new Foundry Agent Service** (``azure-ai-projects>=2.0``).
Counterpart to ``scripts/provision_agents.py`` (which targets v1 / classic).

Run once during v2 bootstrap. The runtime orchestrator (``orchestrator_v2``)
looks up agents by name — it does NOT create them.

Usage:
    python scripts/provision_agents_v2.py              # Create if missing
    python scripts/provision_agents_v2.py --recreate   # New version of all 3
    python scripts/provision_agents_v2.py --list

Models (per plan):
    - intake_agent_v2     : gpt-5-mini   (cheap classifier)
    - profile_builder_v2  : gpt-5-mini   (structured Q&A)
    - matching_agent_v2   : gpt-5.2      (multi-step reasoning)
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dotenv import load_dotenv
load_dotenv()

from azure.identity import ClientSecretCredential, DefaultAzureCredential
from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool, PromptAgentDefinition

from foundry_agents.prompts import (
    INTAKE_AGENT_PROMPT,
    PROFILE_BUILDER_PROMPT,
    MATCHING_AGENT_PROMPT,
)
from foundry_agents.tools import TOOL_DEFINITIONS


AGENT_NAMES = {
    "intake": "intake-agent-v2",
    "profile_builder": "profile-builder-v2",
    "matching": "matching-agent-v2",
}

MODELS = {
    "intake": "gpt-5-mini",
    "profile_builder": "gpt-5-mini",
    "matching": "gpt-5.2",
}


def get_project() -> AIProjectClient:
    endpoint = os.getenv("AZURE_AI_PROJECT_ENDPOINT_V2")
    if not endpoint:
        print("ERROR: AZURE_AI_PROJECT_ENDPOINT_V2 not set")
        sys.exit(1)

    tenant_id = os.getenv("AZURE_AI_SP_TENANT_ID")
    client_id = os.getenv("AZURE_AI_SP_CLIENT_ID")
    client_secret = os.getenv("AZURE_AI_SP_CLIENT_SECRET")
    if tenant_id and client_id and client_secret:
        credential = ClientSecretCredential(tenant_id, client_id, client_secret)
    else:
        credential = DefaultAzureCredential()

    return AIProjectClient(endpoint=endpoint, credential=credential)


def _function_tools_for(names: set[str]) -> list[FunctionTool]:
    tools = []
    for t in TOOL_DEFINITIONS:
        fn = t["function"]
        if fn["name"] in names:
            tools.append(FunctionTool(
                name=fn["name"],
                description=fn["description"],
                parameters=fn["parameters"],
            ))
    return tools


def existing_names(project: AIProjectClient) -> set[str]:
    try:
        return {a.name for a in project.agents.list()}
    except Exception:
        return set()


def create_version(project: AIProjectClient, key: str, definition: PromptAgentDefinition):
    name = AGENT_NAMES[key]
    agent_version = project.agents.create_version(
        agent_name=name,
        definition=definition,
    )
    print(f"  Created/updated: {name} (version {agent_version.version}, model {MODELS[key]})")
    return agent_version


def provision(project: AIProjectClient, force_new_version: bool = False):
    existing = existing_names(project)

    intake_def = PromptAgentDefinition(
        model=MODELS["intake"],
        instructions=INTAKE_AGENT_PROMPT,
        tools=[],
    )
    profile_def = PromptAgentDefinition(
        model=MODELS["profile_builder"],
        instructions=PROFILE_BUILDER_PROMPT,
        tools=_function_tools_for({"save_mentee_profile"}),
    )
    matching_def = PromptAgentDefinition(
        model=MODELS["matching"],
        instructions=MATCHING_AGENT_PROMPT,
        tools=_function_tools_for({
            "get_available_mentors", "find_best_match",
            "create_match", "get_mentor_details",
        }),
    )

    for key, definition in (
        ("intake", intake_def),
        ("profile_builder", profile_def),
        ("matching", matching_def),
    ):
        name = AGENT_NAMES[key]
        if name in existing and not force_new_version:
            print(f"  Skipped (already exists): {name}")
            continue
        create_version(project, key, definition)


def cmd_list(project: AIProjectClient):
    found = []
    for a in project.agents.list():
        if a.name in AGENT_NAMES.values():
            found.append(a)
    if not found:
        print("No v2 mentoring agents found.")
        return
    print(f"Found {len(found)} v2 agent(s):")
    for a in found:
        print(f"  {a.name}")
    missing = set(AGENT_NAMES.values()) - {a.name for a in found}
    if missing:
        print(f"\nMissing: {', '.join(missing)}")
    else:
        print("\nAll 3 v2 agents present ✓")


def main():
    parser = argparse.ArgumentParser(description="Provision Foundry V2 agents")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--list", action="store_true")
    group.add_argument("--recreate", action="store_true",
                       help="Create a new version of every agent (does NOT delete prior versions)")
    args = parser.parse_args()

    project = get_project()

    if args.list:
        cmd_list(project)
    else:
        provision(project, force_new_version=args.recreate)
        print("\nAll v2 agents provisioned ✓")


if __name__ == "__main__":
    main()
