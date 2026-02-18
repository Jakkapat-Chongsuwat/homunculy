"""SQLite participant registry adapter.

Implements ``ParticipantRegistryPort`` with three tables
(groups, users, group_members) stored in a single SQLite file.
Channel-agnostic — works for LINE, WhatsApp, Discord, etc.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from domain.entities.participant import (
    ConversationGroup,
    GroupMembership,
    MembershipStatus,
    Participant,
)
from domain.interfaces.participant import ParticipantRegistryPort


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteParticipantRegistry(ParticipantRegistryPort):
    """SQLite-backed participant registry."""

    def __init__(self, db_file: str) -> None:
        self._conn = sqlite3.connect(db_file, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    # ── Group ────────────────────────────────────────────────────────

    def upsert_group(self, group: ConversationGroup) -> None:
        self._conn.execute(
            """
            INSERT INTO groups (group_id, channel, tenant_id, group_name, last_synced_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(group_id) DO UPDATE SET
                group_name   = excluded.group_name,
                last_synced_at = excluded.last_synced_at
            """,
            (
                group.group_id,
                group.channel,
                group.tenant_id,
                group.group_name,
                group.last_synced_at.isoformat(),
            ),
        )
        self._conn.commit()

    def get_group(self, group_id: str) -> ConversationGroup | None:
        row = self._conn.execute(
            "SELECT * FROM groups WHERE group_id = ?",
            (group_id,),
        ).fetchone()
        return self._row_to_group(row) if row else None

    # ── Participant ──────────────────────────────────────────────────

    def upsert_participant(self, participant: Participant) -> None:
        self._conn.execute(
            """
            INSERT INTO users (user_id, display_name, picture_url, last_seen_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                display_name = excluded.display_name,
                picture_url  = excluded.picture_url,
                last_seen_at = excluded.last_seen_at
            """,
            (
                participant.user_id,
                participant.display_name,
                participant.picture_url,
                participant.last_seen_at.isoformat(),
            ),
        )
        self._conn.commit()

    def get_participant(self, user_id: str) -> Participant | None:
        row = self._conn.execute(
            "SELECT * FROM users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return self._row_to_participant(row) if row else None

    # ── Membership ───────────────────────────────────────────────────

    def join(self, group_id: str, user_id: str) -> None:
        now = _now_iso()
        self._conn.execute(
            """
            INSERT INTO group_members (group_id, user_id, status, joined_at, left_at, last_seen_at)
            VALUES (?, ?, 'joined', ?, NULL, ?)
            ON CONFLICT(group_id, user_id) DO UPDATE SET
                status      = 'joined',
                left_at     = NULL,
                last_seen_at = excluded.last_seen_at
            """,
            (group_id, user_id, now, now),
        )
        self._conn.commit()

    def leave(self, group_id: str, user_id: str) -> None:
        now = _now_iso()
        self._conn.execute(
            """
            UPDATE group_members
            SET status = 'left', left_at = ?, last_seen_at = ?
            WHERE group_id = ? AND user_id = ?
            """,
            (now, now, group_id, user_id),
        )
        self._conn.commit()

    def touch(self, group_id: str, user_id: str) -> None:
        now = _now_iso()
        self._conn.execute(
            """
            UPDATE group_members
            SET last_seen_at = ?
            WHERE group_id = ? AND user_id = ? AND status = 'joined'
            """,
            (now, group_id, user_id),
        )
        self._conn.commit()

    def get_active_members(self, group_id: str) -> list[GroupMembership]:
        rows = self._conn.execute(
            "SELECT * FROM group_members WHERE group_id = ? AND status = 'joined'",
            (group_id,),
        ).fetchall()
        return [self._row_to_membership(r) for r in rows]

    def sync_members(self, group_id: str, user_ids: list[str]) -> None:
        now = _now_iso()
        # mark everyone currently joined as left
        self._conn.execute(
            "UPDATE group_members SET status = 'left', left_at = ? WHERE group_id = ? AND status = 'joined'",
            (now, group_id),
        )
        # upsert each known user_id as joined
        for uid in user_ids:
            self._conn.execute(
                """
                INSERT INTO group_members (group_id, user_id, status, joined_at, left_at, last_seen_at)
                VALUES (?, ?, 'joined', ?, NULL, ?)
                ON CONFLICT(group_id, user_id) DO UPDATE SET
                    status      = 'joined',
                    left_at     = NULL,
                    last_seen_at = excluded.last_seen_at
                """,
                (group_id, uid, now, now),
            )
        self._conn.commit()

    # ── Schema ───────────────────────────────────────────────────────

    def _init_schema(self) -> None:
        cur = self._conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS groups (
                group_id       TEXT PRIMARY KEY,
                channel        TEXT NOT NULL,
                tenant_id      TEXT NOT NULL,
                group_name     TEXT NOT NULL DEFAULT '',
                last_synced_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                user_id      TEXT PRIMARY KEY,
                display_name TEXT NOT NULL DEFAULT '',
                picture_url  TEXT NOT NULL DEFAULT '',
                last_seen_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS group_members (
                group_id     TEXT NOT NULL,
                user_id      TEXT NOT NULL,
                status       TEXT NOT NULL DEFAULT 'joined',
                joined_at    TEXT NOT NULL,
                left_at      TEXT,
                last_seen_at TEXT NOT NULL,
                PRIMARY KEY (group_id, user_id)
            );
            """
        )
        self._conn.commit()

    # ── Row mappers ──────────────────────────────────────────────────

    @staticmethod
    def _row_to_group(row: sqlite3.Row) -> ConversationGroup:
        return ConversationGroup(
            group_id=row["group_id"],
            channel=row["channel"],
            tenant_id=row["tenant_id"],
            group_name=row["group_name"],
            last_synced_at=datetime.fromisoformat(row["last_synced_at"]),
        )

    @staticmethod
    def _row_to_participant(row: sqlite3.Row) -> Participant:
        return Participant(
            user_id=row["user_id"],
            display_name=row["display_name"],
            picture_url=row["picture_url"],
            last_seen_at=datetime.fromisoformat(row["last_seen_at"]),
        )

    @staticmethod
    def _row_to_membership(row: sqlite3.Row) -> GroupMembership:
        left_at_raw = row["left_at"]
        return GroupMembership(
            group_id=row["group_id"],
            user_id=row["user_id"],
            status=MembershipStatus(row["status"]),
            joined_at=datetime.fromisoformat(row["joined_at"]),
            left_at=datetime.fromisoformat(left_at_raw) if left_at_raw else None,
            last_seen_at=datetime.fromisoformat(row["last_seen_at"]),
        )
