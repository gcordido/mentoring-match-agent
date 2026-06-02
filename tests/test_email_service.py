"""Tests for MatchEmailService — the match-notification email service."""

import json
import logging
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.foundry_agents.email_service import (
    MatchEmailService,
    get_default_email_service,
)


# ----------------------------------------------------------------------
# Helpers / fixtures
# ----------------------------------------------------------------------

def _make_mentee(name="Mara Mentee", email="mara@microsoft.com"):
    return SimpleNamespace(name=name, email=email)


def _make_mentor(name="Manny Mentor", email="manny@microsoft.com"):
    return SimpleNamespace(name=name, email=email)


def _make_repo():
    """Mock repository with an async update_match_email_status."""
    repo = MagicMock()
    async def update(*args, **kwargs):
        return None
    repo.update_match_email_status = MagicMock(side_effect=update)
    return repo


def _wait_for_threads():
    """Give daemon threads a beat to finish."""
    import time
    time.sleep(0.05)
    # Up to 1s if needed.
    for _ in range(20):
        import threading
        active = [
            t for t in threading.enumerate()
            if t.name.startswith("match-email-")
        ]
        if not active:
            return
        time.sleep(0.05)


# ----------------------------------------------------------------------
# is_configured
# ----------------------------------------------------------------------

class TestIsConfigured:
    def test_configured_when_url_set(self):
        svc = MatchEmailService(flow_url="https://flow.example/invoke")
        assert svc.is_configured is True

    def test_not_configured_when_url_blank(self, monkeypatch):
        monkeypatch.delenv("MATCH_EMAIL_FLOW_URL", raising=False)
        svc = MatchEmailService(flow_url=None)
        assert svc.is_configured is False


# ----------------------------------------------------------------------
# Body / payload builders
# ----------------------------------------------------------------------

class TestBuildBody:
    def test_contains_both_names_and_explanation(self):
        svc = MatchEmailService(flow_url="https://x")
        body = svc._build_body(
            _make_mentee("Alex Smith"), _make_mentor("Pat Jones"),
            "You both love hiking and Python.",
        )
        assert "Alex" in body
        assert "Pat" in body
        assert "hiking and Python" in body
        assert body.strip().startswith("<html>")

    def test_explanation_is_html_escaped(self):
        svc = MatchEmailService(flow_url="https://x")
        body = svc._build_body(
            _make_mentee(), _make_mentor(),
            "<script>alert(1)</script>",
        )
        # Raw script tag must not survive.
        assert "<script>" not in body
        assert "&lt;script&gt;" in body


class TestBuildPayload:
    def test_payload_matches_flow_schema(self):
        svc = MatchEmailService(
            flow_url="https://x", from_address="somosleads@microsoft.com",
        )
        payload = svc._build_payload(
            _make_mentee(email="a@x.com"),
            _make_mentor(email="b@x.com"),
            "fit",
        )
        # Required fields from src/flow/call.json: to, subject, body, from
        assert set(payload.keys()) >= {"to", "subject", "body", "from"}
        # Both recipients in the same To: line, comma-joined.
        assert payload["to"] == "a@x.com,b@x.com"
        assert payload["from"] == "somosleads@microsoft.com"
        assert "matched" in payload["subject"].lower()


# ----------------------------------------------------------------------
# send_match_notification — the three branches
# ----------------------------------------------------------------------

class TestSendMatchNotification:
    def test_missing_token_writes_status_and_skips_thread(self):
        svc = MatchEmailService(flow_url="https://flow")
        repo = _make_repo()
        with patch.object(svc, "_send_and_record") as mock_target:
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit",
                user_token=None, repository=repo,
            )
            mock_target.assert_not_called()
        # Status was updated to missing_token.
        call = repo.update_match_email_status.call_args
        assert call.args[0] == "m1"
        assert call.args[1] == "missing_token"

    def test_not_configured_writes_status(self):
        svc = MatchEmailService(flow_url=None)
        repo = _make_repo()
        svc.send_match_notification(
            "m1", _make_mentee(), _make_mentor(), "fit",
            user_token="tok", repository=repo,
        )
        call = repo.update_match_email_status.call_args
        assert call.args[1] == "not_configured"

    def test_success_writes_sent_status(self):
        svc = MatchEmailService(flow_url="https://flow")
        repo = _make_repo()

        # Mock urlopen to return a 202.
        with patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 202
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False
            mock_urlopen.return_value = mock_resp

            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit",
                user_token="USER_TOKEN", repository=repo,
            )
            _wait_for_threads()

        # Bearer header carries our token.
        request = mock_urlopen.call_args.args[0]
        assert request.get_header("Authorization") == "Bearer USER_TOKEN"
        assert request.get_method() == "POST"
        # Body matches the flow schema.
        sent_body = json.loads(request.data.decode("utf-8"))
        assert "to" in sent_body and "subject" in sent_body and "from" in sent_body

        # Status was written as "sent" with a timestamp.
        call = repo.update_match_email_status.call_args
        assert call.args[0] == "m1"
        assert call.args[1] == "sent"
        assert isinstance(call.kwargs.get("sent_at"), datetime)

    def test_http_failure_writes_failed_status(self):
        svc = MatchEmailService(flow_url="https://flow")
        repo = _make_repo()

        import urllib.error
        with patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_urlopen.side_effect = urllib.error.HTTPError(
                url="https://flow", code=401, msg="Unauthorized",
                hdrs=None, fp=None,
            )

            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit",
                user_token="USER_TOKEN", repository=repo,
            )
            _wait_for_threads()

        call = repo.update_match_email_status.call_args
        assert call.args[1] == "failed"
        err = call.kwargs.get("error", "")
        assert "401" in err
        # Critical: the user token must never leak into the error string.
        assert "USER_TOKEN" not in err

    def test_thread_is_daemon(self):
        svc = MatchEmailService(flow_url="https://flow")
        repo = _make_repo()
        with patch.object(svc, "_send_and_record"):
            import threading as _t
            existing = set(t.ident for t in _t.enumerate())

            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit",
                user_token="t", repository=repo,
            )

            new_threads = [
                t for t in _t.enumerate()
                if t.ident not in existing and t.name.startswith("match-email-")
            ]
            # Either still running (daemon=True) or already finished — either
            # way, if it ran, it ran as a daemon.
            for t in new_threads:
                assert t.daemon is True


# ----------------------------------------------------------------------
# Token redaction in logs
# ----------------------------------------------------------------------

class TestTokenRedaction:
    def test_user_token_never_appears_in_logs(self, caplog):
        svc = MatchEmailService(flow_url="https://flow")
        repo = _make_repo()

        with caplog.at_level(logging.DEBUG), patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_urlopen.side_effect = RuntimeError("network down")
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit",
                user_token="SECRET_TOKEN_DO_NOT_LOG", repository=repo,
            )
            _wait_for_threads()

        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "SECRET_TOKEN_DO_NOT_LOG" not in joined


# ----------------------------------------------------------------------
# Singleton helper
# ----------------------------------------------------------------------

class TestSingleton:
    def test_get_default_email_service_returns_same_instance(self):
        import src.foundry_agents.email_service as mod
        mod._default_service = None
        a = get_default_email_service()
        b = get_default_email_service()
        assert a is b
