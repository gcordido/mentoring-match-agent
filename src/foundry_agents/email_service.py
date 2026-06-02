"""
Match-notification email service.

Sends a single congratulations email to both the mentee and the mentor
when a match is created. Delivery is performed by a Power Automate
cloud flow whose HTTP trigger is gated by Entra auth — we pass the
signed-in user's access token (obtained by the frontend from
``/.auth/me`` and forwarded on the chat request) as a bearer.

Design properties:

* **Fire-and-forget.** ``send_match_notification`` spawns a daemon
  thread and returns immediately so the chat response goes back to
  the user without added latency.
* **Auditable.** The thread writes the outcome back onto the match
  record (``email_status``, ``email_sent_at``, ``email_error``) via
  the repository, so failures are visible in the admin dashboard for
  manual resend.
* **Token never logged.** Any error logging that touches the request
  context must redact the ``Authorization`` header.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from data.models import MenteeProfile, MentorProfile
    from data.repository import CosmosRepository

logger = logging.getLogger(__name__)

DEFAULT_FROM = "somosleads@microsoft.com"
HTTP_TIMEOUT_SECONDS = 10
ERROR_MAX_CHARS = 500


class MatchEmailService:
    """Sends match-notification emails via a Power Automate cloud flow."""

    def __init__(
        self,
        flow_url: Optional[str] = None,
        from_address: Optional[str] = None,
    ):
        self.flow_url = flow_url or os.getenv("MATCH_EMAIL_FLOW_URL")
        self.from_address = from_address or os.getenv("MATCH_EMAIL_FROM", DEFAULT_FROM)

        if not self.flow_url:
            logger.info(
                "MatchEmailService: MATCH_EMAIL_FLOW_URL not set — emails will no-op"
            )

    @property
    def is_configured(self) -> bool:
        return bool(self.flow_url)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def send_match_notification(
        self,
        match_id: str,
        mentee: "MenteeProfile",
        mentor: "MentorProfile",
        explanation: str,
        *,
        user_token: Optional[str],
        repository: "CosmosRepository",
    ) -> None:
        """Schedule a match-notification email send.

        Returns immediately. Outcome is written back to the match
        record by the background thread.
        """
        if not self.is_configured:
            # Caller should normally guard on is_configured before calling.
            # If we get here, mark the record so the admin sees it.
            self._update_status_safe(repository, match_id, "not_configured")
            return

        if not user_token:
            logger.warning(
                "MatchEmailService: no user token forwarded for match %s — "
                "marking missing_token", match_id,
            )
            self._update_status_safe(repository, match_id, "missing_token")
            return

        payload = self._build_payload(mentee, mentor, explanation)

        thread = threading.Thread(
            target=self._send_and_record,
            args=(match_id, payload, user_token, repository),
            name=f"match-email-{match_id}",
            daemon=True,
        )
        thread.start()

    # ------------------------------------------------------------------
    # Body / payload construction (pure, easily tested)
    # ------------------------------------------------------------------

    def _build_payload(
        self,
        mentee: "MenteeProfile",
        mentor: "MentorProfile",
        explanation: str,
    ) -> dict:
        """Build the JSON body for the Power Automate flow.

        Matches the schema in ``src/flow/call.json``: to, subject, body,
        from, importance.
        """
        to_field = f"{mentee.email},{mentor.email}"
        subject = "🎉 You've been matched! HOLA/SOMOS Mentoring Program"
        body = self._build_body(mentee, mentor, explanation)
        return {
            "to": to_field,
            "subject": subject,
            "body": body,
            "from": self.from_address,
            "importance": "Normal",
        }

    def _build_body(
        self,
        mentee: "MenteeProfile",
        mentor: "MentorProfile",
        explanation: str,
    ) -> str:
        """Build the HTML body. Reuses the agent's explanation verbatim."""
        mentee_first = mentee.name.split()[0] if mentee.name else "Mentee"
        mentor_first = mentor.name.split()[0] if mentor.name else "Mentor"
        # Escape the explanation lightly — it's authored by an LLM so we
        # treat it as text rather than HTML.
        from html import escape
        explanation_html = escape(explanation).replace("\n", "<br>")

        return f"""\
<html><body style="font-family: -apple-system, Segoe UI, Roboto, sans-serif; color: #222; line-height: 1.5;">
<p>Hi <strong>{escape(mentee_first)}</strong> and <strong>{escape(mentor_first)}</strong>! 👋</p>

<p>Great news — you've been paired up through the
<strong>HOLA/SOMOS Mentoring Program</strong> at Microsoft.</p>

<p><strong>Why this match:</strong></p>
<p style="background:#f4f6fa; padding:12px 16px; border-radius:8px;">
{explanation_html}
</p>

<p><strong>Suggested next step:</strong> schedule a 30-minute intro call
to get to know each other. {escape(mentor_first)}, if you can take the
first step and send {escape(mentee_first)} a calendar invite, that's a
great way to start.</p>

<p>If you have any questions or run into trouble, reach out to the program
coordinators at
<a href="mailto:somosleads@microsoft.com">somosleads@microsoft.com</a>.</p>

<p>Cheers,<br>The HOLA/SOMOS Mentoring Program</p>
</body></html>
"""

    # ------------------------------------------------------------------
    # Thread target — HTTP POST + status write-back
    # ------------------------------------------------------------------

    def _send_and_record(
        self,
        match_id: str,
        payload: dict,
        user_token: str,
        repository: "CosmosRepository",
    ) -> None:
        try:
            self._post(payload, user_token)
        except Exception as exc:
            # Never include the user_token or full request context in logs.
            err = self._safe_error_message(exc)
            logger.warning(
                "Match email failed for match %s: %s", match_id, err,
            )
            self._update_status_safe(
                repository, match_id, "failed", error=err,
            )
            return

        self._update_status_safe(
            repository, match_id, "sent", sent_at=datetime.utcnow(),
        )

    def _post(self, payload: dict, user_token: str) -> None:
        """POST to the flow URL. Raises on any non-2xx or transport error.

        On HTTPError, attach the response body + WWW-Authenticate header
        as ``exc._flow_detail`` so the caller can log a richer reason.
        """
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self.flow_url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {user_token}",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
                status = resp.getcode()
                if status < 200 or status >= 300:
                    raise RuntimeError(f"flow returned HTTP {status}")
        except urllib.error.HTTPError as exc:
            # Capture diagnostic detail before propagating. Never includes
            # the user token — we are only reading the response.
            try:
                resp_body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                resp_body = ""
            www_auth = exc.headers.get("WWW-Authenticate", "") if exc.headers else ""
            exc._flow_detail = {
                "www_authenticate": www_auth,
                "body": resp_body[:300],
            }
            raise

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_error_message(exc: BaseException) -> str:
        """Best-effort error string that never echoes the user token."""
        if isinstance(exc, urllib.error.HTTPError):
            base = f"HTTP {exc.code}: {exc.reason}"
            detail = getattr(exc, "_flow_detail", None)
            if detail:
                # WWW-Authenticate / body are flow-side metadata, NOT the user token.
                if detail.get("www_authenticate"):
                    base += f" | WWW-Authenticate: {detail['www_authenticate']}"
                if detail.get("body"):
                    base += f" | body: {detail['body']}"
            return base[:ERROR_MAX_CHARS]
        if isinstance(exc, urllib.error.URLError):
            return f"URLError: {exc.reason}"[:ERROR_MAX_CHARS]
        return f"{type(exc).__name__}: {str(exc)}"[:ERROR_MAX_CHARS]

    @staticmethod
    def _update_status_safe(
        repository: "CosmosRepository",
        match_id: str,
        status: str,
        *,
        sent_at: Optional[datetime] = None,
        error: Optional[str] = None,
    ) -> None:
        """Write status back; swallow any repository error."""
        import asyncio
        try:
            asyncio.run(
                repository.update_match_email_status(
                    match_id, status, sent_at=sent_at, error=error,
                )
            )
        except Exception:
            logger.exception(
                "Failed to write email status %s for match %s", status, match_id,
            )


# Module-level singleton: most call sites just want "the" service.
_default_service: Optional[MatchEmailService] = None


def get_default_email_service() -> MatchEmailService:
    """Return the process-wide default MatchEmailService instance."""
    global _default_service
    if _default_service is None:
        _default_service = MatchEmailService()
    return _default_service
