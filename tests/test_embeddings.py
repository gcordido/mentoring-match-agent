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

    def test_configured_with_service_principal_no_api_key(self, monkeypatch):
        monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
        c = EmbeddingClient(
            endpoint="https://x",
            sp_tenant_id="t", sp_client_id="c", sp_client_secret="s",
        )
        assert c.is_configured is True
        assert c._auth_mode == "service_principal"

    def test_api_key_wins_over_sp_when_both_present(self):
        c = EmbeddingClient(
            endpoint="https://x", api_key="k",
            sp_tenant_id="t", sp_client_id="c", sp_client_secret="s",
        )
        assert c._auth_mode == "api_key"

    def test_partial_sp_creds_not_enough(self, monkeypatch):
        # Strip env so partials don't get filled in from .env during local runs.
        for v in ("AZURE_OPENAI_API_KEY", "AZURE_AI_SP_TENANT_ID",
                  "AZURE_AI_SP_CLIENT_ID", "AZURE_AI_SP_CLIENT_SECRET",
                  "AZURE_CLIENT_ID", "MSI_ENDPOINT", "IDENTITY_ENDPOINT",
                  "AZURE_USERNAME"):
            monkeypatch.delenv(v, raising=False)
        c = EmbeddingClient(
            endpoint="https://x",
            sp_tenant_id="t", sp_client_id="c",  # missing secret
        )
        assert c.is_configured is False


class TestClientConstruction:
    """Verify the right AzureOpenAI kwargs are produced for each auth mode."""

    def test_api_key_path_passes_api_key(self):
        c = EmbeddingClient(endpoint="https://x", api_key="my-key")
        with patch("openai.AzureOpenAI") as mock_oai:
            _ = c.client
        kwargs = mock_oai.call_args.kwargs
        assert kwargs["api_key"] == "my-key"
        assert "azure_ad_token_provider" not in kwargs

    def test_sp_path_passes_token_provider(self, monkeypatch):
        monkeypatch.delenv("AZURE_OPENAI_API_KEY", raising=False)
        c = EmbeddingClient(
            endpoint="https://x",
            sp_tenant_id="t", sp_client_id="c", sp_client_secret="s",
        )
        with patch("openai.AzureOpenAI") as mock_oai, \
             patch("azure.identity.ClientSecretCredential") as mock_cred, \
             patch("azure.identity.get_bearer_token_provider",
                   return_value="<provider>") as mock_provider:
            _ = c.client
        mock_cred.assert_called_once_with("t", "c", "s")
        # provider receives (credential, scope)
        assert mock_provider.call_args.args[1] == \
            "https://cognitiveservices.azure.com/.default"
        kwargs = mock_oai.call_args.kwargs
        assert kwargs.get("azure_ad_token_provider") == "<provider>"
        assert "api_key" not in kwargs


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
