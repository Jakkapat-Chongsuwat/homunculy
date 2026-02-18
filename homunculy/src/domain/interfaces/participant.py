"""Participant registry port – channel-agnostic contract.

Any infrastructure adapter (SQLite, Postgres, Redis, …) can implement this
port so the domain/application layers stay decoupled from storage technology.
Works equally for LINE, WhatsApp, Discord, etc.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from domain.entities.participant import (
    ConversationGroup,
    GroupMembership,
    Participant,
)


class ParticipantRegistryPort(ABC):
    """Read/write contract for persistent participant awareness."""

    # ── Group lifecycle ──────────────────────────────────────────────

    @abstractmethod
    def upsert_group(self, group: ConversationGroup) -> None:
        """Create or update a conversation group."""
        ...

    @abstractmethod
    def get_group(self, group_id: str) -> ConversationGroup | None:
        """Return the group or *None* if unknown."""
        ...

    # ── Participant lifecycle ────────────────────────────────────────

    @abstractmethod
    def upsert_participant(self, participant: Participant) -> None:
        """Create or update a participant (user profile)."""
        ...

    @abstractmethod
    def get_participant(self, user_id: str) -> Participant | None:
        """Return the participant or *None* if unknown."""
        ...

    # ── Membership lifecycle ─────────────────────────────────────────

    @abstractmethod
    def join(self, group_id: str, user_id: str) -> None:
        """Record that *user_id* joined *group_id* (idempotent)."""
        ...

    @abstractmethod
    def leave(self, group_id: str, user_id: str) -> None:
        """Record that *user_id* left *group_id*."""
        ...

    @abstractmethod
    def touch(self, group_id: str, user_id: str) -> None:
        """Update ``last_seen_at`` for an active member."""
        ...

    @abstractmethod
    def get_active_members(self, group_id: str) -> list[GroupMembership]:
        """Return memberships with status == JOINED for a group."""
        ...

    # ── Bulk sync ────────────────────────────────────────────────────

    @abstractmethod
    def sync_members(self, group_id: str, user_ids: list[str]) -> None:
        """Hard-reset: mark *user_ids* as joined, everyone else as left."""
        ...
