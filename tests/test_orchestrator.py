"""Tests for orchestrator consent classification and stage logic."""

import pytest
from unittest.mock import patch, MagicMock

from src.foundry_agents.orchestrator import (
    MentoringOrchestrator,
    _CONSENT_KEYWORDS,
    _DECLINE_KEYWORDS,
    _AMBIGUOUS_KEYWORDS,
    STAGE_INTAKE,
    STAGE_PROFILE,
    STAGE_MATCHING,
    STAGE_COMPLETE,
)


class TestConsentKeywords:
    """Verify keyword sets are non-overlapping and reasonable."""

    def test_no_overlap_consent_decline(self):
        overlap = _CONSENT_KEYWORDS & _DECLINE_KEYWORDS
        assert not overlap, f"Overlap between consent and decline: {overlap}"

    def test_no_overlap_consent_ambiguous(self):
        overlap = _CONSENT_KEYWORDS & _AMBIGUOUS_KEYWORDS
        assert not overlap, f"Overlap between consent and ambiguous: {overlap}"

    def test_no_overlap_decline_ambiguous(self):
        overlap = _DECLINE_KEYWORDS & _AMBIGUOUS_KEYWORDS
        assert not overlap, f"Overlap between decline and ambiguous: {overlap}"

    def test_consent_keywords_exist(self):
        for kw in ["yes", "sure", "ok", "let's go", "si"]:
            assert kw in _CONSENT_KEYWORDS

    def test_decline_keywords_exist(self):
        for kw in ["no", "nope", "not interested", "pass"]:
            assert kw in _DECLINE_KEYWORDS

    def test_ambiguous_keywords_exist(self):
        for kw in ["maybe", "tell me more", "not sure"]:
            assert kw in _AMBIGUOUS_KEYWORDS


class TestConsentClassification:
    """Test the orchestrator's _classify_consent method."""

    @pytest.fixture
    def orchestrator(self):
        with patch.object(MentoringOrchestrator, '__init__', lambda self, **kwargs: None):
            orch = MentoringOrchestrator.__new__(MentoringOrchestrator)
            orch.connection_string = "fake"
            orch.model_deployment = "gpt-5.2"
            return orch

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
        # Negation veto: an affirmation-looking opener with a clear
        # decline must still be NO.
        for variant in ["no thanks", "not now", "nah I'm good", "no way"]:
            assert orchestrator._classify_consent(variant) == "no", (
                f"{variant!r} should classify as 'no'"
            )

    def test_consent_question_marker_is_unclear(self, orchestrator):
        # A clarifying question should stay UNCLEAR even though "what"
        # is short — so the user gets the re-explain fallback.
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
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="YES"))]
        mock_client.chat.completions.create.return_value = mock_response

        result = orchestrator._classify_consent("I'm totally game!")
        assert result == "yes"

    @patch("openai.AzureOpenAI")
    def test_consent_llm_fallback_no(self, mock_oai_cls, orchestrator):
        mock_client = MagicMock()
        mock_oai_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="NO"))]
        mock_client.chat.completions.create.return_value = mock_response

        result = orchestrator._classify_consent("I'd rather not do this")
        assert result == "no"

    @patch("openai.AzureOpenAI")
    def test_consent_llm_fallback_unclear(self, mock_oai_cls, orchestrator):
        mock_client = MagicMock()
        mock_oai_cls.return_value = mock_client
        mock_response = MagicMock()
        mock_response.choices = [MagicMock(message=MagicMock(content="UNCLEAR"))]
        mock_client.chat.completions.create.return_value = mock_response

        result = orchestrator._classify_consent("what exactly does this involve?")
        assert result == "unclear"

    @patch("openai.AzureOpenAI")
    def test_consent_llm_error_defaults_unclear(self, mock_oai_cls, orchestrator):
        mock_oai_cls.side_effect = Exception("API error")
        result = orchestrator._classify_consent("some random text")
        assert result == "unclear"


class TestStageConstants:
    """Verify stage constants are distinct."""

    def test_stages_are_unique(self):
        stages = [STAGE_INTAKE, STAGE_PROFILE, STAGE_MATCHING, STAGE_COMPLETE]
        assert len(stages) == len(set(stages))
