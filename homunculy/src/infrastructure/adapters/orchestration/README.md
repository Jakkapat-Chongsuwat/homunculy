# Orchestration adapter structure

This package is intentionally organized by runtime mode:

- `langgraph/`
  - single-agent orchestration implementation
- `supervisor/`
  - multi-agent routing/handoff policy
- `swarm/`
  - alternative orchestration runtime

Shared cross-orchestrator concerns live outside this folder:

- `infrastructure/adapters/summary/` for rolling conversation summaries

## Import rules

Use these imports in new code:

- `from infrastructure.adapters.orchestration.langgraph import ...`
- `from infrastructure.adapters.orchestration.supervisor import ...`
- `from infrastructure.adapters.orchestration.swarm import ...`

or package root re-exports:

- `from infrastructure.adapters.orchestration import ...`

Legacy compatibility shims were removed in favor of direct package imports.
