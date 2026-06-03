"""Tests for the embedding client + helper functions."""

import math
from unittest.mock import MagicMock, patch

import pytest

from src.foundry_agents.embeddings import (
    EmbeddingClient,
    _canonicalize,
    cosine_similarity,
    embed_profile_fields,
    get_default_embedding_client,
)


class TestIsConfigured:
    def test_not_configured_when_endpoint_missing(self, monkeypatch):
        monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
        monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
        c = EmbeddingClient()
        assert c.is_configured is False

    def test_configured_when_both_set(self):
        c = EmbeddingClient(endpoint="https://x", api_key="k")
        assert c.is_configured is True


class TestCanonicalize:
    def test_list_to_sentence_form(self):
        assert _canonicalize(["Hiking", "Cooking"]) == "Hiking. Cooking"

    def test_filters_blanks(self):
        assert _canonicalize(["", "Hiking", None, "Cooking"]) == "Hiking. Cooking"

    def test_string_stripped(self):
        assert _canonicalize("  hello  ") == "hello"

    def test_empty_inputs(self):
        assert _canonicalize(None) == ""
        assert _canonicalize([]) == ""
        assert _canonicalize("") == ""


class TestCosineSimilarity:
    def test_identical_vectors_are_one(self):
        v = [1.0, 0.0, 0.0]
        assert cosine_similarity(v, v) == pytest.approx(1.0)

    def test_orthogonal_vectors_are_zero(self):
        a = [1.0, 0.0]
        b = [0.0, 1.0]
        assert cosine_similarity(a, b) == pytest.approx(0.0)

    def test_opposite_clamps_to_zero(self):
        # Real-world: anti-correlated text rarely happens, but we clamp
        # negatives out so the score can't go below 0.
        a = [1.0, 0.0]
        b = [-1.0, 0.0]
        assert cosine_similarity(a, b) == 0.0

    def test_degenerate_inputs_return_zero(self):
        assert cosine_similarity([], [1.0]) == 0.0
        assert cosine_similarity([1.0], []) == 0.0
        assert cosine_similarity([1.0, 2.0], [1.0]) == 0.0  # mismatched dims
        assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0  # zero norm


class TestEmbedCaching:
    def _make_client_with_mock(self):
        c = EmbeddingClient(endpoint="https://x", api_key="k")
        mock_oai = MagicMock()
        # Each call returns a unique vector so we can detect cache hits.
        counter = {"n": 0}

        def fake_create(**kwargs):
            counter["n"] += 1
            return MagicMock(data=[MagicMock(embedding=[float(counter["n"])])])

        mock_oai.embeddings.create = MagicMock(side_effect=fake_create)
        c._client = mock_oai
        return c, mock_oai

    def test_same_text_uses_cache(self):
        c, mock = self._make_client_with_mock()
        v1 = c.embed("hello world")
        v2 = c.embed("hello world")
        assert v1 == v2
        assert mock.embeddings.create.call_count == 1

    def test_different_text_calls_api(self):
        c, mock = self._make_client_with_mock()
        c.embed("first")
        c.embed("second")
        assert mock.embeddings.create.call_count == 2

    def test_empty_text_returns_none_without_calling_api(self):
        c, mock = self._make_client_with_mock()
        assert c.embed("") is None
        assert c.embed("   ") is None
        assert mock.embeddings.create.call_count == 0

    def test_not_configured_returns_none(self, monkeypatch):
        monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
        monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
        c = EmbeddingClient()
        assert c.embed("anything") is None

    def test_api_failure_returns_none(self):
        c, mock = self._make_client_with_mock()
        mock.embeddings.create.side_effect = RuntimeError("API down")
        assert c.embed("anything") is None


class TestEmbedProfileFields:
    def test_returns_three_fields(self):
        c = EmbeddingClient(endpoint="https://x", api_key="k")
        mock = MagicMock()
        mock.embeddings.create = MagicMock(
            return_value=MagicMock(data=[MagicMock(embedding=[0.1, 0.2])])
        )
        c._client = mock
        result = embed_profile_fields(
            c,
            hobbies=["Hiking"],
            mentoring_areas=["Networking"],
            interesting_fact="Loves dogs",
        )
        assert set(result.keys()) == {
            "hobbies_embedding",
            "mentoring_areas_embedding",
            "interesting_fact_embedding",
        }
        assert all(v == [0.1, 0.2] for v in result.values())
        assert mock.embeddings.create.call_count == 3

    def test_returns_none_fields_when_not_configured(self, monkeypatch):
        monkeypatch.delenv("AZURE_OPENAI_ENDPOINT", raising=False)
        monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
        c = EmbeddingClient()
        result = embed_profile_fields(
            c, hobbies=["x"], mentoring_areas=["y"], interesting_fact="z",
        )
        assert all(v is None for v in result.values())

    def test_empty_field_returns_none_for_that_slot(self):
        c = EmbeddingClient(endpoint="https://x", api_key="k")
        mock = MagicMock()
        mock.embeddings.create = MagicMock(
            return_value=MagicMock(data=[MagicMock(embedding=[0.1])])
        )
        c._client = mock
        result = embed_profile_fields(
            c, hobbies=["Hiking"], mentoring_areas=[], interesting_fact="",
        )
        assert result["hobbies_embedding"] == [0.1]
        assert result["mentoring_areas_embedding"] is None
        assert result["interesting_fact_embedding"] is None


class TestSingleton:
    def test_returns_same_instance(self):
        import src.foundry_agents.embeddings as mod
        mod._default_client = None
        a = get_default_embedding_client()
        b = get_default_embedding_client()
        assert a is b
