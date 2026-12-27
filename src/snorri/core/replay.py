"""state replay (story s2.3; prd "current state"; arch d2).

replay is pure and deterministic: canon entities plus the event list in, a
`WorldState` out. it runs in two passes — first collect the set of retracted
event ids, then fold the remaining events in `event_seq` order — so a
retraction may postdate its target and file order never matters.

replayed values are never written back to frontmatter (invariant 4); the
baselines here come from canon, the events fold on top.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

from snorri.core.load import LoadedWorld
from snorri.core.schemas.entity import Attitude, Item, Npc
from snorri.core.schemas.events import Event, EventType

type SituationStatusValue = Literal["open", "resolved", "abandoned"]


@dataclass(frozen=True)
class SituationStatus:
    """the replayed status of a situation."""

    status: SituationStatusValue
    resolution: str | None = None


@dataclass
class NpcAttitude:
    """one npc's attitude: baseline, party value and per-pc values.

    resolution (prd "current state"): a pc's own latest value wins, then the
    party's latest, then the npc's baseline.
    """

    baseline: Attitude | None = None
    party: Attitude | None = None
    per_pc: dict[str, Attitude] = field(default_factory=lambda: {})

    def resolve(self, pc: str | None = None) -> Attitude | None:
        if pc is not None and pc in self.per_pc:
            return self.per_pc[pc]
        if self.party is not None:
            return self.party
        return self.baseline


@dataclass
class WorldState:
    """the current state: canon baselines plus every replayed event."""

    attitudes: dict[str, NpcAttitude] = field(default_factory=lambda: {})
    #: fact id -> who knows it (`known_by` plus `learned` events)
    knowledge: dict[str, set[str]] = field(default_factory=lambda: {})
    #: item id -> current holder (None: nobody holds it)
    holders: dict[str, str | None] = field(default_factory=lambda: {})
    #: item id -> where it was dropped (None: not dropped / taken again)
    item_locations: dict[str, str | None] = field(default_factory=lambda: {})
    #: npc id -> current location
    npc_locations: dict[str, str] = field(default_factory=lambda: {})
    #: situation id -> latest clock position
    clocks: dict[str, int] = field(default_factory=lambda: {})
    #: situation id -> latest status
    statuses: dict[str, SituationStatus] = field(default_factory=lambda: {})
    #: the location of the most recent `visited` event
    party_location: str | None = None

    def attitude_of(self, npc_id: str, pc: str | None = None) -> Attitude | None:
        """the npc's attitude toward the party, or toward one pc."""
        attitude = self.attitudes.get(npc_id)
        return attitude.resolve(pc) if attitude is not None else None

    def knows(self, fact_id: str, who: str) -> bool:
        """whether *who* (a pc or npc id) knows the fact."""
        return who in self.knowledge.get(fact_id, set())

    def holder_of(self, item_id: str) -> str | None:
        """the item's current holder, or None if nobody holds it."""
        return self.holders.get(item_id)

    def item_location_of(self, item_id: str) -> str | None:
        """where the item was last dropped, if anywhere."""
        return self.item_locations.get(item_id)

    def npc_location(self, npc_id: str) -> str | None:
        """the npc's current location."""
        return self.npc_locations.get(npc_id)

    def clock_position(self, situation_id: str) -> int | None:
        """the situation's latest clock position, or None if never advanced."""
        return self.clocks.get(situation_id)

    def status_of(self, situation_id: str) -> SituationStatus | None:
        """the situation's latest status, or None if never set."""
        return self.statuses.get(situation_id)


def _baselines(world: LoadedWorld, state: WorldState) -> None:
    """seed the state from canon: npc attitudes and locations, item holders, facts."""
    for entity in world.entities.values():
        if isinstance(entity, Npc):
            state.attitudes[entity.id] = NpcAttitude(baseline=entity.attitude)
            if entity.location is not None:
                state.npc_locations[entity.id] = entity.location
        elif isinstance(entity, Item):
            state.holders[entity.id] = entity.holder
        for fact in entity.facts:
            if fact.known_by:
                state.knowledge.setdefault(fact.id, set()).update(fact.known_by)


def _apply(state: WorldState, event: Event) -> None:  # noqa: PLR0912  # a linear per-type dispatcher
    """fold one event into the state; events with no state effect are ignored."""
    data: Any = event.data
    match event.type:
        case EventType.VISITED:
            if event.target is not None:
                state.party_location = event.target
        case EventType.ATTITUDE_CHANGED:
            if event.target is not None:
                entry = state.attitudes.setdefault(event.target, NpcAttitude())
                pcs: list[str] = data.pcs
                if pcs:
                    for pc in pcs:
                        entry.per_pc[pc] = data.to
                else:
                    entry.party = data.to
        case EventType.LEARNED:
            if event.target is not None:
                state.knowledge.setdefault(event.target, set()).update(event.actors)
        case EventType.TOOK:
            if event.target is not None:
                state.holders[event.target] = event.actors[0] if event.actors else None
                state.item_locations[event.target] = None
        case EventType.GAVE:
            if event.target is not None:
                state.holders[event.target] = data.to
                state.item_locations[event.target] = None
        case EventType.DROPPED:
            if event.target is not None:
                state.holders[event.target] = None
                if data.at is not None:
                    state.item_locations[event.target] = data.at
        case EventType.NPC_MOVED:
            if event.target is not None:
                state.npc_locations[event.target] = data.to
        case EventType.CLOCK_ADVANCED:
            if event.target is not None:
                state.clocks[event.target] = data.position
        case EventType.SITUATION_STATUS:
            if event.target is not None:
                state.statuses[event.target] = SituationStatus(status=data.status, resolution=data.resolution)
        case _:  # session, met, interaction, state_changed, note: log only
            return


def replay(world: LoadedWorld, events: Iterable[Event]) -> WorldState:
    """replay *events* on top of the canon *world*; two passes, `event_seq` order."""
    state = WorldState()
    _baselines(world, state)
    event_list = list(events)
    # pass 1: the set of retracted event ids
    retracted = {event.data.retracts[0] for event in event_list if event.type is EventType.RETRACTED}
    # pass 2: fold the rest in event_seq order (the only sort key replay uses)
    for event in sorted(
        (event for event in event_list if event.id not in retracted),
        key=lambda event: event.event_seq,
    ):
        _apply(state, event)
    return state
