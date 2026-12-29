"""prep service: the session sheet and prep-screen data (story s5.1; prd w6).

a session sheet is a markdown briefing for the gm before a session: where the
party is, who is there, the open threads and their clocks, and the places the
open situations point at. it is derived — canon plus replayed state, never a
second source of truth — and saving it writes `sessions/NNN/plan.md`, the one
prep artifact the repository layout allows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from snorri.core.events import SessionInfo, active_session, all_events, session_numbers
from snorri.core.load import LoadedWorld, load_world
from snorri.core.replay import WorldState, replay
from snorri.core.schemas.entity import Attitude, Npc, Situation


class PrepError(Exception):
    """a prep operation was refused: no world, or no session to save a plan to."""


@dataclass(frozen=True)
class SheetLocation:
    """the party's current location, by id and name."""

    entity_id: str
    name: str


@dataclass(frozen=True)
class SheetPerson:
    """one npc at the party's location, with their attitude toward the party."""

    entity_id: str
    name: str
    attitude: str | None


@dataclass(frozen=True)
class SheetThread:
    """one open situation: its scale, clock position and the step that is next."""

    entity_id: str
    name: str
    scale: str
    status: str
    clock_position: int | None
    next_step: str | None


def _no_people() -> list[SheetPerson]:
    """an explicitly typed empty list; pyright cannot infer `default_factory=list` here."""
    return []


def _no_threads() -> list[SheetThread]:
    """an explicitly typed empty list; pyright cannot infer `default_factory=list` here."""
    return []


def _no_places() -> list[str]:
    """an explicitly typed empty list; pyright cannot infer `default_factory=list` here."""
    return []


def _no_warnings() -> list[str]:
    """an explicitly typed empty list; pyright cannot infer `default_factory=list` here."""
    return []


@dataclass(frozen=True)
class SessionSheet:
    """everything the prep screen shows before a session (prd w6)."""

    session: int | None
    day: int | None
    location: SheetLocation | None
    people: list[SheetPerson] = field(default_factory=_no_people)
    threads: list[SheetThread] = field(default_factory=_no_threads)
    #: location names the open situations' clues point at
    places: list[str] = field(default_factory=_no_places)
    warnings: list[str] = field(default_factory=_no_warnings)


def _attitude_value(attitude: Attitude | None) -> str | None:
    return None if attitude is None else attitude.value


def _open(situation: Situation, state: WorldState) -> bool:
    """a situation is open when it was never closed, or explicitly reopened."""
    status = state.status_of(situation.id)
    return status is None or status.status == "open"


def _next_step(situation: Situation, state: WorldState) -> str | None:
    """the clock step that happens next if nobody intervenes."""
    position = state.clock_position(situation.id) or 0
    if 0 <= position < len(situation.clock):
        return situation.clock[position]
    return None


def people_at(world: LoadedWorld, state: WorldState, location_id: str) -> list[SheetPerson]:
    """every canon npc whose replayed location is *location_id*, sorted by name."""
    people = [
        SheetPerson(
            entity_id=entity.id,
            name=entity.name,
            attitude=_attitude_value(state.attitude_of(entity.id)),
        )
        for entity in world.entities.values()
        if isinstance(entity, Npc)
        and entity.status.value == "canon"
        and (state.npc_location(entity.id) or entity.location) == location_id
    ]
    return sorted(people, key=lambda person: person.name.casefold())


def _sheet_location(world: LoadedWorld, state: WorldState) -> SheetLocation | None:
    if state.party_location is None:
        return None
    entity = world.entities.get(state.party_location)
    if entity is None:
        return SheetLocation(entity_id=state.party_location, name=state.party_location)
    return SheetLocation(entity_id=entity.id, name=entity.name)


def _clue_places(world: LoadedWorld, threads: list[Situation]) -> list[str]:
    """names of the places the open situations' clues were found at, deduplicated."""
    names: dict[str, None] = {}
    for situation in threads:
        for clue in situation.clues:
            entity = world.entities.get(clue.found_at)
            name = entity.name if entity is not None else clue.found_at
            names.setdefault(name, None)
    return sorted(names)


def build_session_sheet(root: Path) -> SessionSheet:
    """assemble the session sheet from canon and replayed state (prd w6)."""
    world, issues = load_world(root)
    if issues:
        raise PrepError(f"world has issues; run `snorri check` first ({len(issues)})")
    state = replay(world, all_events(root))
    warnings = _no_warnings()
    session_info: SessionInfo | None = active_session(root)
    numbers = session_numbers(root)
    session = session_info.number if session_info is not None else (numbers[-1] if numbers else None)
    day = session_info.day if session_info is not None else None
    if session_info is None and numbers:
        warnings.append(f"session {numbers[-1]:03d} is closed; start a new session before the next game")
    location = _sheet_location(world, state)
    if location is None:
        warnings.append("the party has visited nowhere yet; log a visit to anchor the sheet")
    open_situations = [
        entity
        for entity in world.entities.values()
        if isinstance(entity, Situation) and entity.status.value == "canon" and _open(entity, state)
    ]
    people = people_at(world, state, location.entity_id) if location is not None else _no_people()
    threads = [
        SheetThread(
            entity_id=situation.id,
            name=situation.name,
            scale=situation.scale,
            status="open",
            clock_position=state.clock_position(situation.id),
            next_step=_next_step(situation, state),
        )
        for situation in sorted(open_situations, key=lambda entity: entity.name.casefold())
    ]
    return SessionSheet(
        session=session,
        day=day,
        location=location,
        people=people,
        threads=threads,
        places=_clue_places(world, open_situations),
        warnings=warnings,
    )


def _render_now(sheet: SessionSheet) -> list[str]:
    lines: list[str] = []
    if sheet.session is not None:
        heading = f"session {sheet.session:03d}"
        if sheet.day is not None:
            heading += f", day {sheet.day}"
        lines.extend((heading, ""))
    if sheet.location is not None:
        lines.extend((f"## now: {sheet.location.name}", ""))
    else:
        lines.extend(("## now: the party has visited nowhere yet", ""))
    return lines


def _render_people(sheet: SessionSheet) -> list[str]:
    if not sheet.people:
        return []
    lines = ["## people here", ""]
    for person in sheet.people:
        attitude = f" — {person.attitude}" if person.attitude else ""
        lines.append(f"- {person.name}{attitude} (`{person.entity_id}`)")
    lines.append("")
    return lines


def _render_threads(sheet: SessionSheet) -> list[str]:
    lines = ["## open threads", ""]
    if not sheet.threads:
        lines.append("- (none open)")
    for thread in sheet.threads:
        position = "-" if thread.clock_position is None else str(thread.clock_position)
        lines.append(f"- [{thread.scale}] {thread.name} (`{thread.entity_id}`), clock {position}")
        if thread.next_step:
            lines.append(f"  - next: {thread.next_step}")
    lines.append("")
    return lines


def _render_rest(sheet: SessionSheet) -> list[str]:
    lines: list[str] = []
    if sheet.places:
        lines.extend(("## places to keep in mind", ""))
        lines.extend(f"- {place}" for place in sheet.places)
        lines.append("")
    if sheet.warnings:
        lines.extend(("## notes", ""))
        lines.extend(f"- {warning}" for warning in sheet.warnings)
        lines.append("")
    return lines


def render_sheet(sheet: SessionSheet) -> str:
    """the sheet as markdown: what the prep screen shows and plan.md holds."""
    lines = ["# session sheet", ""]
    lines.extend(_render_now(sheet))
    lines.extend(_render_people(sheet))
    lines.extend(_render_threads(sheet))
    lines.extend(_render_rest(sheet))
    return "\n".join(lines)


def save_plan(root: Path, sheet: SessionSheet) -> Path:
    """write the sheet to `sessions/NNN/plan.md` of the active (or latest) session."""
    numbers = session_numbers(root)
    if not numbers:
        raise PrepError("no session exists yet; run `session start` first")
    session = sheet.session if sheet.session is not None else numbers[-1]
    if session not in numbers:
        raise PrepError(f"session {session:03d} has no event log")
    path = root / "sessions" / f"{session:03d}" / "plan.md"
    path.write_text(render_sheet(sheet), encoding="utf-8")
    return path
