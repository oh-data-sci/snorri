"""tests for the `update <aspect>` play service (story s2.2; prd draft 0.4).

run against a copy of the sample village: a session is opened once per test,
each aspect writes its one event, and the guards (unique items, clock
direction) are checked against replayed state.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from snorri.cli import app
from snorri.core.events import EventLogError, all_events, read_events, start_session
from snorri.core.load import load_world
from snorri.core.replay import WorldState, replay
from snorri.core.resolve import AmbiguousReferenceError, UnknownReferenceError
from snorri.core.schemas.events import EventValidationError
from snorri.services.play import Common, PlayError, record_update

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    start_session(copy, day=1)
    return copy


def _state(root: Path) -> WorldState:
    world, _ = load_world(root)
    return replay(world, all_events(root))


def _update(root: Path, aspect: str, refs: dict[str, object], **common: object):
    return record_update(root, aspect, refs, Common(**common))  # type: ignore[arg-type]


# -- visit, meet, interact ------------------------------------------------------


def test_visit_defaults_to_every_canon_pc(village: Path) -> None:
    event = _update(village, "visit", {"location": "tarred-barrel"})
    assert event.type.value == "visited"
    assert event.target == "location.tarred-barrel"
    assert sorted(event.actors) == ["pc.asa", "pc.ulf"]


def test_visit_with_explicit_pcs(village: Path) -> None:
    event = _update(village, "visit", {"location": "harbour", "with": ("asa",)})
    assert event.actors == ["pc.asa"]


def test_visit_day_and_world_time(village: Path) -> None:
    event = _update(village, "visit", {"location": "mill"}, day=3, world_time="day 3, dawn")
    assert event.day == 3
    assert event.world_time == "day 3, dawn"


def test_meet_records_summary_and_actors(village: Path) -> None:
    event = _update(village, "meet", {"npc": "bram-aleson", "summary": "haggled", "with": ("ulf",)})
    assert event.type.value == "met"
    assert event.target == "npc.bram-aleson"
    assert event.data.summary == "haggled"  # type: ignore[union-attr]
    assert event.actors == ["pc.ulf"]


def test_interact_needs_a_summary(village: Path) -> None:
    with pytest.raises(PlayError, match="--summary"):
        _update(village, "interact", {"entity": "harbour"})
    event = _update(village, "interact", {"entity": "tarred barrel", "summary": "cleaned the taproom"})
    assert event.target == "location.tarred-barrel"
    assert event.data.summary == "cleaned the taproom"  # type: ignore[union-attr]


# -- attitude and knowledge ------------------------------------------------------


def test_attitude_party_and_pc(village: Path) -> None:
    _update(village, "attitude", {"npc": "bram", "toward": "party", "to": "friendly", "why": "paid his debt"})
    _update(village, "attitude", {"npc": "bram-aleson", "toward": "asa", "to": "wary", "why": "snooping"})
    state = _state(village)
    assert state.attitude_of("npc.bram-aleson") == "friendly"
    assert state.attitude_of("npc.bram-aleson", "pc.asa") == "wary"
    assert state.attitude_of("npc.bram-aleson", "pc.ulf") == "friendly"


def test_attitude_rejects_an_unknown_pc(village: Path) -> None:
    with pytest.raises(UnknownReferenceError):
        _update(village, "attitude", {"npc": "bram", "toward": "nobody", "to": "friendly"})


def test_knowledge_for_several_pcs(village: Path) -> None:
    event = _update(village, "knowledge", {"pcs": ("asa", "ulf"), "fact": "cellar-smuggling"})
    assert event.type.value == "learned"
    assert event.target == "fact.cellar-smuggling"
    assert sorted(event.actors) == ["pc.asa", "pc.ulf"]
    state = _state(village)
    assert state.knows("fact.cellar-smuggling", "pc.asa")
    assert state.knows("fact.cellar-smuggling", "pc.ulf")


def test_knowledge_needs_a_pc(village: Path) -> None:
    with pytest.raises(PlayError, match="--pc"):
        _update(village, "knowledge", {"pcs": (), "fact": "cellar-smuggling"})


# -- owner: custody forms and the unique-item guard -------------------------------


def test_owner_took_then_the_unique_guard(village: Path) -> None:
    _update(village, "owner", {"item": "silver-key", "to": "asa"})
    assert _state(village).holder_of("item.silver-key") == "pc.asa"
    with pytest.raises(PlayError, match=r"unique and pc\.asa holds it"):
        _update(village, "owner", {"item": "the silver key", "to": "ulf"})


def test_owner_gave_and_dropped(village: Path) -> None:
    _update(village, "owner", {"item": "silver-key", "to": "asa"})
    gave = _update(village, "owner", {"item": "silver-key", "from": "asa", "to": "ulf"})
    assert gave.type.value == "gave"
    assert gave.data.to == "pc.ulf"  # type: ignore[union-attr]
    assert _state(village).holder_of("item.silver-key") == "pc.ulf"

    dropped = _update(village, "owner", {"item": "silver-key", "from": "ulf", "at": "harbour"})
    assert dropped.type.value == "dropped"
    state = _state(village)
    assert state.holder_of("item.silver-key") is None
    assert state.item_location_of("item.silver-key") == "location.harbour"


def test_owner_giving_to_the_giver_is_refused(village: Path) -> None:
    with pytest.raises(PlayError, match="same entity"):
        _update(village, "owner", {"item": "silver-key", "from": "asa", "to": "asa"})


def test_owner_needs_a_custody_form(village: Path) -> None:
    with pytest.raises(PlayError, match="needs --to"):
        _update(village, "owner", {"item": "silver-key"})


def test_owner_gave_to_an_npc(village: Path) -> None:
    _update(village, "owner", {"item": "silver-key", "to": "asa"})
    event = _update(village, "owner", {"item": "silver-key", "from": "asa", "to": "greta"})
    assert event.data.to == "npc.greta-halvard"  # type: ignore[union-attr]
    assert _state(village).holder_of("item.silver-key") == "npc.greta-halvard"


# -- position, state, clock, status, note -----------------------------------------


def test_position_moves_an_npc(village: Path) -> None:
    event = _update(village, "position", {"npc": "bram", "to": "location.harbour"})
    assert event.type.value == "npc_moved"
    assert _state(village).npc_location("npc.bram-aleson") == "location.harbour"


def test_state_changed_records_free_text(village: Path) -> None:
    event = _update(village, "state", {"entity": "location.tarred-barrel", "text": "cellar busted"})
    assert event.type.value == "state_changed"
    assert event.data.change == "cellar busted"  # type: ignore[union-attr]


def test_clock_moves_forward_or_not_at_all(village: Path) -> None:
    _update(village, "clock", {"situation": "smuggling", "to": 2})
    assert _state(village).clock_position("situation.smuggling") == 2
    with pytest.raises(PlayError, match="forward"):
        _update(village, "clock", {"situation": "smuggling", "to": 1})
    _update(village, "clock", {"situation": "smuggling", "to": 2})  # equal is allowed
    assert _state(village).clock_position("situation.smuggling") == 2


def test_status_resolved_needs_a_resolution(village: Path) -> None:
    with pytest.raises(PlayError, match="--resolution"):
        _update(village, "status", {"situation": "smuggling", "set": "resolved"})
    event = _update(
        village, "status", {"situation": "smuggling", "set": "resolved", "resolution": "the watch took bram"}
    )
    assert event.data.resolution == "the watch took bram"  # type: ignore[union-attr]
    assert _state(village).status_of("situation.smuggling") is not None


def test_note_with_and_without_a_target(village: Path) -> None:
    event = _update(village, "note", {"text": "the harbourmaster limps", "about": "npc.bram-aleson"})
    assert event.type.value == "note"
    assert event.target == "npc.bram-aleson"
    assert event.note == "the harbourmaster limps"
    plain = _update(village, "note", {"text": "a light on the mill"})
    assert plain.target is None


# -- references, present, session, world health ------------------------------------


def test_ambiguous_names_are_refused_with_candidates(village: Path) -> None:
    with pytest.raises(AmbiguousReferenceError) as excinfo:
        _update(village, "owner", {"item": "the", "to": "asa"})
    assert "item.silver-key" in excinfo.value.candidates
    assert "item.lantern" in excinfo.value.candidates


def test_unknown_names_are_refused(village: Path) -> None:
    with pytest.raises(UnknownReferenceError):
        _update(village, "visit", {"location": "nowhere"})


def test_present_holds_pcs_and_npcs_only(village: Path) -> None:
    with pytest.raises(UnknownReferenceError):
        _update(village, "visit", {"location": "mill"}, present=("location.mill",))
    event = _update(village, "meet", {"npc": "bram"}, present=("asa", "greta"))
    assert event.present == ["pc.asa", "npc.greta-halvard"]


def test_without_a_session_nothing_is_logged(village: Path) -> None:
    (village / "sessions" / "001" / "events.jsonl").unlink()
    with pytest.raises(EventLogError):
        _update(village, "visit", {"location": "mill"})


def test_a_world_with_issues_is_refused(village: Path) -> None:
    (village / "world" / "npcs" / "broken.md").write_text(
        "---\nid: npc.x\ntype: npc\nname:\n---\n", encoding="utf-8"
    )
    with pytest.raises(PlayError, match="issues"):
        _update(village, "visit", {"location": "mill"})


def test_invalid_attitude_values_fail_schema_validation(village: Path) -> None:
    with pytest.raises(EventValidationError, match="to"):
        _update(village, "attitude", {"npc": "bram", "toward": "party", "to": "beloved"})


def test_unknown_aspects_are_refused(village: Path) -> None:
    with pytest.raises(PlayError, match="unknown aspect"):
        _update(village, "teleport", {})


# -- cli ------------------------------------------------------------------------


def _invoke(*args: str) -> Result:
    return runner.invoke(app, [*args, "--json"])


def test_cli_update_visit(village: Path) -> None:
    result = _invoke("update", "visit", "--location", "tarred-barrel", "--root", str(village))
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["data"]["type"] == "visited"
    assert payload["data"]["session"] == 1


def test_cli_update_ambiguity_exits_two_with_candidates(village: Path) -> None:
    result = _invoke("update", "owner", "--item", "the", "--to", "asa", "--root", str(village))
    assert result.exit_code == 2
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "ambiguous_name"
    assert "item.silver-key" in payload["error"]["candidates"]


def test_cli_update_unknown_name_exits_one(village: Path) -> None:
    result = _invoke("update", "visit", "--location", "nowhere", "--root", str(village))
    assert result.exit_code == 1
    assert "nowhere" in result.stdout


def test_cli_update_unique_guard_exits_one(village: Path) -> None:
    _invoke("update", "owner", "--item", "silver-key", "--to", "asa", "--root", str(village))
    result = _invoke("update", "owner", "--item", "silver-key", "--to", "ulf", "--root", str(village))
    assert result.exit_code == 1
    assert "unique and pc.asa holds it" in result.stdout


def test_cli_update_help_lists_the_aspects(village: Path) -> None:
    result = runner.invoke(app, ["update", "--help"])
    assert result.exit_code == 0
    aspects = (
        "visit",
        "meet",
        "interact",
        "attitude",
        "knowledge",
        "owner",
        "position",
        "state",
        "clock",
        "status",
        "note",
    )
    for aspect in aspects:
        assert aspect in result.stdout


def test_cli_full_flow_logs_one_event_per_update(village: Path) -> None:
    _invoke("update", "visit", "--location", "tarred-barrel", "--root", str(village))
    _invoke("update", "meet", "--npc", "bram", "--summary", "haggled", "--root", str(village))
    _invoke(
        "update", "attitude", "--npc", "bram", "--toward", "party", "--to", "friendly", "--root", str(village)
    )
    events = read_events(village, 1)
    assert [event.type.value for event in events] == [
        "session_started",
        "visited",
        "met",
        "attitude_changed",
    ]
