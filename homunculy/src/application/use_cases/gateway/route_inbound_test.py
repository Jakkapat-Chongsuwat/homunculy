"""Unit tests for RouteInboundUseCase."""

import pytest

from application.use_cases.gateway import RouteInboundInput, RouteInboundUseCase
from domain.interfaces import (
    ChannelClientPort,
    ChannelInbound,
    ChannelOutbound,
    OrchestrationInput,
    OrchestrationOutput,
    OrchestratorPort,
    SessionStorePort,
    TenantPolicyPort,
)
from infrastructure.persistence.session import InMemorySessionStore


class _AllowAll(TenantPolicyPort):
    def allow(self, inbound) -> bool:
        return True


class _DenyAll(TenantPolicyPort):
    def allow(self, inbound) -> bool:
        return False


class _StubOrchestrator(OrchestratorPort):
    def __init__(self) -> None:
        self.session_ids: list[str] = []

    async def invoke(self, input_: OrchestrationInput) -> OrchestrationOutput:
        self.session_ids.append(input_.session_id)
        return OrchestrationOutput(message=f"ok:{input_.message}")

    async def stream(self, input_: OrchestrationInput):
        yield f"ok:{input_.message}"


class _SpyChannel(ChannelClientPort):
    def __init__(self) -> None:
        self.sent: list[ChannelOutbound] = []

    async def send(self, message: ChannelOutbound) -> None:
        self.sent.append(message)


def _use_case(policy: TenantPolicyPort, store: SessionStorePort, channel: ChannelClientPort):
    orchestrator = _StubOrchestrator()
    return RouteInboundUseCase(orchestrator, store, policy, channel), orchestrator


@pytest.mark.asyncio
async def test_routes_allowed_message() -> None:
    store = InMemorySessionStore()
    channel = _SpyChannel()
    use_case, _ = _use_case(_AllowAll(), store, channel)

    input_ = RouteInboundInput("t1", "line", "u1", "hello", {})
    output = await use_case.execute(input_)

    assert output.allowed is True
    assert output.response_text.startswith("ok:")
    assert channel.sent[0].text.startswith("ok:")


@pytest.mark.asyncio
async def test_blocks_denied_message() -> None:
    store = InMemorySessionStore()
    channel = _SpyChannel()
    use_case, _ = _use_case(_DenyAll(), store, channel)

    input_ = RouteInboundInput("t1", "line", "u1", "hello", {})
    output = await use_case.execute(input_)

    assert output.allowed is False
    assert channel.sent == []


@pytest.mark.asyncio
async def test_uses_session_thread_id_for_orchestration() -> None:
    store = InMemorySessionStore()
    channel = _SpyChannel()
    use_case, orchestrator = _use_case(_AllowAll(), store, channel)

    input_ = RouteInboundInput("t1", "line", "u1", "hello", {})
    await use_case.execute(input_)

    session = store.get_or_create(ChannelInbound("t1", "line", "u1", "hello", {}))
    assert session.id != session.thread_id
    assert orchestrator.session_ids == [session.thread_id]


@pytest.mark.asyncio
async def test_reuses_same_thread_id_across_turns() -> None:
    store = InMemorySessionStore()
    channel = _SpyChannel()
    use_case, orchestrator = _use_case(_AllowAll(), store, channel)

    first = RouteInboundInput("t1", "line", "u1", "first", {})
    second = RouteInboundInput("t1", "line", "u1", "second", {})

    await use_case.execute(first)
    await use_case.execute(second)

    assert len(orchestrator.session_ids) == 2
    assert orchestrator.session_ids[0] == orchestrator.session_ids[1]
