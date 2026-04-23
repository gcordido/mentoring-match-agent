"""Tools for Foundry Agents to interact with Cosmos DB."""

import json
import re
from datetime import datetime

try:
    from data.repository import CosmosRepository
    from data.models import MenteeProfile, MentorProfile, Match
except ImportError:
    from src.data.repository import CosmosRepository
    from src.data.models import MenteeProfile, MentorProfile, Match

# Validation limits
MAX_STRING_LENGTH = 500
MAX_LIST_ITEMS = 10
MAX_LIST_ITEM_LENGTH = 200
EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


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

    async def get_available_mentors(self) -> str:
        """
        Get all mentors who have capacity for new mentees.
        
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
        location: str,
        open_to_in_person: bool,
        business_function: str,
        education_level: str,
        team: str,
        hobbies: list[str],
        mentoring_areas: list[str],
        erg_affiliation: list[str],
        interesting_fact: str,
    ) -> str:
        """
        Save an intern's profile to the database.
        
        Args:
            name: Intern's full name
            email: Intern's email address
            location: City, State (e.g., Redmond, WA)
            open_to_in_person: Whether the intern is open to meeting in person
            business_function: Business function alignment
            education_level: Education level being pursued
            team: Team the intern is on or joining
            hobbies: Three activities the intern enjoys
            mentoring_areas: Areas the intern wants mentorship in
            erg_affiliation: ERG affiliations (SOMOS, HOLA, or both)
            interesting_fact: An interesting or fun fact about the intern
            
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
        confidence_score: float,
        explanation: str,
    ) -> str:
        """
        Create a match between a mentee and mentor.
        
        Args:
            mentee_id: The mentee's profile ID
            mentor_id: The matched mentor's ID
            confidence_score: Match confidence (0.0 to 1.0)
            explanation: Explanation of why this match was made
            
        Returns:
            JSON string with match confirmation and details.
        """
        # Validate inputs
        mentee_id = _validate_string(mentee_id, "mentee_id")
        mentor_id = _validate_string(mentor_id, "mentor_id")
        explanation = _validate_string(explanation, "explanation", max_length=2000)
        if not isinstance(confidence_score, (int, float)) or not (0.0 <= confidence_score <= 1.0):
            confidence_score = max(0.0, min(1.0, float(confidence_score)))

        # Check if mentee already has a match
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

        match = Match(
            mentee_id=mentee_id,
            mentor_id=mentor_id,
            confidence_score=confidence_score,
            match_explanation=explanation,
        )

        await self.repository.create_match(match)

        # Update mentee with matched mentor
        mentee = await self.repository.get_mentee(mentee_id)
        if mentee:
            mentee.matched_mentor_id = mentor_id
            await self.repository.update_mentee(mentee)

        # Update mentor's current mentee count
        mentor = await self.repository.get_mentor(mentor_id)
        if mentor:
            mentor.current_mentees += 1
            await self.repository.update_mentor(mentor)

        return json.dumps({
            "success": True,
            "match_id": match.id,
            "mentee_id": mentee_id,
            "mentor_id": mentor_id,
            "confidence_score": confidence_score,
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
                    "location": {"type": "string", "description": "City, State (e.g., Redmond, WA)"},
                    "open_to_in_person": {"type": "boolean", "description": "Whether the intern is open to meeting their mentor in person"},
                    "business_function": {"type": "string", "description": "Business function alignment (e.g., Software Engineering, Product Management)"},
                    "education_level": {"type": "string", "enum": ["Bachelor's", "Master's", "PhD"], "description": "Education level being pursued"},
                    "team": {"type": "string", "description": "Team the intern is on or joining"},
                    "hobbies": {"type": "array", "items": {"type": "string"}, "description": "Three activities the intern enjoys in their free time"},
                    "mentoring_areas": {"type": "array", "items": {"type": "string"}, "description": "Areas the intern wants mentorship in"},
                    "erg_affiliation": {"type": "array", "items": {"type": "string"}, "description": "ERG affiliations (SOMOS, HOLA, or both)"},
                    "interesting_fact": {"type": "string", "description": "An interesting or fun fact about the intern"},
                },
                "required": ["name", "email", "location", "open_to_in_person", "business_function", "education_level", "team", "hobbies", "mentoring_areas", "erg_affiliation", "interesting_fact"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_match",
            "description": "Create a match between a mentee and their best-fit mentor.",
            "parameters": {
                "type": "object",
                "properties": {
                    "mentee_id": {"type": "string", "description": "The mentee's profile ID"},
                    "mentor_id": {"type": "string", "description": "The matched mentor's ID"},
                    "confidence_score": {"type": "number", "description": "Match confidence score from 0.0 to 1.0"},
                    "explanation": {"type": "string", "description": "Explanation of why this mentor is the best match"},
                },
                "required": ["mentee_id", "mentor_id", "confidence_score", "explanation"],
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
