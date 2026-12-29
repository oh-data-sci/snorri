"""headless smoke tests for the terminal interface (milestone 5; prd w7).

these run the real textual app with `run_test`: the command bar, the tab
switching, the review worker and the prep table are exercised the way a gm
would use them. they assert on what lands on disk and on the screen text —
never on internals.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

import pytest
from textual.pilot import Pilot
from textual.widgets import DataTable, Input, RichLog, Static, TabbedContent

from snorri.core.events import read_events, session_numbers, start_session
from snorri.tui.app import SnorriApp
from snorri.tui.modals import TextModal
from snorri.tui.play_screen import PlayScreen
from snorri.tui.prep_screen import PrepScreen
from snorri.tui.review_screen import ReviewScreen

VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy)
    start_session(copy, day=1)
    return copy


def _run(root: Path, body: Callable[[Pilot[None], SnorriApp], Awaitable[None]]) -> None:
    """run *body* inside a real app over *root*."""

    async def main() -> None:
        app = SnorriApp(root)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            await body(pilot, app)

    asyncio.run(main())


async def _submit(pilot: Pilot[None], screen: PlayScreen, text: str) -> None:
    """type *text* into the command bar and press enter."""
    command = screen.query_one("#command", Input)
    command.value = text
    await pilot.press("enter")
    await pilot.pause()


# -- play -------------------------------------------------------------------------


def test_command_bar_logs_an_update(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        screen = app.query_one(PlayScreen)
        scene = screen.query_one("#scene", Static)
        assert "visited nowhere" in str(scene.content)
        await _submit(pilot, screen, "update visit --location tarred-barrel")
        assert "the tarred barrel" in str(scene.content)
        events = read_events(village, session_numbers(village)[-1])
        assert [event.type.value for event in events] == ["session_started", "visited"]

    _run(village, body)


def test_command_bar_rejects_a_bad_line(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        screen = app.query_one(PlayScreen)
        before = len(read_events(village, session_numbers(village)[-1]))
        await _submit(pilot, screen, "update visit")
        await _submit(pilot, screen, "brew ale")
        after = len(read_events(village, session_numbers(village)[-1]))
        assert after == before  # nothing written, the app is still alive

    _run(village, body)


def test_undo_retracts_through_the_command_bar(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        screen = app.query_one(PlayScreen)
        await _submit(pilot, screen, "update visit --location tarred-barrel")
        events = read_events(village, session_numbers(village)[-1])
        visit = next(event for event in events if event.type.value == "visited")
        await _submit(pilot, screen, f"undo {visit.id}")
        scene = screen.query_one("#scene", Static)
        assert "visited nowhere" in str(scene.content)
        after = read_events(village, session_numbers(village)[-1])
        assert [event.type.value for event in after] == [
            "session_started",
            "visited",
            "retracted",
        ]

    _run(village, body)


def test_show_opens_an_entity_modal(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        screen = app.query_one(PlayScreen)
        await _submit(pilot, screen, "show tarred-barrel")
        await pilot.pause()
        assert isinstance(app.screen, TextModal)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, TextModal)

    _run(village, body)


# -- tabs ---------------------------------------------------------------------------


def test_review_tab_runs_the_review_and_queues_a_proposal(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        tabs = app.query_one(TabbedContent)
        tabs.active = "review"
        await pilot.pause()
        review = app.query_one(ReviewScreen)
        await pilot.click("#review-run")
        report = review.query_one("#review-report", RichLog)
        for _ in range(60):  # the review runs on a worker thread
            await pilot.pause()
            await asyncio.sleep(0.05)
            if report.lines:
                break
        assert report.lines, "the review report stayed empty"
        drafts = cast("DataTable[str]", review.query_one("#review-drafts", DataTable))
        assert drafts.row_count == 1  # attitude/clock proposals staged as one

    _run(village, body)


def test_prep_tab_lists_the_world(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        tabs = app.query_one(TabbedContent)
        tabs.active = "prep"
        await pilot.pause()
        prep = app.query_one(PrepScreen)
        table = cast("DataTable[str]", prep.query_one("#prep-entities", DataTable))
        assert table.row_count > 0
        # the sample village has more than a handful of entities
        assert table.row_count >= 20

    _run(village, body)


def test_tabs_switch_back_and_forth(village: Path) -> None:
    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        tabs = app.query_one(TabbedContent)
        assert tabs.active == "play"
        for tab in ("prep", "review", "play"):
            tabs.active = tab
            await pilot.pause()
            await pilot.pause()
            assert tabs.active == tab

    _run(village, body)


def test_session_start_from_a_fresh_world(tmp_path: Path) -> None:
    root = tmp_path / "village"
    shutil.copytree(VILLAGE, root)

    async def body(pilot: Pilot[None], app: SnorriApp) -> None:
        screen = app.query_one(PlayScreen)
        scene = screen.query_one("#scene", Static)
        assert "no session is open" in str(scene.content)
        await _submit(pilot, screen, "session start --day 4")
        assert "session 001" in str(scene.content)
        assert "day 4" in str(scene.content)

    _run(root, body)
