"""DEPRECATED: compatibility shim.

Prefer:
        from infrastructure.adapters.orchestration.langgraph import LangGraphOrchestrator
"""

from infrastructure.adapters.orchestration.langgraph.adapter import LangGraphOrchestrator

__all__ = ["LangGraphOrchestrator"]
