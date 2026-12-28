"""offline improvisation: a named npc from `world/tables`, no model call (s3.7).

prd p7: improvise a named npc with three traits instantly and offline. the
name is drawn from the name sections of the tables; traits are drawn from
the remaining sections, so an improvisation never borrows the name tables
twice. nothing is written: improvise prints, the gm decides whether the
result deserves a `snorri new npc` or a `snorri edit`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path

from snorri.core.load import load_world
from snorri.core.resolve import resolve_reference
from snorri.core.tables import draw_seeds, load_tables, name_sections


class ImproviseError(Exception):
    """improvise was refused: no tables, or no name sections to draw from."""


@dataclass(frozen=True)
class Improvised:
    """one improvised npc: a name, up to three traits, and the anchor if given."""

    name: str
    traits: list[tuple[str, str]]  # (section, item)
    location_id: str | None = None
    location_name: str | None = None


def improvise_npc(root: Path, *, at: str | None = None, rng: random.Random | None = None) -> Improvised:
    """draw a name and traits from the world tables; `at` anchors the result.

    `rng` makes the draw reproducible (`--seed`); by default it is random.
    `at` is resolved loosely against canon locations, like every other
    reference in snorri.
    """
    rng = rng if rng is not None else random.SystemRandom()
    tables = load_tables(root)
    if not tables:
        raise ImproviseError("no tables under world/tables/; add names (and traits) first")
    given, surname = name_sections(tables)
    given_items = [item for section in given for item in tables[section]]
    if not given_items:
        raise ImproviseError(
            "no name sections in world/tables/; a `## given` (or `## first names`) section is required"
        )
    name = rng.choice(given_items)
    surname_items = [item for section in surname for item in tables[section]]
    if surname_items:
        name = f"{name} {rng.choice(surname_items)}"
    trait_tables = {section: items for section, items in tables.items() if section not in given + surname}
    traits = draw_seeds(trait_tables, rng, count=3)

    location_id: str | None = None
    location_name: str | None = None
    if at:
        world, _issues = load_world(root)
        location_id = resolve_reference(world, at, ("location",), root=root)
        location_name = str(world.entities[location_id].name)
    return Improvised(name=name, traits=traits, location_id=location_id, location_name=location_name)
