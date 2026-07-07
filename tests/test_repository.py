"""Tests for CosmosRepository container-name resolution.

These cover the configurable container-name overrides added for the
one-time in-person event matcher: production code paths (no env vars,
no constructor overrides) must resolve to today's hard-coded container
names, while an event deployment can override them via env vars or
constructor args without touching production data.
"""

from unittest.mock import MagicMock, patch

from src.data.repository import CosmosRepository


def _make_repo(**kwargs) -> CosmosRepository:
    """Build a CosmosRepository with CosmosClient mocked out."""
    with patch("src.data.repository.CosmosClient") as mock_client_cls:
        mock_client = MagicMock()
        mock_client_cls.return_value = mock_client
        mock_database = MagicMock()
        mock_client.get_database_client.return_value = mock_database
        # get_container_client just echoes back the name it was called
        # with so we can assert on it.
        mock_database.get_container_client.side_effect = lambda name: name
        repo = CosmosRepository(
            endpoint="https://example.documents.azure.com:443/",
            key="fake-key",
            **kwargs,
        )
    return repo


class TestContainerNameDefaults:
    """No overrides anywhere -> production container names, unchanged."""

    def test_defaults_match_production_names(self, monkeypatch):
        monkeypatch.delenv("MENTORS_CONTAINER_NAME", raising=False)
        monkeypatch.delenv("MENTEES_CONTAINER_NAME", raising=False)
        monkeypatch.delenv("MATCHES_CONTAINER_NAME", raising=False)
        monkeypatch.delenv("CONVERSATIONS_CONTAINER_NAME", raising=False)

        repo = _make_repo()

        assert repo.mentors_container == "mentors"
        assert repo.mentees_container == "mentees"
        assert repo.matches_container == "matches"
        assert repo.conversations_container == "conversations"


class TestContainerNameEnvOverrides:
    """Env vars (e.g. set on the event preview environment) win over
    defaults but never require call-site changes."""

    def test_env_vars_override_defaults(self, monkeypatch):
        monkeypatch.setenv("MENTORS_CONTAINER_NAME", "event_mentors")
        monkeypatch.setenv("MENTEES_CONTAINER_NAME", "event_mentees")
        monkeypatch.setenv("MATCHES_CONTAINER_NAME", "event_matches")
        monkeypatch.setenv("CONVERSATIONS_CONTAINER_NAME", "event_conversations")

        repo = _make_repo()

        assert repo.mentors_container == "event_mentors"
        assert repo.mentees_container == "event_mentees"
        assert repo.matches_container == "event_matches"
        assert repo.conversations_container == "event_conversations"


class TestContainerNameConstructorOverrides:
    """Explicit constructor args win over both env vars and defaults."""

    def test_constructor_args_override_env_and_defaults(self, monkeypatch):
        monkeypatch.setenv("MENTORS_CONTAINER_NAME", "should_not_be_used")

        repo = _make_repo(mentors_container_name="event_mentors")

        assert repo.mentors_container == "event_mentors"
        # Unaffected containers still fall back to defaults.
        assert repo.mentees_container == "mentees"
        assert repo.matches_container == "matches"
        assert repo.conversations_container == "conversations"
