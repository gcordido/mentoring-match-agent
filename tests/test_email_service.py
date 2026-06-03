"""Tests for MatchEmailService — the match-notification email service.

Auth model: backend acquires a token for the Power Automate audience via
DefaultAzureCredential (managed identity in SWA). No user-token forwarding.
"""

import json
import logging
import time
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
    repo = MagicMock()
    async def update(*args, **kwargs):
        return None
    repo.update_match_email_status = MagicMock(side_effect=update)
    return repo


def _fake_cred(token="MI_ACCESS_TOKEN"):
    cred = MagicMock()
    cred.get_token = MagicMock(return_value=SimpleNamespace(
        token=token, expires_on=int(time.time()) + 3600,
    ))
    return cred


def _wait_for_threads():
    import threading
    time.sleep(0.05)
    for _ in range(20):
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
        assert "Alex" in body and "Pat" in body
        assert "hiking and Python" in body
        # Body uses <br> for line breaks; no full HTML wrapper.
        assert "<br>" in body
        assert "<html>" not in body and "<body" not in body

    def test_explanation_is_html_escaped(self):
        svc = MatchEmailService(flow_url="https://x")
        body = svc._build_body(
            _make_mentee(), _make_mentor(),
            "<script>alert(1)</script>",
        )
        assert "<script>" not in body
        assert "&lt;script&gt;" in body


class TestBuildPayload:
    def test_payload_matches_flow_schema(self):
        svc = MatchEmailService(flow_url="https://x")
        payload = svc._build_payload(
            _make_mentee(email="a@x.com"),
            _make_mentor(email="b@x.com"),
            "fit",
        )
        assert set(payload.keys()) == {
            "menteeEmail", "mentorEmail", "emailSubject", "emailBody",
        }
        assert payload["menteeEmail"] == "a@x.com"
        assert payload["mentorEmail"] == "b@x.com"
        assert "matched" in payload["emailSubject"].lower()


# ----------------------------------------------------------------------
# Token acquisition + caching
# ----------------------------------------------------------------------

class TestTokenAcquisition:
    def test_get_access_token_uses_configured_scope(self):
        svc = MatchEmailService(
            flow_url="https://x",
            flow_audience="https://example.audience/",
        )
        cred = _fake_cred()
        svc._credential = cred
        token = svc._get_access_token()
        assert token == "MI_ACCESS_TOKEN"
        cred.get_token.assert_called_once_with("https://example.audience/.default")

    def test_token_is_cached(self):
        svc = MatchEmailService(flow_url="https://x")
        cred = _fake_cred()
        svc._credential = cred
        svc._get_access_token()
        svc._get_access_token()
        svc._get_access_token()
        assert cred.get_token.call_count == 1


# ----------------------------------------------------------------------
# send_match_notification — every outcome
# ----------------------------------------------------------------------

class TestSendMatchNotification:
    def test_not_configured_writes_status(self):
        svc = MatchEmailService(flow_url=None)
        repo = _make_repo()
        svc.send_match_notification(
            "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
        )
        call = repo.update_match_email_status.call_args
        assert call.args[1] == "not_configured"

    def test_success_writes_sent_status(self):
        svc = MatchEmailService(flow_url="https://flow")
        svc._credential = _fake_cred()
        repo = _make_repo()

        with patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 202
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False
            mock_urlopen.return_value = mock_resp

            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        request = mock_urlopen.call_args.args[0]
        assert request.get_header("Authorization") == "Bearer MI_ACCESS_TOKEN"
        assert request.get_method() == "POST"
        sent_body = json.loads(request.data.decode("utf-8"))
        assert (
            "menteeEmail" in sent_body
            and "mentorEmail" in sent_body
            and "emailSubject" in sent_body
            and "emailBody" in sent_body
        )

        call = repo.update_match_email_status.call_args
        assert call.args[0] == "m1"
        assert call.args[1] == "sent"
        assert isinstance(call.kwargs.get("sent_at"), datetime)

    def test_http_failure_writes_failed_status(self):
        svc = MatchEmailService(flow_url="https://flow")
        svc._credential = _fake_cred()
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
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        call = repo.update_match_email_status.call_args
        assert call.args[1] == "failed"
        err = call.kwargs.get("error", "")
        assert "401" in err
        assert "MI_ACCESS_TOKEN" not in err

    def test_token_acquisition_failure_writes_failed_status(self):
        svc = MatchEmailService(flow_url="https://flow")
        bad_cred = MagicMock()
        bad_cred.get_token = MagicMock(side_effect=RuntimeError("no IMDS"))
        svc._credential = bad_cred
        repo = _make_repo()

        svc.send_match_notification(
            "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
        )
        _wait_for_threads()

        call = repo.update_match_email_status.call_args
        assert call.args[1] == "failed"
        err = call.kwargs.get("error", "")
        assert "token acquisition" in err.lower()
        assert "no IMDS" in err

    def test_thread_is_daemon(self):
        svc = MatchEmailService(flow_url="https://flow")
        svc._credential = _fake_cred()
        repo = _make_repo()

        import threading as _t
        existing = set(t.ident for t in _t.enumerate())

        with patch.object(svc, "_post"):
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            new_threads = [
                t for t in _t.enumerate()
                if t.ident not in existing and t.name.startswith("match-email-")
            ]
            for t in new_threads:
                assert t.daemon is True


# ----------------------------------------------------------------------
# Token redaction in logs
# ----------------------------------------------------------------------

class TestTokenRedaction:
    def test_access_token_never_appears_in_logs(self, caplog):
        svc = MatchEmailService(flow_url="https://flow")
        svc._credential = _fake_cred(token="SECRET_MI_TOKEN_DO_NOT_LOG")
        repo = _make_repo()

        with caplog.at_level(logging.DEBUG), patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_urlopen.side_effect = RuntimeError("network down")
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert "SECRET_MI_TOKEN_DO_NOT_LOG" not in joined


class TestAuthMode:
    """auth_mode='none' skips token acquisition and sends no Authorization header."""

    def test_default_auth_mode_is_bearer(self):
        svc = MatchEmailService(flow_url="https://flow")
        assert svc.auth_mode == "bearer"

    def test_unknown_auth_mode_falls_back_to_bearer(self):
        svc = MatchEmailService(flow_url="https://flow", auth_mode="wat")
        assert svc.auth_mode == "bearer"

    def test_auth_mode_re_reads_env_on_every_access(self, monkeypatch):
        """A SWA app-settings change must take effect without a worker
        restart — the property re-reads the env var on every access."""
        monkeypatch.delenv("MATCH_EMAIL_FLOW_AUTH_MODE", raising=False)
        svc = MatchEmailService(flow_url="https://flow")
        assert svc.auth_mode == "bearer"
        monkeypatch.setenv("MATCH_EMAIL_FLOW_AUTH_MODE", "none")
        assert svc.auth_mode == "none"
        monkeypatch.setenv("MATCH_EMAIL_FLOW_AUTH_MODE", "bearer")
        assert svc.auth_mode == "bearer"

    def test_explicit_ctor_arg_overrides_env(self, monkeypatch):
        monkeypatch.setenv("MATCH_EMAIL_FLOW_AUTH_MODE", "none")
        svc = MatchEmailService(flow_url="https://flow", auth_mode="bearer")
        assert svc.auth_mode == "bearer"

    def test_none_mode_skips_token_and_header(self):
        svc = MatchEmailService(flow_url="https://flow", auth_mode="none")
        repo = _make_repo()

        # Wire a credential that would CRASH if called — we must not call it.
        bad_cred = MagicMock()
        bad_cred.get_token = MagicMock(
            side_effect=AssertionError("get_token should not be called in 'none' mode"),
        )
        svc._credential = bad_cred

        with patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_resp = MagicMock()
            mock_resp.getcode.return_value = 202
            mock_resp.__enter__.return_value = mock_resp
            mock_resp.__exit__.return_value = False
            mock_urlopen.return_value = mock_resp

            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        # No bearer header on the outgoing request.
        request = mock_urlopen.call_args.args[0]
        assert request.get_header("Authorization") is None
        # Match still marked as sent.
        call = repo.update_match_email_status.call_args
        assert call.args[1] == "sent"


class TestFlowUrlRedaction:
    """Critical for anyone-with-URL flow auth mode: the URL itself IS
    the credential and must never appear in logs or the email_error
    field on the match record."""

    def test_flow_url_redacted_from_exception_message(self):
        secret_url = "https://flow.example.com/secret/path?sig=ABCDEFGHIJ"
        svc = MatchEmailService(flow_url=secret_url)
        svc._credential = _fake_cred()
        repo = _make_repo()

        # urlopen raises a plain exception whose str() contains the URL.
        with patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_urlopen.side_effect = ValueError(
                f"Could not parse: {secret_url}"
            )
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        call = repo.update_match_email_status.call_args
        err = call.kwargs.get("error", "")
        assert call.args[1] == "failed"
        assert secret_url not in err
        assert "<flow_url>" in err

    def test_flow_url_redacted_from_logs(self, caplog):
        secret_url = "https://flow.example.com/secret/path?sig=ABCDEFGHIJ"
        svc = MatchEmailService(flow_url=secret_url)
        svc._credential = _fake_cred()
        repo = _make_repo()

        with caplog.at_level(logging.DEBUG), patch(
            "src.foundry_agents.email_service.urllib.request.urlopen",
        ) as mock_urlopen:
            mock_urlopen.side_effect = ValueError(
                f"Could not parse: {secret_url}"
            )
            svc.send_match_notification(
                "m1", _make_mentee(), _make_mentor(), "fit", repository=repo,
            )
            _wait_for_threads()

        joined = "\n".join(r.getMessage() for r in caplog.records)
        assert secret_url not in joined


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
