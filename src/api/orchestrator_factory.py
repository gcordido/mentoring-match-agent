"""
Singleton factory for the MentoringOrchestrator.

Azure Functions may reuse the same process across invocations,
so we lazily initialize the orchestrator once and reuse it.
"""

import asyncio
import sys
from pathlib import Path
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from foundry_agents.orchestrator import MentoringOrchestrator

# Support both source layout (src/api + src/foundry_agents) and packaged layout
# (api/function_app.py + api/foundry_agents) used by SWA managed functions.
_api_dir = Path(__file__).resolve().parent
_candidate_paths = (_api_dir, _api_dir.parent)
for _path in _candidate_paths:
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

_orchestrator: Optional["MentoringOrchestrator"] = None
_lock = asyncio.Lock()


async def get_orchestrator() -> "MentoringOrchestrator":
    """Get or create the singleton orchestrator instance."""
    global _orchestrator

    if _orchestrator is None:
        async with _lock:
            # Double-check after acquiring lock
            if _orchestrator is None:
                from foundry_agents.orchestrator import MentoringOrchestrator

                _orchestrator = MentoringOrchestrator()
                await _orchestrator.setup_agents()

    return _orchestrator
