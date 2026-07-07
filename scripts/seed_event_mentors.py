#!/usr/bin/env python3
"""Seed the in-person event mentor pool into a dedicated Cosmos container.

This is a one-off tool for the in-person event matcher: it loads a
curated CSV of mentors who will be physically present at the event
(a completely separate group from the 104-mentor mentoring program)
into the `event_mentors` container (or whatever
``EVENT_MENTORS_CONTAINER_NAME``/``--container`` resolves to), and
precomputes the same embeddings used by the regular matching flow so
scoring behaves identically.

The CSV is expected to have the same column layout as the regular
SOMOS mentor sign-up CSV consumed by ``src/data/seed.py`` (this script
reuses its parsing/normalization logic) — just with the event's own
mentor rows.

Usage:
    python scripts/seed_event_mentors.py --csv /path/to/event_mentors.csv
    python scripts/seed_event_mentors.py --csv /path/to/event_mentors.csv --container event_mentors

Requires env: COSMOS_ENDPOINT (+ auth: COSMOS_KEY or AZURE_AI_SP_* or
DefaultAzureCredential), AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY
(or AZURE_AI_SP_* equivalents), AZURE_OPENAI_EMBEDDING_DEPLOYMENT
(defaults to text-embedding-3-small).
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv
load_dotenv()

from data.repository import CosmosRepository
from data.seed import load_mentors_from_csv, seed_mentors
from foundry_agents.embeddings import embed_profile_fields, get_default_embedding_client


DEFAULT_EVENT_CONTAINER = "event_mentors"


async def _seed_with_embeddings(repo: CosmosRepository, csv_path: Path) -> None:
    mentors = load_mentors_from_csv(csv_path)
    if not mentors:
        print("No mentors parsed from CSV — nothing to seed.")
        return

    client = get_default_embedding_client()
    if client.is_configured:
        for mentor in mentors:
            embeddings = embed_profile_fields(
                client,
                hobbies=mentor.hobbies,
                mentoring_areas=mentor.mentoring_areas,
                interesting_fact=mentor.interesting_fact,
            )
            for field, value in embeddings.items():
                setattr(mentor, field, value)
    else:
        print(
            "Embedding client not configured — seeding without embeddings; "
            "scoring will fall back to literal/token matching for these mentors."
        )

    await seed_mentors(repo, mentors)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv", required=True, help="Path to the event mentor sign-up CSV"
    )
    parser.add_argument(
        "--container",
        default=DEFAULT_EVENT_CONTAINER,
        help=f"Cosmos container to seed into (default: {DEFAULT_EVENT_CONTAINER})",
    )
    args = parser.parse_args()

    csv_path = Path(args.csv).expanduser()
    if not csv_path.is_file():
        raise FileNotFoundError(f"CSV not found at {csv_path}")

    repo = CosmosRepository(mentors_container_name=args.container)
    asyncio.run(_seed_with_embeddings(repo, csv_path))


if __name__ == "__main__":
    main()
