"""tests for the prep service: the session sheet (story s5.1; prd w6).

the sheet is derived — canon plus replayed state — so these tests run against
a copy of the sample village and check what the replayed state says, not what
the frontmatter happens to claim.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from snorri.core.events import all_events, start_session
from snorri.core.load import load_world
from snorri.core.replay import replay
from snorri.services.play import Common, record_update
from snorri.services.prep import (
    PrepError,
    build_session_sheet,
    people_at,
    render_sheet,
    save_plan,
)

VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def _visit(root: Path, location: str = "tarred-barrel") -> None:
    record_update(root, "visit", {"location": location}, Common())


def test_sheet_without_a_session_warns(village: Path) -> None:
    sheet = build_session_sheet(village)
    assert sheet.session is None
    assert sheet.day is None
    assert sheet.location is None
    assert any("nowhere" in warning for warning in sheet.warnings)


def test_sheet_after_a_visit(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    sheet = build_session_sheet(village)
    assert sheet.session == 1
    assert sheet.day == 1
    assert sheet.location is not None
    assert sheet.location.entity_id == "location.tarred-barrel"
    assert sheet.location.name == "the tarred barrel"


def test_sheet_lists_the_people_there(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    sheet = build_session_sheet(village)
    ids = [person.entity_id for person in sheet.people]
    # canon npcs whose replayed location is the tarred barrel
    assert "npc.bo-grav" in ids
    assert "npc.bram-aleson" in ids
    # sorted by name, and attitudes come from the replay
    assert sheet.people == sorted(sheet.people, key=lambda person: person.name.casefold())
    attitudes = {person.entity_id: person.attitude for person in sheet.people}
    assert attitudes["npc.bo-grav"] == "friendly"
    assert attitudes["npc.bram-aleson"] == "wary"


def test_sheet_lists_open_threads_with_clocks(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    sheet = build_session_sheet(village)
    assert any(thread.entity_id == "situation.smuggling" for thread in sheet.threads)
    thread = next(thread for thread in sheet.threads if thread.entity_id == "situation.smuggling")
    assert thread.status == "open"
    assert thread.clock_position is None  # no clock events logged yet
    assert thread.next_step == "more barrels come ashore, unmarked"


def test_sheet_places_are_the_clue_locations(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    sheet = build_session_sheet(village)
    # the smuggling clues were found at the barrel, the harbour and the mill
    assert sheet.places == ["the harbour", "the old mill", "the tarred barrel"]


def test_people_at_follows_the_replay(village: Path) -> None:
    start_session(village, day=1)
    world, _issues = load_world(village)
    state = replay(world, all_events(village))
    here = people_at(world, state, "location.tarred-barrel")
    assert any(person.entity_id == "npc.bo-grav" for person in here)
    # bram moves to the harbour: he is no longer "here"
    record_update(village, "position", {"npc": "bram-aleson", "to": "harbour"}, Common())
    state = replay(world, all_events(village))
    after = people_at(world, state, "location.tarred-barrel")
    assert not any(person.entity_id == "npc.bram-aleson" for person in after)


def test_render_sheet_is_markdown(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    text = render_sheet(build_session_sheet(village))
    assert text.startswith("# session sheet")
    assert "## now: the tarred barrel" in text
    assert "## people here" in text
    assert "## open threads" in text
    assert "situation.smuggling" in text


def test_save_plan_writes_into_the_session(village: Path) -> None:
    start_session(village, day=1)
    _visit(village)
    path = save_plan(village, build_session_sheet(village))
    assert path == village / "sessions" / "001" / "plan.md"
    assert "the tarred barrel" in path.read_text(encoding="utf-8")


def test_save_plan_without_a_session_refuses(village: Path) -> None:
    with pytest.raises(PrepError, match="session start"):
        save_plan(village, build_session_sheet(village))


def test_build_sheet_refuses_a_broken_world(village: Path) -> None:
    # drop a required field: the loader reports a schema issue instead of raising
    harbour = village / "world" / "locations" / "harbour.md"
    harbour.write_text(
        harbour.read_text(encoding="utf-8").replace("name: the harbour\n", "", 1),
        encoding="utf-8",
    )
    with pytest.raises(PrepError, match="snorri check"):
        build_session_sheet(village)
