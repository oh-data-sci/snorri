"""the session event log (story s2.1; prd "events", "seq assignment").

each session is a numbered directory `sessions/NNN/` with one append-only
`events.jsonl`. the active session is the highest-numbered one without
`session_ended`. every append assigns `event_seq` by scanning the session
file, validates the event against its type contract, and fsyncs before
returning (invariant 9). damaged lines are reported with file and line
number and never skipped (invariant 10).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from snorri.core.schemas.events import Event, EventType, EventValidationError, validate_event_line
from snorri.core.schemas.seq import MAX_DAY, MAX_SESSION, SeqOverflowError, next_event_seq
from snorri.core.ulid import new_ulid

_EVENT_LOG = "events.jsonl"


class EventLogError(Exception):
    """a session or event-log operation failed."""


class NoActiveSessionError(EventLogError):
    """no session is open."""


class ActiveSessionError(EventLogError):
    """a session is already open; end it before starting another."""


class DamagedEventLogError(EventLogError):
    """a log line failed validation; it is reported, never skipped."""

    def __init__(self, path: Path, line_number: int, message: str) -> None:
        self.path = path
        self.line_number = line_number
        self.message = message
        super().__init__(f"{path}: line {line_number}: {message}")


@dataclass(frozen=True)
class SessionInfo:
    """an open or just-closed session: its number, current day and log path."""

    number: int
    day: int | None
    path: Path


def event_log_path(root: Path, session: int) -> Path:
    """the `events.jsonl` path of session *session* under *root*."""
    return root / "sessions" / f"{session:03d}" / _EVENT_LOG


def session_numbers(root: Path) -> list[int]:
    """session numbers that hold an event log, ascending."""
    sessions_dir = root / "sessions"
    if not sessions_dir.is_dir():
        return []
    numbers: list[int] = []
    for entry in sorted(sessions_dir.iterdir()):
        if (
            entry.is_dir()
            and entry.name.isdigit()
            and len(entry.name) == 3
            and (entry / _EVENT_LOG).is_file()
        ):
            numbers.append(int(entry.name))
    return numbers


def read_events(root: Path, session: int) -> list[Event]:
    """every event of one session, in file order; a damaged line is fatal."""
    path = event_log_path(root, session)
    if not path.is_file():
        raise EventLogError(f"session {session} has no event log ({path})")
    events: list[Event] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            events.append(validate_event_line(line))
        except EventValidationError as exc:
            raise DamagedEventLogError(path, number, str(exc)) from exc
    return events


def all_events(root: Path) -> list[Event]:
    """every event of every session, in `event_seq` order (the replay key)."""
    events: list[Event] = []
    for session in session_numbers(root):
        events.extend(read_events(root, session))
    events.sort(key=lambda event: event.event_seq)
    return events


def active_session(root: Path) -> SessionInfo | None:
    """the highest-numbered session without `session_ended`, or None."""
    for session in reversed(session_numbers(root)):
        events = read_events(root, session)
        if any(event.type is EventType.SESSION_ENDED for event in events):
            continue
        if not events:
            raise EventLogError(f"session {session} has an empty event log")
        highest = max(events, key=lambda event: event.event_seq)
        return SessionInfo(number=session, day=highest.day, path=event_log_path(root, session))
    return None


def start_session(root: Path, *, day: int = 1) -> SessionInfo:
    """open the next session number and write `session_started` on *day*."""
    if not 1 <= day <= MAX_DAY:
        raise EventLogError(f"day must be 1..{MAX_DAY}, got {day}")
    current = active_session(root)
    if current is not None:
        raise ActiveSessionError(f"session {current.number} is still active; run `snorri session end` first")
    numbers = session_numbers(root)
    number = max(numbers) + 1 if numbers else 1
    if number > MAX_SESSION:
        raise EventLogError(f"sessions are numbered up to {MAX_SESSION}")
    append_event(root, event_type=EventType.SESSION_STARTED, day=day, session=number)
    return SessionInfo(number=number, day=day, path=event_log_path(root, number))


def end_session(root: Path) -> SessionInfo:
    """close the active session with `session_ended` on its current day."""
    current = active_session(root)
    if current is None:
        raise NoActiveSessionError("no active session")
    if current.day is None:
        raise EventLogError(f"session {current.number} has no events")
    append_event(root, event_type=EventType.SESSION_ENDED, day=current.day, session=current.number)
    return SessionInfo(number=current.number, day=current.day, path=current.path)


def append_event(  # noqa: PLR0913  # the event writer takes the whole envelope
    root: Path,
    *,
    event_type: EventType | str,
    target: str | None = None,
    actors: list[str] | tuple[str, ...] = (),
    present: list[str] | tuple[str, ...] = (),
    data: BaseModel | dict[str, Any] | None = None,
    note: str = "",
    world_time: str = "",
    day: int | None = None,
    session: int | None = None,
) -> Event:
    """append one validated event to a session log and fsync it (invariant 9).

    the session defaults to the active one; the day defaults to the session's
    current day (the day of its most recent event). `event_seq` is derived by
    scanning the session file — nothing is stored separately.
    """
    if session is None:
        current = active_session(root)
        if current is None:
            raise NoActiveSessionError("no active session; run `snorri session start` first")
        session = current.number
    path = event_log_path(root, session)
    if path.is_file():
        events = read_events(root, session)
    else:
        if day is None:
            raise EventLogError(f"session {session} has no events to take a day from")
        events = []
        path.parent.mkdir(parents=True, exist_ok=True)
    if day is None:
        if not events:
            raise EventLogError(f"session {session} has no events to take a day from")
        day = max(events, key=lambda event: event.event_seq).day
    seq = next_event_seq([event.event_seq for event in events], session, day)
    payload: dict[str, Any] = {
        "id": new_ulid(),
        "event_seq": seq,
        "session": session,
        "day": day,
        "ts": datetime.now(UTC),
        "world_time": world_time,
        "type": event_type,
        "actors": list(actors),
        "target": target,
        "data": data.model_dump(exclude_defaults=True) if isinstance(data, BaseModel) else (data or {}),
        "present": list(present),
        "note": note,
    }
    event = validate_event_line(payload)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event.to_line()) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    return event


def retract_event(root: Path, event_id: str, *, day: int | None = None) -> Event:
    """append a `retracted` event naming *event_id* to the target's session.

    retraction is permanent (prd "events"): a retraction cannot itself be
    retracted, an already-retracted event is refused, and a correction is
    always a new event. the retraction is dated with *day* (default: the
    target session's current day), so file order and `event_seq` order agree.
    """
    target: Event | None = None
    retracted: set[str] = set()
    for session in session_numbers(root):
        for event in read_events(root, session):
            if event.type is EventType.RETRACTED:
                retracted.add(event.data.retracts[0])  # type: ignore[union-attr]
            if target is None and event.id == event_id:
                target = event
    if target is None:
        raise EventLogError(f"no event with id {event_id}")
    if target.type is EventType.RETRACTED:
        raise EventLogError("a retraction cannot itself be retracted")
    if event_id in retracted:
        raise EventLogError(f"event {event_id} is already retracted")
    return append_event(
        root,
        event_type=EventType.RETRACTED,
        data={"retracts": [event_id]},
        day=day,
        session=target.session,
    )


__all__ = [
    "ActiveSessionError",
    "DamagedEventLogError",
    "EventLogError",
    "NoActiveSessionError",
    "SeqOverflowError",
    "SessionInfo",
    "active_session",
    "all_events",
    "append_event",
    "end_session",
    "event_log_path",
    "read_events",
    "retract_event",
    "session_numbers",
    "start_session",
]
