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
    """Tests for create_match tool with mocked Cosmos DB."""

    @pytest.fixture
    def mock_repo(self):
        repo = MagicMock()
        repo.get_match_by_mentee = AsyncMock(return_value=None)
        repo.create_match = AsyncMock()
        repo.get_mentee = AsyncMock(return_value=MagicMock(id="m1", matched_mentor_id=None))
        repo.get_mentor = AsyncMock(return_value=MagicMock(id="t1", current_mentees=0))
        repo.update_mentee = AsyncMock()
        repo.update_mentor = AsyncMock()
        return repo

    @pytest.fixture
    def tools(self, mock_repo):
        return MentorTools(repository=mock_repo)

    @pytest.mark.asyncio
    async def test_create_match_success(self, tools, mock_repo):
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t1",
            confidence_score=0.85, explanation="Great match",
        )
        data = json.loads(result)
        assert data["success"] is True
        mock_repo.create_match.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_match_clamps_score(self, tools, mock_repo):
        result = await tools.create_match(
            mentee_id="m1", mentor_id="t1",
            confidence_score=1.5, explanation="Over-confident match",
        )
        data = json.loads(result)
        assert data["success"] is True
        assert data["confidence_score"] == 1.0

    @pytest.mark.asyncio
    async def test_create_match_blocks_duplicate(self, tools, mock_repo):
        from src.data.models import Match
        existing = Match(id="match-1", mentee_id="m1", mentor_id="t1",
                        confidence_score=0.9, match_explanation="First match")
        mock_repo.get_match_by_mentee = AsyncMock(return_value=existing)

        result = await tools.create_match(
            mentee_id="m1", mentor_id="t2",
            confidence_score=0.8, explanation="Second try",
        )
        data = json.loads(result)
        assert data["already_matched"] is True
        mock_repo.create_match.assert_not_called()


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
