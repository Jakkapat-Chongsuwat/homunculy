"""Unit tests for LINE webhook context enrichment at API layer."""

from __future__ import annotations

from dependency_injector import providers
from fastapi import FastAPI
from fastapi.testclient import TestClient

from application.services.participant_sync import ParticipantSyncService
from application.use_cases.gateway import RouteInboundOutput, RouteInboundUseCase
from domain.interfaces import ChannelContextPort
from infrastructure.container import container
from presentation.http.handlers.line_webhook import (
    get_channel_context_service,
    get_gateway_use_case,
    get_participant_sync_service,
    router,
)
from settings import line as line_module


class _SpyUseCase(RouteInboundUseCase):
    def __init__(self) -> None:
        self.last_input = None

    async def execute(self, input_):
        self.last_input = input_
        return RouteInboundOutput(session_id="s1", response_text="ok", allowed=True)


class _StubContextService(ChannelContextPort):
    async def enrich_inbound(
        self,
        tenant_id: str,
        channel: str,
        source_type: str,
        target_id: str,
        sender_id: str,
    ) -> dict:
        return {
            "sender_name": "Alice",
            "line_conversation_member_ids": ["u1", "u2"],
            "line_conversation_member_count": 2,
        }


class _StubTokenProvider:
    def get_token(self, tenant_id: str, channel: str, target_id: str) -> str | None:
        return None

    def get_secret(self, tenant_id: str, channel: str, target_id: str) -> str | None:
        return None


class _StubParticipantSync(ParticipantSyncService):
    def __init__(self) -> None:
        self.joined: list[tuple[str, list[str]]] = []
        self.left: list[tuple[str, list[str]]] = []

    def on_interaction(self, **kwargs) -> None:  # pragma: no cover - not asserted here
        return None

    def on_member_joined(
        self, *, tenant_id: str, channel: str, group_id: str, user_ids: list[str]
    ) -> None:
        self.joined.append((group_id, user_ids))

    def on_member_left(self, *, group_id: str, user_ids: list[str]) -> None:
        self.left.append((group_id, user_ids))

    def sync_all(self, **kwargs) -> None:  # pragma: no cover - not asserted here
        return None


def _line_event_payload() -> dict:
    return {
        "events": [
            {
                "type": "message",
                "eventId": "evt-1",
                "timestamp": 123,
                "replyToken": "reply-1",
                "message": {"type": "text", "text": "who is here?"},
                "source": {"type": "group", "groupId": "g1", "userId": "u1"},
            }
        ]
    }


def test_webhook_enriches_sender_and_member_context() -> None:
    app = FastAPI()
    app.include_router(router)

    use_case = _SpyUseCase()
    participant_sync = _StubParticipantSync()
    app.dependency_overrides[get_gateway_use_case] = lambda: use_case
    app.dependency_overrides[get_channel_context_service] = lambda: _StubContextService()
    app.dependency_overrides[get_participant_sync_service] = lambda: participant_sync

    container.token_provider.override(providers.Object(_StubTokenProvider()))
    original_secret = line_module.line_settings.channel_secret
    line_module.line_settings.channel_secret = ""

    try:
        client = TestClient(app)
        resp = client.post("/line/webhook", json=_line_event_payload())
        assert resp.status_code == 200
        assert use_case.last_input is not None

        metadata = use_case.last_input.metadata
        assert metadata["sender_id"] == "u1"
        assert metadata["sender_name"] == "Alice"
        assert metadata["line_conversation_member_ids"] == ["u1", "u2"]
        assert metadata["line_conversation_member_count"] == 2
    finally:
        line_module.line_settings.channel_secret = original_secret
        container.token_provider.reset_override()
        app.dependency_overrides.clear()


def test_webhook_handles_member_joined_event() -> None:
    app = FastAPI()
    app.include_router(router)

    use_case = _SpyUseCase()
    participant_sync = _StubParticipantSync()
    app.dependency_overrides[get_gateway_use_case] = lambda: use_case
    app.dependency_overrides[get_channel_context_service] = lambda: _StubContextService()
    app.dependency_overrides[get_participant_sync_service] = lambda: participant_sync

    container.token_provider.override(providers.Object(_StubTokenProvider()))
    original_secret = line_module.line_settings.channel_secret
    line_module.line_settings.channel_secret = ""

    payload = {
        "events": [
            {
                "type": "memberJoined",
                "eventId": "evt-join-1",
                "timestamp": 123,
                "source": {"type": "group", "groupId": "g1"},
                "joined": {"members": [{"type": "user", "userId": "u2"}]},
            }
        ]
    }

    try:
        client = TestClient(app)
        resp = client.post("/line/webhook", json=payload)
        assert resp.status_code == 200
        assert participant_sync.joined == [("g1", ["u2"])]
        assert use_case.last_input is None
    finally:
        line_module.line_settings.channel_secret = original_secret
        container.token_provider.reset_override()
        app.dependency_overrides.clear()


def test_webhook_handles_member_left_event() -> None:
    app = FastAPI()
    app.include_router(router)

    use_case = _SpyUseCase()
    participant_sync = _StubParticipantSync()
    app.dependency_overrides[get_gateway_use_case] = lambda: use_case
    app.dependency_overrides[get_channel_context_service] = lambda: _StubContextService()
    app.dependency_overrides[get_participant_sync_service] = lambda: participant_sync

    container.token_provider.override(providers.Object(_StubTokenProvider()))
    original_secret = line_module.line_settings.channel_secret
    line_module.line_settings.channel_secret = ""

    payload = {
        "events": [
            {
                "type": "memberLeft",
                "eventId": "evt-left-1",
                "timestamp": 123,
                "source": {"type": "group", "groupId": "g1"},
                "left": {"members": [{"type": "user", "userId": "u2"}]},
            }
        ]
    }

    try:
        client = TestClient(app)
        resp = client.post("/line/webhook", json=payload)
        assert resp.status_code == 200
        assert participant_sync.left == [("g1", ["u2"])]
        assert use_case.last_input is None
    finally:
        line_module.line_settings.channel_secret = original_secret
        container.token_provider.reset_override()
        app.dependency_overrides.clear()
