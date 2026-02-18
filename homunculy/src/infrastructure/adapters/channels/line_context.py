"""LINE inbound context resolver.

Provides sender identity and group membership context for inbound LINE events,
so orchestration receives explicit conversation participants.

Now backed by ``ParticipantSyncService`` for persistent awareness:
- Reads cached participants from the registry first.
- Falls back to LINE API and persists the result.
- Every interaction updates ``last_seen_at``.
"""

from __future__ import annotations

import httpx

from application.services.participant_sync import ParticipantSyncService
from common.logger import get_logger
from domain.interfaces import ChannelContextPort, ChannelTokenProviderPort, JsonObject, JsonValue
from settings import line

logger = get_logger(__name__)

_GROUP = "group"
_ROOM = "room"
_USER = "user"


class LineChannelContextAdapter(ChannelContextPort):
    """Resolve LINE sender and participant metadata for inbound events.

    Uses ``ParticipantSyncService`` to persist and recall group knowledge.
    """

    def __init__(
        self,
        tokens: ChannelTokenProviderPort,
        participant_sync: ParticipantSyncService | None = None,
    ) -> None:
        self._tokens = tokens
        self._sync = participant_sync

    async def enrich_inbound(
        self,
        tenant_id: str,
        channel: str,
        source_type: str,
        target_id: str,
        sender_id: str,
    ) -> JsonObject:
        """Return LINE sender and participant context for LLM routing."""
        if channel != "line":
            return {}
        token = self._resolve_token(tenant_id, target_id)
        if not token:
            return {}

        context: JsonObject = {
            "sender_id": sender_id,
            "line_source_type": source_type,
            "line_conversation_id": target_id,
        }

        try:
            sender_name = await self._sender_name(token, source_type, target_id, sender_id)
            if sender_name:
                context["sender_name"] = sender_name

            member_ids = await self._resolve_member_ids(
                token,
                tenant_id,
                channel,
                source_type,
                target_id,
                sender_id,
                sender_name,
            )
            participant_values: list[JsonValue] = list(member_ids)
            context["line_conversation_member_ids"] = participant_values
            context["line_conversation_member_count"] = len(member_ids)

            # Attach display names where known (for LLM awareness)
            member_names = self._member_display_names(target_id)
            if member_names:
                context["line_conversation_members"] = member_names

            # Track interaction in persistent registry
            self._track_interaction(
                tenant_id=tenant_id,
                channel=channel,
                group_id=target_id,
                sender_id=sender_id,
                sender_name=sender_name or "",
            )
        except Exception:
            logger.warning(
                "Failed to enrich LINE context",
                source_type=source_type,
                target_id=target_id,
                sender_id=sender_id,
                exc_info=True,
            )

        return context

    # ── Member resolution (API → persist → cache-read) ───────────────

    async def _resolve_member_ids(
        self,
        token: str,
        tenant_id: str,
        channel: str,
        source_type: str,
        target_id: str,
        sender_id: str,
        sender_name: str,
    ) -> list[str]:
        """Get member IDs: try LINE API first, persist, fall back to registry."""
        api_ids = await self._participants(token, source_type, target_id)

        if api_ids:
            # Persist the authoritative list
            self._sync_all(
                tenant_id=tenant_id,
                channel=channel,
                group_id=target_id,
                member_ids=api_ids,
            )
            return api_ids

        # API returned nothing — read from persistent registry
        if self._sync and source_type in {_GROUP, _ROOM}:
            cached = self._sync.active_member_ids(target_id)
            if cached:
                return cached

        # Last resort: just the sender
        return [sender_id]

    # ── Persistence helpers ──────────────────────────────────────────

    def _track_interaction(
        self,
        *,
        tenant_id: str,
        channel: str,
        group_id: str,
        sender_id: str,
        sender_name: str,
    ) -> None:
        if self._sync:
            self._sync.on_interaction(
                tenant_id=tenant_id,
                channel=channel,
                group_id=group_id,
                sender_id=sender_id,
                sender_name=sender_name,
            )

    def _sync_all(
        self,
        *,
        tenant_id: str,
        channel: str,
        group_id: str,
        member_ids: list[str],
    ) -> None:
        if self._sync:
            self._sync.sync_all(
                tenant_id=tenant_id,
                channel=channel,
                group_id=group_id,
                member_ids=member_ids,
            )

    def _member_display_names(self, group_id: str) -> list[JsonValue]:
        """Return ``[{user_id, display_name}, ...]`` from persistent registry."""
        if not self._sync:
            return []
        entries = self._sync.active_members_with_names(group_id)
        # Only include entries that actually have a known display name
        result: list[JsonValue] = [
            {"user_id": e["user_id"], "display_name": e["display_name"]}
            for e in entries
            if e.get("display_name")
        ]
        return result

    # ── LINE API helpers (unchanged) ─────────────────────────────────

    def _resolve_token(self, tenant_id: str, target_id: str) -> str:
        token = self._tokens.get_token(tenant_id, "line", target_id)
        return token or line.line_settings.channel_access_token

    async def _sender_name(
        self,
        token: str,
        source_type: str,
        target_id: str,
        sender_id: str,
    ) -> str:
        url = _profile_url(source_type, target_id, sender_id)
        if not url:
            return ""
        try:
            payload = await _get_json(url, token)
        except httpx.HTTPStatusError as exc:
            logger.debug(
                "LINE profile API unavailable",
                status=exc.response.status_code,
                sender_id=sender_id,
            )
            return ""
        except Exception:
            logger.debug(
                "LINE profile API failed",
                sender_id=sender_id,
                exc_info=True,
            )
            return ""
        return str(payload.get("displayName") or "")

    async def _participants(self, token: str, source_type: str, target_id: str) -> list[str]:
        if source_type == _USER:
            return []
        if source_type not in {_GROUP, _ROOM}:
            return []

        url = _members_ids_url(source_type, target_id)
        try:
            payload = await _get_json(url, token)
        except httpx.HTTPStatusError as exc:
            logger.debug(
                "LINE members/ids API unavailable",
                status=exc.response.status_code,
                target_id=target_id,
            )
            return []
        except Exception:
            logger.debug(
                "LINE members/ids API failed",
                target_id=target_id,
                exc_info=True,
            )
            return []
        member_ids = payload.get("memberIds")
        if isinstance(member_ids, list):
            return [str(mid) for mid in member_ids if isinstance(mid, str)]
        return []


async def _get_json(url: str, token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(timeout=8.0) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    return data if isinstance(data, dict) else {}


def _profile_url(source_type: str, target_id: str, sender_id: str) -> str:
    base = line.line_settings.api_base
    if source_type == _GROUP:
        return f"{base}/v2/bot/group/{target_id}/member/{sender_id}"
    if source_type == _ROOM:
        return f"{base}/v2/bot/room/{target_id}/member/{sender_id}"
    return f"{base}/v2/bot/profile/{sender_id}"


def _members_ids_url(source_type: str, target_id: str) -> str:
    base = line.line_settings.api_base
    if source_type == _GROUP:
        return f"{base}/v2/bot/group/{target_id}/members/ids"
    return f"{base}/v2/bot/room/{target_id}/members/ids"
