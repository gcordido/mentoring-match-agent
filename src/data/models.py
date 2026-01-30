"""Pydantic models for mentors, mentees, and matches."""

from datetime import datetime
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field
import uuid


class CommunicationPreference(str, Enum):
    ASYNC = "async"
    SYNC = "sync"
    FLEXIBLE = "flexible"


class MeetingFrequency(str, Enum):
    WEEKLY = "weekly"
    BIWEEKLY = "biweekly"
    MONTHLY = "monthly"


class LearningStyle(str, Enum):
    HANDS_ON = "hands-on"
    OBSERVATIONAL = "observational"
    STRUCTURED = "structured"


class WorkingStyle(BaseModel):
    """Working style preferences for mentors and mentees."""

    communication_preference: CommunicationPreference = CommunicationPreference.FLEXIBLE
    meeting_frequency: MeetingFrequency = MeetingFrequency.BIWEEKLY
    learning_style: LearningStyle = LearningStyle.HANDS_ON


class Availability(BaseModel):
    """Availability information."""

    timezone: str = "UTC"
    hours_per_month: Optional[int] = None


class MentorProfile(BaseModel):
    """Mentor profile stored in Cosmos DB."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    partition_key: str = "mentor"
    name: str
    email: str
    title: str
    department: str
    skills: list[str] = []
    career_path: str = ""
    years_experience: int = 0
    working_style: WorkingStyle = Field(default_factory=WorkingStyle)
    availability: Availability = Field(default_factory=Availability)
    current_mentees: int = 0
    max_mentees: int = 3
    bio: str = ""

    model_config = {"populate_by_name": True}


class MenteeProfile(BaseModel):
    """Mentee profile stored in Cosmos DB."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    partition_key: str = "mentee"
    name: str
    email: str
    intern_program: str = ""
    start_date: Optional[datetime] = None
    skills: list[str] = []
    learning_goals: list[str] = []
    career_interests: str = ""
    working_style: WorkingStyle = Field(default_factory=WorkingStyle)
    availability: Availability = Field(default_factory=Availability)
    profile_completed_at: Optional[datetime] = None
    matched_mentor_id: Optional[str] = None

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

    model_config = {"populate_by_name": True}
