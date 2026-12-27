"""play service: the `update <aspect>` dialect (story s2.2; prd draft 0.4).

one `snorri update <aspect>` writes exactly one event. this module owns the
dialect's semantics: reference resolution, the owner custody forms, the
party-actor default (all canon pcs when no `--with` is given — a pc-free world
logs no actors, design principle 7) and the log-time guards: a unique item
cannot be taken while someone holds it (invariant 8), and clocks move forward
or not at all. the cli only parses options and shows output.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from snorri.core.events import Event, all_events, append_event
from snorri.core.load import LoadedWorld, load_world
from snorri.core.replay import WorldState, replay
from snorri.core.resolve import resolve_fact, resolve_reference
from snorri.core.schemas.entity import EntityStatus, Item, Pc
from snorri.core.schemas.events import EventType


class PlayError(Exception):
    """a log-time refusal: custody form, guard or invalid aspect."""


@dataclass(frozen=True)
class Common:
    """options every update understands."""

    day: int | None = None
    world_time: str = ""
    present: tuple[str, ...] = ()
    note: str = ""


@dataclass(frozen=True)
class _Written:
    """what one aspect resolved to, ready to append."""

    event_type: EventType
    target: str | None
    actors: tuple[str, ...]
    data: dict[str, Any]
    note: str = ""


type StateProvider = Callable[[], WorldState]
type Handler = Callable[[LoadedWorld, Path, dict[str, Any], StateProvider], _Written]


def _ref(world: LoadedWorld, root: Path, query: str, kinds: tuple[str, ...]) -> str:
    return resolve_reference(world, query, kinds, root=root)


def _refs(
    world: LoadedWorld, root: Path, queries: tuple[str, ...], kinds: tuple[str, ...]
) -> tuple[str, ...]:
    return tuple(_ref(world, root, query, kinds) for query in queries)


def _party(world: LoadedWorld, with_pcs: tuple[str, ...]) -> tuple[str, ...]:
    """the actors of an observation event: the named pcs, or every canon pc."""
    if with_pcs:
        return with_pcs
    return tuple(
        sorted(
            entity_id
            for entity_id, entity in world.entities.items()
            if isinstance(entity, Pc) and entity.status is EntityStatus.CANON
        )
    )


def _visit(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    location = _ref(world, root, refs["location"], ("location",))
    with_pcs = _refs(world, root, refs.get("with", ()), ("pc",))
    return _Written(EventType.VISITED, location, _party(world, with_pcs), {})


def _meet(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    npc = _ref(world, root, refs["npc"], ("npc",))
    with_pcs = _refs(world, root, refs.get("with", ()), ("pc",))
    summary = refs.get("summary")
    data = {"summary": summary} if summary else {}
    return _Written(EventType.MET, npc, _party(world, with_pcs), data)


def _interact(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    entity = _ref(world, root, refs["entity"], ("npc", "location"))
    summary = refs.get("summary")
    if not summary:
        raise PlayError("interact needs --summary")
    with_pcs = _refs(world, root, refs.get("with", ()), ("pc",))
    return _Written(EventType.INTERACTION, entity, _party(world, with_pcs), {"summary": summary})


def _attitude(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    npc = _ref(world, root, refs["npc"], ("npc",))
    toward = refs["toward"]
    pcs: tuple[str, ...] = () if toward == "party" else _refs(world, root, (toward,), ("pc",))
    return _Written(
        EventType.ATTITUDE_CHANGED,
        npc,
        (),
        {"to": refs["to"], "pcs": list(pcs)},
        note=str(refs.get("why") or ""),
    )


def _knowledge(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    pcs = _refs(world, root, refs.get("pcs", ()), ("pc",))
    if not pcs:
        raise PlayError("knowledge needs --pc")
    fact = resolve_fact(world, refs["fact"], root=root)
    return _Written(EventType.LEARNED, fact, pcs, {})


def _owner(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    """the custody forms: --to (took), --from --to (gave), --from (dropped)."""
    item = _ref(world, root, refs["item"], ("item",))
    from_ref: str | None = refs.get("from")
    to_ref: str | None = refs.get("to")
    if from_ref and to_ref:
        giver = _ref(world, root, from_ref, ("pc",))
        receiver = _ref(world, root, to_ref, ("pc", "npc"))
        if giver == receiver:
            raise PlayError("--from and --to name the same entity; an item cannot be given to its holder")
        return _Written(EventType.GAVE, item, (giver,), {"to": receiver})
    if from_ref:
        actor = _ref(world, root, from_ref, ("pc",))
        data: dict[str, Any] = {}
        if refs.get("at"):
            data["at"] = _ref(world, root, refs["at"], ("location",))
        return _Written(EventType.DROPPED, item, (actor,), data)
    if to_ref:
        actor = _ref(world, root, to_ref, ("pc",))
        entity = world.entities[item]
        holder = state().holder_of(item)
        if isinstance(entity, Item) and entity.unique and holder is not None:
            raise PlayError(f"{item} is unique and {holder} holds it")
        return _Written(EventType.TOOK, item, (actor,), {})
    raise PlayError("the owner aspect needs --to (took), --from --to (gave) or --from (dropped)")


def _position(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    npc = _ref(world, root, refs["npc"], ("npc",))
    to = _ref(world, root, refs["to"], ("location",))
    return _Written(EventType.NPC_MOVED, npc, (), {"to": to})


def _state(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    entity = _ref(world, root, refs["entity"], ("any",))
    text = refs.get("text")
    if not text:
        raise PlayError("state needs --text")
    return _Written(EventType.STATE_CHANGED, entity, (), {"change": text})


def _clock(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    situation = _ref(world, root, refs["situation"], ("situation",))
    position = int(refs["to"])
    current = state().clock_position(situation)
    if current is not None and position < current:
        raise PlayError(
            f"situation {situation} is already at clock position {current}; clocks move forward or not at all"
        )
    return _Written(EventType.CLOCK_ADVANCED, situation, (), {"position": position})


def _status(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    situation = _ref(world, root, refs["situation"], ("situation",))
    status = str(refs["set"])
    resolution = refs.get("resolution")
    if status == "resolved" and not resolution:
        raise PlayError("--resolution is required when the status is resolved")
    data: dict[str, Any] = {"status": status}
    if resolution:
        data["resolution"] = resolution
    return _Written(EventType.SITUATION_STATUS, situation, (), data)


def _note(world: LoadedWorld, root: Path, refs: dict[str, Any], state: StateProvider) -> _Written:
    text = refs.get("text")
    if not text:
        raise PlayError("note needs --text")
    about = refs.get("about")
    target = _ref(world, root, about, ("any",)) if about else None
    return _Written(EventType.NOTE, target, (), {}, note=str(text))


_HANDLERS: dict[str, Handler] = {
    "visit": _visit,
    "meet": _meet,
    "interact": _interact,
    "attitude": _attitude,
    "knowledge": _knowledge,
    "owner": _owner,
    "position": _position,
    "state": _state,
    "clock": _clock,
    "status": _status,
    "note": _note,
}


def record_update(root: Path, aspect: str, refs: dict[str, Any], common: Common) -> Event:
    """resolve, guard and append the event one `snorri update <aspect>` writes."""
    world, issues = load_world(root)
    if issues:
        raise PlayError(f"world has issues; run `snorri check` first ({len(issues)})")
    handler = _HANDLERS.get(aspect)
    if handler is None:
        raise PlayError(f"unknown aspect {aspect!r}; run `snorri update --help` for the vocabulary")
    present = _refs(world, root, common.present, ("pc", "npc"))

    cache: WorldState | None = None

    def state() -> WorldState:
        nonlocal cache
        if cache is None:
            cache = replay(world, all_events(root))
        return cache

    written = handler(world, root, refs, state)
    return append_event(
        root,
        event_type=written.event_type,
        target=written.target,
        actors=list(written.actors),
        present=list(present),
        data=written.data,
        note=written.note or common.note,
        world_time=common.world_time,
        day=common.day,
    )
