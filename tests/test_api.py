"""Tests for API layer auth, validation, and error handling."""

import base64
import json
import pytest
from unittest.mock import MagicMock, patch

from src.api.function_app import (
    _get_user_email_from_principal,
    _check_domain,
    _require_auth,
    MAX_MESSAGE_LENGTH,
)


def _make_request(headers=None, body=None):
    """Create a mock Azure Functions HttpRequest."""
    req = MagicMock()
    req.headers = headers or {}
    if body is not None:
        req.get_json.return_value = body
    else:
        req.get_json.side_effect = ValueError("No JSON")
    return req


def _make_principal(email: str) -> str:
    """Create a base64-encoded X-MS-CLIENT-PRINCIPAL header value."""
    principal = {
        "claims": [
            {"typ": "preferred_username", "val": email},
        ],
        "userDetails": email,
    }
    return base64.b64encode(json.dumps(principal).encode()).decode()


class TestGetUserEmail:
    """Tests for extracting user email from SWA auth headers."""

    def test_extracts_email_from_claims(self):
        req = _make_request(headers={
            "X-MS-CLIENT-PRINCIPAL": _make_principal("user@microsoft.com")
        })
        assert _get_user_email_from_principal(req) == "user@microsoft.com"

    def test_returns_empty_without_header(self):
        req = _make_request(headers={})
        assert _get_user_email_from_principal(req) == ""

    def test_handles_malformed_base64(self):
        req = _make_request(headers={"X-MS-CLIENT-PRINCIPAL": "not-valid-base64!!!"})
        assert _get_user_email_from_principal(req) == ""


class TestDomainCheck:
    """Tests for the @microsoft.com domain gate."""

    def test_allows_microsoft_email(self):
        req = _make_request(headers={
            "X-MS-CLIENT-PRINCIPAL": _make_principal("user@microsoft.com")
        })
        assert _check_domain(req) is None

    def test_blocks_non_microsoft_email(self):
        req = _make_request(headers={
            "X-MS-CLIENT-PRINCIPAL": _make_principal("user@gmail.com")
        })
        response = _check_domain(req)
        assert response is not None
        assert response.status_code == 403

    def test_blocks_missing_email(self):
        req = _make_request(headers={})
        response = _check_domain(req)
        assert response is not None
        assert response.status_code == 403


class TestRequireAuth:
    """Tests for authentication requirement."""

    def test_returns_user_id_when_present(self):
        req = _make_request(headers={"X-MS-CLIENT-PRINCIPAL-ID": "user-123"})
        user_id, error = _require_auth(req)
        assert user_id == "user-123"
        assert error is None

    def test_returns_401_when_missing(self):
        req = _make_request(headers={})
        user_id, error = _require_auth(req)
        assert user_id is None
        assert error.status_code == 401


class TestMessageValidation:
    """Tests for message length and format validation."""

    def test_max_message_length_constant(self):
        assert MAX_MESSAGE_LENGTH == 2000

    def test_message_within_limit(self):
        msg = "a" * 2000
        assert len(msg) <= MAX_MESSAGE_LENGTH

    def test_message_exceeds_limit(self):
        msg = "a" * 2001
        assert len(msg) > MAX_MESSAGE_LENGTH


class TestErrorResponsesNoLeaks:
    """Verify error responses don't leak internal details."""

    @patch("src.api.function_app._load_orchestrator")
    def test_init_error_no_traceback(self, mock_load):
        mock_load.side_effect = RuntimeError("Missing agents")

        from src.api.function_app import chat
        req = _make_request(
            headers={
                "X-MS-CLIENT-PRINCIPAL": _make_principal("user@microsoft.com"),
                "X-MS-CLIENT-PRINCIPAL-ID": "user-123",
            },
            body={"message": "hello", "userName": "Test"},
        )
        response = chat(req)
        assert response.status_code == 500
        body = json.loads(response.get_body())
        assert "detail" not in body
        assert "trace" not in body
        assert "traceback" not in body.get("error", "").lower()

    @patch("src.api.function_app._load_orchestrator")
    def test_chat_error_no_traceback(self, mock_load):
        mock_orch = MagicMock()
        mock_orch.process_message.side_effect = Exception("DB connection failed")
        mock_load.return_value = mock_orch

        from src.api.function_app import chat
        req = _make_request(
            headers={
                "X-MS-CLIENT-PRINCIPAL": _make_principal("user@microsoft.com"),
                "X-MS-CLIENT-PRINCIPAL-ID": "user-123",
            },
            body={"message": "hello", "userName": "Test"},
        )
        response = chat(req)
        assert response.status_code == 500
        body = json.loads(response.get_body())
        assert "detail" not in body
        assert "trace" not in body
        assert "DB connection" not in body.get("error", "")
