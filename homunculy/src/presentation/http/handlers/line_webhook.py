"""LINE webhook handler for channel routing."""

import base64
import hashlib
import hmac
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from application.services.participant_sync import ParticipantSyncService
from application.use_cases.gateway import RouteInboundInput, RouteInboundUseCase
from domain.interfaces import ChannelContextPort
from infrastructure.container import container
from settings import line

router = APIRouter()


class LineWebhookResponse(BaseModel):
    """LINE webhook response."""

    status: str
    handled: int


def get_gateway_use_case() -> RouteInboundUseCase:
    """DI provider for gateway use case."""
    return RouteInboundUseCase(
        orchestrator=container.gateway_orchestrator(),
        sessions=container.session_store(),
        policy=container.tenant_policy(),
        channel=container.channel_client(),
    )


def get_channel_context_service() -> ChannelContextPort:
    """DI provider for channel context enrichment."""
    return container.channel_context()


def get_participant_sync_service() -> ParticipantSyncService:
    """DI provider for participant sync service."""
    return container.participant_sync()


@router.post("/line/webhook", response_model=LineWebhookResponse)
async def line_webhook(
    request: Request,
    use_case: RouteInboundUseCase = Depends(get_gateway_use_case),
    context_service: ChannelContextPort = Depends(get_channel_context_service),
    participant_sync: ParticipantSyncService = Depends(get_participant_sync_service),
) -> LineWebhookResponse:
    """Handle LINE webhook events."""
    body = await request.body()
    _verify_signature(request, body)
    payload = json.loads(body)
    tenant_id = _tenant_id(request)
    handled = await _handle_events(payload, tenant_id, use_case, context_service, participant_sync)
    return LineWebhookResponse(status="ok", handled=handled)


@router.get("/line/webhook", include_in_schema=False)
async def line_webhook_verify() -> LineWebhookResponse:
    """Handle webhook verification."""
    return LineWebhookResponse(status="ok", handled=0)


async def _handle_events(
    payload: dict,
    tenant_id: str,
    use_case: RouteInboundUseCase,
    context_service: ChannelContextPort,
    participant_sync: ParticipantSyncService,
) -> int:
    """Handle LINE events payload."""
    handled = 0
    for event in _events(payload):
        handled += await _handle_event(
            event,
            tenant_id,
            use_case,
            context_service,
            participant_sync,
        )
    return handled


async def _handle_event(
    event: dict,
    tenant_id: str,
    use_case: RouteInboundUseCase,
    context_service: ChannelContextPort,
    participant_sync: ParticipantSyncService,
) -> int:
    """Handle a single LINE event."""
    event_type = event.get("type", "")

    if event_type == "memberJoined":
        _handle_member_joined(event, tenant_id, participant_sync)
        return 1

    if event_type == "memberLeft":
        _handle_member_left(event, participant_sync)
        return 1

    if _is_text_event(event):
        await use_case.execute(await _input(event, tenant_id, context_service))
        return 1

    return 0


def _handle_member_joined(
    event: dict,
    tenant_id: str,
    participant_sync: ParticipantSyncService,
) -> None:
    """Process LINE memberJoined event."""
    group_id = _target_id(event)
    joined = event.get("joined", {})
    members = joined.get("members", [])
    user_ids = [m.get("userId", "") for m in members if m.get("userId")]
    participant_sync.on_member_joined(
        tenant_id=tenant_id,
        channel="line",
        group_id=group_id,
        user_ids=user_ids,
    )


def _handle_member_left(
    event: dict,
    participant_sync: ParticipantSyncService,
) -> None:
    """Process LINE memberLeft event."""
    group_id = _target_id(event)
    left = event.get("left", {})
    members = left.get("members", [])
    user_ids = [m.get("userId", "") for m in members if m.get("userId")]
    participant_sync.on_member_left(
        group_id=group_id,
        user_ids=user_ids,
    )


async def _input(
    event: dict,
    tenant_id: str,
    context_service: ChannelContextPort,
) -> RouteInboundInput:
    """Map LINE event to use-case input."""
    return RouteInboundInput(
        tenant_id,
        "line",
        _target_id(event),
        _text(event),
        await _meta(event, tenant_id, context_service),
    )


def _events(payload: dict) -> list[dict]:
    """Extract events list from payload."""
    return payload.get("events", [])


def _is_text_event(event: dict) -> bool:
    """Check if LINE event is a text message."""
    message = event.get("message", {})
    return event.get("type") == "message" and message.get("type") == "text"


def _text(event: dict) -> str:
    """Extract message text."""
    return event.get("message", {}).get("text", "")


def _user_id(event: dict) -> str:
    """Extract user id."""
    return _source(event).get("userId", "unknown")


async def _meta(event: dict, tenant_id: str, context_service: ChannelContextPort) -> dict:
    """Extract metadata from event."""
    source_type = _source_type(event)
    target_id = _target_id(event)
    sender_id = _user_id(event)
    context = await context_service.enrich_inbound(
        tenant_id=tenant_id,
        channel="line",
        source_type=source_type,
        target_id=target_id,
        sender_id=sender_id,
    )

    return {
        "event_id": event.get("eventId"),
        "timestamp": event.get("timestamp"),
        "reply_token": _reply_token(event),
        "source_type": source_type,
        "sender_id": sender_id,
        "target_id": target_id,
        **context,
    }


def _verify_signature(request: Request, body: bytes) -> None:
    """Verify LINE signature if secret is configured."""
    secret = _resolve_secret(request)
    if not secret:
        return
    header = request.headers.get("X-Line-Signature", "")
    expected = _signature(secret, body)
    if not hmac.compare_digest(header, expected):
        raise HTTPException(status_code=401, detail="Invalid signature")


def _signature(secret: str, body: bytes) -> str:
    """Compute LINE signature header value."""
    mac = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    return base64.b64encode(mac).decode("utf-8")


def _resolve_secret(request: Request) -> str:
    """Resolve channel secret from token provider or settings."""
    tenant_id = _tenant_id(request)
    token_provider = container.token_provider()
    secret = token_provider.get_secret(tenant_id, "line", "default")
    return secret or line.line_settings.channel_secret


def _source(event: dict) -> dict:
    """Extract source object."""
    return event.get("source", {})


def _source_type(event: dict) -> str:
    """Extract source type."""
    return _source(event).get("type", "user")


def _target_id(event: dict) -> str:
    """Extract target id (user/group/room)."""
    return _target_by_type(_source(event), _source_type(event))


def _target_by_type(source: dict, source_type: str) -> str:
    """Map source type to target id."""
    if source_type == "group":
        return source.get("groupId", "unknown")
    if source_type == "room":
        return source.get("roomId", "unknown")
    return source.get("userId", "unknown")


def _reply_token(event: dict) -> str:
    """Extract reply token."""
    return event.get("replyToken", "")


def _tenant_id(request: Request) -> str:
    """Resolve tenant id from headers."""
    return request.headers.get("X-Tenant-Id", "default")
