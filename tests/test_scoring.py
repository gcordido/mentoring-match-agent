"""Golden tests for the deterministic scoring engine."""

import pytest

from src.data.models import MentorProfile, MenteeProfile
from src.foundry_agents.scoring import score_pair, WEIGHTS


def _mk_mentor(**kw) -> MentorProfile:
    base = dict(
        name="M",
        email="m@x.com",
        business_function="Software Engineering",
        education_level="Master's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Hiking", "Cooking", "Guitar"],
        mentoring_areas=["Career Development", "Networking"],
        erg_affiliation=["HOLA"],
        interesting_fact="Climbed Rainier",
    )
    base.update(kw)
    return MentorProfile(**base)


def _mk_mentee(**kw) -> MenteeProfile:
    base = dict(
        name="N",
        email="n@x.com",
        business_function="Software Engineering",
        education_level="Master's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Hiking", "Cooking", "Guitar"],
        mentoring_areas=["Career Development", "Networking"],
        erg_affiliation=["HOLA"],
        interesting_fact="Loves hiking",
    )
    base.update(kw)
    return MenteeProfile(**base)


def test_weights_sum_to_one():
    assert abs(sum(WEIGHTS.values()) - 1.0) < 1e-9


def test_identical_profiles_score_near_one():
    # With no embeddings, interesting_fact (weight 0.15) returns sub=0,
    # capping the achievable score at 0.90 (everything else perfect).
    result = score_pair(_mk_mentor(), _mk_mentee())
    assert result["weighted_total"] >= 0.85
    assert result["method"] == "deterministic-v2"
    assert set(result["factors"]) == set(WEIGHTS)


def test_identical_profiles_with_embeddings_score_near_one():
    # Same vector on both sides → cosine 1.0 → sub-score 1.0.
    perfect_embedding = [1.0] + [0.0] * 1535
    mentor = _mk_mentor(
        hobbies_embedding=perfect_embedding,
        mentoring_areas_embedding=perfect_embedding,
        interesting_fact_embedding=perfect_embedding,
    )
    mentee = _mk_mentee(
        hobbies_embedding=perfect_embedding,
        mentoring_areas_embedding=perfect_embedding,
        interesting_fact_embedding=perfect_embedding,
    )
    result = score_pair(mentor, mentee)
    assert result["weighted_total"] >= 0.95
    # interesting_fact factor should now contribute non-zero.
    assert result["factors"]["interesting_fact"]["sub"] == 1.0


def test_wholly_disjoint_scores_low():
    mentor = _mk_mentor(
        business_function="Hardware Engineering",
        education_level="PhD",
        location="Munich, Germany",
        open_to_in_person=False,
        hobbies=["Chess", "Sailing", "Pottery"],
        mentoring_areas=["Industry insights"],
        erg_affiliation=[],
    )
    mentee = _mk_mentee(
        business_function="Marketing",
        education_level="Bachelor's",
        location="Austin, TX",
        open_to_in_person=False,
        hobbies=["Skateboarding", "Painting", "Surfing"],
        mentoring_areas=["Leadership"],
        erg_affiliation=[],
    )
    result = score_pair(mentor, mentee)
    assert result["weighted_total"] <= 0.30, result


def test_business_function_exact_match_gives_full_weight():
    f = score_pair(_mk_mentor(), _mk_mentee())["factors"]["business_function"]
    assert f["sub"] == 1.0
    assert f["weighted"] == WEIGHTS["business_function"]


def test_business_function_mismatch_is_partial():
    mentor = _mk_mentor(business_function="Product Management")
    f = score_pair(mentor, _mk_mentee())["factors"]["business_function"]
    assert f["sub"] == 0.3


def test_location_same_state_partial_credit():
    mentor = _mk_mentor(location="Seattle, WA")
    mentee = _mk_mentee(location="Redmond, WA")
    f = score_pair(mentor, mentee)["factors"]["location"]
    # 0.6 same-state * 1.0 in-person mult = 0.6
    assert f["sub"] == pytest.approx(0.6, abs=1e-6)


def test_location_in_person_multiplier():
    mentor = _mk_mentor(open_to_in_person=False)
    f = score_pair(mentor, _mk_mentee())["factors"]["location"]
    # 1.0 same-city * 0.85 mult = 0.85
    assert f["sub"] == pytest.approx(0.85, abs=1e-6)


def test_mentoring_areas_fractional_coverage():
    mentee = _mk_mentee(
        mentoring_areas=["Career Development", "Leadership", "Networking", "Industry insights"]
    )
    mentor = _mk_mentor(mentoring_areas=["Career Development", "Networking"])
    f = score_pair(mentor, mentee)["factors"]["mentoring_areas"]
    assert f["sub"] == pytest.approx(0.5, abs=1e-6)


def test_personal_connection_shared_erg():
    mentor = _mk_mentor(erg_affiliation=["HOLA", "SOMOS"])
    mentee = _mk_mentee(erg_affiliation=["SOMOS"])
    f = score_pair(mentor, mentee)["factors"]["personal_connection"]
    assert f["sub"] == 1.0


def test_personal_connection_no_overlap():
    mentor = _mk_mentor(erg_affiliation=["HOLA"])
    mentee = _mk_mentee(erg_affiliation=["SOMOS"])
    f = score_pair(mentor, mentee)["factors"]["personal_connection"]
    assert f["sub"] == 0.5


def test_education_adjacent_partial():
    mentor = _mk_mentor(education_level="PhD")
    mentee = _mk_mentee(education_level="Master's")
    f = score_pair(mentor, mentee)["factors"]["education"]
    assert f["sub"] == pytest.approx(0.7, abs=1e-6)


def test_education_two_steps_apart():
    mentor = _mk_mentor(education_level="PhD")
    mentee = _mk_mentee(education_level="Bachelor's")
    f = score_pair(mentor, mentee)["factors"]["education"]
    assert f["sub"] == pytest.approx(0.4, abs=1e-6)


# --------------------------------------------------------------------
# Semantic (embedding-based) scoring paths
# --------------------------------------------------------------------

def test_hobbies_uses_semantic_when_both_embeddings_present():
    # Highly similar vectors → high sub-score.
    near_match = [0.99, 0.01, 0.0]
    mentor = _mk_mentor(hobbies=["photography"], hobbies_embedding=[1.0, 0.0, 0.0])
    mentee = _mk_mentee(hobbies=["amateur photographer"], hobbies_embedding=near_match)
    f = score_pair(mentor, mentee)["factors"]["hobbies"]
    # Cosine ~0.99 → well above floor → near 1.0 sub-score.
    assert f["sub"] > 0.9
    assert "semantic similarity" in f["rationale"]


def test_hobbies_falls_back_to_tokens_when_embedding_missing():
    mentor = _mk_mentor(hobbies=["Hiking", "Cooking"])  # no embedding
    mentee = _mk_mentee(hobbies=["Hiking", "Yoga"])      # no embedding
    f = score_pair(mentor, mentee)["factors"]["hobbies"]
    # Token overlap = {hiking} / {hiking, cooking, yoga} = 1/3
    assert f["sub"] == pytest.approx(1 / 3, abs=1e-3)
    assert "no embeddings available" in f["rationale"]


def test_mentoring_areas_uses_semantic_when_embeddings_present():
    mentor = _mk_mentor(mentoring_areas_embedding=[1.0, 0.0])
    mentee = _mk_mentee(mentoring_areas_embedding=[0.95, 0.05])
    f = score_pair(mentor, mentee)["factors"]["mentoring_areas"]
    assert f["sub"] > 0.8
    assert "semantic" in f["rationale"]


def test_interesting_fact_semantic_only():
    mentor = _mk_mentor(interesting_fact_embedding=[1.0, 0.0])
    mentee = _mk_mentee(interesting_fact_embedding=[1.0, 0.0])
    f = score_pair(mentor, mentee)["factors"]["interesting_fact"]
    assert f["sub"] == 1.0


def test_interesting_fact_missing_embedding_returns_zero():
    # No embeddings on either side — factor returns 0 (no literal fallback).
    f = score_pair(_mk_mentor(), _mk_mentee())["factors"]["interesting_fact"]
    assert f["sub"] == 0.0
    assert "missing" in f["rationale"]


def test_semantic_floor_excludes_noise():
    # Low-similarity vectors should score 0, not a small positive.
    mentor = _mk_mentor(hobbies_embedding=[1.0, 0.0, 0.0])
    mentee = _mk_mentee(hobbies_embedding=[0.1, 0.99, 0.0])  # cosine ~0.1
    f = score_pair(mentor, mentee)["factors"]["hobbies"]
    assert f["sub"] == 0.0


def test_real_match_one_passes_threshold():
    """Gustavo ↔ Gabriel: re-scored 0.84 by LLM rubric; deterministic should also clear 0.6."""
    mentor = _mk_mentor(
        name="Gabriel Banda",
        business_function="Software Engineering",
        education_level="Bachelor's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Marathon training", "Guitar", "Cooking"],
        mentoring_areas=["Career Development", "Leadership", "Networking", "Industry insights"],
        erg_affiliation=["SOMOS"],
    )
    mentee = _mk_mentee(
        name="Gustavo Cordido",
        business_function="Software Engineering",
        education_level="Bachelor's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Soccer", "Saxophone", "Reading"],
        mentoring_areas=["Career Development", "Leadership", "Networking"],
        erg_affiliation=["SOMOS"],
    )
    assert score_pair(mentor, mentee)["weighted_total"] >= 0.6


def test_real_match_two_passes_threshold():
    """Andrea ↔ Maximiliano: re-scored 0.86 by LLM rubric; deterministic should also clear 0.6."""
    mentor = _mk_mentor(
        name="Maximiliano Uribe Falcon",
        business_function="Software Engineering",
        education_level="Bachelor's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Soccer", "Reading", "Hiking"],
        mentoring_areas=["Career Development", "Leadership", "Networking"],
        erg_affiliation=["SOMOS"],
    )
    mentee = _mk_mentee(
        name="Andrea Aguilar",
        business_function="Software Engineering",
        education_level="Bachelor's",
        location="Redmond, WA",
        open_to_in_person=True,
        hobbies=["Knitting", "Ceramics", "Reading"],
        mentoring_areas=["Career Development"],
        erg_affiliation=["SOMOS"],
    )
    assert score_pair(mentor, mentee)["weighted_total"] >= 0.6
