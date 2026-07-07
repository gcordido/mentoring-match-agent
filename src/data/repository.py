"""Cosmos DB repository for mentor and mentee data."""

import hashlib
import logging
import os
from datetime import datetime
from typing import Optional
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError
from azure.identity import ClientSecretCredential, DefaultAzureCredential

from .models import MentorProfile, MenteeProfile, Match

logger = logging.getLogger(__name__)


class CosmosRepository:
    """Repository for interacting with Cosmos DB."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        key: Optional[str] = None,
        database_name: str = "mentoring",
        mentors_container_name: Optional[str] = None,
        mentees_container_name: Optional[str] = None,
        matches_container_name: Optional[str] = None,
        conversations_container_name: Optional[str] = None,
    ):
        self.endpoint = endpoint or os.getenv("COSMOS_ENDPOINT")
        self.key = key or os.getenv("COSMOS_KEY")
        self.database_name = database_name

        # Container names are overridable so a separate deployment (e.g. a
        # one-time in-person-event matcher) can point at its own set of
        # containers within the same Cosmos database, without touching the
        # production `mentors`/`mentees`/`matches`/`conversations` data.
        # Defaults preserve today's behavior exactly.
        self.mentors_container_name = (
            mentors_container_name
            or os.getenv("MENTORS_CONTAINER_NAME")
            or "mentors"
        )
        self.mentees_container_name = (
            mentees_container_name
            or os.getenv("MENTEES_CONTAINER_NAME")
            or "mentees"
        )
        self.matches_container_name = (
            matches_container_name
            or os.getenv("MATCHES_CONTAINER_NAME")
            or "matches"
        )
        self.conversations_container_name = (
            conversations_container_name
            or os.getenv("CONVERSATIONS_CONTAINER_NAME")
            or "conversations"
        )

        if not self.endpoint:
            raise ValueError("COSMOS_ENDPOINT is required")

        # Auth precedence:
        #   1. Explicit account key (COSMOS_KEY env var or constructor arg)
        #   2. Explicit service principal via AZURE_AI_SP_* env vars (matches
        #      the orchestrator's pattern — used on the SWA because the
        #      AZURE_CLIENT_ID/SECRET there are EasyAuth user-sign-in creds
        #      whose SP doesn't live in the resource tenant).
        #   3. DefaultAzureCredential (managed identity, az login, etc.)
        if self.key:
            self.client = CosmosClient(self.endpoint, credential=self.key)
        else:
            tenant_id = os.getenv("AZURE_AI_SP_TENANT_ID")
            client_id = os.getenv("AZURE_AI_SP_CLIENT_ID")
            client_secret = os.getenv("AZURE_AI_SP_CLIENT_SECRET")
            if tenant_id and client_id and client_secret:
                credential = ClientSecretCredential(tenant_id, client_id, client_secret)
            else:
                credential = DefaultAzureCredential()
            self.client = CosmosClient(self.endpoint, credential=credential)

        self.database = self.client.get_database_client(self.database_name)
        self.mentors_container = self.database.get_container_client(
            self.mentors_container_name
        )
        self.mentees_container = self.database.get_container_client(
            self.mentees_container_name
        )
        self.matches_container = self.database.get_container_client(
            self.matches_container_name
        )
        self.conversations_container = self.database.get_container_client(
            self.conversations_container_name
        )

    # Mentor operations
    async def create_mentor(self, mentor: MentorProfile) -> MentorProfile:
        """Create a new mentor profile."""
        data = mentor.model_dump(by_alias=True)
        data["partitionKey"] = mentor.partition_key
        self.mentors_container.create_item(body=data)
        return mentor

    async def get_mentor(self, mentor_id: str) -> Optional[MentorProfile]:
        """Get a mentor by ID."""
        try:
            item = self.mentors_container.read_item(item=mentor_id, partition_key="mentor")
            return MentorProfile(**item)
        except CosmosResourceNotFoundError:
            return None

    async def get_all_mentors(self) -> list[MentorProfile]:
        """Get all mentors."""
        query = "SELECT * FROM c WHERE c.partitionKey = 'mentor'"
        items = list(self.mentors_container.query_items(query=query, enable_cross_partition_query=True))
        return [MentorProfile(**item) for item in items]

    async def get_available_mentors(self) -> list[MentorProfile]:
        """Get all mentors eligible to be matched.

        No seat-capacity cap: for the in-person event every full-timer
        remains eligible regardless of ``current_mentees``/``max_mentees``.
        Prioritization between mentors with and without an existing match
        is handled by the caller (see ``foundry_agents.tools.create_match``).
        """
        query = "SELECT * FROM c WHERE c.partitionKey = 'mentor'"
        items = list(self.mentors_container.query_items(query=query, enable_cross_partition_query=True))
        return [MentorProfile(**item) for item in items]

    async def update_mentor(self, mentor: MentorProfile) -> MentorProfile:
        """Update a mentor profile."""
        data = mentor.model_dump(by_alias=True)
        data["partitionKey"] = mentor.partition_key
        self.mentors_container.upsert_item(body=data)
        return mentor

    # Mentee operations
    async def create_mentee(self, mentee: MenteeProfile) -> MenteeProfile:
        """Create a new mentee profile."""
        data = mentee.model_dump(by_alias=True, mode="json")
        data["partitionKey"] = mentee.partition_key
        self.mentees_container.create_item(body=data)
        return mentee

    async def get_mentee(self, mentee_id: str) -> Optional[MenteeProfile]:
        """Get a mentee by ID."""
        try:
            item = self.mentees_container.read_item(item=mentee_id, partition_key="mentee")
            return MenteeProfile(**item)
        except CosmosResourceNotFoundError:
            return None

    async def get_mentee_by_email(self, email: str) -> Optional[MenteeProfile]:
        """Get a mentee by email."""
        query = "SELECT * FROM c WHERE c.partitionKey = 'mentee' AND c.email = @email"
        items = list(
            self.mentees_container.query_items(
                query=query,
                parameters=[{"name": "@email", "value": email}],
                enable_cross_partition_query=True,
            )
        )
        if items:
            return MenteeProfile(**items[0])
        return None

    async def update_mentee(self, mentee: MenteeProfile) -> MenteeProfile:
        """Update a mentee profile."""
        data = mentee.model_dump(by_alias=True, mode="json")
        data["partitionKey"] = mentee.partition_key
        self.mentees_container.upsert_item(body=data)
        return mentee

    # Match operations
    async def create_match(self, match: Match) -> Match:
        """Create a new match record."""
        data = match.model_dump(by_alias=True, mode="json")
        data["partitionKey"] = match.partition_key
        self.matches_container.create_item(body=data)
        return match

    async def get_match_by_mentee(self, mentee_id: str) -> Optional[Match]:
        """Get the match for a mentee."""
        query = "SELECT * FROM c WHERE c.partitionKey = 'match' AND c.mentee_id = @mentee_id"
        items = list(
            self.matches_container.query_items(
                query=query,
                parameters=[{"name": "@mentee_id", "value": mentee_id}],
                enable_cross_partition_query=True,
            )
        )
        if items:
            return Match(**items[0])
        return None

    async def update_match_email_status(
        self,
        match_id: str,
        status: str,
        *,
        sent_at: Optional[datetime] = None,
        error: Optional[str] = None,
    ) -> Optional[Match]:
        """Patch the email_* fields on a match record.

        Best-effort: returns None if the match no longer exists rather
        than raising — the caller is the email background thread, which
        must never crash the request.
        """
        try:
            doc = self.matches_container.read_item(
                item=match_id, partition_key="match",
            )
        except Exception:
            return None

        doc["email_status"] = status
        if sent_at is not None:
            doc["email_sent_at"] = sent_at.isoformat()
        if error is not None:
            doc["email_error"] = error[:500]
        self.matches_container.upsert_item(body=doc)
        return Match(**doc)

    async def get_all_mentees(self) -> list[MenteeProfile]:
        """Get all mentees."""
        query = "SELECT * FROM c WHERE c.partitionKey = 'mentee'"
        items = list(self.mentees_container.query_items(query=query, enable_cross_partition_query=True))
        return [MenteeProfile(**item) for item in items]

    async def get_all_matches(self) -> list[Match]:
        """Get all matches."""
        query = "SELECT * FROM c WHERE c.partitionKey = 'match'"
        items = list(self.matches_container.query_items(query=query, enable_cross_partition_query=True))
        return [Match(**item) for item in items]

    async def delete_match(self, match_id: str) -> dict:
        """
        Delete a match and cascade: decrement the mentor's mentee count
        (floor 0) and delete the mentee profile entirely so they restart
        onboarding from scratch.

        Returns a dict describing what actually happened. ``deleted`` is
        False only when the match document itself did not exist (404).
        Other sub-steps are best-effort and recorded individually so a
        corrupt foreign key doesn't block cleanup of the rest.
        """
        # 1. Read the match to discover mentor_id / mentee_id.
        try:
            match_doc = self.matches_container.read_item(
                item=match_id, partition_key="match"
            )
        except CosmosResourceNotFoundError:
            return {
                "deleted": False,
                "mentor_id": None,
                "mentee_id": None,
                "mentor_updated": False,
                "mentee_deleted": False,
            }

        mentor_id = match_doc.get("mentor_id")
        mentee_id = match_doc.get("mentee_id")

        # 2. Decrement mentor capacity (floor 0). Tolerate missing mentor.
        mentor_updated = False
        if mentor_id:
            try:
                mentor = await self.get_mentor(mentor_id)
                if mentor is not None:
                    mentor.current_mentees = max(0, mentor.current_mentees - 1)
                    await self.update_mentor(mentor)
                    mentor_updated = True
            except Exception:  # pragma: no cover - best-effort cascade
                import logging
                logging.getLogger(__name__).exception(
                    "Failed to decrement mentor %s on match %s deletion",
                    mentor_id, match_id,
                )

        # 3. Delete the mentee entirely. Tolerate missing mentee.
        mentee_deleted = False
        if mentee_id:
            try:
                mentee_deleted = await self.delete_mentee(mentee_id)
            except Exception:  # pragma: no cover - best-effort cascade
                import logging
                logging.getLogger(__name__).exception(
                    "Failed to delete mentee %s on match %s deletion",
                    mentee_id, match_id,
                )

        # 4. Delete the match document.
        try:
            self.matches_container.delete_item(item=match_id, partition_key="match")
            deleted = True
        except CosmosResourceNotFoundError:
            deleted = False

        return {
            "deleted": deleted,
            "mentor_id": mentor_id,
            "mentee_id": mentee_id,
            "mentor_updated": mentor_updated,
            "mentee_deleted": mentee_deleted,
        }

    async def delete_mentee(self, mentee_id: str) -> bool:
        """Delete a mentee by ID. Returns True if deleted."""
        try:
            self.mentees_container.delete_item(item=mentee_id, partition_key="mentee")
            return True
        except CosmosResourceNotFoundError:
            return False

    async def delete_mentor(self, mentor_id: str) -> bool:
        """Delete a mentor by ID. Returns True if deleted."""
        try:
            self.mentors_container.delete_item(item=mentor_id, partition_key="mentor")
            return True
        except CosmosResourceNotFoundError:
            return False

    # ------------------------------------------------------------------
    # Per-user conversation state (stage, mentee_id, thread/conv IDs)
    # ------------------------------------------------------------------
    #
    # The orchestrator's in-memory dicts are per-process and don't
    # survive SWA Managed Function worker recycles. We mirror them here
    # so a fresh worker can resume an in-progress onboarding session
    # instead of dropping the user back into the intake consent flow.
    #
    # IDs are hashed before being used as the Cosmos document id — Easy
    # Auth IDs are stable strings today but Cosmos has restrictions on
    # the id field characters, and we don't want raw auth identifiers
    # in document IDs anyway. The raw id is kept in ``userId`` (also the
    # partition key) for debugging.

    @staticmethod
    def _user_state_id(user_id: str) -> str:
        return hashlib.sha256(user_id.encode("utf-8")).hexdigest()

    async def get_user_state(self, user_id: str) -> Optional[dict]:
        """Point-read the user's state document.

        Returns ``None`` if the document does not exist. **Raises** on
        any other Cosmos error so the caller can distinguish 'no state
        yet' (default to INTAKE) from 'Cosmos is down' (don't reset the
        user mid-conversation).
        """
        try:
            return self.conversations_container.read_item(
                item=self._user_state_id(user_id),
                partition_key=user_id,
            )
        except CosmosResourceNotFoundError:
            return None

    async def upsert_user_state(self, user_id: str, state: dict) -> None:
        """Upsert the user's state. Caller passes the fields they care
        about; this method adds ``id``/``userId``/``updated_at``.

        Best-effort: logs and swallows transient failures so a Cosmos
        hiccup mid-conversation doesn't surface as a 500 to the user
        (they'd still see the agent reply; the next turn just won't
        find a stored state and will fall back gracefully).
        """
        doc = dict(state)
        doc["id"] = self._user_state_id(user_id)
        doc["userId"] = user_id
        doc["type"] = "conversation"
        doc["updated_at"] = datetime.utcnow().isoformat()
        try:
            self.conversations_container.upsert_item(body=doc)
        except Exception:
            logger.warning(
                "upsert_user_state failed for user (state will live only "
                "in-memory until next successful write)",
                exc_info=True,
            )

    async def delete_user_state(self, user_id: str) -> bool:
        """Best-effort delete. Returns True if a row was removed."""
        try:
            self.conversations_container.delete_item(
                item=self._user_state_id(user_id),
                partition_key=user_id,
            )
            return True
        except CosmosResourceNotFoundError:
            return False
        except Exception:
            logger.warning(
                "delete_user_state failed for user (will be TTL-purged later)",
                exc_info=True,
            )
            return False
