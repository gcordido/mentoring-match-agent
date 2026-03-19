"""Tests for the data models and matching logic."""

import pytest

from src.data.models import MenteeProfile, MentorProfile, Match


@pytest.fixture
def sample_mentee():
    """Create a sample mentee profile for testing."""
    return MenteeProfile(
        id="test-mentee-001",
        name="Test Mentee",
        email="test.mentee@microsoft.com",
        alias="tmentee",
        location="Redmond, WA",
        open_to_in_person=True,
        business_function="Software Engineering",
        education_level="Bachelor's",
        team="Azure Core",
        hobbies=["Hiking", "Cooking", "Reading"],
        mentoring_areas=["Career Development", "Networking"],
        erg_affiliation=["HOLA"],
        interesting_fact="Completed a marathon last year",
    )


@pytest.fixture
def sample_mentors():
    """Create sample mentor profiles for testing."""
    return [
        MentorProfile(
            id="mentor-001",
            name="Maria Garcia",
            email="mgarcia@microsoft.com",
            alias="mgarcia",
            location="Redmond, WA",
            open_to_in_person=True,
            business_function="Software Engineering",
            education_level="Master's",
            team="Azure Core",
            current_work_summary="Building distributed caching services.",
            hobbies=["Salsa dancing", "Hiking", "Board games"],
            mentoring_areas=["Career Development", "Networking"],
            erg_affiliation=["HOLA", "SOMOS"],
            interesting_fact="Hiked every major trail in Washington state.",
            current_mentees=1,
            max_mentees=3,
        ),
        MentorProfile(
            id="mentor-002",
            name="Carlos Rodriguez",
            email="crodriguez@microsoft.com",
            alias="crodriguez",
            location="New York, NY",
            open_to_in_person=False,
            business_function="Product Management",
            education_level="Master's",
            team="AI Products",
            current_work_summary="Leading AI product strategy.",
            hobbies=["Photography", "Soccer", "Cooking"],
            mentoring_areas=["Leadership", "Industry insights"],
            erg_affiliation=["SOMOS"],
            interesting_fact="Published a photography book.",
            current_mentees=2,
            max_mentees=3,
        ),
    ]


class TestMentorProfile:
    """Tests for the MentorProfile model."""

    def test_mentor_creation(self, sample_mentors):
        """Test creating a MentorProfile with interest-based fields."""
        mentor = sample_mentors[0]
        assert mentor.name == "Maria Garcia"
        assert mentor.location == "Redmond, WA"
        assert mentor.business_function == "Software Engineering"
        assert mentor.education_level == "Master's"
        assert "Hiking" in mentor.hobbies
        assert "Career Development" in mentor.mentoring_areas
        assert "HOLA" in mentor.erg_affiliation
        assert mentor.max_mentees == 3

    def test_mentor_defaults(self):
        """Test MentorProfile default values."""
        mentor = MentorProfile(name="Min Mentor", email="min@microsoft.com")
        assert mentor.partition_key == "mentor"
        assert mentor.max_mentees == 3
        assert mentor.current_mentees == 0
        assert mentor.open_to_in_person is False
        assert mentor.hobbies == []
        assert mentor.mentoring_areas == []
        assert mentor.erg_affiliation == []
        assert mentor.id  # auto-generated UUID


class TestMenteeProfile:
    """Tests for the MenteeProfile model."""

    def test_mentee_creation(self, sample_mentee):
        """Test creating a MenteeProfile with interest-based fields."""
        assert sample_mentee.name == "Test Mentee"
        assert sample_mentee.location == "Redmond, WA"
        assert sample_mentee.business_function == "Software Engineering"
        assert sample_mentee.education_level == "Bachelor's"
        assert "Hiking" in sample_mentee.hobbies
        assert "Career Development" in sample_mentee.mentoring_areas
        assert "HOLA" in sample_mentee.erg_affiliation

    def test_mentee_defaults(self):
        """Test MenteeProfile default values."""
        mentee = MenteeProfile(name="Min Mentee", email="min@microsoft.com")
        assert mentee.partition_key == "mentee"
        assert mentee.open_to_in_person is False
        assert mentee.matched_mentor_id is None
        assert mentee.profile_completed_at is None
        assert mentee.hobbies == []
        assert mentee.id  # auto-generated UUID

    def test_mentee_has_no_current_work_summary(self):
        """Mentee model should not have current_work_summary field."""
        assert "current_work_summary" not in MenteeProfile.model_fields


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
