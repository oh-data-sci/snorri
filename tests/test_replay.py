"""golden-state tests for replay (story s2.3; prd "current state") — written first.

replay is pure: canon entities plus the full event list in, a `WorldState`
out. two passes — collect retracted ids, then fold the rest in `event_seq`
order — so a retraction may postdate its target and file order never matters.
attitude resolves pc latest > party latest > baseline; knowledge is `known_by`
plus `learned` events; holder, npc location and clock position follow the
latest relevant event.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from snorri.core.load import LoadedWorld
from snorri.core.replay import SituationStatus, replay
from snorri.core.schemas.entity import Attitude, EntityBase, Fact, Item, Location, Npc, Pc
from snorri.core.schemas.events import Event, validate_event_line
from snorri.core.schemas.seq import make_seq
from snorri.core.ulid import new_ulid


def _event(
    counter: int, event_type: str = "note", *, session: int = 1, day: int = 1, **fields: object
) -> Event:
    raw: dict[str, object] = {
        "id": new_ulid(),
        "event_seq": make_seq(session, day, counter),
        "session": session,
        "day": day,
        "ts": datetime.now(UTC),
        "type": event_type,
        **fields,
    }
    return validate_event_line(raw)


def _world(*entities: EntityBase) -> LoadedWorld:
    return LoadedWorld(
        root=Path(),
        entities={entity.id: entity for entity in entities},
        sources={},
        bodies={},
        extras={},
        config={},
        style=None,
        session_dirs=[],
    )


NPC = Npc(
    id="npc.bram-aleson",
    name="Bram Aleson",
    type="npc",
    attitude=Attitude.NEUTRAL,
    location="location.mill",
)
ASA = Pc(id="pc.asa", name="Asa", type="pc", player="anna")
ULF = Pc(id="pc.ulf", name="Ulf", type="pc", player="bo")
KEY = Item(id="item.silver-key", name="Silver Key", type="item", unique=True, holder=None)
HARBOUR = Location(id="location.harbour", name="Harbour", type="location")
MILL = Location(id="location.mill", name="Mill", type="location")
SECRET = Fact(
    id="fact.cellar-smuggling",
    text="bram hides smuggled goods under the tavern.",
    truth=True,
    known_by=["npc.bram-aleson"],
)
GRETA = Npc(id="npc.greta-halvard", name="Greta Halvard", type="npc", facts=[SECRET])


# -- baselines ---------------------------------------------------------------


def test_no_events_returns_the_baselines() -> None:
    world = _world(NPC, KEY, ASA, ULF, GRETA)
    state = replay(world, [])
    assert state.attitude_of("npc.bram-aleson") is Attitude.NEUTRAL
    assert state.holder_of("item.silver-key") is None
    assert state.npc_location("npc.bram-aleson") == "location.mill"
    assert state.knows("fact.cellar-smuggling", "npc.bram-aleson")
    assert not state.knows("fact.cellar-smuggling", "pc.asa")


# -- attitude ----------------------------------------------------------------


def test_pc_attitude_wins_over_party_wins_over_baseline() -> None:
    world = _world(NPC, ASA, ULF)
    events = [
        _event(1, "attitude_changed", target="npc.bram-aleson", data={"to": "friendly"}),
        _event(2, "attitude_changed", target="npc.bram-aleson", data={"to": "wary", "pcs": ["pc.asa"]}),
    ]
    state = replay(world, events)
    assert state.attitude_of("npc.bram-aleson", "pc.asa") is Attitude.WARY
    assert state.attitude_of("npc.bram-aleson", "pc.ulf") is Attitude.FRIENDLY
    assert state.attitude_of("npc.bram-aleson") is Attitude.FRIENDLY


def test_the_latest_attitude_event_wins() -> None:
    world = _world(NPC, ASA, ULF)
    events = [
        _event(1, "attitude_changed", target="npc.bram-aleson", data={"to": "friendly"}),
        _event(2, "attitude_changed", target="npc.bram-aleson", data={"to": "hostile"}),
    ]
    state = replay(world, events)
    assert state.attitude_of("npc.bram-aleson") is Attitude.HOSTILE


def test_pc_specific_events_do_not_touch_the_party_value() -> None:
    world = _world(NPC, ASA, ULF)
    events = [
        _event(1, "attitude_changed", target="npc.bram-aleson", data={"to": "wary", "pcs": ["pc.asa"]}),
    ]
    state = replay(world, events)
    assert state.attitude_of("npc.bram-aleson", "pc.asa") is Attitude.WARY
    assert state.attitude_of("npc.bram-aleson", "pc.ulf") is Attitude.NEUTRAL  # the baseline


# -- knowledge ---------------------------------------------------------------


def test_knowledge_is_known_by_plus_learned_events() -> None:
    world = _world(GRETA, ASA, ULF)
    events = [
        _event(1, "learned", target="fact.cellar-smuggling", actors=["pc.asa"]),
        _event(2, "learned", target="fact.cellar-smuggling", actors=["pc.asa", "pc.ulf"]),
    ]
    state = replay(world, events)
    assert state.knows("fact.cellar-smuggling", "pc.asa")
    assert state.knows("fact.cellar-smuggling", "pc.ulf")
    assert state.knows("fact.cellar-smuggling", "npc.bram-aleson")  # from known_by
    assert not state.knows("fact.cellar-smuggling", "npc.greta-halvard")


# -- items -------------------------------------------------------------------


def test_took_gave_dropped_chain() -> None:
    world = _world(KEY, ASA, ULF)
    events = [
        _event(1, "took", target="item.silver-key", actors=["pc.asa"]),
        _event(2, "gave", target="item.silver-key", actors=["pc.asa"], data={"to": "pc.ulf"}),
        _event(3, "dropped", target="item.silver-key", actors=["pc.ulf"], data={"at": "location.harbour"}),
    ]
    state = replay(world, events)
    assert state.holder_of("item.silver-key") is None
    assert state.item_location_of("item.silver-key") == "location.harbour"

    # taking it again moves it and clears the drop place
    later = replay(world, [*events, _event(4, "took", target="item.silver-key", actors=["pc.ulf"])])
    assert later.holder_of("item.silver-key") == "pc.ulf"
    assert later.item_location_of("item.silver-key") is None


def test_a_canon_holder_is_the_baseline() -> None:
    key_held = Item(id="item.lantern", name="Lantern", type="item", unique=True, holder="pc.asa")
    state = replay(_world(key_held, ASA), [])
    assert state.holder_of("item.lantern") == "pc.asa"


# -- locations, clocks, statuses ---------------------------------------------


def test_npc_moved_follows_the_latest_event() -> None:
    world = _world(NPC, HARBOUR)
    events = [
        _event(1, "npc_moved", target="npc.bram-aleson", data={"to": "location.harbour"}),
        _event(2, "npc_moved", target="npc.bram-aleson", data={"to": "location.mill"}),
    ]
    state = replay(world, events)
    assert state.npc_location("npc.bram-aleson") == "location.mill"


def test_clock_position_follows_the_latest_event() -> None:
    world = _world()
    events = [
        _event(1, "clock_advanced", target="situation.smuggling", data={"position": 2}),
        _event(2, "clock_advanced", target="situation.smuggling", data={"position": 3}),
    ]
    state = replay(world, events)
    assert state.clock_position("situation.smuggling") == 3
    assert state.clock_position("situation.other") is None


def test_situation_status_records_resolution() -> None:
    world = _world()
    events = [
        _event(
            1,
            "situation_status",
            target="situation.smuggling",
            data={"status": "resolved", "resolution": "the watch took bram"},
        ),
    ]
    state = replay(world, events)
    assert state.status_of("situation.smuggling") == SituationStatus(
        status="resolved", resolution="the watch took bram"
    )
    assert state.status_of("situation.other") is None


def test_visited_sets_the_party_location() -> None:
    world = _world(HARBOUR, MILL)
    events = [
        _event(1, "visited", target="location.harbour", actors=["pc.asa"]),
        _event(2, "visited", target="location.mill", actors=["pc.asa"]),
    ]
    state = replay(world, events)
    assert state.party_location == "location.mill"


# -- ordering, retraction, cross-session --------------------------------------


def test_replay_sorts_by_event_seq_not_file_order() -> None:
    world = _world(NPC, ASA, ULF)
    friendly = _event(1, "attitude_changed", target="npc.bram-aleson", data={"to": "friendly"})
    hostile = _event(2, "attitude_changed", target="npc.bram-aleson", data={"to": "hostile"})
    state = replay(world, [hostile, friendly])  # reversed file order
    assert state.attitude_of("npc.bram-aleson") is Attitude.HOSTILE


def test_retracted_events_are_skipped() -> None:
    world = _world(KEY, ASA)
    took = _event(1, "took", target="item.silver-key", actors=["pc.asa"])
    events = [took, _event(2, "retracted", data={"retracts": [took.id]})]
    state = replay(world, events)
    assert state.holder_of("item.silver-key") is None


def test_a_retraction_may_postdate_its_target_across_sessions() -> None:
    world = _world(NPC, ASA, ULF)
    friendly = _event(1, "attitude_changed", target="npc.bram-aleson", data={"to": "friendly"})
    hostile = _event(2, "attitude_changed", target="npc.bram-aleson", data={"to": "hostile"})
    retraction = _event(1, "retracted", session=2, data={"retracts": [hostile.id]})
    state = replay(world, [friendly, hostile, retraction])
    assert state.attitude_of("npc.bram-aleson") is Attitude.FRIENDLY


def test_state_changed_and_note_events_have_no_state_effect() -> None:
    world = _world(NPC)
    events = [
        _event(1, "state_changed", target="npc.bram-aleson", data={"change": "bram sells the mill"}),
        _event(2, "note", note="bram limps"),
    ]
    state = replay(world, events)
    assert state.attitude_of("npc.bram-aleson") is Attitude.NEUTRAL
