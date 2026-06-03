"""Pydantic models for mentors, mentees, and matches."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
import uuid


# Business function options
BUSINESS_FUNCTIONS = [
    "Software Engineering",
    "Product Management",
    "Program Management",
    "Hardware Engineering",
    "User Experience (UX)",
    "Research",
    "Human Resources",
    "Marketing",
    "Sales / MCAPS",
    "CELA",
    "Finance",
    "Operations / Supply Chain",
]

# Mentoring area options
MENTORING_AREAS = [
    "Career Development",
    "Leadership",
    "Getting involved with ERGs at Microsoft",
    "Navigating conversations with managers",
    "Industry insights",
    "Networking",
    "Help with relocation (e.g. tips, advice, previous experiences)",
    "Personal Growth and Well Being",
    "Being Latino/Hispanic at Microsoft and the U.S.",
]

# Education levels
EDUCATION_LEVELS = ["Bachelor's", "Master's", "PhD"]

# ERG affiliations
ERG_AFFILIATIONS = ["SOMOS", "HOLA"]


class MentorProfile(BaseModel):
    """Mentor profile stored in Cosmos DB."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    partition_key: str = "mentor"
    alias: str = ""  # Microsoft alias (e.g. jdoe)
    name: str
    email: str
    max_mentees: int = 3
    current_mentees: int = 0
    location: str = ""  # City, State (e.g. Redmond, WA)
    open_to_in_person: bool = False
    business_function: str = ""  # From BUSINESS_FUNCTIONS
    education_level: str = ""  # From EDUCATION_LEVELS (background fit for matching)
    team: str = ""
    current_work_summary: str = ""  # One sentence about current work
    hobbies: list[str] = []  # Three free-time activities
    mentoring_areas: list[str] = []  # From MENTORING_AREAS
    erg_affiliation: list[str] = []  # SOMOS, HOLA, or both
    interesting_fact: str = ""

    # Precomputed embeddings for semantic scoring (see foundry_agents.scoring).
    # Populated by save paths via foundry_agents.embeddings.embed_profile.
    # Backward-compatible: missing fields default to None and the scorer
    # falls back to literal/token matching.
    hobbies_embedding: Optional[list[float]] = None
    mentoring_areas_embedding: Optional[list[float]] = None
    interesting_fact_embedding: Optional[list[float]] = None

    model_config = {"populate_by_name": True}


class MenteeProfile(BaseModel):
    """Mentee (intern) profile stored in Cosmos DB."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    partition_key: str = "mentee"
    alias: str = ""  # Microsoft alias
    name: str
    email: str
    location: str = ""  # City, State
    open_to_in_person: bool = False
    business_function: str = ""  # From BUSINESS_FUNCTIONS
    education_level: str = ""  # From EDUCATION_LEVELS
    team: str = ""
    hobbies: list[str] = []  # Three free-time activities
    mentoring_areas: list[str] = []  # From MENTORING_AREAS
    erg_affiliation: list[str] = []  # SOMOS, HOLA, or both
    interesting_fact: str = ""
    profile_completed_at: Optional[datetime] = None
    matched_mentor_id: Optional[str] = None

    # Precomputed embeddings for semantic scoring (see foundry_agents.scoring).
    # Populated by save paths via foundry_agents.embeddings.embed_profile.
    hobbies_embedding: Optional[list[float]] = None
    mentoring_areas_embedding: Optional[list[float]] = None
    interesting_fact_embedding: Optional[list[float]] = None

    model_config = {"populate_by_name": True}


class Match(BaseModel):
    """Match record between a mentee and mentor."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    partition_key: str = "match"
    mentee_id: str
    mentor_id: str
    confidence_score: float = 0.0
    match_explanation: str = ""
    created_at: datetime = Field(default_factory=datetime.utcnow)
    status: str = "pending"  # pending, accepted, rejected
    score_breakdown: Optional[dict] = None  # per-factor breakdown from scoring.score_pair
    below_threshold: bool = False  # True when best available was below MATCH_QUALITY_THRESHOLD
    scoring_method: str = "legacy-llm"  # "deterministic-v1" for new matches

    # Email notification status (set by MatchEmailService background thread).
    # Values: pending / sent / failed / not_configured
    email_status: str = "pending"
    email_sent_at: Optional[datetime] = None
    email_error: Optional[str] = None  # truncated to ~500 chars

    model_config = {"populate_by_name": True}
