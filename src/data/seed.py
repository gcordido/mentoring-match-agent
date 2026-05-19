"""Seed Cosmos DB with mentor profiles loaded from the SOMOS sign-up CSV."""

from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Iterable

from .models import (
    BUSINESS_FUNCTIONS,
    EDUCATION_LEVELS,
    ERG_AFFILIATIONS,
    MENTORING_AREAS,
    MentorProfile,
)


DEFAULT_CSV_PATH = (
    "/Users/gcordido/Library/CloudStorage/OneDrive-Microsoft/Documents/"
    "Clawpilot/SOMOS Mentorship Program - 2026 Mentor Sign Up responses.csv"
)


def _resolve_csv_path() -> Path:
    raw = os.getenv("MENTORS_CSV_PATH", DEFAULT_CSV_PATH)
    path = Path(raw).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Mentor CSV not found at {path}")
    return path


def _normalize_education(value: str) -> str:
    v = (value or "").strip().lower()
    if "phd" in v or "ph.d" in v or "doctor" in v:
        return "PhD"
    if "master" in v:
        return "Master's"
    if "bachelor" in v:
        return "Bachelor's"
    # Fallback: return the original if it already matches the enum
    for level in EDUCATION_LEVELS:
        if value and value.strip() == level:
            return level
    return ""


def _normalize_business_function(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    # Exact match first
    for bf in BUSINESS_FUNCTIONS:
        if v == bf:
            return bf
    # Loose match (case-insensitive contains)
    lower = v.lower()
    for bf in BUSINESS_FUNCTIONS:
        if bf.lower() in lower or lower in bf.lower():
            return bf
    return v  # keep original if unknown so we don't silently drop data


def _split_list(value: str, separators: str = ";,") -> list[str]:
    if not value:
        return []
    # Split on any of the given separator characters
    pattern = f"[{re.escape(separators)}]"
    parts = [p.strip() for p in re.split(pattern, value)]
    return [p for p in parts if p]


def _normalize_mentoring_areas(value: str) -> list[str]:
    raw_parts = _split_list(value, separators=";")
    normalized: list[str] = []
    for part in raw_parts:
        lower = part.lower()
        match = next(
            (a for a in MENTORING_AREAS if a.lower() == lower or a.lower() in lower),
            None,
        )
        normalized.append(match or part)
    # De-dupe while preserving order
    seen: set[str] = set()
    out: list[str] = []
    for item in normalized:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _normalize_ergs(value: str) -> list[str]:
    if not value:
        return []
    upper = value.upper()
    found = [erg for erg in ERG_AFFILIATIONS if erg in upper]
    return found or [value.strip()]


def _normalize_in_person(value: str) -> bool:
    return (value or "").strip().lower().startswith("y")


def _parse_int(value: str, default: int = 1) -> int:
    try:
        return int(str(value).strip())
    except (ValueError, TypeError):
        return default


def _get(row: dict, *keys: str, default: str = "") -> str:
    """Return the first non-empty value among `keys` from `row`."""
    for key in keys:
        if key in row and row[key] is not None and str(row[key]).strip():
            return str(row[key]).strip()
    return default


def _row_to_mentor(row: dict) -> MentorProfile | None:
    alias = _get(row, "Alias (e.g. jdoe)", "Alias").lower()
    name = _get(row, "First and Last Name", "Name")
    email = _get(row, "Email").lower()
    if not (alias and name and email):
        return None

    return MentorProfile(
        id=f"mentor-{alias}",
        alias=alias,
        name=name,
        email=email,
        max_mentees=_parse_int(_get(row, "Number of mentees you are willing to take?"), default=1),
        current_mentees=0,
        location=_get(row, "Work Location (City, State. e.g. Redmond, WA)"),
        open_to_in_person=_normalize_in_person(
            _get(row, "Would you be interested in meeting your mentee(s) in person?")
        ),
        business_function=_normalize_business_function(
            _get(row, "Where does your business function align best?")
        ),
        education_level=_normalize_education(
            _get(
                row,
                "Where does your background fit best? (Used to match Master's and PhD pursuers appropriately)",
            )
        ),
        team=_get(row, "What team are you on?"),
        current_work_summary=_get(
            row, "In ONE sentence, tell us what you are currently working on"
        ),
        hobbies=_split_list(
            _get(
                row,
                "Please share three activities you like to participate in during your free time. (ex: Hobby 1, Hobby 2, Hobby 3)",
            ),
            separators=",",
        ),
        mentoring_areas=_normalize_mentoring_areas(
            _get(row, "What areas are you able to mentor in?")
        ),
        erg_affiliation=_normalize_ergs(
            _get(row, "Are you affiliated with SOMOS (Early-In-Career) or HOLA?")
        ),
        interesting_fact=_get(
            row, "What's an interesting fact about you? (This will be used to improve matches)"
        ),
    )


def load_mentors_from_csv(path: Path | str | None = None) -> list[MentorProfile]:
    """Parse the SOMOS mentor sign-up CSV into MentorProfile objects."""
    csv_path = Path(path).expanduser() if path else _resolve_csv_path()
    mentors: list[MentorProfile] = []
    skipped = 0
    with csv_path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            mentor = _row_to_mentor(row)
            if mentor is None:
                skipped += 1
                continue
            mentors.append(mentor)
    if skipped:
        print(f"Skipped {skipped} rows missing alias/name/email")
    return mentors


async def seed_mentors(
    repository, mentors: Iterable[MentorProfile] | None = None
) -> list[MentorProfile]:
    """Upsert the provided mentors (or load from CSV by default) into Cosmos DB."""
    mentors = list(mentors) if mentors is not None else load_mentors_from_csv()
    created: list[MentorProfile] = []
    for mentor in mentors:
        try:
            await repository.update_mentor(mentor)  # upsert keeps re-runs idempotent
            created.append(mentor)
            print(f"Seeded mentor: {mentor.name} ({mentor.alias})")
        except Exception as exc:  # noqa: BLE001
            print(f"Error seeding mentor {mentor.name}: {exc}")
    print(f"\nDone. Seeded {len(created)} of {len(mentors)} mentors.")
    return created


if __name__ == "__main__":
    import asyncio
    from .repository import CosmosRepository

    async def main() -> None:
        repo = CosmosRepository()
        await seed_mentors(repo)

    asyncio.run(main())
