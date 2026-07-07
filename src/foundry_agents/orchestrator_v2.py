"""
Mentoring Orchestrator V2 — Azure AI Foundry (new Agent stack).

Uses the new Foundry Agent stack:
  - ``azure-ai-projects>=2.0`` with ``AIProjectClient``
  - OpenAI Responses API via ``project.get_openai_client()``
  - **Conversations** (replaces threads) — one per (user_id, stage)
  - **Responses** (replaces runs) — synchronous, returns ``output[]`` with
    ``function_call`` items that we dispatch via :class:`MentorTools`
  - **Agent references** — agents are authored in the Foundry portal under the
    new project; we reference them by name (and optional version) from the
    response request

The v1 orchestrator (``orchestrator.py``) targets the classic hub-based
Foundry. Both can coexist; ``orchestrator_factory.py`` chooses one at runtime
via the ``USE_FOUNDRY_V2`` env var.

Endpoint env var: ``AZURE_AI_PROJECT_ENDPOINT_V2`` (format:
``https://<account>.services.ai.azure.com/api/projects/<project>``).

Agent names in the portal (with ``-v2`` suffix for clarity, hyphens because
the new API rejects underscores in agent names):
  - ``intake-agent-v2``
  - ``profile-builder-v2``
  - ``matching-agent-v2``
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

from azure.identity import ClientSecretCredential, DefaultAzureCredential
from azure.ai.projects import AIProjectClient

from .tools import MentorTools

logger = logging.getLogger(__name__)

# Max seconds to wait for a single tool call (DB query, API call, etc.)
TOOL_CALL_TIMEOUT = 30

# Cap on consecutive Responses turns inside one tool-call loop. Prevents
# runaway tool loops if an agent misbehaves.
MAX_TOOL_LOOP_ITERATIONS = 8

# Fast-path consent keywords (checked before LLM call) — identical to v1.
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

_DECLINE_KEYWORDS = {
    "no", "nope", "nah", "no thanks", "no thank you", "not interested",
    "i don't want to", "i dont want to", "pass", "not now", "decline",
    "i refuse", "no way", "never", "not for me", "i'm good", "im good",
}

_AMBIGUOUS_KEYWORDS = {
    "maybe", "not sure", "tell me more", "what is this", "what's this",
    "idk", "i don't know", "i dont know", "depends", "possibly",
    "can you explain", "how does it work", "what do you mean",
    "hmm", "hm", "let me think", "thinking", "perhaps",
}

# Permissive affirmation regex. Matches replies that *open* with an
# affirmation pattern — covers natural variants the keyword set doesn't
# (drawn-out spellings, emoji, casual interjections). Anchored at the
# start; the decline check runs first so this can't false-positive a
# reply like "no, sure I'm kidding".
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

_CONSENT_MARKER = "[CONSENT_GIVEN]"


def _run_async(coro, timeout: float = TOOL_CALL_TIMEOUT):
    """Run an async coroutine from synchronous code with a timeout."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(asyncio.run, coro)
        return future.result(timeout=timeout)


class MentoringOrchestratorV2:
    """
    Multi-agent orchestrator for the mentoring matching system, V2.

    Same external contract as :class:`MentoringOrchestrator` (v1):
      - ``process_message(user_id, user_name, user_email, message) -> str``
      - ``reset_thread(user_id)``
      - ``setup_agents()`` (no-op for v2 — agents are portal-authored)

    Internals differ: conversations instead of threads, the Responses API
    instead of runs, and a synchronous tool-call loop instead of polling.
    """

    # Agent names as they appear in the Foundry portal. Override via env vars
    # if you renamed them.
    _AGENT_NAMES = {
        "intake": os.getenv("FOUNDRY_V2_INTAKE_AGENT", "intake-agent-v2"),
        "profile_builder": os.getenv("FOUNDRY_V2_PROFILE_AGENT", "profile-builder-v2"),
        "matching": os.getenv("FOUNDRY_V2_MATCHING_AGENT", "matching-agent-v2"),
    }

    def __init__(
        self,
        project_endpoint: Optional[str] = None,
        model_deployment: str = "gpt-5-mini",
    ):
        self.project_endpoint = project_endpoint or os.getenv(
            "AZURE_AI_PROJECT_ENDPOINT_V2"
        )
        # ``model_deployment`` is informational here — actual model is bound to
        # each agent in the portal. Kept for parity with v1 and for the
        # consent-classifier fallback.
        self.model_deployment = model_deployment
        self.tools = MentorTools()

        # Per-user state (protected by _lock)
        self._lock = threading.Lock()
        self._user_stages: dict[str, str] = {}
        # (user_id) -> (stage) -> conversation_id
        self._user_conversations: dict[str, dict[str, str]] = {}
        self._mentee_ids: dict[str, str] = {}
        # Tracks which users have had their Cosmos state loaded into the
        # in-memory cache. We use a dedicated sentinel set (rather than
        # presence in _user_stages) so we never mark a user "hydrated"
        # until the Cosmos read has actually completed successfully —
        # otherwise a transient backend failure on a cold cache would
        # silently drop the user back to STAGE_INTAKE mid-conversation.
        self._hydrated_users: set[str] = set()

        self._project: Optional[AIProjectClient] = None
        self._openai = None  # OpenAI Responses client (lazy)

    # ------------------------------------------------------------------
    # Client lifecycle
    # ------------------------------------------------------------------

    @property
    def project(self) -> AIProjectClient:
        """Lazy AIProjectClient. Same auth precedence as v1 orchestrator."""
        if self._project is None:
            if not self.project_endpoint:
                raise ValueError(
                    "Azure AI Foundry v2 project endpoint is required. "
                    "Set AZURE_AI_PROJECT_ENDPOINT_V2 environment variable "
                    "(format: https://<account>.services.ai.azure.com/api/projects/<project>)."
                )
            tenant_id = os.getenv("AZURE_AI_SP_TENANT_ID")
            client_id = os.getenv("AZURE_AI_SP_CLIENT_ID")
            client_secret = os.getenv("AZURE_AI_SP_CLIENT_SECRET")
            if tenant_id and client_id and client_secret:
                credential = ClientSecretCredential(tenant_id, client_id, client_secret)
            else:
                credential = DefaultAzureCredential()
            self._project = AIProjectClient(
                endpoint=self.project_endpoint,
                credential=credential,
            )
        return self._project

    @property
    def openai(self):
        """Lazy OpenAI Responses client obtained from the project."""
        if self._openai is None:
            self._openai = self.project.get_openai_client()
        return self._openai

    def setup_agents(self):
        """Verify all required agents exist in the portal.

        Unlike v1, we do not provision agents — they are authored in the
        Foundry portal. This method just validates that the configured names
        resolve, so misconfiguration fails loudly at startup rather than on
        the first user request.
        """
        try:
            existing = {a.name for a in self.project.agents.list()}
        except Exception as exc:
            logger.warning(
                "Could not list v2 agents at startup (will retry on first use): %s", exc
            )
            return

        missing = [n for n in self._AGENT_NAMES.values() if n not in existing]
        if missing:
            raise RuntimeError(
                f"Missing v2 agents in Foundry project: {', '.join(missing)}. "
                "Author them in the Foundry portal under the configured project."
            )
        logger.info("Verified %d v2 agents in Foundry portal", len(self._AGENT_NAMES))

    # ------------------------------------------------------------------
    # Per-user state helpers
    # ------------------------------------------------------------------
    #
    # State for an in-progress onboarding session (stage, mentee_id,
    # conversation IDs) is mirrored to Cosmos so it survives SWA Function
    # worker recycles. The in-memory dicts are a per-process cache;
    # ``_hydrate_state`` populates them on first access for a user_id by
    # reading from Cosmos. ``_persist_state`` writes the merged state
    # back.
    #
    # On STAGE_COMPLETE / reset / matched-mentee short-circuit we wipe
    # both the cache and the Cosmos row — the user explicitly does not
    # want any session info to linger past matching.

    def _get_stage(self, user_id: str) -> str:
        self._hydrate_state(user_id)
        with self._lock:
            return self._user_stages.get(user_id, STAGE_INTAKE)

    def _set_stage(self, user_id: str, stage: str):
        self._hydrate_state(user_id)
        with self._lock:
            self._user_stages[user_id] = stage
        self._persist_state(user_id)

    def _set_mentee_id(self, user_id: str, mentee_id: str):
        self._hydrate_state(user_id)
        with self._lock:
            self._mentee_ids[user_id] = mentee_id
        self._persist_state(user_id)

    def _agent_name_for_stage(self, stage: str) -> str:
        return {
            STAGE_INTAKE: self._AGENT_NAMES["intake"],
            STAGE_PROFILE: self._AGENT_NAMES["profile_builder"],
            STAGE_MATCHING: self._AGENT_NAMES["matching"],
        }[stage]

    def _get_or_create_conversation(self, user_id: str, stage: str) -> str:
        """Get or create a conversation ID for a (user, stage) pair."""
        self._hydrate_state(user_id)
        created = False
        with self._lock:
            convs = self._user_conversations.setdefault(user_id, {})
            if stage not in convs:
                conv = self.openai.conversations.create()
                convs[stage] = conv.id
                created = True
            conv_id = convs[stage]
        if created:
            self._persist_state(user_id)
        return conv_id

    def reset_thread(self, user_id: str):
        """Reset all state for a user. Conversations on the server are left
        to expire — the IDs are simply forgotten locally and the
        durable state row is removed."""
        self._clear_user_state(user_id)

    def _hydrate_state(self, user_id: str) -> None:
        """Load state from Cosmos into the in-memory cache on first
        access for ``user_id``. No-op on cache hit.

        Distinguishes 'no row' (default to INTAKE) from 'Cosmos error'
        (raise so the caller can surface a retryable error instead of
        silently dropping the user back into the intake flow — which
        was a real bug that caused mid-conversation users to be asked
        for consent again after a worker recycle)."""
        with self._lock:
            if user_id in self._hydrated_users:
                return

        try:
            state = _run_async(self.tools.repository.get_user_state(user_id))
        except Exception:
            logger.warning(
                "v2 get_user_state failed for user %s; refusing to fall "
                "back to STAGE_INTAKE — caller must surface retry hint",
                user_id, exc_info=True,
            )
            # Do NOT mark hydrated; do NOT touch the cache. Re-raise so
            # the caller can return a "please try again" message rather
            # than silently restarting the user's session at intake.
            raise

        with self._lock:
            if user_id in self._hydrated_users:
                return  # another thread won the hydration race
            if state:
                self._user_stages[user_id] = state.get("stage", STAGE_INTAKE)
                mentee_id = state.get("mentee_id")
                if mentee_id:
                    self._mentee_ids[user_id] = mentee_id
                convs = state.get("conversations") or {}
                if convs:
                    self._user_conversations[user_id] = dict(convs)
            else:
                # No stored state — genuine new user. Default to intake.
                self._user_stages.setdefault(user_id, STAGE_INTAKE)
            self._hydrated_users.add(user_id)

    def _persist_state(self, user_id: str) -> None:
        """Write the current cached state for ``user_id`` to Cosmos."""
        with self._lock:
            doc = {
                "stage": self._user_stages.get(user_id, STAGE_INTAKE),
                "mentee_id": self._mentee_ids.get(user_id),
                "conversations": dict(self._user_conversations.get(user_id, {})),
            }
        try:
            _run_async(
                self.tools.repository.upsert_user_state(user_id, doc)
            )
        except Exception:
            logger.warning(
                "v2 upsert_user_state failed for user %s (cache still warm)",
                user_id, exc_info=True,
            )

    def _clear_user_state(self, user_id: str) -> None:
        """Wipe state for a user: in-memory cache + Cosmos row.

        Called on Restart and immediately after a successful
        ``create_match``. Best-effort on Cosmos — TTL purges any
        leftover row after the container default (30 days) as a safety
        net."""
        with self._lock:
            self._user_conversations.pop(user_id, None)
            self._user_stages.pop(user_id, None)
            self._mentee_ids.pop(user_id, None)
            self._hydrated_users.discard(user_id)
        try:
            _run_async(
                self.tools.repository.delete_user_state(user_id)
            )
        except Exception:
            logger.warning(
                "v2 delete_user_state failed for user %s (will TTL-purge)",
                user_id, exc_info=True,
            )

    # ------------------------------------------------------------------
    # Consent classification — identical logic to v1
    # ------------------------------------------------------------------

    def _classify_consent(self, message: str) -> str:
        """Classify a user reply to the consent question. Permissive on YES.

        See ``orchestrator._classify_consent`` for the full design notes —
        this is intentionally identical logic to v1.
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
        if normalized.endswith("?") and not _AFFIRM_PATTERN.match(stripped):
            return "unclear"

        # 3. Permissive affirmation: keyword set, phrase match, regex.
        if stripped in _CONSENT_KEYWORDS:
            return "yes"
        if any(f" {kw} " in padded for kw in _CONSENT_KEYWORDS):
            return "yes"
        if _AFFIRM_PATTERN.match(stripped) and not _NEGATION_PATTERN.search(stripped):
            return "yes"

        # 4. LLM fallback — permissive prompt biased toward YES.
        try:
            from openai import AzureOpenAI

            oai = AzureOpenAI(
                azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT", ""),
                api_key=os.getenv("AZURE_OPENAI_API_KEY", ""),
                api_version="2024-12-01-preview",
            )
            completion = oai.chat.completions.create(
                model=os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5-mini"),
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
            return "unclear"
        except Exception:
            logger.warning(
                "v2 consent LLM classifier unavailable; defaulting to 'unclear'",
                exc_info=True,
            )
            return "unclear"

    # ------------------------------------------------------------------
    # Responses + tool-call loop
    # ------------------------------------------------------------------

    def _agent_reference(self, agent_name: str) -> dict:
        """Build the ``agent_reference`` payload for the Responses API."""
        return {"name": agent_name, "type": "agent_reference"}

    def _run_responses(
        self,
        user_id: str,
        stage: str,
        agent_name: str,
        conversation_id: str,
        initial_input,
    ) -> tuple[str, bool]:
        """
        Drive the Responses API tool-call loop to completion.

        Returns ``(assistant_text, did_stage_transition)``.

        ``initial_input`` is either a string (user message) or a list of input
        items (used on subsequent loop iterations to send function_call_output).
        """
        did_transition = False
        loop_input = initial_input

        for iteration in range(MAX_TOOL_LOOP_ITERATIONS):
            response = self.openai.responses.create(
                input=loop_input,
                conversation=conversation_id,
                extra_body={"agent_reference": self._agent_reference(agent_name)},
            )

            output_items = getattr(response, "output", None) or []

            # Collect function calls (if any) and the assistant text.
            tool_calls = [
                item for item in output_items
                if getattr(item, "type", None) == "function_call"
            ]
            assistant_text = self._extract_text(output_items)

            if not tool_calls:
                return assistant_text, did_transition

            # Dispatch tool calls and build function_call_output items for the
            # next responses.create call.
            next_input = []
            for call in tool_calls:
                name = getattr(call, "name", None) or ""
                arguments = getattr(call, "arguments", "") or "{}"
                call_id = getattr(call, "call_id", None) or getattr(call, "id", None)

                try:
                    args = json.loads(arguments) if arguments else {}
                except (json.JSONDecodeError, ValueError):
                    args = {}

                result, transitioned = self._dispatch_tool(
                    name, args, user_id, stage,
                )
                if transitioned:
                    did_transition = True

                next_input.append({
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": result,
                })

            loop_input = next_input

        logger.warning(
            "v2 tool loop exceeded %d iterations for user %s stage %s",
            MAX_TOOL_LOOP_ITERATIONS, user_id, stage,
        )
        return "", did_transition

    @staticmethod
    def _extract_text(output_items) -> str:
        """Pull assistant text out of a Responses ``output[]`` list."""
        parts: list[str] = []
        for item in output_items:
            if getattr(item, "type", None) != "message":
                continue
            content = getattr(item, "content", None) or []
            for c in content:
                ctype = getattr(c, "type", None)
                if ctype in ("output_text", "text"):
                    text = getattr(c, "text", None)
                    if text:
                        parts.append(text)
        return "".join(parts).strip()

    def _dispatch_tool(
        self, name: str, args: dict, user_id: str, stage: str,
    ) -> tuple[str, bool]:
        """Run a single tool call. Returns (output_json, did_transition).

        Preserves the v1 stage-transition side effects on
        ``save_mentee_profile`` and ``create_match``.
        """
        did_transition = False
        try:
            if name == "get_available_mentors":
                result = _run_async(self.tools.get_available_mentors())
            elif name == "save_mentee_profile":
                result = _run_async(self.tools.save_mentee_profile(**args))
                try:
                    result_data = json.loads(result)
                    if result_data.get("success") and result_data.get("mentee_id"):
                        self._set_mentee_id(user_id, result_data["mentee_id"])
                        self._set_stage(user_id, STAGE_MATCHING)
                        did_transition = True
                except (json.JSONDecodeError, KeyError):
                    pass
            elif name == "create_match":
                args.pop("confidence_score", None)
                result = _run_async(self.tools.create_match(**args))
                try:
                    result_data = json.loads(result)
                    if result_data.get("success"):
                        # Match created — wipe all session state. The
                        # DB short-circuit at the top of process_message
                        # handles future requests for this user.
                        self._clear_user_state(user_id)
                        did_transition = True
                except (json.JSONDecodeError, KeyError):
                    pass
            elif name == "find_best_match":
                result = _run_async(self.tools.find_best_match(**args))
            elif name == "get_mentor_details":
                result = _run_async(self.tools.get_mentor_details(**args))
            else:
                result = json.dumps({"error": f"Unknown tool: {name}"})
        except (TimeoutError, concurrent.futures.TimeoutError):
            result = json.dumps({"error": f"Tool '{name}' timed out"})
        except Exception as exc:
            result = json.dumps({"error": f"Tool '{name}' failed: {str(exc)}"})

        return result, did_transition

    # ------------------------------------------------------------------
    # Message processing — mirrors v1 state machine
    # ------------------------------------------------------------------

    def _send_to_agent(
        self, user_id: str, user_name: str, user_email: str,
        stage: str, content: str,
    ) -> str:
        """Send a message to a stage's agent and return its response."""
        agent_name = self._agent_name_for_stage(stage)
        conv_id = self._get_or_create_conversation(user_id, stage)

        text, _ = self._run_responses(
            user_id=user_id, stage=stage, agent_name=agent_name,
            conversation_id=conv_id, initial_input=content,
        )
        return text

    def process_message(
        self,
        user_id: str,
        user_name: str,
        user_email: str,
        message: str,
        user_token: Optional[str] = None,
    ) -> str:
        """Process a user message through the v2 state-machine orchestrator.

        ``user_token`` is accepted for backward compatibility with the
        previous email-auth scheme but is no longer used — email auth
        is via the backend's managed identity.
        """
        # Check database for existing match (survives restarts/redeployments).
        if user_email:
            try:
                existing_mentee = _run_async(
                    self.tools.repository.get_mentee_by_email(user_email)
                )
                if existing_mentee:
                    if existing_mentee.matched_mentor_id:
                        # Already matched — make sure no stale session
                        # state lingers in Cosmos either.
                        self._clear_user_state(user_id)
                        try:
                            mentor = _run_async(
                                self.tools.repository.get_mentor(
                                    existing_mentee.matched_mentor_id
                                )
                            )
                            mentor_info = (
                                f"**{mentor.name}** ({mentor.team})"
                                if mentor else "your assigned mentor"
                            )
                        except Exception:
                            mentor_info = "your assigned mentor"
                        return (
                            "You've already been matched with a mentor! 🎉\n\n"
                            f"**Your mentor:** {mentor_info}\n\n"
                            "If you have questions, reach out to the program coordinators."
                        )
                    else:
                        self._set_mentee_id(user_id, existing_mentee.id)
                        self._set_stage(user_id, STAGE_MATCHING)
            except Exception:
                logger.debug(
                    "DB lookup failed for %s — falling through to normal flow",
                    user_email,
                )

        try:
            stage = self._get_stage(user_id)
        except Exception:
            logger.warning(
                "v2 hydrate failed for user %s; asking user to retry "
                "rather than silently dropping them back to intake",
                user_id, exc_info=True,
            )
            return (
                "I'm having trouble accessing your session right now. "
                "Please try again in a moment — your progress is saved."
            )

        if stage == STAGE_COMPLETE:
            return (
                "You've already been matched with a mentor! 🎉 "
                "If you need to start over, click the Restart button."
            )

        # Intake — static welcome + consent classification (identical to v1).
        if stage == STAGE_INTAKE:
            if not message:
                first_name = user_name.split()[0] if user_name else "there"
                return (
                    f"Hey {first_name}! 👋 Welcome to the HOLA/SOMOS Mentoring Program.\n\n"
                    "We'll match you with a mentor based on your interests, hobbies, "
                    "and goals — not just work stuff.\n\n"
                    "Can I ask you a few questions to find your perfect match?"
                )

            consent = self._classify_consent(message)
            logger.info("v2 consent classification for user %s: %s", user_id, consent)
            if consent == "yes":
                self._set_stage(user_id, STAGE_PROFILE)
                response = "Thanks for agreeing! 🎉"
                try:
                    profile_response = self._send_to_agent(
                        user_id, user_name, user_email, STAGE_PROFILE,
                        f"[Context: user_name={user_name}, user_email={user_email}]\n"
                        "The intern has consented. Please start gathering their profile.",
                    )
                    if profile_response:
                        response = response + "\n\n" + profile_response
                except Exception:
                    logger.warning(
                        "Failed to auto-start v2 profile builder for user %s",
                        user_id, exc_info=True,
                    )
                return response

            if consent == "no":
                return (
                    "No worries at all! The mentoring program is completely optional. "
                    "If you change your mind, just come back anytime. 😊"
                )
            # unclear — re-explain *and* tell the user exactly what reply
            # we're expecting so they aren't left guessing.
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

        # Profile / matching stages — dispatch to the right agent.
        agent_name = self._agent_name_for_stage(stage)
        conv_id = self._get_or_create_conversation(user_id, stage)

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

        try:
            text, transition_triggered = self._run_responses(
                user_id=user_id, stage=stage, agent_name=agent_name,
                conversation_id=conv_id,
                initial_input=context_prefix + message,
            )
        except Exception as exc:
            logger.error("v2 Responses call failed for user %s: %s", user_id, exc, exc_info=True)
            return (
                "I'm sorry, something went wrong. "
                "Please try again or click Restart to start over."
            )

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
            text = (text.rstrip() + "\n\n---\n\n" + matching_text).strip()

        if not text:
            return "I'm sorry, I didn't get a response. Please try again."
        return text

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
                "v2 auto-matching after profile save failed for user %s: %s",
                user_id, exc, exc_info=True,
            )
            return retry_hint

        # process_message swallows agent failures and returns generic
        # apology strings rather than raising — treat those as failures
        # so the user knows to retry instead of seeing a bare apology.
        if not matching_text or matching_text.startswith(
            ("I'm sorry, something went wrong", "I'm sorry, I didn't get a response")
        ):
            return retry_hint
        return matching_text
