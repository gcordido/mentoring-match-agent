"""Tests for the matching algorithm."""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch

from src.data.models import (
    MenteeProfile,
    MentorProfile,
    WorkingStyle,
    Availability,
    CommunicationPreference,
    MeetingFrequency,
    LearningStyle,
)
from src.agents.matching import MatchingAgent


@pytest.fixture
def sample_mentee():
    """Create a sample mentee profile for testing."""
    return MenteeProfile(
        id="test-mentee-001",
        name="Test Mentee",
        email="test.mentee@company.com",
        skills=["Python", "Azure", "Machine Learning"],
        learning_goals=["Learn cloud architecture", "Improve coding skills"],
        career_interests="Backend engineering with focus on ML infrastructure",
        working_style=WorkingStyle(
            communication_preference=CommunicationPreference.FLEXIBLE,
            meeting_frequency=MeetingFrequency.BIWEEKLY,
            learning_style=LearningStyle.HANDS_ON,
        ),
        availability=Availability(timezone="America/Los_Angeles"),
    )


@pytest.fixture
def sample_mentors():
    """Create sample mentor profiles for testing."""
    return [
        MentorProfile(
            id="mentor-001",
            name="Sarah Chen",
            email="sarah.chen@company.com",
            title="Senior Software Engineer",
            department="Cloud Platform",
            skills=["Python", "Azure", "Kubernetes", "Go"],
            career_path="Backend Engineering",
            years_experience=8,
            working_style=WorkingStyle(
                communication_preference=CommunicationPreference.FLEXIBLE,
                meeting_frequency=MeetingFrequency.BIWEEKLY,
                learning_style=LearningStyle.HANDS_ON,
            ),
            availability=Availability(
                timezone="America/Los_Angeles", hours_per_month=8
            ),
            current_mentees=1,
            max_mentees=3,
            bio="Backend engineer passionate about mentoring.",
        ),
        MentorProfile(
            id="mentor-002",
            name="Marcus Johnson",
            email="marcus.johnson@company.com",
            title="Principal PM",
            department="AI Products",
            skills=["Product Strategy", "AI/ML", "User Research"],
            career_path="Product Management",
            years_experience=12,
            working_style=WorkingStyle(
                communication_preference=CommunicationPreference.ASYNC,
                meeting_frequency=MeetingFrequency.WEEKLY,
                learning_style=LearningStyle.STRUCTURED,
            ),
            availability=Availability(timezone="America/New_York", hours_per_month=6),
            current_mentees=2,
            max_mentees=3,
            bio="PM focused on AI products.",
        ),
    ]


class TestMatchingAgent:
    """Tests for the MatchingAgent class."""

    @pytest.mark.asyncio
    @patch("src.agents.matching.AzureOpenAI")
    async def test_find_match_no_mentors(self, mock_openai_class, sample_mentee):
        """Test matching when no mentors are available."""
        mock_client = MagicMock()
        mock_openai_class.return_value = mock_client
        
        agent = MatchingAgent(openai_client=mock_client)

        result = await agent.find_match(sample_mentee, [])

        assert result["match"] is None
        assert "no mentors" in result["explanation"].lower()

    @pytest.mark.asyncio
    @patch("src.agents.matching.AzureOpenAI")
    async def test_find_match_with_mentors(
        self, mock_openai_class, sample_mentee, sample_mentors
    ):
        """Test matching with available mentors."""
        # Mock the OpenAI response
        mock_response = MagicMock()
        mock_response.choices = [
            MagicMock(
                message=MagicMock(
                    content='''```json
{
  "best_match": {
    "mentor_id": "mentor-001",
    "confidence_score": 0.85,
    "explanation": "Sarah is a great match due to Python and Azure skills alignment."
  },
  "analysis": []
}
```'''
                )
            )
        ]

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_response
        mock_openai_class.return_value = mock_client

        agent = MatchingAgent(openai_client=mock_client)
        result = await agent.find_match(sample_mentee, sample_mentors)

        assert result["match"] is not None
        assert result["match"].mentor_id == "mentor-001"
        assert result["match"].confidence_score == 0.85
        assert "Sarah" in result["explanation"]


class TestMatchModel:
    """Tests for the Match data model."""

    def test_match_creation(self):
        """Test creating a Match object."""
        from src.data.models import Match

        match = Match(
            mentee_id="mentee-001",
            mentor_id="mentor-001",
            confidence_score=0.85,
            match_explanation="Great skill alignment",
        )

        assert match.mentee_id == "mentee-001"
        assert match.mentor_id == "mentor-001"
        assert match.confidence_score == 0.85
        assert match.status == "pending"
