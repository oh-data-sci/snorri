"""lookup service: `snorri find` and `snorri show` (story s2.5; prd "command line").

find searches the disposable fts index over canon and retired entities —
retired excluded by default (prd "draft semantics") — and show resolves a
loose reference and pairs the entity with its replayed state slice. lookups
never refuse a world with issues: reads stay available while `snorri check`
reports the damage.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from snorri.core.events import all_events
from snorri.core.load import LoadedWorld, load_world
from snorri.core.replay import WorldState, replay
from snorri.core.resolve import resolve_reference
from snorri.core.roles import GM, Role, RoleError, parse_role
from snorri.core.roles import read as role_read
from snorri.core.schemas.entity import Attitude, Item, Npc, Situation
from snorri.core.search import SearchHit, SearchIndex


@dataclass(frozen=True)
class EntityView:
    """one entity as `show` presents it: frontmatter, prose body and state slice."""

    entity_id: str
    type: str
    name: str
    aliases: list[str]
    tags: list[str]
    status: str
    links: list[dict[str, str]]
    facts: list[dict[str, Any]]
    body: str
    state: dict[str, object]


def _attitude_dict(attitude: Attitude | None) -> str | None:
    return None if attitude is None else attitude.value


def _state_slice(world: LoadedWorld, state: WorldState, entity_id: str) -> dict[str, object]:
    """the replayed facts worth showing for this entity, by type."""
    entity = world.entities[entity_id]
    if isinstance(entity, Npc):
        entry = state.attitudes.get(entity_id)
        per_pc: dict[str, str] = {}
        if entry is not None:
            per_pc = {pc: value.value for pc, value in entry.per_pc.items()}
        attitude = {
            "baseline": _attitude_dict(entry.baseline) if entry else _attitude_dict(entity.attitude),
            "party": _attitude_dict(entry.party) if entry else None,
            "per_pc": per_pc,
        }
        location = state.npc_location(entity_id) or entity.location
        return {"attitude": attitude, "location": location}
    if isinstance(entity, Item):
        return {
            "holder": state.holder_of(entity_id),
            "dropped_at": state.item_location_of(entity_id),
        }
    if isinstance(entity, Situation):
        status = state.status_of(entity_id)
        return {
            "clock_position": state.clock_position(entity_id),
            "status": None if status is None else {"status": status.status, "resolution": status.resolution},
        }
    if entity_id.startswith("location."):
        return {"party_here": state.party_location == entity_id}
    return {}


def find_entities(
    root: Path,
    query: str,
    *,
    limit: int = 10,
    include_retired: bool = False,
) -> list[SearchHit]:
    """ranked search over the fts index; retired entities are excluded by default."""
    world, _issues = load_world(root)
    with SearchIndex.open(root) as index:
        index.sync(world)
        # over-fetch so the retired filter cannot starve the limit
        hits = index.search(query, limit=limit * 3)
    if include_retired:
        return hits[:limit]
    return [hit for hit in hits if world.entities[hit.id].status.value == "canon"][:limit]


def show_entity(
    root: Path,
    query: str,
    *,
    include_retired: bool = False,
    role: Role = GM,
) -> EntityView:
    """resolve a loose reference and pair the entity with its replayed state.

    every read goes through the role-aware gate in `core/roles.py`
    (invariant 9): the default gm role sees the whole ledger; an npc or pc
    role sees only the facts its character knows and the public state keys.
    """
    world, _issues = load_world(root)
    entity_id = resolve_reference(world, query, ("any",), root=root, include_retired=include_retired)
    entity = world.entities[entity_id]
    state = replay(world, all_events(root))
    view = role_read(
        role,
        facts=entity.facts,
        knowledge=state.knowledge,
        state=_state_slice(world, state, entity_id),
    )
    return EntityView(
        entity_id=entity_id,
        type=entity_id.split(".", 1)[0],
        name=entity.name,
        aliases=list(entity.aliases),
        tags=list(entity.tags),
        status=entity.status.value,
        links=[{"relation": link.relation, "target": link.target} for link in entity.links],
        facts=view.facts,
        body=world.bodies.get(entity_id, ""),
        state=view.state,
    )


def resolve_role(root: Path, text: str) -> Role:
    """parse a role string and check an npc or pc role names a real entity.

    the role is given when the server starts, so a typo fails fast here
    instead of silently reading a hollow world.
    """
    role = parse_role(text)
    if role.is_gm:
        return role
    world, _issues = load_world(root)
    entity = world.entities.get(role.id or "")
    if entity is None or not entity.id.startswith(f"{role.kind}."):
        raise RoleError(f"role {text!r} names no {role.kind} in this world")
    return role
