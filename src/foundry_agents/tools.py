"""Tools for Foundry Agents to interact with Cosmos DB."""

import json
import os
import re
import logging
from datetime import datetime
from typing import Optional

try:
    from data.repository import CosmosRepository
    from data.models import MenteeProfile, MentorProfile, Match
    from foundry_agents.scoring import score_pair, METHOD_NAME as SCORING_METHOD
except ImportError:
    from src.data.repository import CosmosRepository
    from src.data.models import MenteeProfile, MentorProfile, Match
    from src.foundry_agents.scoring import score_pair, METHOD_NAME as SCORING_METHOD


def _quality_threshold() -> float:
    """Read MATCH_QUALITY_THRESHOLD env var; default 0.6, clamped to [0, 1]."""
    try:
        v = float(os.getenv("MATCH_QUALITY_THRESHOLD", "0.6"))
    except ValueError:
        v = 0.6
    return max(0.0, min(1.0, v))

# Validation limits
MAX_STRING_LENGTH = 500
MAX_LIST_ITEMS = 10
MAX_LIST_ITEM_LENGTH = 200
EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")

logger = logging.getLogger(__name__)


def _json_default(obj):
    """Handle datetime serialization for json.dumps."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _validate_string(value: str, field_name: str, max_length: int = MAX_STRING_LENGTH) -> str:
    """Validate and truncate a string field."""
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string")
    return value.strip()[:max_length]


def _validate_list(items: list, field_name: str, max_items: int = MAX_LIST_ITEMS) -> list[str]:
    """Validate and truncate a list of strings."""
    if not isinstance(items, list):
        raise ValueError(f"{field_name} must be a list")
    return [str(item).strip()[:MAX_LIST_ITEM_LENGTH] for item in items[:max_items]]


def _validate_email(email: str) -> str:
    """Validate email format."""
    email = email.strip()
    if not EMAIL_PATTERN.match(email):
        raise ValueError(f"Invalid email format: {email}")
    return email


class MentorTools:
    """
    Tools that Foundry Agents can call to interact with the mentor database.
    These are registered as functions/tools with the Agent Service.
    """

    def __init__(self, repository: CosmosRepository = None):
        self._repository = repository

    @property
    def repository(self) -> CosmosRepository:
        if self._repository is None:
            self._repository = CosmosRepository()
        return self._repository

    def _populate_embeddings(self, profile) -> None:
        """Embed hobbies / mentoring_areas / interesting_fact and store
        on the profile in-place. Best-effort: if the embedding service
        isn't configured (or fails) the fields stay None and the scorer
        falls back to literal matching for that profile.
        """
        try:
            from .embeddings import embed_profile_fields, get_default_embedding_client
            client = get_default_embedding_client()
            if not client.is_configured:
                # Already warned once at client construction; mention the
                # specific profile so log search can correlate which
                # profile saves degraded.
                logger.warning(
                    "Embedding skipped for profile id=%s (EmbeddingClient "
                    "not configured) — match score will use token fallback",
                    getattr(profile, "id", "<no-id>"),
                )
                return
            embeddings = embed_profile_fields(
                client,
                hobbies=profile.hobbies,
                mentoring_areas=profile.mentoring_areas,
                interesting_fact=profile.interesting_fact,
            )
            for field, value in embeddings.items():
                setattr(profile, field, value)
            # One audit line per save so we can verify in production logs
            # which fields actually got an embedding.
            populated = [k for k, v in embeddings.items() if v]
            logger.info(
                "Embeddings populated for profile id=%s: %s",
                getattr(profile, "id", "<no-id>"),
                populated or "none",
            )
        except Exception:
            # Never let embedding failure break profile save — but DO
            # surface it. Previously this was silently swallowed and the
            # only symptom was depressed match scores in prod.
            logger.warning(
                "Embedding population failed for profile id=%s — match "
                "score will use token fallback",
                getattr(profile, "id", "<no-id>"),
                exc_info=True,
            )

    async def get_available_mentors(self) -> str:
        """
        Get all mentors eligible for matching (no seat-capacity cap for the
        in-person event — every full-timer stays eligible regardless of
        current_mentees/max_mentees).

        Returns:
            JSON string with list of available mentors and their profiles.
        """
        mentors = await self.repository.get_available_mentors()
        
        mentor_list = []
        for m in mentors:
            mentor_list.append({
                "id": m.id,
                "name": m.name,
                "alias": m.alias,
                "location": m.location,
                "open_to_in_person": m.open_to_in_person,
                "business_function": m.business_function,
                "education_level": m.education_level,
                "team": m.team,
                "current_work_summary": m.current_work_summary,
                "hobbies": m.hobbies,
                "mentoring_areas": m.mentoring_areas,
                "erg_affiliation": m.erg_affiliation,
                "interesting_fact": m.interesting_fact,
                "current_mentees": m.current_mentees,
                "max_mentees": m.max_mentees,
            })
        
        return json.dumps({"available_mentors": mentor_list, "count": len(mentor_list)}, default=_json_default)

    async def save_mentee_profile(
        self,
        name: str,
        email: str,
        business_function: str,
        education_level: str,
        team: str,
        hobbies: list[str],
        mentoring_areas: list[str],
        erg_affiliation: list[str],
        interesting_fact: str,
        location: str = "",
        open_to_in_person: bool = True,
    ) -> str:
        """
        Save an intern's profile to the database.

        Args:
            name: Intern's full name
            email: Intern's email address
            business_function: Business function alignment
            education_level: Education level being pursued
            team: Team the intern is on or joining
            hobbies: Three activities the intern enjoys
            mentoring_areas: Areas the intern wants mentorship in
            erg_affiliation: ERG affiliations (SOMOS, HOLA, or both)
            interesting_fact: An interesting or fun fact about the intern
            location: City, State (e.g., Redmond, WA). Not collected for the
                in-person event — everyone is already co-located — so this
                defaults to empty and the scoring rubric ignores it.
            open_to_in_person: Whether the intern is open to meeting in
                person. Defaults to True for the in-person event.

        Returns:
            JSON string with the created profile ID and confirmation.
        """
        from datetime import datetime

        # Validate inputs
        name = _validate_string(name, "name")
        email = _validate_email(email)
        location = _validate_string(location, "location")
        business_function = _validate_string(business_function, "business_function")
        education_level = _validate_string(education_level, "education_level")
        team = _validate_string(team, "team")
        hobbies = _validate_list(hobbies, "hobbies")
        mentoring_areas = _validate_list(mentoring_areas, "mentoring_areas")
        erg_affiliation = _validate_list(erg_affiliation, "erg_affiliation")
        interesting_fact = _validate_string(interesting_fact, "interesting_fact")

        # Check if mentee already exists by email
        existing = await self.repository.get_mentee_by_email(email)
        if existing:
            existing.name = name
            existing.location = location
            existing.open_to_in_person = open_to_in_person
            existing.business_function = business_function
            existing.education_level = education_level
            existing.team = team
            existing.hobbies = hobbies
            existing.mentoring_areas = mentoring_areas
            existing.erg_affiliation = erg_affiliation
            existing.interesting_fact = interesting_fact
            existing.profile_completed_at = datetime.utcnow()

            self._populate_embeddings(existing)
            await self.repository.update_mentee(existing)

            return json.dumps({
                "success": True,
                "mentee_id": existing.id,
                "message": f"Profile updated for {name}",
            }, default=_json_default)

        mentee = MenteeProfile(
            name=name,
            email=email,
            location=location,
            open_to_in_person=open_to_in_person,
            business_function=business_function,
            education_level=education_level,
            team=team,
            hobbies=hobbies,
            mentoring_areas=mentoring_areas,
            erg_affiliation=erg_affiliation,
            interesting_fact=interesting_fact,
            profile_completed_at=datetime.utcnow(),
        )

        self._populate_embeddings(mentee)
        await self.repository.create_mentee(mentee)

        return json.dumps({
            "success": True,
            "mentee_id": mentee.id,
            "message": f"Profile created for {name}",
        }, default=_json_default)

    async def create_match(
        self,
        mentee_id: str,
        mentor_id: str,
        explanation: str,
    ) -> str:
        """
        Create a match between a mentee and the chosen mentor.

        The confidence score is computed server-side via the deterministic
        rubric (foundry_agents.scoring.score_pair). The agent does NOT
        supply a score — if a `confidence_score` kwarg is passed for
        backward compatibility it is ignored.

        Event mode has no seat-capacity cap — a full-timer may end up with
        more than one intern — but unmatched full-timers are always
        prioritized:
          0. If the requested mentor already has a match, swap to the
             best-scoring full-timer who doesn't have one yet (if any
             exist). Only fall back to an already-matched full-timer once
             every full-timer has at least one match.

        Quality gate (single forced retry, server-side):
          1. Score the (mentee, mentor) pair from step 0.
          2. If score >= MATCH_QUALITY_THRESHOLD (env, default 0.6) →
             persist and return success.
          3. If below threshold → re-rank the pool (still preferring
             unmatched full-timers first).
             - If a different mentor in the pool scores HIGHER than
               the requested one AND clears the threshold, swap to
               that mentor and persist normally.
             - Otherwise persist the requested mentor anyway with
               below_threshold=True so an admin sees the quality dip
               (the program's explicit choice: never leave a mentee
               unmatched).

        Returns:
            JSON string with the match details including the
            server-computed score, the per-factor breakdown, and a
            below_threshold flag.
        """
        mentee_id = _validate_string(mentee_id, "mentee_id")
        mentor_id = _validate_string(mentor_id, "mentor_id")
        explanation = _validate_string(explanation, "explanation", max_length=2000)

        # Idempotency: never double-match.
        existing_match = await self.repository.get_match_by_mentee(mentee_id)
        if existing_match:
            return json.dumps({
                "success": True,
                "match_id": existing_match.id,
                "mentee_id": mentee_id,
                "mentor_id": existing_match.mentor_id,
                "confidence_score": existing_match.confidence_score,
                "message": "A match already exists for this mentee",
                "already_matched": True,
            }, default=_json_default)

        mentee = await self.repository.get_mentee(mentee_id)
        if mentee is None:
            return json.dumps({"success": False, "error": "Mentee not found", "mentee_id": mentee_id})

        chosen_mentor = await self.repository.get_mentor(mentor_id)
        if chosen_mentor is None:
            return json.dumps({"success": False, "error": "Mentor not found", "mentor_id": mentor_id})

        # Event mode has no seat-capacity cap (a full-timer can take more
        # than one intern), but we still want to spread interns across
        # full-timers who don't have a match yet before doubling up on
        # someone who is already matched.
        all_mentors = await self.repository.get_available_mentors()

        def _rank(pool):
            scored = [(m, score_pair(m, mentee)["weighted_total"]) for m in pool]
            scored.sort(key=lambda t: t[1], reverse=True)
            return scored

        if chosen_mentor.current_mentees > 0:
            # The requested mentor already has a match — prefer the
            # best-scoring full-timer who doesn't, if one exists.
            unmatched_pool = [
                m for m in all_mentors
                if m.current_mentees == 0 and m.id != chosen_mentor.id
            ]
            ranked_unmatched = _rank(unmatched_pool)
            if ranked_unmatched:
                chosen_mentor, _ = ranked_unmatched[0]

        breakdown = score_pair(chosen_mentor, mentee)
        score = breakdown["weighted_total"]
        threshold = _quality_threshold()
        below_threshold = False

        if score < threshold:
            # Forced single retry: re-rank the whole available pool, still
            # preferring unmatched full-timers first, then falling back to
            # already-matched ones if no unmatched candidate is available.
            unmatched_pool = [m for m in all_mentors if m.current_mentees == 0]
            candidates = unmatched_pool or all_mentors
            ranked = _rank(candidates)
            if ranked:
                top_mentor, top_score = ranked[0]
                if top_score > score and top_score >= threshold:
                    # Swap to the better candidate.
                    chosen_mentor = top_mentor
                    breakdown = score_pair(chosen_mentor, mentee)
                    score = breakdown["weighted_total"]
                # If retry didn't surface a passing candidate, accept the
                # best-so-far anyway and flag it.
            if score < threshold:
                below_threshold = True

        match = Match(
            mentee_id=mentee_id,
            mentor_id=chosen_mentor.id,
            confidence_score=score,
            match_explanation=explanation,
            score_breakdown=breakdown,
            below_threshold=below_threshold,
            scoring_method=SCORING_METHOD,
        )

        await self.repository.create_match(match)

        # Update mentee with matched mentor
        mentee.matched_mentor_id = chosen_mentor.id
        await self.repository.update_mentee(mentee)

        # Update mentor's current mentee count
        chosen_mentor.current_mentees += 1
        await self.repository.update_mentor(chosen_mentor)

        # Fire-and-forget match-notification email. Auth is via the
        # backend's managed identity (no user-token plumbing). Failures
        # are recorded on the match record itself (email_status="failed"|
        # "not_configured").
        try:
            from .email_service import get_default_email_service
            email_service = get_default_email_service()
            if email_service.is_configured:
                email_service.send_match_notification(
                    match.id, mentee, chosen_mentor, explanation,
                    repository=self.repository,
                )
            else:
                await self.repository.update_match_email_status(
                    match.id, "not_configured",
                )
        except Exception:
            # Best-effort: do not let any email plumbing failure surface
            # to the user — they already have a match.
            pass

        return json.dumps({
            "success": True,
            "match_id": match.id,
            "mentee_id": mentee_id,
            "mentor_id": chosen_mentor.id,
            "mentor_name": chosen_mentor.name,
            "confidence_score": score,
            "below_threshold": below_threshold,
            "threshold": threshold,
            "breakdown": breakdown,
        }, default=_json_default)

    async def find_best_match(self, mentee_id: str) -> str:
        """
        Score every available mentor against the mentee using the
        deterministic rubric and return them ranked, plus the best
        candidate's breakdown.

        Args:
            mentee_id: The mentee's profile ID.

        Returns:
            JSON string with shape:
              {
                "best": { mentor_id, mentor_name, score, breakdown } | null,
                "all_ranked": [ { mentor_id, mentor_name, score }, ... ],
                "threshold": float,
                "above_threshold": bool,
                "available_count": int
              }
        """
        mentee_id = _validate_string(mentee_id, "mentee_id")
        mentee = await self.repository.get_mentee(mentee_id)
        if mentee is None:
            return json.dumps({"error": "Mentee not found", "mentee_id": mentee_id})

        mentors = await self.repository.get_available_mentors()
        threshold = _quality_threshold()

        if not mentors:
            return json.dumps({
                "best": None,
                "all_ranked": [],
                "threshold": threshold,
                "above_threshold": False,
                "available_count": 0,
            })

        scored = [(m, score_pair(m, mentee)) for m in mentors]
        scored.sort(key=lambda t: t[1]["weighted_total"], reverse=True)
        top_mentor, top_breakdown = scored[0]
        top_score = top_breakdown["weighted_total"]

        return json.dumps({
            "best": {
                "mentor_id": top_mentor.id,
                "mentor_name": top_mentor.name,
                "score": top_score,
                "breakdown": top_breakdown,
            },
            "all_ranked": [
                {
                    "mentor_id": m.id,
                    "mentor_name": m.name,
                    "score": br["weighted_total"],
                }
                for m, br in scored
            ],
            "threshold": threshold,
            "above_threshold": top_score >= threshold,
            "available_count": len(mentors),
        }, default=_json_default)

    async def get_mentor_details(self, mentor_id: str) -> str:
        """
        Get detailed information about a specific mentor.
        
        Args:
            mentor_id: The mentor's profile ID
            
        Returns:
            JSON string with mentor details.
        """
        mentor = await self.repository.get_mentor(mentor_id)
        
        if not mentor:
            return json.dumps({"error": "Mentor not found", "mentor_id": mentor_id})

        return json.dumps({
            "id": mentor.id,
            "name": mentor.name,
            "email": mentor.email,
            "alias": mentor.alias,
            "location": mentor.location,
            "open_to_in_person": mentor.open_to_in_person,
            "business_function": mentor.business_function,
            "education_level": mentor.education_level,
            "team": mentor.team,
            "current_work_summary": mentor.current_work_summary,
            "hobbies": mentor.hobbies,
            "mentoring_areas": mentor.mentoring_areas,
            "erg_affiliation": mentor.erg_affiliation,
            "interesting_fact": mentor.interesting_fact,
            "current_mentees": mentor.current_mentees,
            "max_mentees": mentor.max_mentees,
        }, default=_json_default)


# Tool definitions for Foundry Agent Service registration
TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_available_mentors",
            "description": "Get all mentors who have capacity for new mentees. Returns their profiles including hobbies, interests, and mentoring areas.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_mentee_profile",
            "description": "Save an intern's profile to the database after gathering their information.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Intern's full name"},
                    "email": {"type": "string", "description": "Intern's email address"},
                    "business_function": {"type": "string", "description": "Business function alignment (e.g., Software Engineering, Product Management)"},
                    "education_level": {"type": "string", "enum": ["Bachelor's", "Master's", "PhD"], "description": "Education level being pursued"},
                    "team": {"type": "string", "description": "Team the intern is on or joining"},
                    "hobbies": {"type": "array", "items": {"type": "string"}, "description": "Three activities the intern enjoys in their free time"},
                    "mentoring_areas": {"type": "array", "items": {"type": "string"}, "description": "Areas the intern wants mentorship in"},
                    "erg_affiliation": {"type": "array", "items": {"type": "string"}, "description": "ERG affiliations (SOMOS, HOLA, or both)"},
                    "interesting_fact": {"type": "string", "description": "An interesting or fun fact about the intern"},
                },
                "required": ["name", "email", "business_function", "education_level", "team", "hobbies", "mentoring_areas", "erg_affiliation", "interesting_fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_match",
            "description": (
                "Persist the match between a mentee and the chosen mentor. "
                "The match score is computed server-side from the deterministic "
                "rubric; do NOT supply a score. The server enforces a quality "
                "gate with one forced retry — if the score is below threshold "
                "it will swap to a higher-scoring mentor if one exists in the "
                "pool, otherwise it persists the best-available and flags it."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mentee_id": {"type": "string", "description": "The mentee's profile ID"},
                    "mentor_id": {"type": "string", "description": "The matched mentor's ID"},
                    "explanation": {"type": "string", "description": "Warm, personal explanation of why this mentor is a good fit (informed by find_best_match breakdown)"},
                },
                "required": ["mentee_id", "mentor_id", "explanation"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_best_match",
            "description": (
                "Score every available mentor against the mentee using the "
                "deterministic rubric and return them ranked. The response "
                "includes the recommended top mentor's per-factor breakdown, "
                "which you should use to write a warm explanation in the "
                "subsequent create_match call."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mentee_id": {"type": "string", "description": "The mentee's profile ID"},
                },
                "required": ["mentee_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_mentor_details",
            "description": "Get detailed information about a specific mentor including hobbies, interests, and mentoring areas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mentor_id": {"type": "string", "description": "The mentor's profile ID"},
                },
                "required": ["mentor_id"],
            },
        },
    },
]
