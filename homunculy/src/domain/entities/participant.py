"""Participant and conversation-group entities.

Channel-agnostic aggregates for tracking who is in a conversation
(LINE group, WhatsApp group, Discord server, etc.).
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum

from pydantic import BaseModel, Field


def _now() -> datetime:
    return datetime.now(timezone.utc)


class MembershipStatus(StrEnum):
    """Whether a participant is currently active in the conversation."""

    JOINED = "joined"
    LEFT = "left"


class Participant(BaseModel):
    """A known user across any channel."""

    user_id: str
    display_name: str = ""
    picture_url: str = ""
    last_seen_at: datetime = Field(default_factory=_now)


class ConversationGroup(BaseModel):
    """A conversation container (group / room / DM)."""

    group_id: str
    channel: str
    tenant_id: str
    group_name: str = ""
    last_synced_at: datetime = Field(default_factory=_now)


class GroupMembership(BaseModel):
    """Link between a conversation group and a participant."""

    group_id: str
    user_id: str
    status: MembershipStatus = MembershipStatus.JOINED
    joined_at: datetime = Field(default_factory=_now)
    left_at: datetime | None = None
    last_seen_at: datetime = Field(default_factory=_now)
