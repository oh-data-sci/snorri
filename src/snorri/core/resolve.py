"""loose name resolution (story s2.2; prd "command line").

entity values on the command line are matched loosely: an exact id, then an
exact name, then an alias, then the id local part, then a prefix of any of
those. the first tier that yields anything decides; more than one entity in a
tier is an ambiguity, never a guess. resolution sees canon entities only — a
retired or draft target is refused, and a pending draft is named so the gm
knows where it went.
"""

from __future__ import annotations

import re
from pathlib import Path

from snorri.core.frontmatter import FrontmatterError, read_document
from snorri.core.load import LoadedWorld
from snorri.core.schemas.entity import EntityStatus

#: kinds a reference may name, as id prefixes. "any" accepts every entity type.
ALL_KINDS: tuple[str, ...] = (
    "location",
    "npc",
    "pc",
    "culture",
    "faction",
    "item",
    "history",
    "situation",
)

_whitespace = re.compile(r"\s+")


class ResolveError(Exception):
    """a command-line reference could not be resolved to exactly one entity."""


class UnknownReferenceError(ResolveError):
    """no canon entity matches; *drafts* names pending drafts that do."""

    def __init__(self, query: str, drafts: list[str]) -> None:
        self.query = query
        self.drafts = drafts
        hint = ""
        if drafts:
            named = ", ".join(f"drafts/{name}/" for name in drafts)
            hint = (
                f" (exists as a pending draft: {named}; accept the proposal with "
                "`snorri drafts accept <proposal-id>` to make it canon)"
            )
        super().__init__(f"no canon entity matches {query!r}{hint}")


class AmbiguousReferenceError(ResolveError):
    """several canon entities match; the gm must choose."""

    def __init__(self, query: str, candidates: list[str]) -> None:
        self.query = query
        self.candidates = candidates
        named = ", ".join(candidates)
        super().__init__(f"{query!r} matches {len(candidates)} entities: {named}")


def _normalize(text: str) -> str:
    return _whitespace.sub(" ", text).strip().casefold()


def _name_tier(entity_name: str, query: str, normalized: str) -> bool:
    name = _normalize(entity_name)
    if name == normalized:
        return True
    # "the tarred barrel" answers to "tarred barrel"
    return name.removeprefix("the ") == normalized or normalized.removeprefix("the ") == name


def _canon_ids(world: LoadedWorld, kinds: tuple[str, ...], *, include_retired: bool = False) -> list[str]:
    allowed = set(ALL_KINDS) if "any" in kinds else set(kinds)
    statuses = {EntityStatus.CANON, EntityStatus.RETIRED} if include_retired else {EntityStatus.CANON}
    return sorted(
        entity_id
        for entity_id, entity in world.entities.items()
        if entity.status in statuses and entity_id.split(".", 1)[0] in allowed
    )


def _tiers(ids: list[str], world: LoadedWorld, query: str) -> list[list[str]]:
    """candidate tiers, most precise first; the caller takes the first non-empty."""
    normalized = _normalize(query)
    exact_id = [entity_id for entity_id in ids if entity_id == query]
    exact_name = [
        entity_id for entity_id in ids if _name_tier(world.entities[entity_id].name, query, normalized)
    ]
    alias = [
        entity_id
        for entity_id in ids
        if any(_normalize(alias) == normalized for alias in world.entities[entity_id].aliases)
    ]
    slug = [entity_id for entity_id in ids if entity_id.split(".", 1)[1] == normalized]
    prefix = [
        entity_id
        for entity_id in ids
        if _normalize(world.entities[entity_id].name).startswith(normalized)
        or any(_normalize(alias).startswith(normalized) for alias in world.entities[entity_id].aliases)
        or entity_id.split(".", 1)[1].startswith(normalized)
    ]
    return [exact_id, exact_name, alias, slug, prefix]


def resolve_reference(
    world: LoadedWorld,
    query: str,
    kinds: tuple[str, ...],
    root: Path | None = None,
    *,
    include_retired: bool = False,
) -> str:
    """resolve a loose reference to exactly one canon entity id of the given kinds.

    retired entities are excluded by default; *include_retired* widens the
    search for lookup commands (prd "draft semantics").
    """
    ids = _canon_ids(world, kinds, include_retired=include_retired)
    for tier in _tiers(ids, world, query):
        if tier:
            if len(tier) > 1:
                raise AmbiguousReferenceError(query, tier)
            return tier[0]
    drafts = find_draft_matches(root, query) if root is not None else []
    raise UnknownReferenceError(query, drafts)


def resolve_fact(world: LoadedWorld, query: str, root: Path | None = None) -> str:
    """resolve a fact reference: its full id or its local part, canon entities only."""
    normalized = _normalize(query)
    matches: list[str] = []
    for _entity_id, entity in world.entities.items():
        if entity.status is not EntityStatus.CANON:
            continue
        for fact in entity.facts:
            if fact.id == query or fact.id.split(".", 1)[1] == normalized:
                matches.append(fact.id)
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise AmbiguousReferenceError(query, sorted(matches))
    drafts = find_draft_matches(root, query) if root is not None else []
    raise UnknownReferenceError(query, drafts)


def find_draft_matches(root: Path, query: str) -> list[str]:
    """proposal ids under `drafts/` holding a file whose id or name matches *query*."""
    drafts_dir = root / "drafts"
    if not drafts_dir.is_dir():
        return []
    normalized = _normalize(query)
    matches: set[str] = set()
    for proposal in sorted(drafts_dir.iterdir()):
        if not proposal.is_dir() or proposal.name.startswith("."):
            continue
        for path in sorted(proposal.rglob("*.md")):
            try:
                front, _ = read_document(path)
            except FrontmatterError:
                continue
            raw_id = front.get("id")
            raw_name = front.get("name")
            id_hit = isinstance(raw_id, str) and (
                raw_id == query or _normalize(raw_id) == normalized or raw_id.split(".", 1)[1] == normalized
            )
            name_hit = isinstance(raw_name, str) and _normalize(raw_name) == normalized
            if id_hit or name_hit:
                matches.add(proposal.name)
    return sorted(matches)
