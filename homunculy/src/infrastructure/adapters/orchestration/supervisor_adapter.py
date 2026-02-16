"""DEPRECATED: compatibility shim.

Prefer:
    from infrastructure.adapters.orchestration.supervisor import (
        LangGraphSupervisorAdapter,
        SupervisorOrchestrator,
    )
"""

from infrastructure.adapters.orchestration.supervisor.adapter import (
    LangGraphSupervisorAdapter,
    SupervisorOrchestrator,
)

__all__ = ["LangGraphSupervisorAdapter", "SupervisorOrchestrator"]
