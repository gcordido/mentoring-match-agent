#!/usr/bin/env python3
"""One-off analysis: re-score every existing match using the rubric.

Pulls every Match document from Cosmos, joins the mentor + mentee
profiles, and asks the LLM to score the pair against the same
six-factor rubric used by the Matching Agent (Business Function 30%,
Hobbies 25%, Location/in-person 15%, Mentoring Areas 15%, Personal
Connection 10%, Education 5%). Prints the stored score next to the
re-computed score and per-factor breakdown.

Usage:
    python scripts/analyze_matches.py
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dotenv import load_dotenv

load_dotenv()

from data.repository import CosmosRepository  # noqa: E402
from openai import AzureOpenAI  # noqa: E402
from azure.identity import DefaultAzureCredential, get_bearer_token_provider  # noqa: E402

import asyncio  # noqa: E402

RUBRIC = """You are auditing an existing mentor↔mentee match.

Score the pair against this exact rubric (must sum to 1.00):
  - Business Function Alignment   (weight 0.30)
  - Hobbies Overlap               (weight 0.25)
  - Location & In-Person Fit      (weight 0.15)
  - Mentoring Areas               (weight 0.15)
  - Personal Connection           (weight 0.10)
  - Education Level Fit           (weight 0.05)

For each factor, assign a sub-score in [0.0, 1.0] reflecting only
how well that single dimension fits, then compute the weighted total.

Return ONLY a JSON object with this exact shape:
{
  "business_function":   {"sub": <float>, "rationale": "<one short sentence>"},
  "hobbies":             {"sub": <float>, "rationale": "..."},
  "location":            {"sub": <float>, "rationale": "..."},
  "mentoring_areas":     {"sub": <float>, "rationale": "..."},
  "personal_connection": {"sub": <float>, "rationale": "..."},
  "education":           {"sub": <float>, "rationale": "..."},
  "weighted_total":      <float>,
  "summary":             "<one or two sentence overall judgement>"
}
No prose outside the JSON."""


def profile_brief(p: dict) -> dict:
    """Strip a profile dict to just the fields the rubric uses."""
    return {
        "name": p.get("name"),
        "business_function": p.get("business_function"),
        "team": p.get("team"),
        "location": p.get("location"),
        "open_to_in_person": p.get("open_to_in_person"),
        "education_level": p.get("education_level"),
        "hobbies": p.get("hobbies", []),
        "mentoring_areas": p.get("mentoring_areas", []),
        "interesting_fact": p.get("interesting_fact"),
        "erg_affiliation": p.get("erg_affiliation", []),
    }


async def main() -> int:
    repo = CosmosRepository()
    matches = await repo.get_all_matches()
    if not matches:
        print("No matches found.")
        return 0

    api_key = os.getenv("AZURE_OPENAI_API_KEY")
    endpoint = os.environ["AZURE_OPENAI_ENDPOINT"]
    if api_key:
        oai = AzureOpenAI(
            azure_endpoint=endpoint,
            api_key=api_key,
            api_version="2024-12-01-preview",
        )
    else:
        token_provider = get_bearer_token_provider(
            DefaultAzureCredential(),
            "https://cognitiveservices.azure.com/.default",
        )
        oai = AzureOpenAI(
            azure_endpoint=endpoint,
            azure_ad_token_provider=token_provider,
            api_version="2024-12-01-preview",
        )
    deployment = os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-5.2")

    print(f"Analyzing {len(matches)} match(es) with model={deployment}\n")

    for i, match in enumerate(matches, 1):
        mentee = await repo.get_mentee(match.mentee_id)
        mentor = await repo.get_mentor(match.mentor_id)

        if mentee is None or mentor is None:
            print(f"--- Match {i}: id={match.id} ---")
            print(f"  ⚠️  Missing profile (mentee={mentee is not None}, "
                  f"mentor={mentor is not None}); skipping.\n")
            continue

        mentee_brief = profile_brief(mentee.model_dump(mode="json"))
        mentor_brief = profile_brief(mentor.model_dump(mode="json"))

        prompt = (
            f"MENTEE:\n{json.dumps(mentee_brief, indent=2)}\n\n"
            f"MENTOR:\n{json.dumps(mentor_brief, indent=2)}"
        )

        completion = oai.chat.completions.create(
            model=deployment,
            messages=[
                {"role": "system", "content": RUBRIC},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0,
        )
        raw = completion.choices[0].message.content or "{}"
        try:
            breakdown = json.loads(raw)
        except json.JSONDecodeError:
            print(f"--- Match {i}: id={match.id} ---")
            print("  ⚠️  Model did not return valid JSON:\n", raw, "\n")
            continue

        stored = match.confidence_score
        computed = breakdown.get("weighted_total", 0.0)

        print(f"--- Match {i}: id={match.id} ---")
        print(f"  Mentee: {mentee.name} ({mentee.business_function or '—'})")
        print(f"  Mentor: {mentor.name} ({mentor.business_function or '—'})")
        print(f"  Stored score   : {stored:.2f}")
        print(f"  Re-scored      : {computed:.2f}  "
              f"(delta {computed - stored:+.2f})")
        print(f"  Breakdown:")
        for key, weight in (
            ("business_function", 0.30),
            ("hobbies", 0.25),
            ("location", 0.15),
            ("mentoring_areas", 0.15),
            ("personal_connection", 0.10),
            ("education", 0.05),
        ):
            entry = breakdown.get(key, {})
            sub = entry.get("sub", 0.0)
            rationale = entry.get("rationale", "")
            print(f"    {key:<22} sub={sub:.2f}  w={weight:.2f}  "
                  f"→ {sub * weight:.3f}  | {rationale}")
        print(f"  Summary: {breakdown.get('summary', '')}\n")

    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
