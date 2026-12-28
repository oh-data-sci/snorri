"""world tables: seeding variety and offline improvisation (stories s3.2, s3.7).

tables are free markdown under `world/tables/`. a `## section` heading opens
a list; items are separated by commas, newlines or `- ` bullets, for example:

    ## given
    bram, greta, ulf

    ## quirks
    - counts coins twice
    - never sits with his back to the door

a bullet line is one item whole — commas inside it are part of the item —
while a plain line is an inline list split on commas. this lets prose
traits ("whispers, then suddenly does not") survive untouched.
table text is data for models and improvisation, never instructions. the
format is deliberately loose: a gm writes prose, snorri reads lists.
"""

from __future__ import annotations

import random
import re
from collections.abc import Mapping, Sequence
from pathlib import Path

#: tables live here (relative to the repository root).
TABLES_DIR = Path("world/tables")

_HEADING = re.compile(r"^##\s+(.+?)\s*$")
_BULLET = re.compile(r"^[-*]\s+")

#: the whole corpus is capped so a pathological file cannot blow up a prompt.
_MAX_ITEMS_PER_SECTION = 200


def load_tables(root: Path) -> dict[str, list[str]]:
    """read every table under `world/tables/`; section name -> items.

    sections keep their heading text; content before the first heading lands
    in the empty section. damaged structure is not possible: any non-empty
    line yields items, so a prose-only file simply yields few items.
    """
    tables: dict[str, list[str]] = {}
    tables_dir = root / TABLES_DIR
    if not tables_dir.is_dir():
        return tables
    for path in sorted(tables_dir.glob("*.md")):
        section = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            heading = _HEADING.match(line.strip())
            if heading:
                section = heading.group(1)
                tables.setdefault(section, [])
                continue
            is_bullet = _BULLET.match(line.strip()) is not None
            stripped = _BULLET.sub("", line.strip())
            if not stripped or stripped.startswith("#"):
                continue
            items = tables.setdefault(section, [])
            for item in [stripped] if is_bullet else stripped.split(","):
                cleaned = item.strip()
                if cleaned and cleaned not in items and len(items) < _MAX_ITEMS_PER_SECTION:
                    items.append(cleaned)
    return {name: items for name, items in tables.items() if items}


def draw_seeds(
    tables: Mapping[str, Sequence[str]], rng: random.Random, count: int = 3
) -> list[tuple[str, str]]:
    """draw up to *count* distinct (section, item) pairs, round-robin over sections.

    drawing across sections is what keeps generated npcs from all sounding
    alike (prd "generation", step 2); an empty corpus yields no seeds.
    """
    sections = [(name, list(items)) for name, items in tables.items() if items]
    if not sections or count <= 0:
        return []
    rng.shuffle(sections)
    seeds: list[tuple[str, str]] = []
    while len(seeds) < count:
        progressed = False
        for name, items in sections:
            if not items:
                continue
            progressed = True
            seeds.append((name, items.pop(rng.randrange(len(items)))))
            if len(seeds) >= count:
                break
        if not progressed:
            break
    return seeds


def name_sections(tables: Mapping[str, Sequence[str]]) -> tuple[list[str], list[str]]:
    """(given-name sections, surname sections) by heading keyword, for improvise."""
    given: list[str] = []
    surname: list[str] = []
    for name in tables:
        lowered = name.casefold()
        if "surname" in lowered or "family" in lowered:
            surname.append(name)
        elif "name" in lowered or "given" in lowered or "first" in lowered:
            given.append(name)
    return given, surname
