"""
Singleton factory for the MentoringOrchestrator.

Azure Functions may reuse the same process across invocations,
so we lazily initialize the orchestrator once and reuse it.

Selects v1 (classic Foundry hub) or v2 (new Foundry agent stack) based on
the ``USE_FOUNDRY_V2`` env var. Both orchestrators implement the same
external contract (``process_message``, ``reset_thread``, ``setup_agents``)
so the calling code does not change.
"""

import os
import sys
import threading
from pathlib import Path
from typing import Optional, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from foundry_agents.orchestrator import MentoringOrchestrator
    from foundry_agents.orchestrator_v2 import MentoringOrchestratorV2

# Support both source layout (src/api + src/foundry_agents) and packaged layout
# (api/function_app.py + api/foundry_agents) used by SWA managed functions.
_api_dir = Path(__file__).resolve().parent
_candidate_paths = (_api_dir, _api_dir.parent)
for _path in _candidate_paths:
    _path_str = str(_path)
    if _path_str not in sys.path:
        sys.path.insert(0, _path_str)

_orchestrator: Optional[Union["MentoringOrchestrator", "MentoringOrchestratorV2"]] = None
_lock = threading.Lock()


def _use_v2() -> bool:
    """Read USE_FOUNDRY_V2 env var (default false)."""
    return os.getenv("USE_FOUNDRY_V2", "").strip().lower() in {"1", "true", "yes", "on"}


def get_orchestrator():
    """Get or create the singleton orchestrator instance.

    Returns either ``MentoringOrchestrator`` (v1, classic hub) or
    ``MentoringOrchestratorV2`` (new Foundry stack) depending on
    ``USE_FOUNDRY_V2``.
    """
    global _orchestrator

    if _orchestrator is None:
        with _lock:
            # Double-check after acquiring lock
            if _orchestrator is None:
                if _use_v2():
                    from foundry_agents.orchestrator_v2 import MentoringOrchestratorV2
                    _orchestrator = MentoringOrchestratorV2()
                else:
                    from foundry_agents.orchestrator import MentoringOrchestrator
                    _orchestrator = MentoringOrchestrator()
                _orchestrator.setup_agents()

    return _orchestrator
