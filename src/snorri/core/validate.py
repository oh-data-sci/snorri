"""`snorri check` rules (story s1.4; prd w2). all rules are code, no model (arch d7).

rules: schema errors, duplicate ids, reused names, broken links and broken
typed id references, `status: draft` in world/ (rejected by the schema),
malformed conclusion slugs and clue rules (enforced by the situation model),
and the id/filename identity rule that keeps ids immutable (invariant 7).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from snorri.core.events import DamagedEventLogError, read_events, session_numbers
from snorri.core.load import Issue, LoadedWorld, load_world
from snorri.core.schemas.entity import EntityBase, Item, Location, Npc, Situation


def _id_references(entity: EntityBase) -> Iterator[tuple[str, str]]:  # noqa: PLR0912  # a linear per-type dispatcher
    """every (field, id) the entity points at; existence is checked by the caller."""
    if isinstance(entity, Location):
        if entity.parent is not None:
            yield ("parent", entity.parent)
        if entity.culture is not None:
            yield ("culture", entity.culture)
    elif isinstance(entity, Npc):
        if entity.location is not None:
            yield ("location", entity.location)
        if entity.culture is not None:
            yield ("culture", entity.culture)
    elif isinstance(entity, Item):
        if entity.holder is not None:
            yield ("holder", entity.holder)
    elif isinstance(entity, Situation):
        for actor in entity.actors:
            yield ("actors.actor", actor.actor)
        for clue in entity.clues:
            yield ("clues.found_at", clue.found_at)
    for fact in entity.facts:
        for who in fact.known_by:
            yield ("facts.known_by", who)


def _check_names(world: LoadedWorld) -> list[Issue]:
    """reused names: two canon entities sharing a name (retired names are free)."""
    by_name: dict[str, list[str]] = defaultdict(list)
    for entity_id, entity in world.entities.items():
        if entity.status.value == "canon":
            by_name[entity.name.casefold()].append(entity_id)
    issues: list[Issue] = []
    for name, ids in by_name.items():
        if len(ids) < 2:
            continue
        others = sorted(ids)
        for entity_id in others:
            partners = ", ".join(other for other in others if other != entity_id)
            issues.append(
                Issue(
                    "reused_name",
                    world.sources[entity_id],
                    entity_id,
                    f"name {name!r} is shared with {partners}",
                )
            )
    return issues


def _check_filenames(world: LoadedWorld) -> list[Issue]:
    """a file's stem is its id's local part; ids never change (invariant 7)."""
    issues: list[Issue] = []
    for entity_id, path in world.sources.items():
        local = entity_id.split(".", 1)[1]
        if path.stem != local:
            issues.append(
                Issue(
                    "id_filename",
                    path.relative_to(world.root),
                    entity_id,
                    f"file {path.name} does not match the id local part {local!r}; ids never change",
                )
            )
    return issues


def _check_references(world: LoadedWorld) -> list[Issue]:
    issues: list[Issue] = []
    for entity_id, entity in world.entities.items():
        path = world.sources[entity_id].relative_to(world.root)
        for field, target in _id_references(entity):
            if target not in world.entities:
                issues.append(Issue("broken_reference", path, entity_id, f"{field}: {target} does not exist"))
        for link in entity.links:
            if link.target not in world.entities:
                issues.append(
                    Issue("broken_link", path, entity_id, f"link target {link.target} does not exist")
                )
    return issues


def _check_event_logs(root: Path) -> list[Issue]:
    """every session log parses; a damaged line is reported with file and line."""
    issues: list[Issue] = []
    for session in session_numbers(root):
        try:
            read_events(root, session)
        except DamagedEventLogError as exc:
            issues.append(
                Issue(
                    "event_log",
                    exc.path.relative_to(root),
                    None,
                    f"line {exc.line_number}: {exc.message}",
                )
            )
    return issues


def check_world(root: Path) -> list[Issue]:
    """validate the world at *root*; return every issue, empty when valid."""
    world, issues = load_world(root)
    log_issues = _check_event_logs(root)
    if issues:
        return [*issues, *log_issues]  # structural problems mask reference checks
    return [*issues, *log_issues, *_check_names(world), *_check_filenames(world), *_check_references(world)]
