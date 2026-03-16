"""
Singleton factory for the MentoringOrchestrator.

Azure Functions may reuse the same process across invocations,
so we lazily initialize the orchestrator once and reuse it.
"""

import asyncio
from typing import Optional

from ..foundry_agents.orchestrator import MentoringOrchestrator

_orchestrator: Optional[MentoringOrchestrator] = None
_lock = asyncio.Lock()


async def get_orchestrator() -> MentoringOrchestrator:
    """Get or create the singleton orchestrator instance."""
    global _orchestrator

    if _orchestrator is None:
        async with _lock:
            # Double-check after acquiring lock
            if _orchestrator is None:
                _orchestrator = MentoringOrchestrator()
                await _orchestrator.setup_agents()

    return _orchestrator
