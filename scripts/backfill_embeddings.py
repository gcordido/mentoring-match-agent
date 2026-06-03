#!/usr/bin/env python3
"""Backfill embeddings on existing mentor / mentee records in Cosmos.

Run once after deploying the embedding-aware scoring. Idempotent: skips
records that already have all three embedding fields populated.

Usage:
    python scripts/backfill_embeddings.py              # both containers
    python scripts/backfill_embeddings.py --mentors    # mentors only
    python scripts/backfill_embeddings.py --mentees    # mentees only
    python scripts/backfill_embeddings.py --force      # re-embed even if present

Requires env: COSMOS_ENDPOINT, AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY,
AZURE_OPENAI_EMBEDDING_DEPLOYMENT (defaults to text-embedding-3-small).
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv
load_dotenv()

from data.repository import CosmosRepository
from foundry_agents.embeddings import (
    embed_profile_fields,
    get_default_embedding_client,
)


def _needs_embeddings(profile, force: bool) -> bool:
    if force:
        return True
    return not (
        profile.hobbies_embedding
        and profile.mentoring_areas_embedding
        and profile.interesting_fact_embedding
    )


async def backfill_mentors(repo: CosmosRepository, client, *, force: bool) -> tuple[int, int]:
    """Returns (processed, skipped)."""
    mentors = await repo.get_all_mentors()
    processed = skipped = 0
    for m in mentors:
        if not _needs_embeddings(m, force):
            skipped += 1
            continue
        embeddings = embed_profile_fields(
            client,
            hobbies=m.hobbies,
            mentoring_areas=m.mentoring_areas,
            interesting_fact=m.interesting_fact,
        )
        for field, value in embeddings.items():
            setattr(m, field, value)
        await repo.update_mentor(m)
        processed += 1
        print(f"  mentor: {m.name} ({m.id})")
    return processed, skipped


async def backfill_mentees(repo: CosmosRepository, client, *, force: bool) -> tuple[int, int]:
    mentees = await repo.get_all_mentees()
    processed = skipped = 0
    for n in mentees:
        if not _needs_embeddings(n, force):
            skipped += 1
            continue
        embeddings = embed_profile_fields(
            client,
            hobbies=n.hobbies,
            mentoring_areas=n.mentoring_areas,
            interesting_fact=n.interesting_fact,
        )
        for field, value in embeddings.items():
            setattr(n, field, value)
        await repo.update_mentee(n)
        processed += 1
        print(f"  mentee: {n.name} ({n.id})")
    return processed, skipped


async def main():
    parser = argparse.ArgumentParser(description="Backfill profile embeddings")
    parser.add_argument("--mentors", action="store_true",
                        help="Backfill mentors only (default: both)")
    parser.add_argument("--mentees", action="store_true",
                        help="Backfill mentees only (default: both)")
    parser.add_argument("--force", action="store_true",
                        help="Re-embed even if fields are already populated")
    args = parser.parse_args()

    do_mentors = args.mentors or not (args.mentors or args.mentees)
    do_mentees = args.mentees or not (args.mentors or args.mentees)

    repo = CosmosRepository()
    client = get_default_embedding_client()

    if not client.is_configured:
        print("ERROR: embedding client not configured. Set AZURE_OPENAI_ENDPOINT "
              "and AZURE_OPENAI_API_KEY (+ optionally AZURE_OPENAI_EMBEDDING_DEPLOYMENT).")
        sys.exit(1)

    print(f"Embedding deployment: {client.deployment}")
    print(f"Endpoint: {client.endpoint}")
    print()

    if do_mentors:
        print("Mentors:")
        processed, skipped = await backfill_mentors(repo, client, force=args.force)
        print(f"  -> {processed} updated, {skipped} skipped (already had embeddings)")
        print()

    if do_mentees:
        print("Mentees:")
        processed, skipped = await backfill_mentees(repo, client, force=args.force)
        print(f"  -> {processed} updated, {skipped} skipped (already had embeddings)")
        print()

    print("Done ✓")


if __name__ == "__main__":
    asyncio.run(main())
