"""entity lifecycle operations: create, edit, retire, link (story s1.3; w1).

these are gm edits to canon files, not events (arch §3.2): they write
`world/` directly, keep ids immutable (invariant 7) and preserve the prose
body and unknown frontmatter on every rewrite.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from pydantic import ValidationError

from snorri.core.frontmatter import dumps_document, read_document, write_document
from snorri.core.load import LoadedWorld, load_world
from snorri.core.schemas.entity import EntityBase, entity_model_for, parse_entity_frontmatter, slugify

#: where each entity type lives under world/ (pcs share world/npcs/).
DIR_FOR_TYPE: dict[str, str] = {
    "location": "locations",
    "npc": "npcs",
    "pc": "npcs",
    "culture": "cultures",
    "faction": "factions",
    "item": "items",
    "history": "history",
    "situation": "situations",
}


class LifecycleError(Exception):
    """a lifecycle operation was refused."""


def _describe(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()]
    return "; ".join(parts)


def _require_source(world: LoadedWorld, entity_id: str) -> Path:
    if entity_id not in world.sources:
        raise LifecycleError(f"{entity_id} not found")
    return world.sources[entity_id]


def create_entity(root: Path, type_name: str, name: str, **fields: Any) -> Path:
    """write a new canon entity file; return its path."""
    model = entity_model_for(type_name)
    if model is None:
        raise LifecycleError(f"unknown entity type: {type_name!r}")
    slug = slugify(name)
    if not slug:
        raise LifecycleError(f"name {name!r} yields an empty id slug")
    entity_id = f"{type_name}.{slug}"
    path = root / "world" / DIR_FOR_TYPE[type_name] / f"{slug}.md"
    if path.exists():
        raise LifecycleError(f"{entity_id} already exists at {path.relative_to(root)}")
    data: dict[str, Any] = {"id": entity_id, "type": type_name, "name": name, "status": "canon", **fields}
    try:
        entity = model.model_validate(data)
    except ValidationError as exc:
        raise LifecycleError(f"invalid {type_name}: {_describe(exc)}") from exc
    front = entity.model_dump(mode="json", exclude_none=True)
    write_document(path, dumps_document(front, ""))
    return path


def _rewrite(root: Path, entity_id: str, updates: Mapping[str, Any]) -> EntityBase:
    world, _issues = load_world(root)
    path = _require_source(world, entity_id)
    front, body = read_document(path)
    for key, value in updates.items():
        if key == "id":
            continue
        front[key] = value
    try:
        entity, _extras = parse_entity_frontmatter(front)
    except ValidationError as exc:
        raise LifecycleError(f"invalid update for {entity_id}: {_describe(exc)}") from exc
    write_document(path, dumps_document(front, body))
    return entity


def edit_entity(root: Path, entity_id: str, updates: Mapping[str, Any]) -> EntityBase:
    """update frontmatter fields of an entity; the prose body is preserved."""
    if "id" in updates and updates["id"] != entity_id:
        raise LifecycleError("entity ids never change")
    return _rewrite(root, entity_id, updates)


def retire_entity(root: Path, entity_id: str) -> EntityBase:
    """set an entity's status to retired."""
    return _rewrite(root, entity_id, {"status": "retired"})


def link_entity(root: Path, entity_id: str, relation: str, target_id: str) -> EntityBase:
    """append a link from *entity_id* to *target_id*; the target must exist."""
    world, _issues = load_world(root)
    _require_source(world, entity_id)
    if target_id not in world.entities:
        raise LifecycleError(f"link target {target_id} not found")
    path = world.sources[entity_id]
    front, body = read_document(path)
    raw_links = front.get("links", [])
    if not isinstance(raw_links, list):
        raise LifecycleError(f"{entity_id}: links must be a list")
    links = cast(list[dict[str, str]], raw_links)
    front["links"] = [*links, {"relation": relation, "target": target_id}]
    try:
        entity, _extras = parse_entity_frontmatter(front)
    except ValidationError as exc:
        raise LifecycleError(f"invalid link on {entity_id}: {_describe(exc)}") from exc
    write_document(path, dumps_document(front, body))
    return entity
