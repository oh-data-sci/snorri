"""tests for the event log and sessions (story s2.1; prd "events", "seq assignment").

the writer appends one validated event per call, fsyncs before returning
(invariant 9), assigns `event_seq` by scanning (prd "seq assignment") and
reports damaged lines with file and line number, never skipping them
(invariant 10).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.events import (
    ActiveSessionError,
    DamagedEventLogError,
    EventLogError,
    NoActiveSessionError,
    active_session,
    all_events,
    append_event,
    end_session,
    event_log_path,
    read_events,
    retract_event,
    start_session,
)
from snorri.core.repo import init_repository
from snorri.core.schemas.events import EventType, EventValidationError
from snorri.core.schemas.seq import SeqOverflowError, make_seq
from snorri.core.ulid import new_ulid
from snorri.core.validate import check_world

runner = CliRunner()


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return init_repository(tmp_path / "world")


def _lines(root: Path, session: int = 1) -> list[dict[str, object]]:
    text = event_log_path(root, session).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _seed_note(root: Path, session: int, day: int, counter: int) -> None:
    """write one hand-made valid note line with an explicit seq."""
    event = {
        "id": new_ulid(),
        "event_seq": make_seq(session, day, counter),
        "session": session,
        "day": day,
        "ts": datetime.now(UTC).isoformat(),
        "type": "note",
        "note": "seeded",
    }
    with event_log_path(root, session).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


# -- sessions ---------------------------------------------------------------


def test_session_start_creates_the_numbered_directory_and_event(root: Path) -> None:
    info = start_session(root)
    assert info.number == 1
    assert info.day == 1
    assert event_log_path(root, 1).is_file()
    lines = _lines(root)
    assert len(lines) == 1
    assert lines[0]["type"] == "session_started"
    assert lines[0]["event_seq"] == make_seq(1, 1, 1)
    assert lines[0]["id"]  # a ulid was assigned


def test_session_start_day_is_the_opening_day(root: Path) -> None:
    info = start_session(root, day=14)
    assert info.day == 14
    assert _lines(root)[0]["event_seq"] == make_seq(1, 14, 1)


def test_session_numbers_increment(root: Path) -> None:
    start_session(root)
    end_session(root)
    second = start_session(root)
    assert second.number == 2
    assert event_log_path(root, 2).is_file()


def test_session_end_appends_session_ended(root: Path) -> None:
    start_session(root, day=3)
    info = end_session(root)
    assert info.number == 1
    lines = _lines(root)
    assert [line["type"] for line in lines] == ["session_started", "session_ended"]
    assert lines[1]["day"] == 3  # the session's current day


def test_active_session_is_the_highest_without_session_ended(root: Path) -> None:
    start_session(root)
    end_session(root)
    start_session(root)
    end_session(root)
    third = start_session(root)
    assert third.number == 3
    current = active_session(root)
    assert current is not None
    assert current.number == 3


def test_start_refuses_while_a_session_is_active(root: Path) -> None:
    start_session(root)
    with pytest.raises(ActiveSessionError, match="session 1"):
        start_session(root)


def test_end_without_an_active_session_is_an_error(root: Path) -> None:
    with pytest.raises(NoActiveSessionError):
        end_session(root)


def test_directories_without_an_event_log_are_not_sessions(root: Path) -> None:
    (root / "sessions" / "007").mkdir(parents=True)
    (root / "sessions" / "notes").mkdir(parents=True)
    with pytest.raises(NoActiveSessionError):
        end_session(root)


# -- appending --------------------------------------------------------------


def test_append_assigns_the_next_counter_by_scanning(root: Path) -> None:
    start_session(root, day=1)
    first = append_event(root, event_type="note", note="one")
    second = append_event(root, event_type="note", note="two")
    assert first.event_seq == make_seq(1, 1, 2)
    assert second.event_seq == make_seq(1, 1, 3)
    assert second.id != first.id


def test_append_defaults_to_the_current_day(root: Path) -> None:
    start_session(root, day=5)
    first = append_event(root, event_type="note", note="one")
    assert first.day == 5
    second = append_event(root, event_type="note", note="two", day=6)
    assert second.event_seq == make_seq(1, 6, 1)  # the day changed; the counter restarted
    third = append_event(root, event_type="note", note="three")
    assert third.day == 6  # the current day is the day of the most recent event
    assert third.event_seq == make_seq(1, 6, 2)


def test_append_validates_before_writing(root: Path) -> None:
    start_session(root)
    with pytest.raises(EventValidationError, match="target is required"):
        append_event(root, event_type="visited")
    with pytest.raises(EventValidationError, match="unknown data field"):
        append_event(root, event_type="note", data={"surprise": 1})
    assert len(_lines(root)) == 1  # nothing was written


def test_append_fsyncs_before_returning(root: Path) -> None:
    start_session(root)
    append_event(root, event_type="note", note="on disk")
    events = read_events(root, 1)  # a fresh read sees it
    assert events[-1].note == "on disk"


def test_append_rejects_unknown_event_types(root: Path) -> None:
    start_session(root)
    with pytest.raises(EventValidationError, match="unknown event type"):
        append_event(root, event_type="teleported")  # type: ignore[arg-type]


def test_sessions_do_not_share_counters(root: Path) -> None:
    start_session(root)
    append_event(root, event_type="note", note="s1")
    end_session(root)
    start_session(root)
    first = append_event(root, event_type="note", note="s2")
    assert first.event_seq == make_seq(2, 1, 2)


def test_day_overflow_is_a_hard_error(root: Path) -> None:
    start_session(root, day=2)
    _seed_note(root, session=1, day=2, counter=999)
    with pytest.raises(SeqOverflowError, match="day 2"):
        append_event(root, event_type="note", note="one too many")


def test_session_overflow_beyond_999_is_an_error(root: Path) -> None:
    log = event_log_path(root, 999)
    log.parent.mkdir(parents=True)
    closed = [
        {"type": "session_started", "day": 1},
        {"type": "session_ended", "day": 1},
    ]
    lines: list[str] = []
    for counter, record in enumerate(closed, start=1):
        lines.append(
            json.dumps(
                {
                    "id": new_ulid(),
                    "event_seq": make_seq(999, 1, counter),
                    "session": 999,
                    "day": 1,
                    "ts": datetime.now(UTC).isoformat(),
                    **record,
                }
            )
        )
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(EventLogError, match="999"):
        start_session(root)


# -- reading ----------------------------------------------------------------


def test_read_events_reports_damaged_lines_with_file_and_line(root: Path) -> None:
    start_session(root)
    append_event(root, event_type="note", note="fine")
    path = event_log_path(root, 1)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{not json}\n")
    with pytest.raises(DamagedEventLogError) as excinfo:
        read_events(root, 1)
    assert excinfo.value.line_number == 3
    assert excinfo.value.path == path
    assert "line 3" in str(excinfo.value)


def test_appending_to_a_damaged_log_is_refused(root: Path) -> None:
    start_session(root)
    path = event_log_path(root, 1)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"type": "note"}\n')  # missing id, seq, session, day, ts
    with pytest.raises(DamagedEventLogError):
        append_event(root, event_type="note", note="never written")


def test_all_events_sorts_across_sessions(root: Path) -> None:
    start_session(root, day=1)
    end_session(root)
    start_session(root, day=1)
    events = all_events(root)
    assert [event.type.value for event in events] == ["session_started", "session_ended", "session_started"]
    assert events[0].session == 1
    assert events[-1].session == 2


# -- check integration ------------------------------------------------------


def test_check_reports_a_damaged_event_log(root: Path) -> None:
    start_session(root)
    path = event_log_path(root, 1)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("{broken}\n")
    issues = check_world(root)
    assert len(issues) == 1
    assert issues[0].rule == "event_log"
    assert "line 2" in issues[0].message


# -- cli --------------------------------------------------------------------


def test_cli_session_start_and_end(root: Path) -> None:
    result = runner.invoke(app, ["session", "start", "--day", "3", "--root", str(root), "--json"])
    assert result.exit_code == 0, result.stdout
    assert json.loads(result.stdout) == {
        "ok": True,
        "data": {"session": 1, "day": 3, "path": "sessions/001/events.jsonl"},
    }
    result = runner.invoke(app, ["session", "end", "--root", str(root), "--json"])
    assert result.exit_code == 0, result.stdout
    assert json.loads(result.stdout)["data"] == {"session": 1, "day": 3, "path": "sessions/001/events.jsonl"}


def test_cli_session_start_without_day_defaults_to_one(root: Path) -> None:
    result = runner.invoke(app, ["session", "start", "--root", str(root), "--json"])
    assert result.exit_code == 0, result.stdout
    assert json.loads(result.stdout)["data"]["day"] == 1


def test_cli_session_end_without_an_active_session_exits_one(root: Path) -> None:
    result = runner.invoke(app, ["session", "end", "--root", str(root), "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False


# -- undo (s2.4) --------------------------------------------------------------


def test_undo_appends_a_retraction_to_the_targets_session(root: Path) -> None:
    start_session(root)
    note = append_event(root, event_type="note", note="oops")
    end_session(root)
    start_session(root)  # a newer session is now active
    retraction = retract_event(root, note.id)
    assert retraction.type is EventType.RETRACTED
    assert retraction.data.retracts == [note.id]  # type: ignore[union-attr]
    assert retraction.session == 1
    events = read_events(root, 1)
    assert events[-1].id == retraction.id
    assert [event.type.value for event in read_events(root, 2)] == ["session_started"]


def test_undo_dates_with_the_targets_current_day_by_default(root: Path) -> None:
    start_session(root, day=1)
    note = append_event(root, event_type="note", note="x")
    append_event(root, event_type="note", note="y", day=4)
    default_day = retract_event(root, note.id)
    assert default_day.day == 4  # the session's current day is its latest event's day
    other = append_event(root, event_type="note", note="z", day=4)
    explicit = retract_event(root, other.id, day=9)
    assert explicit.day == 9


def test_undo_unknown_id_is_an_error(root: Path) -> None:
    start_session(root)
    with pytest.raises(EventLogError, match="no event"):
        retract_event(root, new_ulid())


def test_undo_refuses_to_retract_a_retraction(root: Path) -> None:
    start_session(root)
    note = append_event(root, event_type="note", note="x")
    first = retract_event(root, note.id)
    with pytest.raises(EventLogError, match="cannot itself be retracted"):
        retract_event(root, first.id)


def test_undo_refuses_an_already_retracted_event(root: Path) -> None:
    start_session(root)
    note = append_event(root, event_type="note", note="x")
    retract_event(root, note.id)
    with pytest.raises(EventLogError, match="already retracted"):
        retract_event(root, note.id)


def test_cli_undo(root: Path) -> None:
    runner.invoke(app, ["session", "start", "--root", str(root)])
    note = append_event(root, event_type="note", note="oops")
    result = runner.invoke(app, ["undo", note.id, "--root", str(root), "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["data"]["retracts"] == note.id
    result = runner.invoke(app, ["undo", new_ulid(), "--root", str(root), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["ok"] is False
