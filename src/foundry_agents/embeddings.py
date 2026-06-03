"""
Embedding client for semantic matching.

Wraps Azure OpenAI's embeddings endpoint with batching and an in-memory
LRU cache. Used by :mod:`foundry_agents.scoring` to compute cosine
similarity for free-form profile fields (hobbies, mentoring areas,
interesting fact).

Configuration (env vars, all required for embeddings to be enabled):
  - ``AZURE_OPENAI_ENDPOINT`` — same Foundry account as the agents
  - ``AZURE_OPENAI_API_KEY``  — optional if using managed identity
  - ``AZURE_OPENAI_EMBEDDING_DEPLOYMENT`` — defaults to
    ``text-embedding-3-small``

If any required setting is missing the client logs once at startup
and ``is_configured`` returns False; callers should fall back to a
non-semantic scoring path.
"""

from __future__ import annotations

import logging
import math
import os
import threading
from functools import lru_cache
from typing import Optional

logger = logging.getLogger(__name__)

DEFAULT_DEPLOYMENT = "text-embedding-3-small"
DEFAULT_API_VERSION = "2024-12-01-preview"
# Cap the cache; embedding vectors are ~6 KB each at 1536 dims.
_CACHE_MAX_ENTRIES = 4096


class EmbeddingClient:
    """Lazy Azure OpenAI embeddings wrapper with in-process LRU cache."""

    def __init__(
        self,
        endpoint: Optional[str] = None,
        api_key: Optional[str] = None,
        deployment: Optional[str] = None,
        api_version: Optional[str] = None,
    ):
        self.endpoint = endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        self.api_key = api_key or os.getenv("AZURE_OPENAI_API_KEY")
        self.deployment = (
            deployment
            or os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", DEFAULT_DEPLOYMENT)
        )
        self.api_version = (
            api_version
            or os.getenv("AZURE_OPENAI_API_VERSION", DEFAULT_API_VERSION)
        )
        self._client = None  # lazy
        self._lock = threading.Lock()

        if not self.is_configured:
            logger.info(
                "EmbeddingClient: AZURE_OPENAI_ENDPOINT / API_KEY not set — "
                "semantic scoring will fall back to token-based"
            )

    @property
    def is_configured(self) -> bool:
        return bool(self.endpoint and self.api_key)

    @property
    def client(self):
        if self._client is None:
            with self._lock:
                if self._client is None:
                    from openai import AzureOpenAI
                    self._client = AzureOpenAI(
                        azure_endpoint=self.endpoint,
                        api_key=self.api_key,
                        api_version=self.api_version,
                    )
        return self._client

    def embed(self, text: str) -> Optional[list[float]]:
        """Return the embedding for ``text``, or None if anything fails.

        Cached: identical strings return the same vector without an API call.
        Returns None for empty/whitespace-only input.
        """
        text = (text or "").strip()
        if not text or not self.is_configured:
            return None
        return self._cached_embed(text)

    def _cached_embed(self, text: str) -> Optional[list[float]]:
        # The lru_cache wrapper is per-instance via __get__ trick below.
        cache = self._get_cache()
        if text in cache:
            return cache[text]
        try:
            resp = self.client.embeddings.create(
                model=self.deployment, input=text,
            )
            vec = list(resp.data[0].embedding)
        except Exception as exc:
            logger.warning("Embedding failed for input of length %d: %s",
                           len(text), exc)
            return None
        if len(cache) >= _CACHE_MAX_ENTRIES:
            # Trim the oldest ~10% so we don't grow unbounded.
            keys = list(cache.keys())[: _CACHE_MAX_ENTRIES // 10]
            for k in keys:
                cache.pop(k, None)
        cache[text] = vec
        return vec

    def _get_cache(self) -> dict[str, list[float]]:
        cache = getattr(self, "_cache", None)
        if cache is None:
            cache = {}
            self._cache = cache
        return cache


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity, returns 0.0 for any degenerate input."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    raw = dot / (na * nb)
    # Embeddings can produce slightly >1 due to FP; clamp.
    return max(0.0, min(1.0, raw))


def _canonicalize(items) -> str:
    """Normalize a hobbies/mentoring_areas list (or string) to a stable
    sentence-like form that gives the embedding model good context.

    - list[str]  →  "Item one. Item two. Item three."
    - str        →  trimmed
    - falsy      →  ""
    """
    if not items:
        return ""
    if isinstance(items, str):
        return items.strip()
    parts = [str(x).strip() for x in items if x]
    return ". ".join(p for p in parts if p)


def embed_profile_fields(
    client: "EmbeddingClient",
    *,
    hobbies=None,
    mentoring_areas=None,
    interesting_fact: Optional[str] = None,
) -> dict[str, Optional[list[float]]]:
    """Embed the three semantic-scoring fields and return them as a dict
    suitable for ``MentorProfile`` / ``MenteeProfile`` model updates.

    Any field whose text is empty (or the client is not configured)
    returns None, which the scorer interprets as "fall back to literal".
    """
    if not client.is_configured:
        return {
            "hobbies_embedding": None,
            "mentoring_areas_embedding": None,
            "interesting_fact_embedding": None,
        }
    return {
        "hobbies_embedding": client.embed(_canonicalize(hobbies)),
        "mentoring_areas_embedding": client.embed(_canonicalize(mentoring_areas)),
        "interesting_fact_embedding": client.embed(
            _canonicalize(interesting_fact)
        ),
    }


# Module-level singleton — most call sites just want "the" embedder.
_default_client: Optional[EmbeddingClient] = None


def get_default_embedding_client() -> EmbeddingClient:
    """Return the process-wide default EmbeddingClient instance."""
    global _default_client
    if _default_client is None:
        _default_client = EmbeddingClient()
    return _default_client
