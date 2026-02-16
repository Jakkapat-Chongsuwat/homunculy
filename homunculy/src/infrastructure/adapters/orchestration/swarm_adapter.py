"""DEPRECATED: compatibility shim.

Prefer:
        from infrastructure.adapters.orchestration.swarm import SwarmOrchestrator
"""

from infrastructure.adapters.orchestration.swarm.adapter import SwarmOrchestrator

__all__ = ["SwarmOrchestrator"]
