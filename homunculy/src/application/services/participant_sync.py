"""Participant sync service – application-layer orchestration.

Coordinates the domain port (ParticipantRegistryPort) and presentation
triggers (webhook join/leave, on-interaction, bulk sync).

Channel-agnostic – LINE, WhatsApp, Discord, etc. all call the same service.
"""

from __future__ import annotations

from common.logger import get_logger
from domain.entities.participant import (
    ConversationGroup,
    Participant,
)
from domain.interfaces.participant import ParticipantRegistryPort

logger = get_logger(__name__)


class ParticipantSyncService:
    """Application service for keeping the participant registry up-to-date."""

    def __init__(self, registry: ParticipantRegistryPort) -> None:
        self._registry = registry

    # ── On every interaction ─────────────────────────────────────────

    def on_interaction(
        self,
        *,
        tenant_id: str,
        channel: str,
        group_id: str,
        sender_id: str,
        sender_name: str = "",
        picture_url: str = "",
    ) -> None:
        """Called on every inbound message.

        * Ensures the group exists.
        * Ensures the sender's profile is stored / updated.
        * Ensures the sender is marked as joined.
        * Updates ``last_seen_at``.
        """
        self._registry.upsert_group(
            ConversationGroup(
                group_id=group_id,
                channel=channel,
                tenant_id=tenant_id,
            )
        )

        self._registry.upsert_participant(
            Participant(
                user_id=sender_id,
                display_name=sender_name,
                picture_url=picture_url,
            )
        )

        self._registry.join(group_id, sender_id)
        self._registry.touch(group_id, sender_id)
        logger.debug(
            "Participant interaction tracked",
            group_id=group_id,
            sender_id=sender_id,
        )

    # ── Webhook lifecycle events ─────────────────────────────────────

    def on_member_joined(
        self,
        *,
        tenant_id: str,
        channel: str,
        group_id: str,
        user_ids: list[str],
    ) -> None:
        """Handle MemberJoinedEvent (LINE) / equivalent on other channels."""
        self._registry.upsert_group(
            ConversationGroup(group_id=group_id, channel=channel, tenant_id=tenant_id),
        )
        for uid in user_ids:
            self._registry.upsert_participant(Participant(user_id=uid))
            self._registry.join(group_id, uid)

        logger.info(
            "Members joined",
            group_id=group_id,
            user_ids=user_ids,
        )

    def on_member_left(
        self,
        *,
        group_id: str,
        user_ids: list[str],
    ) -> None:
        """Handle MemberLeftEvent (LINE) / equivalent on other channels."""
        for uid in user_ids:
            self._registry.leave(group_id, uid)

        logger.info(
            "Members left",
            group_id=group_id,
            user_ids=user_ids,
        )

    # ── Bulk sync (called by enrichment adapter) ─────────────────────

    def sync_all(
        self,
        *,
        tenant_id: str,
        channel: str,
        group_id: str,
        member_ids: list[str],
    ) -> None:
        """Hard-reset members list from an authoritative source."""
        self._registry.upsert_group(
            ConversationGroup(group_id=group_id, channel=channel, tenant_id=tenant_id),
        )
        self._registry.sync_members(group_id, member_ids)
        logger.info(
            "Participant registry synced",
            group_id=group_id,
            count=len(member_ids),
        )

    # ── Query helpers ────────────────────────────────────────────────

    def active_member_ids(self, group_id: str) -> list[str]:
        """Return user IDs of currently active members."""
        return [m.user_id for m in self._registry.get_active_members(group_id)]

    def active_member_count(self, group_id: str) -> int:
        """Return count of currently active members."""
        return len(self._registry.get_active_members(group_id))

    def get_display_name(self, user_id: str) -> str:
        """Return the stored display name, or empty string."""
        p = self._registry.get_participant(user_id)
        return p.display_name if p else ""

    def active_members_with_names(self, group_id: str) -> list[dict[str, str]]:
        """Return ``[{user_id, display_name}, ...]`` for active members.

        Only includes members whose display_name has been observed.
        """
        result: list[dict[str, str]] = []
        for membership in self._registry.get_active_members(group_id):
            p = self._registry.get_participant(membership.user_id)
            name = p.display_name if p else ""
            result.append({"user_id": membership.user_id, "display_name": name})
        return result
