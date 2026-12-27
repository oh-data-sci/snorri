"""per-type event models (prd "event schemas" is authoritative).

every event has `event_seq`, `id` (a ulid), `ts`, `session`, `day`,
`world_time`, `type`, `actors`, `target`, `data`, `present` and `note`.
`data`, `target` and `present` are typed per event type; unknown `data`
fields are a schema error. damaged lines are reported with their position
and never skipped silently.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from snorri.core.schemas.entity import SLUG, AnyEntityId, Attitude, KnownById, LocationId, NpcId, PcId
from snorri.core.schemas.seq import MAX_DAY, MAX_SESSION, SeqVersionError, seq_parts
from snorri.core.ulid import ULID_PATTERN

type EventId = Annotated[str, Field(pattern=ULID_PATTERN)]
type AnyTargetId = Annotated[
    str, Field(pattern=rf"^(?:location|npc|pc|culture|faction|item|history|situation|fact)\.{SLUG}$")
]


class EventType(StrEnum):
    """the sixteen event types (prd "event schemas")."""

    SESSION_STARTED = "session_started"
    SESSION_ENDED = "session_ended"
    VISITED = "visited"
    MET = "met"
    INTERACTION = "interaction"
    ATTITUDE_CHANGED = "attitude_changed"
    LEARNED = "learned"
    TOOK = "took"
    GAVE = "gave"
    DROPPED = "dropped"
    NPC_MOVED = "npc_moved"
    STATE_CHANGED = "state_changed"
    CLOCK_ADVANCED = "clock_advanced"
    SITUATION_STATUS = "situation_status"
    NOTE = "note"
    RETRACTED = "retracted"


class EventValidationError(Exception):
    """a log line failed schema validation."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoData(_Strict):
    """event types that carry no `data` payload."""


class MetData(_Strict):
    """data for met: an optional summary."""

    summary: str | None = None


class InteractionData(_Strict):
    """data for interaction: a required summary."""

    summary: str = Field(min_length=1)


class AttitudeChangedData(_Strict):
    """data for attitude_changed: the new attitude, optionally per pc."""

    to: Attitude
    pcs: list[PcId] = Field(default_factory=list)


class GaveData(_Strict):
    """data for gave: who received the item."""

    to: PcId | NpcId


class DroppedData(_Strict):
    """data for dropped: where, if known."""

    at: LocationId | None = None


class NpcMovedData(_Strict):
    """data for npc_moved: the destination."""

    to: LocationId


class StateChangedData(_Strict):
    """data for state_changed: what changed."""

    change: str = Field(min_length=1)


class ClockAdvancedData(_Strict):
    """data for clock_advanced: the new clock position, 1-based."""

    position: int = Field(ge=1)


class SituationStatusData(_Strict):
    """data for situation_status: open, resolved or abandoned."""

    status: Literal["open", "resolved", "abandoned"]
    resolution: str | None = None

    @model_validator(mode="after")
    def _resolved_needs_resolution(self) -> SituationStatusData:
        if self.status == "resolved" and not self.resolution:
            raise ValueError("resolution is required when status is resolved")
        return self


class RetractedData(_Strict):
    """data for retracted: the single event being retracted."""

    retracts: list[EventId] = Field(min_length=1, max_length=1)


@dataclass(frozen=True)
class EventSpec:
    """the target and data contract of one event type."""

    target: str  # "required" | "optional" | "forbidden"
    target_kind: str | None  # key into _TARGET_PATTERNS
    data_model: type[BaseModel]


_TARGET_PATTERNS: dict[str, re.Pattern[str]] = {
    kind: re.compile(rf"^(?:{prefix})\.{SLUG}$")
    for kind, prefix in {
        "location": "location",
        "npc": "npc",
        "npc_or_location": "npc|location",
        "fact": "fact",
        "item": "item",
        "situation": "situation",
        "any": "location|npc|pc|culture|faction|item|history|situation",
        "pc_or_npc": "npc|pc",
    }.items()
}

SPECS: dict[EventType, EventSpec] = {
    EventType.SESSION_STARTED: EventSpec("forbidden", None, NoData),
    EventType.SESSION_ENDED: EventSpec("forbidden", None, NoData),
    EventType.VISITED: EventSpec("required", "location", NoData),
    EventType.MET: EventSpec("required", "npc", MetData),
    EventType.INTERACTION: EventSpec("required", "npc_or_location", InteractionData),
    EventType.ATTITUDE_CHANGED: EventSpec("required", "npc", AttitudeChangedData),
    EventType.LEARNED: EventSpec("required", "fact", NoData),
    EventType.TOOK: EventSpec("required", "item", NoData),
    EventType.GAVE: EventSpec("required", "item", GaveData),
    EventType.DROPPED: EventSpec("required", "item", DroppedData),
    EventType.NPC_MOVED: EventSpec("required", "npc", NpcMovedData),
    EventType.STATE_CHANGED: EventSpec("optional", "any", StateChangedData),
    EventType.CLOCK_ADVANCED: EventSpec("required", "situation", ClockAdvancedData),
    EventType.SITUATION_STATUS: EventSpec("required", "situation", SituationStatusData),
    EventType.NOTE: EventSpec("optional", "any", NoData),
    EventType.RETRACTED: EventSpec("forbidden", None, RetractedData),
}


class Event(_Strict):
    """one line of `events.jsonl`, fully validated."""

    id: EventId
    event_seq: int
    session: int = Field(ge=1, le=MAX_SESSION)
    day: int = Field(ge=1, le=MAX_DAY)
    ts: datetime
    world_time: str = ""
    type: EventType
    actors: list[AnyEntityId] = Field(default_factory=list)
    target: AnyTargetId | None = None
    data: Any = None  # the validated, typed data model for this event type
    present: list[KnownById] = Field(default_factory=list)
    note: str = ""

    def to_line(self) -> dict[str, Any]:
        """the json dict for this event, ready for `events.jsonl`."""
        return {
            "id": self.id,
            "event_seq": self.event_seq,
            "session": self.session,
            "day": self.day,
            "ts": _format_ts(self.ts),
            "world_time": self.world_time,
            "type": self.type.value,
            "actors": list(self.actors),
            "target": self.target,
            "data": self.data.model_dump(exclude_defaults=True),
            "present": list(self.present),
            "note": self.note,
        }


def _format_ts(ts: datetime) -> str:
    text = ts.isoformat()
    return text.replace("+00:00", "Z") if text.endswith("+00:00") else text


def _describe_envelope(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()]
    return "; ".join(parts)


def _describe_data(exc: ValidationError) -> str:
    errors = exc.errors()
    extras = [str(err["loc"][-1]) for err in errors if err["type"] == "extra_forbidden"]
    if extras:
        return "unknown data field(s): " + ", ".join(extras)
    first = errors[0]
    loc = ".".join(str(part) for part in first["loc"])
    return f"invalid data at {loc}: {first.get('msg', exc)}"


def _check_target(type_name: str, spec: EventSpec, target: str | None) -> None:
    if spec.target == "forbidden":
        if target is not None:
            raise EventValidationError(f"{type_name}: target is not allowed (got {target!r})")
        return
    if spec.target == "required" and target is None:
        raise EventValidationError(f"{type_name}: target is required")
    if target is not None and spec.target_kind is not None:
        pattern = _TARGET_PATTERNS[spec.target_kind]
        if pattern.fullmatch(target) is None:
            raise EventValidationError(f"{type_name}: target must match {spec.target_kind}, got {target!r}")


def validate_event_line(raw: dict[str, Any] | str) -> Event:
    """validate one event (dict or json text) against its type's contract."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise EventValidationError(f"malformed json: {exc}") from exc
    if not isinstance(raw, dict):
        raise EventValidationError("event must be a json object")

    type_name = raw.get("type")
    if not isinstance(type_name, str):
        raise EventValidationError(f"unknown event type: {type_name!r}")
    try:
        event_type = EventType(type_name)
    except ValueError:
        raise EventValidationError(f"unknown event type: {type_name!r}") from None
    spec = SPECS[event_type]

    envelope = {key: value for key, value in raw.items() if key != "data"}
    try:
        event = Event.model_validate(envelope)
    except ValidationError as exc:
        raise EventValidationError(_describe_envelope(exc)) from exc

    try:
        _, seq_session, seq_day, _ = seq_parts(event.event_seq)
    except SeqVersionError as exc:
        raise EventValidationError(str(exc)) from exc
    if seq_session != event.session or seq_day != event.day:
        raise EventValidationError(
            f"event_seq {event.event_seq} does not match session {event.session} day {event.day}"
        )

    _check_target(type_name, spec, event.target)

    data_raw = raw.get("data", {})
    if not isinstance(data_raw, dict):
        raise EventValidationError("data must be a json object")
    try:
        data = spec.data_model.model_validate(data_raw)
    except ValidationError as exc:
        raise EventValidationError(_describe_data(exc)) from exc

    event.data = data
    return event


def validate_event_lines(text: str) -> list[Event]:
    """validate a whole `events.jsonl`; a damaged line is reported with its number."""
    events: list[Event] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            events.append(validate_event_line(line))
        except EventValidationError as exc:
            raise EventValidationError(f"line {number}: {exc}") from exc
    return events
