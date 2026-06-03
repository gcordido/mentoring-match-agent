"""Deterministic match scoring for mentor↔mentee pairs.

Replaces LLM-judged scoring with a pure-Python rubric so scores are
reproducible, comparable across runs, and auditable. The weights
mirror the rubric previously embedded in MATCHING_AGENT_PROMPT.

v2 (``deterministic-v2``): adds semantic cosine-similarity scoring for
``hobbies``, ``mentoring_areas``, and a new ``interesting_fact`` factor.
Embeddings are precomputed on profile save (see
``foundry_agents.embeddings``) and stored on the Cosmos docs. When an
embedding is missing on either side (legacy record, embedding service
not configured, save-time failure), the factor falls back to:

* literal token overlap — for ``hobbies`` and ``mentoring_areas``
* sub-score 0 — for ``interesting_fact``

so the score never breaks; it just degrades to v1 behavior per-factor.

Public surface:
    score_pair(mentor, mentee) -> dict
"""

from __future__ import annotations

import re
from typing import Iterable

try:
    from data.models import MentorProfile, MenteeProfile
except ImportError:  # pragma: no cover - alt import path used in unit tests
    from src.data.models import MentorProfile, MenteeProfile

from .embeddings import cosine_similarity


METHOD_NAME = "deterministic-v2"

# Weights must sum to 1.0.
WEIGHTS = {
    "business_function": 0.25,
    "hobbies": 0.20,
    "location": 0.15,
    "mentoring_areas": 0.10,
    "personal_connection": 0.10,
    "interesting_fact": 0.15,
    "education": 0.05,
}

# Minimum cosine-similarity that counts as "any match at all". Below
# this the factor reports 0 with a rationale so we don't reward random
# semantic noise.
_SEMANTIC_FLOOR = 0.30
# Map raw cosine into the [0, 1] sub-score range so a 0.5 cosine
# (typical "loosely related") becomes a reasonable 0.5 sub-score.
# Linear stretch from [_SEMANTIC_FLOOR, 0.95] -> [0, 1].
_SEMANTIC_CEIL = 0.95

_EDUCATION_RANK = {"bachelor's": 0, "bachelors": 0, "master's": 1, "masters": 1, "phd": 2}

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _normalize(s: str | None) -> str:
    return (s or "").strip().lower()


def _tokenize(items: Iterable[str]) -> set[str]:
    """Lowercase + split each item into word tokens. Returns the union set."""
    tokens: set[str] = set()
    for item in items or []:
        if not item:
            continue
        tokens.update(_TOKEN_RE.findall(item.lower()))
    return tokens


def _score_business_function(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    m, n = _normalize(mentor.business_function), _normalize(mentee.business_function)
    if not m or not n:
        return 0.0, "Missing business function on at least one side."
    if m == n:
        return 1.0, f"Both work in {mentor.business_function}."
    return 0.3, f"Different functions ({mentor.business_function} vs {mentee.business_function})."


def _semantic_subscore(cosine: float) -> float:
    """Stretch raw cosine into the [0, 1] sub-score range.

    Below the floor → 0. Linear from floor → ceiling. Capped at 1.
    """
    if cosine < _SEMANTIC_FLOOR:
        return 0.0
    span = _SEMANTIC_CEIL - _SEMANTIC_FLOOR
    return min(1.0, (cosine - _SEMANTIC_FLOOR) / span)


def _score_hobbies(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    # Prefer semantic if both sides have precomputed embeddings.
    m_emb = getattr(mentor, "hobbies_embedding", None)
    n_emb = getattr(mentee, "hobbies_embedding", None)
    if m_emb and n_emb:
        cos = cosine_similarity(m_emb, n_emb)
        sub = _semantic_subscore(cos)
        return sub, f"Hobby semantic similarity {cos:.2f} (mentor: {', '.join(mentor.hobbies or [])} | mentee: {', '.join(mentee.hobbies or [])})."

    # Fallback: literal token overlap (v1 behavior).
    mt, nt = _tokenize(mentor.hobbies), _tokenize(mentee.hobbies)
    if not mt or not nt:
        return 0.0, "Hobbies missing on at least one side."
    union = mt | nt
    inter = mt & nt
    sub = len(inter) / len(union)
    shared = ", ".join(sorted(inter)) if inter else "no direct token overlap"
    return sub, f"Hobby token overlap (no embeddings available): {shared}."


def _score_location(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    m, n = _normalize(mentor.location), _normalize(mentee.location)
    if not m or not n:
        base = 0.0
        detail = "Location missing on at least one side."
    elif m == n:
        base = 1.0
        detail = f"Same city ({mentor.location})."
    else:
        m_state = m.split(",")[-1].strip()
        n_state = n.split(",")[-1].strip()
        if m_state and m_state == n_state:
            base = 0.6
            detail = f"Same state ({m_state.upper()}) but different city."
        else:
            base = 0.2
            detail = "Different state."
    # In-person multiplier: both must opt in for a full-weight signal.
    if mentor.open_to_in_person and mentee.open_to_in_person:
        mult, mult_detail = 1.0, " Both open to in-person."
    else:
        mult, mult_detail = 0.85, " At least one not open to in-person."
    return base * mult, detail + mult_detail


def _score_mentoring_areas(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    # Prefer semantic if both sides have precomputed embeddings.
    m_emb = getattr(mentor, "mentoring_areas_embedding", None)
    n_emb = getattr(mentee, "mentoring_areas_embedding", None)
    if m_emb and n_emb:
        cos = cosine_similarity(m_emb, n_emb)
        sub = _semantic_subscore(cos)
        return sub, f"Mentoring-area semantic similarity {cos:.2f}."

    # Fallback: literal set overlap (v1 behavior).
    wanted = {_normalize(a) for a in (mentee.mentoring_areas or []) if a}
    offered = {_normalize(a) for a in (mentor.mentoring_areas or []) if a}
    if not wanted:
        return 0.0, "Mentee listed no mentoring areas."
    overlap = wanted & offered
    sub = len(overlap) / len(wanted)
    if overlap:
        detail = f"Mentor covers {len(overlap)}/{len(wanted)} requested areas (no embeddings available)."
    else:
        detail = "Mentor does not cover any of the mentee's requested areas (no embeddings available)."
    return sub, detail


def _score_interesting_fact(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    """Semantic-only factor — there is no good literal fallback for
    free-form interesting-fact strings, so if either embedding is missing
    we return 0 with an explanatory rationale."""
    m_emb = getattr(mentor, "interesting_fact_embedding", None)
    n_emb = getattr(mentee, "interesting_fact_embedding", None)
    if not m_emb or not n_emb:
        return 0.0, "Interesting-fact embedding missing on at least one side."
    cos = cosine_similarity(m_emb, n_emb)
    sub = _semantic_subscore(cos)
    return sub, f"Interesting-fact semantic similarity {cos:.2f}."


def _score_personal_connection(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    m_ergs = {_normalize(e) for e in (mentor.erg_affiliation or []) if e}
    n_ergs = {_normalize(e) for e in (mentee.erg_affiliation or []) if e}
    shared = m_ergs & n_ergs
    if shared:
        return 1.0, f"Shared ERG affiliation: {', '.join(sorted(shared)).upper()}."
    if m_ergs or n_ergs:
        return 0.5, "ERG affiliations don't overlap."
    return 0.5, "No ERG signal available."


def _score_education(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    m, n = _normalize(mentor.education_level), _normalize(mentee.education_level)
    if not m or not n:
        return 0.0, "Education level missing on at least one side."
    mr, nr = _EDUCATION_RANK.get(m), _EDUCATION_RANK.get(n)
    if mr is None or nr is None:
        return 0.0, "Unrecognized education level."
    gap = abs(mr - nr)
    if gap == 0:
        return 1.0, f"Both at {mentor.education_level}."
    if gap == 1:
        return 0.7, f"Adjacent education levels ({mentor.education_level} ↔ {mentee.education_level})."
    return 0.4, f"Education levels two steps apart ({mentor.education_level} ↔ {mentee.education_level})."


_FACTORS = {
    "business_function": _score_business_function,
    "hobbies": _score_hobbies,
    "location": _score_location,
    "mentoring_areas": _score_mentoring_areas,
    "personal_connection": _score_personal_connection,
    "interesting_fact": _score_interesting_fact,
    "education": _score_education,
}


def score_pair(mentor: MentorProfile, mentee: MenteeProfile) -> dict:
    """Compute the deterministic match score and per-factor breakdown.

    Returns:
        {
          "weighted_total": float in [0, 1] rounded to 4 dp,
          "factors": {
            <name>: {"sub": float, "weight": float, "weighted": float, "rationale": str},
            ...
          },
          "method": "deterministic-v1"
        }
    """
    factors: dict[str, dict] = {}
    total = 0.0
    for name, fn in _FACTORS.items():
        sub, rationale = fn(mentor, mentee)
        sub = max(0.0, min(1.0, float(sub)))
        weight = WEIGHTS[name]
        weighted = sub * weight
        total += weighted
        factors[name] = {
            "sub": round(sub, 4),
            "weight": weight,
            "weighted": round(weighted, 4),
            "rationale": rationale,
        }
    return {
        "weighted_total": round(total, 4),
        "factors": factors,
        "method": METHOD_NAME,
    }
