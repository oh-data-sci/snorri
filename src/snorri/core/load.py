"""load a world repository from disk (story s1.3; arch §4.3).

files are the truth: the loader reads `world/`, `snorri.toml` and `style.md`
and never writes. problems are collected as `Issue` values naming file, entity
and rule — a damaged file is reported, never skipped silently (invariant 10).
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from snorri.core.frontmatter import FrontmatterError, read_document
from snorri.core.schemas.entity import EntityBase, entity_model_for, parse_entity_frontmatter

#: directories under world/ that hold entity files. `tables/` holds raw
#: improvisation material, not entities. pcs live in world/npcs/ as
#: `type: pc` (the repository layout has no separate pcs directory).
WORLD_TYPE_DIRS: tuple[str, ...] = (
    "locations",
    "npcs",
    "cultures",
    "factions",
    "items",
    "history",
    "situations",
)


@dataclass(frozen=True)
class Issue:
    """one problem found while loading or validating a world."""

    rule: str
    path: Path | None
    entity_id: str | None
    message: str

    def format(self) -> str:
        where = str(self.path) if self.path is not None else "<world>"
        who = f" ({self.entity_id})" if self.entity_id else ""
        return f"{self.rule}: {where}{who}: {self.message}"


@dataclass
class LoadedWorld:
    """everything the loader found: entities, sources, prose, extras and config."""

    root: Path
    entities: dict[str, EntityBase]
    sources: dict[str, Path]
    bodies: dict[str, str]
    extras: dict[str, dict[str, Any]]
    config: dict[str, Any]
    style: str | None
    session_dirs: list[Path]


def _describe(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()]
    return "; ".join(parts)


def load_world(root: Path) -> tuple[LoadedWorld, list[Issue]]:
    """read the world at *root*; return what loaded plus every issue found."""
    root = root.resolve()
    issues: list[Issue] = []
    world = LoadedWorld(
        root=root,
        entities={},
        sources={},
        bodies={},
        extras={},
        config={},
        style=None,
        session_dirs=[],
    )

    # config
    config_path = root / "snorri.toml"
    if not config_path.exists():
        issues.append(Issue("config", config_path, None, "no snorri.toml: not a snorri world?"))
    else:
        try:
            with config_path.open("rb") as handle:
                world.config = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            issues.append(Issue("config", config_path, None, f"malformed snorri.toml: {exc}"))

    # style guide
    style_path = root / "style.md"
    if style_path.exists():
        world.style = style_path.read_text(encoding="utf-8")

    # sessions
    sessions_dir = root / "sessions"
    if sessions_dir.is_dir():
        world.session_dirs = sorted(path for path in sessions_dir.iterdir() if path.is_dir())

    # entities
    for dir_name in WORLD_TYPE_DIRS:
        type_dir = root / "world" / dir_name
        if not type_dir.is_dir():
            continue
        for path in sorted(type_dir.glob("*.md")):
            relative = path.relative_to(root)
            try:
                front, body = read_document(path)
            except FrontmatterError as exc:
                issues.append(Issue("unreadable", relative, None, str(exc)))
                continue
            raw_id = front.get("id")
            entity_id = raw_id if isinstance(raw_id, str) else None
            type_name = front.get("type")
            if not isinstance(type_name, str) or entity_model_for(type_name) is None:
                issues.append(
                    Issue("unknown_type", relative, entity_id, f"unknown entity type: {type_name!r}")
                )
                continue
            try:
                entity, extras = parse_entity_frontmatter(front)
            except ValidationError as exc:
                issues.append(Issue("schema", relative, entity_id, _describe(exc)))
                continue
            if entity.id in world.entities:
                issues.append(
                    Issue(
                        "duplicate_id",
                        relative,
                        entity.id,
                        f"{entity.id} is already declared at {world.sources[entity.id].relative_to(root)}",
                    )
                )
                continue
            world.entities[entity.id] = entity
            world.sources[entity.id] = path
            world.bodies[entity.id] = body
            world.extras[entity.id] = extras

    return world, issues
