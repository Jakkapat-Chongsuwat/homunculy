"""Orchestration adapters (single entrypoint).

Story by hierarchy:
- langgraph/: core single-agent orchestration
- supervisor/: multi-agent routing + handoff policy + summary integration
- swarm/: alternative orchestration runtime

Consumers should import from this package root, not internal modules.
"""

from infrastructure.adapters.orchestration.langgraph.adapter import LangGraphOrchestrator
from infrastructure.adapters.orchestration.langgraph.graph_builder import (
    LangGraphBuilder,
    create_langgraph_builder,
)
from infrastructure.adapters.orchestration.supervisor.adapter import (
    LangGraphSupervisorAdapter,
    SupervisorOrchestrator,
)
from infrastructure.adapters.orchestration.supervisor.agents import (
    create_companion_agent,
    create_math_agent,
    create_researcher_agent,
    register_all_agents,
)
from infrastructure.adapters.orchestration.swarm.adapter import SwarmOrchestrator

__all__ = [
    # Core adapters
    "LangGraphOrchestrator",
    "SwarmOrchestrator",
    # Official supervisor (langgraph-supervisor-py)
    "LangGraphSupervisorAdapter",
    "SupervisorOrchestrator",
    # Graph builder
    "LangGraphBuilder",
    "create_langgraph_builder",
    # Agent factories
    "create_companion_agent",
    "create_math_agent",
    "create_researcher_agent",
    "register_all_agents",
]
