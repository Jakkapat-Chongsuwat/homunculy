"""Integration test for gateway session/thread continuity.

Regression covered:
- Orchestrator must receive the persistent `Session.thread_id`
- Public session id can differ from internal thread id
"""

from __future__ import annotations

import pytest

from application.use_cases.gateway import RouteInboundInput, RouteInboundUseCase
from domain.interfaces import (
    ChannelClientPort,
    ChannelInbound,
    ChannelOutbound,
    OrchestrationInput,
    OrchestrationOutput,
    OrchestratorPort,
    TenantPolicyPort,
)
from infrastructure.persistence.session import InMemorySessionStore


class _AllowAll(TenantPolicyPort):
    def allow(self, inbound) -> bool:
        return True


class _CaptureOrchestrator(OrchestratorPort):
    def __init__(self) -> None:
        self.calls: list[OrchestrationInput] = []

    async def invoke(self, input_: OrchestrationInput) -> OrchestrationOutput:
        self.calls.append(input_)
        return OrchestrationOutput(message=f"ok:{input_.message}")

    async def stream(self, input_: OrchestrationInput):
        yield f"ok:{input_.message}"


class _SpyChannel(ChannelClientPort):
    def __init__(self) -> None:
        self.sent: list[ChannelOutbound] = []

    async def send(self, message: ChannelOutbound) -> None:
        self.sent.append(message)


@pytest.mark.asyncio
async def test_gateway_preserves_conversation_thread_across_turns() -> None:
    store = InMemorySessionStore()
    policy = _AllowAll()
    channel = _SpyChannel()
    orchestrator = _CaptureOrchestrator()
    use_case = RouteInboundUseCase(orchestrator, store, policy, channel)

    await use_case.execute(RouteInboundInput("tenant-1", "line", "user-1", "hello", {}))
    await use_case.execute(RouteInboundInput("tenant-1", "line", "user-1", "again", {}))

    assert len(orchestrator.calls) == 2
    first_thread = orchestrator.calls[0].session_id
    second_thread = orchestrator.calls[1].session_id
    assert first_thread == second_thread

    session = store.get_or_create(
        ChannelInbound("tenant-1", "line", "user-1", "hello", {}),
    )
    assert first_thread == session.thread_id
    assert first_thread != session.id

    # Session id returned to clients is a different identifier than thread id.
    assert channel.sent[0].text == "ok:hello"
    assert channel.sent[1].text == "ok:again"
