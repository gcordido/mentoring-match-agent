"""
Mentoring Orchestrator using Azure AI Foundry Agent Service.

Uses a code-based state machine to route messages to the appropriate
sub-agent (intake → profile_builder → matching).  Each sub-agent runs
independently via the Foundry Agent Service; orchestration logic lives
in Python, not in a connected-agents AI agent.

Agent creation is handled separately by ``scripts/provision_agents.py``.
Uses the ``azure-ai-agents`` SDK (AgentsClient).
"""

import asyncio
import concurrent.futures
import json
import logging
import os
import re
import threading
import time
from typing import Optional

logger = logging.getLogger(__name__)

from azure.identity import ClientSecretCredential, DefaultAzureCredential
from azure.ai.agents import AgentsClient
from azure.ai.agents.models import (
    ToolOutput,
)

from .tools import MentorTools

# Max seconds to wait for a single tool call (DB query, API call, etc.)
TOOL_CALL_TIMEOUT = 30

# Fast-path consent keywords (checked before LLM call)
_CONSENT_KEYWORDS = {
    "yes", "yeah", "yep", "yup", "yupp", "ya", "yass", "yas",
    "sure", "ok", "okay", "k", "kk", "y", "yea",
    "absolutely", "definitely", "of course", "let's go", "lets go",
    "go ahead", "i agree", "sounds good", "si", "please", "ready",
    "let's do it", "lets do it", "i consent", "for sure", "why not",
    "i'm down", "im down", "bet", "down", "totally",
    "i'm in", "im in", "count me in", "let's roll", "lets roll",
    "affirmative", "roger", "uh huh", "uhuh", "mhm", "mhmm",
    "do it", "go for it", "100", "100%", "fine", "alright", "aight",
}

# Fast-path decline keywords
_DECLINE_KEYWORDS = {
    "no", "nope", "nah", "no thanks", "no thank you", "not interested",
    "i don't want to", "i dont want to", "pass", "not now", "decline",
    "i refuse", "no way", "never", "not for me", "i'm good", "im good",
}

# Ambiguous keywords — user needs more information
_AMBIGUOUS_KEYWORDS = {
    "maybe", "not sure", "tell me more", "what is this", "what's this",
    "idk", "i don't know", "i dont know", "depends", "possibly",
    "can you explain", "how does it work", "what do you mean",
    "hmm", "hm", "let me think", "thinking", "perhaps",
}

# Permissive affirmation regex. Matches replies that *open* with an
# affirmation pattern — covers natural variants the keyword set doesn't
# (drawn-out spellings, emoji, casual interjections). Anchored at the
# start so a reply like "no, sure I'm kidding" isn't caught as YES; the
# decline check runs first anyway.
_AFFIRM_PATTERN = re.compile(
    r"^("
    r"y+(e+(s+|p+|a+h*)?|u+p+|a+|o+|ass+)"          # y, ya, yo, yas, yass, yes, yep, yup, yeah
    r"|sure|absolutely|definitely|of\s+cou?rse"
    r"|ok+|kk+|k|aye|aight|alright|ight"
    r"|mhmm*|uh+[-\s]?u?h+|mm+h*"
    r"|cool|word|bet|fine|good|great"
    r"|i'?m\s+(in|down|game|ready)"
    r"|count\s+me\s+in|let'?s\s+(go|do\s+it|roll|start)"
    r"|go\s+(ahead|for\s+it)"
    r"|do\s+it|please|ready|totally"
    r"|si|claro|por\s+supuesto|dale|vale"
    r"|💯|👍|✅|🙌|👌|🆗"
    r")",
    re.IGNORECASE | re.UNICODE,
)

# Negation veto — if any of these appear as a whole word, an
# otherwise-affirmative-looking reply is NOT consent.
_NEGATION_PATTERN = re.compile(
    r"\b(no|not|nope|nah|never|pass|decline|refuse|cant|can't|won't|wont)\b",
    re.IGNORECASE,
)

# Conversation stages
STAGE_INTAKE = "intake"
STAGE_PROFILE = "profile"
STAGE_MATCHING = "matching"
STAGE_COMPLETE = "complete"

# Consent detection: explicit marker from intake agent
_CONSENT_MARKER = "[CONSENT_GIVEN]"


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
    return conn_str


def _run_async(coro, timeout: float = TOOL_CALL_TIMEOUT):
    """Run an async coroutine from synchronous code with a timeout."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, coro)
        return future.result(timeout=timeout)


class MentoringOrchestrator:
    """
    Multi-agent orchestrator for the mentoring matching system.

    Uses a Python state machine to coordinate three Foundry agents:
    - Intake Agent: welcomes user and collects consent
    - Profile Builder: gathers mentee information
    - Matching Agent: finds best mentor match
    """

    def __init__(
        self,
        project_connection_string: Optional[str] = None,
        model_deployment: str = "gpt-5.2",
    ):
        self.connection_string = project_connection_string or os.getenv(
            "AZURE_AI_PROJECT_CONNECTION_STRING"
        )
        self.model_deployment = model_deployment
        self.tools = MentorTools()

        # Agent references (loaded on first use)
        self.intake_agent = None
        self.profile_builder_agent = None
        self.matching_agent = None

        # Per-user state (protected by _lock).
        # ``_user_threads`` stores Foundry thread *IDs* (strings) rather
        # than ``AgentThread`` objects so the dict can be serialised to
        # Cosmos for resumption after SWA worker recycles.
        self._lock = threading.Lock()
        self._user_stages: dict[str, str] = {}
        self._user_threads: dict[str, dict[str, str]] = {}
        self._mentee_ids: dict[str, str] = {}

        self._client: Optional[AgentsClient] = None

    @property
    def client(self) -> AgentsClient:
        """Lazy initialization of the AgentsClient.

        Auth precedence:
          1. Explicit service principal via AZURE_AI_SP_* env vars (for local dev
             or scenarios where managed identity isn't available).
          2. DefaultAzureCredential, which on the SWA resolves to the
             system-assigned managed identity.

        Note: AZURE_CLIENT_ID / AZURE_CLIENT_SECRET on the SWA are EasyAuth
        (user sign-in) credentials and are intentionally NOT used for service
        auth — that app has no service principal in our tenant.
        """
        if self._client is None:
            if not self.connection_string:
                raise ValueError(
                    "Azure AI Foundry project connection string is required. "
                    "Set AZURE_AI_PROJECT_CONNECTION_STRING environment variable."
                )
            tenant_id = os.getenv("AZURE_AI_SP_TENANT_ID")
            client_id = os.getenv("AZURE_AI_SP_CLIENT_ID")
            client_secret = os.getenv("AZURE_AI_SP_CLIENT_SECRET")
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
    # Agent lifecycle
    # ------------------------------------------------------------------

    _AGENT_NAMES = {
        "intake": "intake_agent",
        "profile_builder": "profile_builder",
        "matching": "matching_agent",
    }

    def _find_existing_agents(self) -> dict[str, object]:
        """Look up already-created agents by name."""
        found: dict[str, object] = {}
        for agent in self.client.list_agents():
            if agent.name in self._AGENT_NAMES.values():
                found[agent.name] = agent
        return found

    def setup_agents(self):
        """Look up pre-provisioned agents. Raises RuntimeError if any missing."""
        existing = self._find_existing_agents()

        self.intake_agent = existing.get(self._AGENT_NAMES["intake"])
        self.profile_builder_agent = existing.get(self._AGENT_NAMES["profile_builder"])
        self.matching_agent = existing.get(self._AGENT_NAMES["matching"])

        missing = [n for n in self._AGENT_NAMES.values() if n not in existing]
        if missing:
            raise RuntimeError(
                f"Missing pre-provisioned agents: {', '.join(missing)}. "
                f"Run 'python scripts/provision_agents.py' to create them."
            )
        logger.info("Loaded %d agents from AI Foundry", len(existing))

    # ------------------------------------------------------------------
    # Per-user state helpers
    # ------------------------------------------------------------------

    def _get_stage(self, user_id: str) -> str:
        self._hydrate_state(user_id)
        with self._lock:
            return self._user_stages.get(user_id, STAGE_INTAKE)

    def _set_stage(self, user_id: str, stage: str):
        self._hydrate_state(user_id)
        with self._lock:
            self._user_stages[user_id] = stage
        self._persist_state(user_id)

    def _get_agent_for_stage(self, stage: str):
        """Return the agent object for a given stage."""
        return {
            STAGE_INTAKE: self.intake_agent,
            STAGE_PROFILE: self.profile_builder_agent,
            STAGE_MATCHING: self.matching_agent,
        }.get(stage)

    def _get_or_create_thread_id(self, user_id: str, stage: str) -> str:
        """Get or create a Foundry thread *ID* for a (user, stage) pair."""
        self._hydrate_state(user_id)
        created = False
        with self._lock:
            user_threads = self._user_threads.setdefault(user_id, {})
            if stage not in user_threads:
                thread = self.client.threads.create()
                user_threads[stage] = thread.id
                created = True
            thread_id = user_threads[stage]
        if created:
            self._persist_state(user_id)
        return thread_id

    def reset_thread(self, user_id: str):
        """Reset all state for a user (in-memory cache + Cosmos row)."""
        self._clear_user_state(user_id)

    def _set_mentee_id(self, user_id: str, mentee_id: str):
        self._hydrate_state(user_id)
        with self._lock:
            self._mentee_ids[user_id] = mentee_id
        self._persist_state(user_id)

    def _hydrate_state(self, user_id: str) -> None:
        """Load state from Cosmos into the in-memory cache on first
        access for ``user_id``. See orchestrator_v2 for full rationale."""
        with self._lock:
            if user_id in self._user_stages or user_id in self._mentee_ids \
                    or user_id in self._user_threads:
                return
            self._user_stages.setdefault(user_id, STAGE_INTAKE)

        try:
            state = _run_async(self.tools.repository.get_user_state(user_id))
        except Exception:
            logger.warning(
                "v1 get_user_state failed for user %s; serving in-memory state",
                user_id, exc_info=True,
            )
            return

        if not state:
            return

        with self._lock:
            self._user_stages[user_id] = state.get("stage", STAGE_INTAKE)
            mentee_id = state.get("mentee_id")
            if mentee_id:
                self._mentee_ids[user_id] = mentee_id
            threads = state.get("threads") or {}
            if threads:
                self._user_threads[user_id] = dict(threads)

    def _persist_state(self, user_id: str) -> None:
        """Write the current cached state for ``user_id`` to Cosmos."""
        with self._lock:
            doc = {
                "stage": self._user_stages.get(user_id, STAGE_INTAKE),
                "mentee_id": self._mentee_ids.get(user_id),
                "threads": dict(self._user_threads.get(user_id, {})),
            }
        try:
            _run_async(self.tools.repository.upsert_user_state(user_id, doc))
        except Exception:
            logger.warning(
                "v1 upsert_user_state failed for user %s (cache still warm)",
                user_id, exc_info=True,
            )

    def _clear_user_state(self, user_id: str) -> None:
        """Wipe state for a user: in-memory cache + Cosmos row."""
        with self._lock:
            self._user_threads.pop(user_id, None)
            self._user_stages.pop(user_id, None)
            self._mentee_ids.pop(user_id, None)
        try:
            _run_async(self.tools.repository.delete_user_state(user_id))
        except Exception:
            logger.warning(
                "v1 delete_user_state failed for user %s (will TTL-purge)",
                user_id, exc_info=True,
            )

    def _classify_consent(self, message: str) -> str:
        """Classify a user reply to the consent question.

        Returns ``'yes'``, ``'no'``, or ``'unclear'``. The classifier is
        intentionally permissive about YES — the goal is to recognise
        *any* affirmation that implies "let's move forward", not just a
        closed set of words. Layers, in order:

        1. **Decline first.** Any reply that contains an explicit
           negation/decline is treated as NO. Zero tolerance for false
           positives here — we never want to move forward when the user
           said no.
        2. **Genuine ambiguity.** Replies that are questions or contain
           explicit hesitation markers go to UNCLEAR so we can re-ask.
        3. **Permissive affirmation.** Keyword set, lenient phrase
           match, *and* a regex heuristic for affirmation patterns
           (``y…``, ``mhm``, ``aye``, emoji, etc.). Any of these wins,
           provided no negation is present.
        4. **LLM fallback.** Only invoked for natural-language replies
           that didn't match the heuristics above. The prompt biases
           toward YES on ambiguity (the user is already in chat and
           opted in; the worst case is they bail in the next turn).
        """
        if not message:
            return "unclear"

        normalized = message.lower().strip()
        if not normalized:
            return "unclear"

        stripped = normalized.rstrip("!.,?…")
        padded = f" {stripped} "

        # 1. Explicit decline — strict, runs first.
        if stripped in _DECLINE_KEYWORDS:
            return "no"
        if any(f" {kw} " in padded for kw in _DECLINE_KEYWORDS):
            return "no"

        # 2. Ambiguous / question-asking.
        if stripped in _AMBIGUOUS_KEYWORDS:
            return "unclear"
        if any(f" {kw} " in padded for kw in _AMBIGUOUS_KEYWORDS):
            return "unclear"
        # Reply ends in a question mark but doesn't open with an
        # affirmation ("ok?" should still count as yes, "what's this?"
        # should be unclear).
        if normalized.endswith("?") and not _AFFIRM_PATTERN.match(stripped):
            return "unclear"

        # 3. Permissive affirmation: keyword set, phrase match, regex.
        if stripped in _CONSENT_KEYWORDS:
            return "yes"
        if any(f" {kw} " in padded for kw in _CONSENT_KEYWORDS):
            return "yes"
        if _AFFIRM_PATTERN.match(stripped) and not _NEGATION_PATTERN.search(stripped):
            return "yes"

        # 4. LLM fallback for natural language ("I think so", "sounds
        #    great let's do it", etc.). Permissive prompt: bias to YES.
        try:
            from openai import AzureOpenAI

            oai = AzureOpenAI(
                azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", ""),
                api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
                api_version="2024-12-01-preview",
            )
            completion = oai.chat.completions.create(
                model=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5.2"),
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are a consent classifier for an opt-in mentoring "
                            "intake chat. The user was asked: "
                            '"Can I ask you a few questions to find your perfect '
                            'match?" Classify their reply.\n\n'
                            "- YES: ANY affirmation, willingness, agreement, or "
                            "casual assent — including informal replies like "
                            "'yup', 'k', 'sure why not', 'go for it', 'mhm', "
                            "'aight', emojis like 👍 ✅, or anything that implies "
                            "they're ready to start.\n"
                            "- NO: an explicit refusal, decline, or 'not now / "
                            "not interested'. Only classify NO when there is no "
                            "doubt the user is declining.\n"
                            "- UNCLEAR: only when the user is genuinely asking a "
                            "clarifying question, saying something off-topic, or "
                            "expressing real hesitation.\n\n"
                            "When in doubt between YES and UNCLEAR, prefer YES — "
                            "the user is already engaged and can opt out in the "
                            "next turn. Respond with exactly one word: YES, NO, "
                            "or UNCLEAR."
                        ),
                    },
                    {"role": "user", "content": message},
                ],
                max_tokens=5,
                temperature=0,
            )
            answer = (
                completion.choices[0].message.content or ""
            ).strip().upper().rstrip(".,!?")
            if answer.startswith("YES"):
                return "yes"
            elif answer.startswith("NO"):
                return "no"
            else:
                return "unclear"
        except Exception:
            logger.warning(
                "Consent LLM classifier unavailable; defaulting to 'unclear'",
                exc_info=True,
            )
            return "unclear"

    # ------------------------------------------------------------------
    # Message processing
    # ------------------------------------------------------------------

    def _send_to_agent(
        self, user_id: str, user_name: str, user_email: str,
        stage: str, content: str,
    ) -> str:
        """Send a message to a stage's agent and return its response."""
        agent = self._get_agent_for_stage(stage)
        thread_id = self._get_or_create_thread_id(user_id, stage)

        self.client.messages.create(
            thread_id=thread_id, role="user", content=content,
        )
        run = self.client.runs.create(
            thread_id=thread_id, agent_id=agent.id,
        )

        timeout_seconds = 90
        start_time = time.monotonic()
        while run.status in ("queued", "in_progress", "requires_action"):
            if time.monotonic() - start_time > timeout_seconds:
                try:
                    self.client.runs.cancel(thread_id=thread_id, run_id=run.id)
                except Exception:
                    pass
                return ""

            if run.status == "requires_action":
                tool_outputs, _ = self._handle_tool_calls(
                    run, user_id, stage,
                )
                run = self.client.runs.submit_tool_outputs(
                    thread_id=thread_id, run_id=run.id,
                    tool_outputs=tool_outputs,
                )
            else:
                time.sleep(0.5)
                run = self.client.runs.get(thread_id=thread_id, run_id=run.id)

        if run.status == "failed":
            return ""

        last = self.client.messages.get_last_message_text_by_role(
            thread_id=thread_id, role="assistant"
        )
        return last.text.value if last else ""

    def process_message(
        self,
        user_id: str,
        user_name: str,
        user_email: str,
        message: str,
        user_token: Optional[str] = None,
    ) -> str:
        """Process a user message through the state-machine orchestrator.

        ``user_token`` is accepted for backward compatibility with the
        previous email-auth scheme but is no longer used — email auth
        is via the backend's managed identity.
        """
        if not self.intake_agent:
            self.setup_agents()

        # Check database for existing match (survives restarts/redeployments)
        if user_email:
            try:
                existing_mentee = _run_async(
                    self.tools.repository.get_mentee_by_email(user_email)
                )
                if existing_mentee:
                    if existing_mentee.matched_mentor_id:
                        # Already matched — wipe any lingering session state.
                        self._clear_user_state(user_id)
                        try:
                            mentor = _run_async(
                                self.tools.repository.get_mentor(
                                    existing_mentee.matched_mentor_id
                                )
                            )
                            mentor_info = f"**{mentor.name}** ({mentor.team})" if mentor else "your assigned mentor"
                        except Exception:
                            mentor_info = "your assigned mentor"
                        return (
                            "You've already been matched with a mentor! 🎉\n\n"
                            f"**Your mentor:** {mentor_info}\n\n"
                            "If you have questions, reach out to the program coordinators."
                        )
                    else:
                        # Profile exists but not matched — resume at matching stage
                        self._set_mentee_id(user_id, existing_mentee.id)
                        self._set_stage(user_id, STAGE_MATCHING)
            except Exception:
                logger.debug("DB lookup failed for %s — falling through to normal flow", user_email)

        stage = self._get_stage(user_id)

        if stage == STAGE_COMPLETE:
            return (
                "You've already been matched with a mentor! 🎉 "
                "If you need to start over, click the Restart button."
            )

        # Handle intake stage — static welcome + consent classification
        if stage == STAGE_INTAKE:
            if not message:
                # Static welcome — instant, no AI call
                first_name = user_name.split()[0] if user_name else "there"
                return (
                    f"Hey {first_name}! 👋 Welcome to the HOLA/SOMOS Mentoring Program.\n\n"
                    "We'll match you with a mentor based on your interests, hobbies, "
                    "and goals — not just work stuff.\n\n"
                    "Can I ask you a few questions to find your perfect match?"
                )
            else:
                consent = self._classify_consent(message)
                logger.info("Consent classification for user %s: %s", user_id, consent)
                if consent == "yes":
                    self._set_stage(user_id, STAGE_PROFILE)
                    response = "Thanks for agreeing! 🎉"

                    # Auto-start profile builder
                    try:
                        profile_response = self._send_to_agent(
                            user_id, user_name, user_email, STAGE_PROFILE,
                            f"[Context: user_name={user_name}, user_email={user_email}]\n"
                            "The intern has consented. Please start gathering their profile.",
                        )
                        if profile_response:
                            response = response + "\n\n" + profile_response
                    except Exception:
                        logger.warning("Failed to auto-start profile builder for user %s", user_id, exc_info=True)
                    return response
                else:
                    if consent == "no":
                        return (
                            "No worries at all! The mentoring program is completely optional. "
                            "If you change your mind, just come back anytime. 😊"
                        )
                    else:
                        # Unclear / ambiguous — re-explain *and* tell the
                        # user exactly what reply we're expecting so they
                        # aren't left guessing.
                        return (
                            "Just to make sure I caught that — I'm looking for a "
                            "**yes** or **no** so I know how to proceed. 🙂\n\n"
                            "Quick recap: the HOLA/SOMOS Mentoring Program pairs "
                            "you with a Microsoft mentor who shares your "
                            "interests and background. I'll ask a few fun "
                            "questions about your hobbies, goals, and what "
                            "you're looking for — then we'll find your perfect "
                            "match!\n\n"
                            "Reply **yes** to get started, or **no** if you'd "
                            "rather not right now."
                        )

        agent = self._get_agent_for_stage(stage)
        thread_id = self._get_or_create_thread_id(user_id, stage)

        # Build context prefix
        context_prefix = ""
        if not message:
            if stage == STAGE_MATCHING:
                with self._lock:
                    mentee_id = self._mentee_ids.get(user_id)
                if mentee_id:
                    context_prefix = f"[Context: mentee_id={mentee_id}]\n"
                    message = "Please find me the best mentor match."
                else:
                    context_prefix = (
                        f"[Context: user_name={user_name}, user_email={user_email}]\n"
                    )
                    message = "Hello, I'd like to join the mentoring program."
            else:
                context_prefix = (
                    f"[Context: user_name={user_name}, user_email={user_email}]\n"
                )
                message = "Hello, I'd like to join the mentoring program."
        elif stage == STAGE_MATCHING:
            with self._lock:
                mentee_id = self._mentee_ids.get(user_id)
            if mentee_id:
                context_prefix = f"[Context: mentee_id={mentee_id}]\n"

        # Send message to the current agent's thread
        self.client.messages.create(
            thread_id=thread_id,
            role="user",
            content=context_prefix + message,
        )

        # Run the agent
        run = self.client.runs.create(
            thread_id=thread_id,
            agent_id=agent.id,
        )

        # Track whether a stage transition was triggered by tool calls
        transition_triggered = False

        # Poll with timeout
        timeout_seconds = 90
        start_time = time.monotonic()
        while run.status in ("queued", "in_progress", "requires_action"):
            if time.monotonic() - start_time > timeout_seconds:
                try:
                    self.client.runs.cancel(thread_id=thread_id, run_id=run.id)
                except Exception:
                    pass
                return (
                    "I'm sorry, the request took too long to process. "
                    "Please try again or type 'restart' to start over."
                )

            if run.status == "requires_action":
                tool_outputs, did_transition = self._handle_tool_calls(
                    run, user_id, stage,
                )
                if did_transition:
                    transition_triggered = True
                run = self.client.runs.submit_tool_outputs(
                    thread_id=thread_id,
                    run_id=run.id,
                    tool_outputs=tool_outputs,
                )
            else:
                time.sleep(0.5)
                run = self.client.runs.get(thread_id=thread_id, run_id=run.id)

        if run.status == "failed":
            logger.error("Agent run failed for user %s: %s", user_id, getattr(run, "last_error", "unknown"))
            return (
                "I'm sorry, something went wrong. "
                "Please try again or click Restart to start over."
            )

        # Get the agent's response
        last = self.client.messages.get_last_message_text_by_role(
            thread_id=thread_id, role="assistant"
        )
        response = last.text.value if last else ""

        if not response:
            response = ""

        # Profile→matching transition: auto-run the matching agent so the
        # user gets the match in the same turn (no manual "yes" needed).
        if (
            transition_triggered
            and stage == STAGE_PROFILE
            and self._get_stage(user_id) == STAGE_MATCHING
        ):
            matching_text = self._run_matching_after_profile(
                user_id=user_id,
                user_name=user_name,
                user_email=user_email,
            )
            response = (response.rstrip() + "\n\n---\n\n" + matching_text).strip()

        if not response:
            return "I'm sorry, I didn't get a response. Please try again."

        return response

    def _run_matching_after_profile(
        self,
        user_id: str,
        user_name: str,
        user_email: str,
    ) -> str:
        """Invoke the matching agent right after profile save.

        Returns the matching agent's response, or a clear retry hint if
        the run fails (whether by exception or by a generic error
        string surfaced through ``process_message``).
        """
        retry_hint = (
            "✅ Your profile is saved. I had trouble looking up your match "
            "just now — please reply **yes** to try again."
        )
        try:
            matching_text = self.process_message(
                user_id=user_id,
                user_name=user_name,
                user_email=user_email,
                message="",
            )
        except Exception as exc:
            logger.warning(
                "Auto-matching after profile save failed for user %s: %s",
                user_id, exc, exc_info=True,
            )
            return retry_hint

        if not matching_text or matching_text.startswith(
            (
                "I'm sorry, something went wrong",
                "I'm sorry, I didn't get a response",
                "I'm sorry, the request took too long",
            )
        ):
            return retry_hint
        return matching_text

    # ------------------------------------------------------------------
    # Tool-call handling
    # ------------------------------------------------------------------

    def _handle_tool_calls(
        self, run, user_id: str, stage: str,
    ) -> tuple[list[ToolOutput], bool]:
        """Handle tool calls. Returns (outputs, did_stage_transition)."""
        tool_outputs: list[ToolOutput] = []
        did_transition = False

        for tool_call in run.required_action.submit_tool_outputs.tool_calls:
            function_name = tool_call.function.name
            arguments = tool_call.function.arguments
            args = json.loads(arguments) if arguments else {}

            try:
                if function_name == "get_available_mentors":
                    result = _run_async(self.tools.get_available_mentors())
                elif function_name == "save_mentee_profile":
                    result = _run_async(self.tools.save_mentee_profile(**args))
                    try:
                        result_data = json.loads(result)
                        if result_data.get("success") and result_data.get("mentee_id"):
                            self._set_mentee_id(user_id, result_data["mentee_id"])
                            self._set_stage(user_id, STAGE_MATCHING)
                            did_transition = True
                    except (json.JSONDecodeError, KeyError):
                        pass
                elif function_name == "create_match":
                    # Strip legacy confidence_score if the agent still sends it;
                    # scoring is server-side now.
                    args.pop("confidence_score", None)
                    result = _run_async(self.tools.create_match(**args))
                    try:
                        result_data = json.loads(result)
                        if result_data.get("success"):
                            # Match created — wipe all session state so no
                            # PII lingers in the conversations container.
                            self._clear_user_state(user_id)
                            did_transition = True
                    except (json.JSONDecodeError, KeyError):
                        pass
                elif function_name == "find_best_match":
                    result = _run_async(self.tools.find_best_match(**args))
                elif function_name == "get_mentor_details":
                    result = _run_async(self.tools.get_mentor_details(**args))
                else:
                    result = json.dumps({"error": f"Unknown tool: {function_name}"})
            except (TimeoutError, concurrent.futures.TimeoutError):
                result = json.dumps({"error": f"Tool '{function_name}' timed out"})
            except Exception as exc:
                result = json.dumps({"error": f"Tool '{function_name}' failed: {str(exc)}"})

            tool_outputs.append(
                ToolOutput(tool_call_id=tool_call.id, output=result)
            )

        return tool_outputs, did_transition
