"""Tests for orchestrator_v2 (new Foundry agent stack).

Mirrors tests/test_orchestrator.py for behavioral parity. The v2 orchestrator
must honor the same consent classification, stage constants, and tool-dispatch
side effects as v1.

These tests do NOT call the network — the OpenAI Responses client is mocked.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.foundry_agents.orchestrator_v2 import (
    MentoringOrchestratorV2,
    _AMBIGUOUS_KEYWORDS,
    _CONSENT_KEYWORDS,
    _DECLINE_KEYWORDS,
    STAGE_COMPLETE,
    STAGE_INTAKE,
    STAGE_MATCHING,
    STAGE_PROFILE,
)


class TestConsentKeywords:
    """Verify keyword sets are non-overlapping and reasonable (same as v1)."""

    def test_no_overlap_consent_decline(self):
        assert not (_CONSENT_KEYWORDS & _DECLINE_KEYWORDS)

    def test_no_overlap_consent_ambiguous(self):
        assert not (_CONSENT_KEYWORDS & _AMBIGUOUS_KEYWORDS)

    def test_no_overlap_decline_ambiguous(self):
        assert not (_DECLINE_KEYWORDS & _AMBIGUOUS_KEYWORDS)


@pytest.fixture
def orchestrator():
    """V2 orchestrator with patched __init__ so we don't touch Azure."""
    with patch.object(MentoringOrchestratorV2, "__init__", lambda self, **kwargs: None):
        orch = MentoringOrchestratorV2.__new__(MentoringOrchestratorV2)
        orch.project_endpoint = "https://fake.services.ai.azure.com/api/projects/fake"
        orch.model_deployment = "gpt-5-mini"
        orch.tools = MagicMock()
        # User-state repo methods are awaited via _run_async, so they must
        # return coroutines. AsyncMock returns the awaitable wrappers we
        # need; default return values mimic 'no row in cosmos / success'.
        orch.tools.repository.get_user_state = AsyncMock(return_value=None)
        orch.tools.repository.upsert_user_state = AsyncMock(return_value=None)
        orch.tools.repository.delete_user_state = AsyncMock(return_value=True)
        import threading as _t
        orch._lock = _t.Lock()
        orch._user_stages = {}
        orch._user_conversations = {}
        orch._mentee_ids = {}
        orch._hydrated_users = set()
        orch._project = None
        orch._openai = None
        return orch


class TestConsentClassification:
    def test_consent_yes_keyword(self, orchestrator):
        assert orchestrator._classify_consent("yes") == "yes"

    def test_consent_yes_with_punctuation(self, orchestrator):
        assert orchestrator._classify_consent("Yes!") == "yes"

    def test_consent_yes_with_whitespace(self, orchestrator):
        assert orchestrator._classify_consent("  sure  ") == "yes"

    def test_consent_yup_variants(self, orchestrator):
        # Regression: "Yup" was previously missing from the keyword set,
        # so the fast path missed and the LLM fallback could misclassify
        # it as "unclear", leaving the user stuck in intake. The
        # classifier is now intent-based and accepts any affirmation.
        for variant in [
            "yup", "Yup", "Yup!", "YUP", "ya", "yass",
            "yo", "yeahhh", "yessir", "yepp", "yuppers",
            "mhm", "uh huh", "aight", "ight", "k", "kk",
            "go for it", "let's roll", "i'm in", "count me in",
            "💯", "👍", "✅",
        ]:
            assert orchestrator._classify_consent(variant) == "yes", (
                f"{variant!r} should classify as 'yes'"
            )

    def test_consent_decline_still_wins(self, orchestrator):
        # Negation veto: a decline reply must still be NO.
        for variant in ["no thanks", "not now", "nah I'm good", "no way"]:
            assert orchestrator._classify_consent(variant) == "no", (
                f"{variant!r} should classify as 'no'"
            )

    def test_consent_question_marker_is_unclear(self, orchestrator):
        assert orchestrator._classify_consent("what is this?") == "unclear"

    def test_consent_no_keyword(self, orchestrator):
        assert orchestrator._classify_consent("no") == "no"

    def test_consent_decline_polite(self, orchestrator):
        assert orchestrator._classify_consent("no thanks") == "no"

    def test_consent_ambiguous_keyword(self, orchestrator):
        assert orchestrator._classify_consent("maybe") == "unclear"

    def test_consent_ambiguous_tell_me_more(self, orchestrator):
        assert orchestrator._classify_consent("tell me more") == "unclear"

    @patch("openai.AzureOpenAI")
    def test_consent_llm_fallback_yes(self, mock_oai_cls, orchestrator):
        mock_client = MagicMock()
        mock_oai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="YES"))]
        )
        assert orchestrator._classify_consent("I'm totally game!") == "yes"

    @patch("openai.AzureOpenAI")
    def test_consent_llm_error_defaults_unclear(self, mock_oai_cls, orchestrator):
        mock_oai_cls.side_effect = Exception("boom")
        assert orchestrator._classify_consent("some random text") == "unclear"


class TestStageConstants:
    def test_stages_are_unique(self):
        stages = [STAGE_INTAKE, STAGE_PROFILE, STAGE_MATCHING, STAGE_COMPLETE]
        assert len(stages) == len(set(stages))


# ----------------------------------------------------------------------
# Helpers to build fake Responses API objects.
# ----------------------------------------------------------------------

def _message_item(text: str):
    return SimpleNamespace(
        type="message",
        content=[SimpleNamespace(type="output_text", text=text)],
    )


def _function_call_item(name: str, arguments: dict, call_id: str = "call_1"):
    return SimpleNamespace(
        type="function_call",
        name=name,
        arguments=json.dumps(arguments),
        call_id=call_id,
        id=call_id,
    )


def _response(output_items):
    return SimpleNamespace(output=output_items)


class TestResponsesLoop:
    """The Responses-based tool-call loop must:
       1. Return text immediately when no tool calls are present.
       2. Dispatch function_call items via MentorTools and re-invoke
          responses.create with function_call_output items.
       3. Trigger stage transitions on save_mentee_profile + create_match.
    """

    def _wire_openai(self, orchestrator, response_sequence):
        """Replace orchestrator.openai with a mock whose responses.create
        returns each item from response_sequence in order."""
        fake_openai = MagicMock()
        fake_openai.responses.create.side_effect = list(response_sequence)
        fake_openai.conversations.create.return_value = SimpleNamespace(id="conv_test")
        orchestrator._openai = fake_openai
        return fake_openai

    def test_simple_text_response_returns_immediately(self, orchestrator):
        fake = self._wire_openai(orchestrator, [_response([_message_item("Hello!")])])
        text, did_transition = orchestrator._run_responses(
            user_id="u1", stage=STAGE_INTAKE, agent_name="intake_agent_v2",
            conversation_id="conv_test", initial_input="hi",
        )
        assert text == "Hello!"
        assert did_transition is False
        assert fake.responses.create.call_count == 1

    def test_save_mentee_profile_transitions_to_matching(self, orchestrator):
        # First response: model invokes save_mentee_profile.
        # Second response (after we submit the output): final text.
        first = _response([_function_call_item(
            "save_mentee_profile", {"name": "Test", "email": "t@x.com"}, call_id="c1",
        )])
        second = _response([_message_item("Profile saved.")])
        fake = self._wire_openai(orchestrator, [first, second])

        # Mock MentorTools to return a successful save.
        async def fake_save(**kwargs):
            return json.dumps({"success": True, "mentee_id": "mentee-123"})
        orchestrator.tools.save_mentee_profile = fake_save

        text, did_transition = orchestrator._run_responses(
            user_id="u1", stage=STAGE_PROFILE, agent_name="profile_builder_v2",
            conversation_id="conv_test", initial_input="my info",
        )
        assert text == "Profile saved."
        assert did_transition is True
        assert orchestrator._get_stage("u1") == STAGE_MATCHING
        assert orchestrator._mentee_ids["u1"] == "mentee-123"
        # Verify the second call carried a function_call_output item.
        second_call_input = fake.responses.create.call_args_list[1].kwargs["input"]
        assert second_call_input[0]["type"] == "function_call_output"
        assert second_call_input[0]["call_id"] == "c1"

    def test_create_match_transitions_to_complete(self, orchestrator):
        first = _response([_function_call_item(
            "create_match",
            {"mentee_id": "m1", "mentor_id": "x1", "explanation": "fit"},
            call_id="c2",
        )])
        second = _response([_message_item("Matched!")])
        self._wire_openai(orchestrator, [first, second])

        async def fake_create_match(**kwargs):
            return json.dumps({"success": True})
        orchestrator.tools.create_match = fake_create_match

        text, did_transition = orchestrator._run_responses(
            user_id="u1", stage=STAGE_MATCHING, agent_name="matching_agent_v2",
            conversation_id="conv_test", initial_input="match me",
        )
        assert text == "Matched!"
        assert did_transition is True
        # On successful create_match the orchestrator wipes all session
        # state (cache + Cosmos row). The DB short-circuit in
        # process_message handles "already matched" on future turns,
        # so STAGE_COMPLETE is never persisted. Verify the wipe.
        assert "u1" not in orchestrator._user_stages
        assert "u1" not in orchestrator._mentee_ids
        assert "u1" not in orchestrator._user_conversations
        orchestrator.tools.repository.delete_user_state.assert_awaited_with("u1")

    def test_unknown_tool_returns_error_output(self, orchestrator):
        first = _response([_function_call_item("nonexistent", {}, call_id="c3")])
        second = _response([_message_item("ok")])
        fake = self._wire_openai(orchestrator, [first, second])

        text, did_transition = orchestrator._run_responses(
            user_id="u1", stage=STAGE_PROFILE, agent_name="profile_builder_v2",
            conversation_id="conv_test", initial_input="hello",
        )
        assert text == "ok"
        assert did_transition is False
        output_payload = json.loads(
            fake.responses.create.call_args_list[1].kwargs["input"][0]["output"]
        )
        assert "Unknown tool" in output_payload["error"]

    def test_max_iterations_caps_runaway_loop(self, orchestrator):
        # Always return a function_call so the loop never terminates naturally.
        from src.foundry_agents.orchestrator_v2 import MAX_TOOL_LOOP_ITERATIONS

        infinite_calls = [
            _response([_function_call_item("get_available_mentors", {}, call_id=f"c{i}")])
            for i in range(MAX_TOOL_LOOP_ITERATIONS + 2)
        ]
        fake = self._wire_openai(orchestrator, infinite_calls)

        async def fake_get():
            return json.dumps([])
        orchestrator.tools.get_available_mentors = fake_get

        text, _ = orchestrator._run_responses(
            user_id="u1", stage=STAGE_MATCHING, agent_name="matching_agent_v2",
            conversation_id="conv_test", initial_input="go",
        )
        assert text == ""
        assert fake.responses.create.call_count == MAX_TOOL_LOOP_ITERATIONS


class TestAgentNames:
    """Agent names default to the _v2 suffix, overridable by env vars."""

    def test_defaults(self):
        assert MentoringOrchestratorV2._AGENT_NAMES["intake"] == "intake-agent-v2"
        assert MentoringOrchestratorV2._AGENT_NAMES["profile_builder"] == "profile-builder-v2"
        assert MentoringOrchestratorV2._AGENT_NAMES["matching"] == "matching-agent-v2"


class TestFactoryFlag:
    """orchestrator_factory must dispatch to v1 or v2 based on env."""

    def test_v2_flag_off_returns_v1(self, monkeypatch):
        monkeypatch.delenv("USE_FOUNDRY_V2", raising=False)
        from src.api import orchestrator_factory as fac
        assert fac._use_v2() is False

    def test_v2_flag_on(self, monkeypatch):
        monkeypatch.setenv("USE_FOUNDRY_V2", "true")
        from src.api import orchestrator_factory as fac
        assert fac._use_v2() is True

    @pytest.mark.parametrize("val", ["1", "TRUE", "yes", "on"])
    def test_v2_flag_truthy_variants(self, monkeypatch, val):
        monkeypatch.setenv("USE_FOUNDRY_V2", val)
        from src.api import orchestrator_factory as fac
        assert fac._use_v2() is True


class TestPersistedConversationState:
    """State for in-progress onboarding (stage, mentee_id, conversation
    IDs) must survive SWA Function worker recycles by round-tripping
    through Cosmos."""

    def test_hydrate_restores_stage_from_cosmos(self, orchestrator):
        """A fresh worker (empty in-memory cache) should resume mid-flow
        when Cosmos has a stored state document for the user."""
        orchestrator.tools.repository.get_user_state = AsyncMock(return_value={
            "stage": STAGE_PROFILE,
            "mentee_id": "mentee-xyz",
            "conversations": {"profile": "conv_abc"},
        })
        assert orchestrator._get_stage("u1") == STAGE_PROFILE
        assert orchestrator._mentee_ids["u1"] == "mentee-xyz"
        assert orchestrator._user_conversations["u1"] == {"profile": "conv_abc"}
        # Subsequent reads hit cache, not Cosmos again.
        orchestrator._get_stage("u1")
        assert orchestrator.tools.repository.get_user_state.await_count == 1

    def test_hydrate_transient_error_does_not_reset_to_intake(self, orchestrator):
        """A Cosmos failure must not silently route the user back into
        the intake flow — that's the exact bug this whole mechanism is
        guarding against."""
        orchestrator.tools.repository.get_user_state = AsyncMock(
            side_effect=RuntimeError("cosmos down")
        )
        # Pre-warm the cache with a PROFILE stage to simulate a
        # mid-conversation user; a transient error must leave it alone.
        orchestrator._user_stages["u1"] = STAGE_PROFILE
        orchestrator._hydrated_users.add("u1")
        assert orchestrator._get_stage("u1") == STAGE_PROFILE

    def test_hydrate_cold_cache_failure_raises_instead_of_silent_intake(
        self, orchestrator,
    ):
        """Regression: when the in-memory cache is cold (e.g. SWA worker
        recycle) AND Cosmos read fails transiently, _hydrate_state used
        to swallow the error and default to STAGE_INTAKE — dropping a
        mid-conversation user back into the consent prompt. The fix
        re-raises so process_message can show a retry hint."""
        orchestrator.tools.repository.get_user_state = AsyncMock(
            side_effect=RuntimeError("cosmos down")
        )
        # Cold cache: user is not in _hydrated_users and has no entry.
        assert "u1" not in orchestrator._hydrated_users
        with pytest.raises(RuntimeError):
            orchestrator._get_stage("u1")
        # And the cache must not have been poisoned with STAGE_INTAKE.
        assert "u1" not in orchestrator._hydrated_users
        assert "u1" not in orchestrator._user_stages

    def test_process_message_returns_retry_hint_on_hydrate_failure(
        self, orchestrator,
    ):
        """End-to-end: a hydration failure must produce a friendly
        retry message instead of silently restarting the user at
        intake (which would re-ask for consent and re-run the profile
        builder from question 1)."""
        orchestrator.tools.repository.get_user_state = AsyncMock(
            side_effect=RuntimeError("cosmos down")
        )
        # No mentee row either, so the existing_mentee short-circuit is
        # skipped and we fall through to _get_stage.
        orchestrator.tools.repository.get_mentee_by_email = AsyncMock(
            return_value=None,
        )
        result = orchestrator.process_message(
            user_id="u1",
            user_name="Test User",
            user_email="test@example.com",
            message="yes",
        )
        assert "trouble" in result.lower() or "try again" in result.lower()
        # Crucially, it must NOT have routed through the intake consent
        # branch (which would emit "Thanks for agreeing").
        assert "Thanks for agreeing" not in result
        assert "Where are you located" not in result

    def test_set_stage_persists_to_cosmos(self, orchestrator):
        orchestrator._set_stage("u1", STAGE_MATCHING)
        orchestrator.tools.repository.upsert_user_state.assert_awaited()
        args, _ = orchestrator.tools.repository.upsert_user_state.call_args
        assert args[0] == "u1"
        assert args[1]["stage"] == STAGE_MATCHING

    def test_reset_thread_clears_cosmos(self, orchestrator):
        orchestrator._user_stages["u1"] = STAGE_PROFILE
        orchestrator._mentee_ids["u1"] = "mentee-1"
        orchestrator._user_conversations["u1"] = {"profile": "conv_1"}
        orchestrator.reset_thread("u1")
        assert "u1" not in orchestrator._user_stages
        assert "u1" not in orchestrator._mentee_ids
        assert "u1" not in orchestrator._user_conversations
        orchestrator.tools.repository.delete_user_state.assert_awaited_with("u1")
