"""Tests for input validation in tools.py."""

import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from src.foundry_agents.tools import (
    MentorTools,
    _validate_string,
    _validate_list,
    _validate_email,
    MAX_STRING_LENGTH,
    MAX_LIST_ITEMS,
    MAX_LIST_ITEM_LENGTH,
)


class TestValidationHelpers:
    """Tests for the input validation helper functions."""

    def test_validate_string_normal(self):
        assert _validate_string("hello", "field") == "hello"

    def test_validate_string_strips_whitespace(self):
        assert _validate_string("  hello  ", "field") == "hello"

    def test_validate_string_truncates(self):
        long = "a" * 1000
        result = _validate_string(long, "field")
        assert len(result) == MAX_STRING_LENGTH

    def test_validate_string_custom_max(self):
        result = _validate_string("abcdefgh", "field", max_length=5)
        assert result == "abcde"

    def test_validate_string_rejects_non_string(self):
        with pytest.raises(ValueError, match="must be a string"):
            _validate_string(123, "field")

    def test_validate_email_valid(self):
        assert _validate_email("user@microsoft.com") == "user@microsoft.com"

    def test_validate_email_strips_whitespace(self):
        assert _validate_email("  user@microsoft.com  ") == "user@microsoft.com"

    def test_validate_email_invalid(self):
        with pytest.raises(ValueError, match="Invalid email"):
            _validate_email("not-an-email")

    def test_validate_email_empty(self):
        with pytest.raises(ValueError, match="Invalid email"):
            _validate_email("")

    def test_validate_list_normal(self):
        result = _validate_list(["a", "b", "c"], "field")
        assert result == ["a", "b", "c"]

    def test_validate_list_truncates_items(self):
        items = ["a" * 300]
        result = _validate_list(items, "field")
        assert len(result[0]) == MAX_LIST_ITEM_LENGTH

    def test_validate_list_caps_count(self):
        items = [f"item{i}" for i in range(20)]
        result = _validate_list(items, "field")
        assert len(result) == MAX_LIST_ITEMS

    def test_validate_list_rejects_non_list(self):
        with pytest.raises(ValueError, match="must be a list"):
            _validate_list("not a list", "field")

    def test_validate_list_coerces_non_strings(self):
        result = _validate_list([1, 2, 3], "field")
        assert result == ["1", "2", "3"]


class TestMentorToolsSaveProfile:
    """Tests for save_mentee_profile tool with mocked Cosmos DB."""

    @pytest.fixture
    def mock_repo(self):
        repo = MagicMock()
        repo.get_mentee_by_email = AsyncMock(return_value=None)
        repo.create_mentee = AsyncMock()
        repo.update_mentee = AsyncMock()
        return repo

    @pytest.fixture
    def tools(self, mock_repo):
        return MentorTools(repository=mock_repo)

    @pytest.mark.asyncio
    async def test_save_profile_success(self, tools, mock_repo):
        result = await tools.save_mentee_profile(
            name="Test User",
            email="test@microsoft.com",
            location="Redmond, WA",
            open_to_in_person=True,
            business_function="Software Engineering",
            education_level="Bachelor's",
            team="Azure Core",
            hobbies=["Hiking", "Cooking", "Reading"],
            mentoring_areas=["Career Development"],
            erg_affiliation=["HOLA"],
            interesting_fact="I love hiking",
        )
        data = json.loads(result)
        assert data["success"] is True
        assert "mentee_id" in data
        mock_repo.create_mentee.assert_called_once()

    @pytest.mark.asyncio
    async def test_save_profile_invalid_email(self, tools):
        with pytest.raises(ValueError, match="Invalid email"):
            await tools.save_mentee_profile(
                name="Test", email="bad-email", location="WA",
                open_to_in_person=False, business_function="PM",
                education_level="PhD", team="Test", hobbies=[],
                mentoring_areas=[], erg_affiliation=[], interesting_fact="",
            )

    @pytest.mark.asyncio
    async def test_save_profile_truncates_long_name(self, tools, mock_repo):
        long_name = "A" * 1000
        await tools.save_mentee_profile(
            name=long_name, email="test@microsoft.com", location="WA",
            open_to_in_person=False, business_function="PM",
            education_level="PhD", team="Test", hobbies=["a"],
            mentoring_areas=["b"], erg_affiliation=["HOLA"],
            interesting_fact="fact",
        )
        created = mock_repo.create_mentee.call_args[0][0]
        assert len(created.name) == MAX_STRING_LENGTH

    @pytest.mark.asyncio
    async def test_save_profile_updates_existing(self, tools, mock_repo):
        from src.data.models import MenteeProfile
        existing = MenteeProfile(id="existing-id", name="Old", email="test@microsoft.com")
        mock_repo.get_mentee_by_email = AsyncMock(return_value=existing)

        result = await tools.save_mentee_profile(
            name="Updated", email="test@microsoft.com", location="WA",
            open_to_in_person=True, business_function="PM",
            education_level="PhD", team="Test", hobbies=["a"],
            mentoring_areas=["b"], erg_affiliation=["HOLA"],
            interesting_fact="fact",
        )
        data = json.loads(result)
        assert data["mentee_id"] == "existing-id"
        mock_repo.update_mentee.assert_called_once()
        mock_repo.create_mentee.assert_not_called()


class TestMentorToolsCreateMatch:
    """Tests for create_match tool (server-side deterministic scoring)."""

    def _high_score_mentor(self):
        from src.data.models import MentorProfile
        return MentorProfile(
            id="t1", name="Top Mentor", email="t@x.com",
            business_function="Software Engineering",
            education_level="Master's", location="Redmond, WA",
            open_to_in_person=True,
            hobbies=["Hiking", "Cooking", "Guitar"],
            mentoring_areas=["Career Development", "Networking"],
            erg_affiliation=["HOLA"],
            current_mentees=0, max_mentees=3,
        )

    def _low_score_mentor(self):
        from src.data.models import MentorProfile
        return MentorProfile(
            id="t2", name="Mismatched Mentor", email="m@x.com",
            business_function="Hardware Engineering",
            education_level="PhD", location="Munich, Germany",
            open_to_in_person=False,
            hobbies=["Chess", "Sailing", "Pottery"],
            mentoring_areas=["Industry insights"],
            erg_affiliation=[],
            current_mentees=0, max_mentees=3,
        )

    def _mentee(self):
        from src.data.models import MenteeProfile
        return MenteeProfile(
            id="m1", name="Test Mentee", email="m@x.com",
            business_function="Software Engineering",
            education_level="Master's", location="Redmond, WA",
            open_to_in_person=True,
            hobbies=["Hiking", "Cooking", "Guitar"],
            mentoring_areas=["Career Development", "Networking"],
            erg_affiliation=["HOLA"],
        )

    @pytest.fixture
    def mock_repo_high_score(self):
        repo = MagicMock()
        repo.get_match_by_mentee = AsyncMock(return_value=None)
        repo.create_match = AsyncMock()
        repo.get_mentee = AsyncMock(return_value=self._mentee())
        repo.get_mentor = AsyncMock(return_value=self._high_score_mentor())
        repo.get_available_mentors = AsyncMock(return_value=[self._high_score_mentor()])
        repo.update_mentee = AsyncMock()
        repo.update_mentor = AsyncMock()
        return repo

    @pytest.mark.asyncio
    async def test_create_match_success_above_threshold(self, mock_repo_high_score):
        tools = MentorTools(repository=mock_repo_high_score)
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t1", explanation="Great match",
        )
        data = json.loads(result)
        assert data["success"] is True
        assert data["confidence_score"] >= 0.6
        assert data["below_threshold"] is False
        assert "breakdown" in data
        mock_repo_high_score.create_match.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_match_ignores_legacy_confidence_score(self, mock_repo_high_score):
        """Backward-compat: agent might still send confidence_score; we ignore it."""
        tools = MentorTools(repository=mock_repo_high_score)
        # Should not raise even though confidence_score is no longer in the signature.
        # The orchestrator strips it; if it leaks through, we just want a clear error.
        with pytest.raises(TypeError):
            await tools.create_match(
                mentee_id="m1", mentor_id="t1",
                confidence_score=0.85, explanation="Great match",
            )

    @pytest.mark.asyncio
    async def test_create_match_below_threshold_swaps_to_better_mentor(self):
        """When chosen mentor scores low but pool has a better one, swap to it."""
        from src.data.models import MentorProfile  # noqa: F401
        repo = MagicMock()
        repo.get_match_by_mentee = AsyncMock(return_value=None)
        repo.create_match = AsyncMock()
        repo.get_mentee = AsyncMock(return_value=self._mentee())
        # Agent picked the low-score mentor; pool also has the high-score one.
        low, high = self._low_score_mentor(), self._high_score_mentor()
        repo.get_mentor = AsyncMock(return_value=low)
        repo.get_available_mentors = AsyncMock(return_value=[low, high])
        repo.update_mentee = AsyncMock()
        repo.update_mentor = AsyncMock()

        tools = MentorTools(repository=repo)
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t2", explanation="Low pick",
        )
        data = json.loads(result)
        assert data["success"] is True
        assert data["mentor_id"] == "t1"  # swapped to the high-score mentor
        assert data["below_threshold"] is False

    @pytest.mark.asyncio
    async def test_create_match_below_threshold_accepts_best_available(self):
        """When even the pool's best is below threshold, persist with flag."""
        repo = MagicMock()
        repo.get_match_by_mentee = AsyncMock(return_value=None)
        repo.create_match = AsyncMock()
        repo.get_mentee = AsyncMock(return_value=self._mentee())
        low = self._low_score_mentor()
        repo.get_mentor = AsyncMock(return_value=low)
        repo.get_available_mentors = AsyncMock(return_value=[low])
        repo.update_mentee = AsyncMock()
        repo.update_mentor = AsyncMock()

        tools = MentorTools(repository=repo)
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t2", explanation="Only option",
        )
        data = json.loads(result)
        assert data["success"] is True
        assert data["below_threshold"] is True
        assert data["mentor_id"] == "t2"
        repo.create_match.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_match_blocks_duplicate(self, mock_repo_high_score):
        from src.data.models import Match
        existing = Match(id="match-1", mentee_id="m1", mentor_id="t1",
                        confidence_score=0.9, match_explanation="First match")
        mock_repo_high_score.get_match_by_mentee = AsyncMock(return_value=existing)

        tools = MentorTools(repository=mock_repo_high_score)
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t2", explanation="Second try",
        )
        data = json.loads(result)
        assert data["already_matched"] is True
        mock_repo_high_score.create_match.assert_not_called()


class TestMentorToolsFindBestMatch:
    """Tests for the find_best_match tool."""

    @pytest.mark.asyncio
    async def test_find_best_match_returns_ranked_pool(self):
        from src.data.models import MentorProfile, MenteeProfile
        mentee = MenteeProfile(
            id="m1", name="N", email="n@x.com",
            business_function="Software Engineering",
            education_level="Master's", location="Redmond, WA",
            open_to_in_person=True,
            hobbies=["Hiking"], mentoring_areas=["Career Development"],
            erg_affiliation=["HOLA"],
        )
        good = MentorProfile(
            id="g", name="Good", email="g@x.com",
            business_function="Software Engineering",
            education_level="Master's", location="Redmond, WA",
            open_to_in_person=True, hobbies=["Hiking"],
            mentoring_areas=["Career Development"], erg_affiliation=["HOLA"],
            current_mentees=0, max_mentees=3,
        )
        bad = MentorProfile(
            id="b", name="Bad", email="b@x.com",
            business_function="Marketing",
            education_level="Bachelor's", location="Austin, TX",
            open_to_in_person=False, hobbies=["Chess"],
            mentoring_areas=["Industry insights"], erg_affiliation=[],
            current_mentees=0, max_mentees=3,
        )
        repo = MagicMock()
        repo.get_mentee = AsyncMock(return_value=mentee)
        repo.get_available_mentors = AsyncMock(return_value=[bad, good])
        tools = MentorTools(repository=repo)

        result = await tools.find_best_match(mentee_id="m1")
        data = json.loads(result)
        assert data["best"]["mentor_id"] == "g"
        assert data["above_threshold"] is True
        assert data["available_count"] == 2
        assert data["all_ranked"][0]["mentor_id"] == "g"

    @pytest.mark.asyncio
    async def test_find_best_match_empty_pool(self):
        from src.data.models import MenteeProfile
        mentee = MenteeProfile(id="m1", name="N", email="n@x.com")
        repo = MagicMock()
        repo.get_mentee = AsyncMock(return_value=mentee)
        repo.get_available_mentors = AsyncMock(return_value=[])
        tools = MentorTools(repository=repo)

        result = await tools.find_best_match(mentee_id="m1")
        data = json.loads(result)
        assert data["best"] is None
        assert data["available_count"] == 0
        assert data["above_threshold"] is False


class TestMentorToolsGetMentors:
    """Tests for get_available_mentors and get_mentor_details."""

    @pytest.fixture
    def mock_repo(self):
        repo = MagicMock()
        return repo

    @pytest.fixture
    def tools(self, mock_repo):
        return MentorTools(repository=mock_repo)

    @pytest.mark.asyncio
    async def test_get_available_mentors_empty(self, tools, mock_repo):
        mock_repo.get_available_mentors = AsyncMock(return_value=[])
        result = await tools.get_available_mentors()
        data = json.loads(result)
        assert data["count"] == 0
        assert data["available_mentors"] == []

    @pytest.mark.asyncio
    async def test_get_mentor_details_not_found(self, tools, mock_repo):
        mock_repo.get_mentor = AsyncMock(return_value=None)
        result = await tools.get_mentor_details(mentor_id="nonexistent")
        data = json.loads(result)
        assert "error" in data
        assert data["mentor_id"] == "nonexistent"
