"""Shared pytest fixtures for the eval suite."""

from __future__ import annotations

import os
from typing import Iterator

import pytest


@pytest.fixture(scope="session")
def repo_root() -> str:
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def datasets_dir(repo_root: str) -> str:
    return os.path.join(repo_root, "evals", "datasets")


@pytest.fixture(scope="session")
def results_dir(repo_root: str) -> str:
    path = os.path.join(repo_root, "evals", "results")
    os.makedirs(path, exist_ok=True)
    return path


@pytest.fixture
def test_mentee() -> dict:
    """Canonical mentee used in workflow + matching evals."""
    return {
        "id": "mentee-eval-test",
        "alias": "evaltest",
        "name": "Eval Test User",
        "email": "evaltest@microsoft.com",
        "location": "Redmond, WA",
        "open_to_in_person": True,
        "business_function": "Software Engineering",
        "education_level": "Bachelor's",
        "team": "Test Team",
        "hobbies": ["Reading", "Hiking", "Cooking"],
        "mentoring_areas": ["Career Development", "Networking"],
        "erg_affiliation": ["SOMOS"],
        "interesting_fact": "I'm a synthetic mentee used for eval runs.",
    }


@pytest.fixture
def cosmos_repository() -> Iterator:
    """Live Cosmos repository — only used by the full suite. Skipped otherwise."""
    if not os.getenv("COSMOS_ENDPOINT"):
        pytest.skip("COSMOS_ENDPOINT not set; skipping live Cosmos fixture")
    from src.data.repository import CosmosRepository

    yield CosmosRepository()
