"""Unit tests for ParticipantSyncService."""

from application.services.participant_sync import ParticipantSyncService
from infrastructure.persistence.participant.in_memory import InMemoryParticipantRegistry


def test_on_interaction_tracks_active_member() -> None:
    registry = InMemoryParticipantRegistry()
    svc = ParticipantSyncService(registry)

    svc.on_interaction(
        tenant_id="t1",
        channel="line",
        group_id="g1",
        sender_id="u1",
        sender_name="Alice",
    )

    assert svc.active_member_ids("g1") == ["u1"]
    assert svc.active_member_count("g1") == 1
    assert svc.get_display_name("u1") == "Alice"


def test_join_and_left_events() -> None:
    registry = InMemoryParticipantRegistry()
    svc = ParticipantSyncService(registry)

    svc.on_member_joined(tenant_id="t1", channel="line", group_id="g1", user_ids=["u1", "u2"])
    assert sorted(svc.active_member_ids("g1")) == ["u1", "u2"]

    svc.on_member_left(group_id="g1", user_ids=["u2"])
    assert svc.active_member_ids("g1") == ["u1"]


def test_sync_all_replaces_members() -> None:
    registry = InMemoryParticipantRegistry()
    svc = ParticipantSyncService(registry)

    svc.sync_all(tenant_id="t1", channel="line", group_id="g1", member_ids=["u1", "u2"])
    assert sorted(svc.active_member_ids("g1")) == ["u1", "u2"]

    svc.sync_all(tenant_id="t1", channel="line", group_id="g1", member_ids=["u3"])
    assert svc.active_member_ids("g1") == ["u3"]
