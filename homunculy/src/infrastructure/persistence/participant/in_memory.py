"""In-memory participant registry for tests and development."""

from __future__ import annotations

from datetime import datetime, timezone

from domain.entities.participant import (
    ConversationGroup,
    GroupMembership,
    MembershipStatus,
    Participant,
)
from domain.interfaces.participant import ParticipantRegistryPort


def _now() -> datetime:
    return datetime.now(timezone.utc)


class InMemoryParticipantRegistry(ParticipantRegistryPort):
    """In-memory participant registry – no persistence across restarts."""

    def __init__(self) -> None:
        self._groups: dict[str, ConversationGroup] = {}
        self._users: dict[str, Participant] = {}
        self._members: dict[tuple[str, str], GroupMembership] = {}

    # ── Group ────────────────────────────────────────────────────────

    def upsert_group(self, group: ConversationGroup) -> None:
        self._groups[group.group_id] = group

    def get_group(self, group_id: str) -> ConversationGroup | None:
        return self._groups.get(group_id)

    # ── Participant ──────────────────────────────────────────────────

    def upsert_participant(self, participant: Participant) -> None:
        self._users[participant.user_id] = participant

    def get_participant(self, user_id: str) -> Participant | None:
        return self._users.get(user_id)

    # ── Membership ───────────────────────────────────────────────────

    def join(self, group_id: str, user_id: str) -> None:
        key = (group_id, user_id)
        now = _now()
        existing = self._members.get(key)
        if existing:
            self._members[key] = existing.model_copy(
                update={"status": MembershipStatus.JOINED, "left_at": None, "last_seen_at": now},
            )
        else:
            self._members[key] = GroupMembership(
                group_id=group_id,
                user_id=user_id,
                joined_at=now,
                last_seen_at=now,
            )

    def leave(self, group_id: str, user_id: str) -> None:
        key = (group_id, user_id)
        existing = self._members.get(key)
        if existing:
            now = _now()
            self._members[key] = existing.model_copy(
                update={"status": MembershipStatus.LEFT, "left_at": now, "last_seen_at": now},
            )

    def touch(self, group_id: str, user_id: str) -> None:
        key = (group_id, user_id)
        existing = self._members.get(key)
        if existing and existing.status == MembershipStatus.JOINED:
            self._members[key] = existing.model_copy(update={"last_seen_at": _now()})

    def get_active_members(self, group_id: str) -> list[GroupMembership]:
        return [
            m
            for (gid, _), m in self._members.items()
            if gid == group_id and m.status == MembershipStatus.JOINED
        ]

    def sync_members(self, group_id: str, user_ids: list[str]) -> None:
        now = _now()
        # mark existing joined members as left
        for (gid, uid), m in list(self._members.items()):
            if gid == group_id and m.status == MembershipStatus.JOINED:
                self._members[(gid, uid)] = m.model_copy(
                    update={"status": MembershipStatus.LEFT, "left_at": now, "last_seen_at": now},
                )
        # upsert current members as joined
        for uid in user_ids:
            key = (group_id, uid)
            self._members[key] = GroupMembership(
                group_id=group_id,
                user_id=uid,
                joined_at=now,
                last_seen_at=now,
            )
