"""
Match-notification email service.

Sends a single congratulations email to both the mentee and the mentor
when a match is created. Delivery is performed by a Power Automate
cloud flow whose HTTP trigger is gated by Entra auth.

Auth model: the **SWA's system-assigned managed identity** acquires a
token for the Power Automate audience via ``DefaultAzureCredential``
and uses it as the bearer. No user-token forwarding — sidesteps SWA
Managed Functions' habit of stripping the ``Authorization`` header
and avoids the AAD app-reg consent friction. Email is sent under the
backend service's identity, not the triggering user's.

Design properties:

* **Fire-and-forget.** ``send_match_notification`` spawns a daemon
  thread and returns immediately so the chat response goes back to
  the user without added latency.
* **Auditable.** The thread writes the outcome back onto the match
  record (``email_status``, ``email_sent_at``, ``email_error``) via
  the repository, so failures are visible in the admin dashboard for
  manual resend.
* **Token cached** with a small safety margin so we don't pay the
  IMDS round-trip on every email.
* **Token never logged.**
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional, TYPE_CHECKING

from azure.identity import ClientSecretCredential, DefaultAzureCredential

if TYPE_CHECKING:
    from data.models import MenteeProfile, MentorProfile
    from data.repository import CosmosRepository

logger = logging.getLogger(__name__)

DEFAULT_FLOW_AUDIENCE = "https://service.flow.microsoft.com"
HTTP_TIMEOUT_SECONDS = 10
ERROR_MAX_CHARS = 500
# Refresh the access token at most this often even if its expiry is far away.
TOKEN_MIN_REFRESH_SKEW_SECONDS = 300


def _mask_email(addr: str) -> str:
    """Partially mask an email for logging: ``ana.garcia@microsoft.com`` -> ``a***a@microsoft.com``."""
    if not addr or "@" not in addr:
        return "<empty>" if not addr else "<invalid>"
    local, _, domain = addr.partition("@")
    if len(local) <= 2:
        masked = local[:1] + "*"
    else:
        masked = f"{local[0]}***{local[-1]}"
    return f"{masked}@{domain}"


class MatchEmailService:
    """Sends match-notification emails via a Power Automate cloud flow.

    Authenticates as the backend's own identity (managed identity in
    Azure, ClientSecretCredential locally when AZURE_AI_SP_* env vars
    are set, falling back to whatever ``DefaultAzureCredential`` finds).
    """

    def __init__(
        self,
        flow_url: Optional[str] = None,
        flow_audience: Optional[str] = None,
        auth_mode: Optional[str] = None,
    ):
        # Explicit ctor args win over env vars (used by tests). When None,
        # the corresponding @property re-reads the env var on every access
        # so SWA app-setting changes take effect without a worker restart.
        self._flow_url_override = flow_url
        self._flow_audience_override = flow_audience
        self._auth_mode_override = auth_mode

        if not self.flow_url:
            logger.info(
                "MatchEmailService: MATCH_EMAIL_FLOW_URL not set — emails will no-op"
            )

        self._credential = None  # lazy
        self._cached_token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._token_lock = threading.Lock()

    @property
    def flow_url(self) -> Optional[str]:
        """Re-read env on every access so SWA appsettings changes take
        effect without a worker restart (no stale singleton)."""
        return self._flow_url_override or os.getenv("MATCH_EMAIL_FLOW_URL")

    @property
    def flow_audience(self) -> str:
        raw = (
            self._flow_audience_override
            or os.getenv("MATCH_EMAIL_FLOW_AUDIENCE", DEFAULT_FLOW_AUDIENCE)
        )
        return raw.rstrip("/")

    @property
    def is_configured(self) -> bool:
        return bool(self.flow_url)

    @staticmethod
    def _normalize_auth_mode(value: str) -> str:
        norm = (value or "").strip().lower()
        if norm not in {"bearer", "none"}:
            logger.warning(
                "Unknown MATCH_EMAIL_FLOW_AUTH_MODE=%r, falling back to 'bearer'",
                value,
            )
            return "bearer"
        return norm

    @property
    def auth_mode(self) -> str:
        """Effective auth mode. Re-reads the env var on every call so
        a SWA app-settings change takes effect without requiring a
        process restart (the singleton wouldn't otherwise notice)."""
        if self._auth_mode_override is not None:
            return self._normalize_auth_mode(self._auth_mode_override)
        return self._normalize_auth_mode(
            os.getenv("MATCH_EMAIL_FLOW_AUTH_MODE", "bearer")
        )

    # ------------------------------------------------------------------
    # Credential / token acquisition
    # ------------------------------------------------------------------

    @property
    def credential(self):
        """Credential precedence:

        1. **Email-specific SP** via ``MATCH_EMAIL_SP_TENANT_ID`` /
           ``MATCH_EMAIL_SP_CLIENT_ID`` / ``MATCH_EMAIL_SP_CLIENT_SECRET``.
           Use this when the Power Automate flow validates against a
           tenant other than the SWA's home tenant (the flow's OAuth
           policy checks ``tid`` — managed identities are tenant-bound
           so we can't satisfy a cross-tenant ``tid`` requirement with
           the SWA's MI).
        2. **Shared Foundry SP** via ``AZURE_AI_SP_*`` (local dev).
        3. ``DefaultAzureCredential`` — managed identity in SWA.
        """
        if self._credential is None:
            email_tenant = os.getenv("MATCH_EMAIL_SP_TENANT_ID")
            email_client = os.getenv("MATCH_EMAIL_SP_CLIENT_ID")
            email_secret = os.getenv("MATCH_EMAIL_SP_CLIENT_SECRET")
            if email_tenant and email_client and email_secret:
                self._credential = ClientSecretCredential(
                    email_tenant, email_client, email_secret,
                )
            else:
                tenant_id = os.getenv("AZURE_AI_SP_TENANT_ID")
                client_id = os.getenv("AZURE_AI_SP_CLIENT_ID")
                client_secret = os.getenv("AZURE_AI_SP_CLIENT_SECRET")
                if tenant_id and client_id and client_secret:
                    self._credential = ClientSecretCredential(
                        tenant_id, client_id, client_secret,
                    )
                else:
                    self._credential = DefaultAzureCredential()
        return self._credential

    def _get_access_token(self) -> str:
        """Return a fresh access token for the flow audience.

        Cached until expiry minus ``TOKEN_MIN_REFRESH_SKEW_SECONDS``.
        Raises if token acquisition fails — the caller marks the match
        record as ``failed`` with the underlying error.
        """
        now = time.time()
        with self._token_lock:
            if self._cached_token and self._token_expires_at - now > 30:
                return self._cached_token

            scope = f"{self.flow_audience}/.default"
            token = self.credential.get_token(scope)
            self._cached_token = token.token
            # Refresh a bit before actual expiry to avoid edge races.
            self._token_expires_at = max(
                token.expires_on - TOKEN_MIN_REFRESH_SKEW_SECONDS,
                now + 60,
            )
            return self._cached_token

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
        repository: "CosmosRepository",
    ) -> None:
        """Schedule a match-notification email send.

        Returns immediately. Outcome is written back to the match
        record by the background thread.
        """
        if not self.is_configured:
            self._update_status_safe(repository, match_id, "not_configured")
            return

        payload = self._build_payload(mentee, mentor, explanation)

        thread = threading.Thread(
            target=self._send_and_record,
            args=(match_id, payload, repository),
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

        Matches the schema in ``src/flow/call.json``: menteeEmail,
        mentorEmail, emailSubject, emailBody. The flow itself is
        responsible for the ``from`` address and importance.
        """
        subject = "🎉 You've been matched! HOLA/SOMOS Mentoring Program"
        body = self._build_body(mentee, mentor, explanation)
        return {
            "menteeEmail": mentee.email,
            "mentorEmail": mentor.email,
            "emailSubject": subject,
            "emailBody": body,
        }

    def _build_body(
        self,
        mentee: "MenteeProfile",
        mentor: "MentorProfile",
        explanation: str,
    ) -> str:
        """Build the email body as an HTML fragment using ``<br>`` for line breaks.

        Requires the flow's *Send an email (V2)* action to be set to
        *Is HTML = Yes*. Outlook renders ``<br>`` as a line break and
        treats the rest as plain text — no ``<html>``/``<body>`` wrapper
        needed.
        """
        mentee_first = mentee.name.split()[0] if mentee.name else "Mentee"
        mentor_first = mentor.name.split()[0] if mentor.name else "Mentor"
        # Escape the explanation lightly — it's authored by an LLM so we
        # treat it as text rather than HTML. Newlines inside the
        # explanation become <br> too.
        from html import escape
        explanation_html = escape(explanation).replace("\n", "<br>")

        return (
            f"Hi {escape(mentee_first)} and {escape(mentor_first)}!<br><br>"
            f"Great news — you've been paired up through the HOLA/SOMOS "
            f"Mentoring Program at Microsoft.<br><br>"
            f"Why this match:<br>"
            f"{explanation_html}<br><br>"
            f"Suggested next step: schedule a 30-minute intro call to get "
            f"to know each other. {escape(mentor_first)}, if you can take "
            f"the first step and send {escape(mentee_first)} a calendar "
            f"invite, that's a great way to start.<br><br>"
            f"If you have any questions or run into trouble, reach out to "
            f"the program coordinators at somosleads@microsoft.com.<br><br>"
            f"Cheers,<br>"
            f"The HOLA/SOMOS Mentoring Program"
        )

    # ------------------------------------------------------------------
    # Thread target — HTTP POST + status write-back
    # ------------------------------------------------------------------

    def _send_and_record(
        self,
        match_id: str,
        payload: dict,
        repository: "CosmosRepository",
    ) -> None:
        token: Optional[str] = None
        if self.auth_mode == "bearer":
            try:
                token = self._get_access_token()
            except Exception as exc:
                err = self._redact_secrets(
                    f"token acquisition failed: {type(exc).__name__}: {str(exc)}"
                )[:ERROR_MAX_CHARS]
                logger.warning(
                    "Match email token acquisition failed for match %s: %s",
                    match_id, err,
                )
                self._update_status_safe(
                    repository, match_id, "failed", error=err,
                )
                return

        try:
            logger.info(
                "Match email POST payload for match %s: keys=%s, "
                "menteeEmail=%s, mentorEmail=%s, emailSubject=%r, "
                "emailBody_len=%d, emailBody_preview=%r",
                match_id,
                sorted(payload.keys()),
                _mask_email(payload.get("menteeEmail", "")),
                _mask_email(payload.get("mentorEmail", "")),
                payload.get("emailSubject", ""),
                len(payload.get("emailBody", "") or ""),
                (payload.get("emailBody", "") or "")[:120],
            )
            self._post(payload, token)
        except Exception as exc:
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

    def _post(self, payload: dict, access_token: Optional[str]) -> None:
        """POST to the flow URL. Raises on any non-2xx or transport error.

        ``access_token`` is omitted when auth_mode == 'none' (Anyone-with-URL
        flow trigger). On HTTPError, attach the response body +
        WWW-Authenticate header as ``exc._flow_detail`` so the caller can
        log a richer reason.
        """
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        req = urllib.request.Request(
            self.flow_url,
            data=body,
            method="POST",
            headers=headers,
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

    def _safe_error_message(self, exc: BaseException) -> str:
        """Best-effort error string that never echoes secrets.

        Strips the flow URL from any exception message so that, even if
        the flow trigger URL is the credential (anyone-with-URL auth
        mode), it never lands in logs or the persisted ``email_error``
        field on the match record.
        """
        if isinstance(exc, urllib.error.HTTPError):
            base = f"HTTP {exc.code}: {exc.reason}"
            detail = getattr(exc, "_flow_detail", None)
            if detail:
                if detail.get("www_authenticate"):
                    base += f" | WWW-Authenticate: {detail['www_authenticate']}"
                if detail.get("body"):
                    base += f" | body: {detail['body']}"
            return self._redact_secrets(base)[:ERROR_MAX_CHARS]
        if isinstance(exc, urllib.error.URLError):
            return self._redact_secrets(f"URLError: {exc.reason}")[:ERROR_MAX_CHARS]
        return self._redact_secrets(
            f"{type(exc).__name__}: {str(exc)}"
        )[:ERROR_MAX_CHARS]

    def _redact_secrets(self, msg: str) -> str:
        """Remove the flow URL (and any access token) from a string."""
        if self.flow_url and self.flow_url in msg:
            msg = msg.replace(self.flow_url, "<flow_url>")
        if self._cached_token and self._cached_token in msg:
            msg = msg.replace(self._cached_token, "<token>")
        return msg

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
