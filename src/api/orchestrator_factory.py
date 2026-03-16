"""
Singleton factory for the MentoringOrchestrator.

Azure Functions may reuse the same process across invocations,
so we lazily initialize the orchestrator once and reuse it.
"""

import asyncio
import sys
from pathlib import Path
from typing import Optional

# Ensure src/ is on the path so foundry_agents and data packages are importable
_src_dir = str(Path(__file__).resolve().parent.parent)
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from foundry_agents.orchestrator import MentoringOrchestrator  # noqa: E402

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
