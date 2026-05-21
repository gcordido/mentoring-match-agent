"""Deterministic match scoring for mentor↔mentee pairs.

Replaces LLM-judged scoring with a pure-Python rubric so scores are
reproducible, comparable across runs, and auditable. The weights
mirror the rubric previously embedded in MATCHING_AGENT_PROMPT.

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


METHOD_NAME = "deterministic-v1"

# Weights must sum to 1.0. Mirrors the rubric in MATCHING_AGENT_PROMPT.
WEIGHTS = {
    "business_function": 0.30,
    "hobbies": 0.25,
    "location": 0.15,
    "mentoring_areas": 0.15,
    "personal_connection": 0.10,
    "education": 0.05,
}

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


def _score_hobbies(mentor: MentorProfile, mentee: MenteeProfile) -> tuple[float, str]:
    mt, nt = _tokenize(mentor.hobbies), _tokenize(mentee.hobbies)
    if not mt or not nt:
        return 0.0, "Hobbies missing on at least one side."
    union = mt | nt
    inter = mt & nt
    sub = len(inter) / len(union)
    shared = ", ".join(sorted(inter)) if inter else "no direct token overlap"
    return sub, f"Hobby token overlap: {shared}."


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
    wanted = {_normalize(a) for a in (mentee.mentoring_areas or []) if a}
    offered = {_normalize(a) for a in (mentor.mentoring_areas or []) if a}
    if not wanted:
        return 0.0, "Mentee listed no mentoring areas."
    overlap = wanted & offered
    sub = len(overlap) / len(wanted)
    if overlap:
        detail = f"Mentor covers {len(overlap)}/{len(wanted)} requested areas."
    else:
        detail = "Mentor does not cover any of the mentee's requested areas."
    return sub, detail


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
