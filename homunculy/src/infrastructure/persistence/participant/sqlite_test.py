"""Unit tests for SQLiteParticipantRegistry."""

from infrastructure.persistence.participant.sqlite import SQLiteParticipantRegistry


def test_sqlite_registry_join_leave_and_sync(tmp_path) -> None:
    db = tmp_path / "participants.db"
    reg = SQLiteParticipantRegistry(str(db))

    reg.join("g1", "u1")
    reg.join("g1", "u2")
    assert sorted([m.user_id for m in reg.get_active_members("g1")]) == ["u1", "u2"]

    reg.leave("g1", "u2")
    assert [m.user_id for m in reg.get_active_members("g1")] == ["u1"]

    reg.sync_members("g1", ["u3", "u4"])
    assert sorted([m.user_id for m in reg.get_active_members("g1")]) == ["u3", "u4"]
