"""tests for world table parsing, seed draws and name sections (s3.2, s3.7)."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from snorri.core.repo import init_repository
from snorri.core.tables import draw_seeds, load_tables, name_sections

VILLAGE_NAMES = """# names for improvising

## given

bram, greta, ulf, asa, halvard

## surnames from places and work

aleson, barman, codline
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    world = init_repository(tmp_path / "world")
    (world / "world" / "tables" / "names.md").write_text(VILLAGE_NAMES, encoding="utf-8")
    return world


def test_load_tables_parses_sections_and_items(root: Path) -> None:
    tables = load_tables(root)
    assert tables["given"] == ["bram", "greta", "ulf", "asa", "halvard"]
    assert tables["surnames from places and work"] == ["aleson", "barman", "codline"]


def test_load_tables_handles_bullets_and_dedupes(tmp_path: Path) -> None:
    world = init_repository(tmp_path / "world")
    (world / "world" / "tables" / "quirks.md").write_text(
        "## quirks\n- counts coins twice\n- never sits with his back to the door\ncounts coins twice\n",
        encoding="utf-8",
    )
    assert load_tables(world)["quirks"] == ["counts coins twice", "never sits with his back to the door"]


def test_load_tables_keeps_bullets_intact(tmp_path: Path) -> None:
    # a bullet line is one item whole: commas inside it are part of the item
    world = init_repository(tmp_path / "world")
    (world / "world" / "tables" / "traits.md").write_text(
        "## voice\n- whispers, then suddenly does not\n",
        encoding="utf-8",
    )
    assert load_tables(world)["voice"] == ["whispers, then suddenly does not"]


def test_load_tables_empty_world(tmp_path: Path) -> None:
    world = init_repository(tmp_path / "world")
    assert load_tables(world) == {}


def test_draw_seeds_is_deterministic_and_distinct(root: Path) -> None:
    tables = load_tables(root)
    first = draw_seeds(tables, random.Random(7), count=3)
    second = draw_seeds(load_tables(root), random.Random(7), count=3)
    assert first == second
    assert len(first) == 3
    assert len({item for _section, item in first}) == 3
    assert all(item in tables[section] for section, item in first)


def test_draw_seeds_respects_corpus_size(root: Path) -> None:
    tables = {"only": ["a", "b"]}
    assert draw_seeds(tables, random.Random(1), count=5) == [("only", "a"), ("only", "b")]


def test_draw_seeds_empty(root: Path) -> None:
    assert draw_seeds({}, random.Random(0), count=3) == []


def test_name_sections_classifies_headings() -> None:
    tables = {"given": ["a"], "surnames from places and work": ["b"], "quirks": ["c"]}
    given, surname = name_sections(tables)
    assert given == ["given"]
    assert surname == ["surnames from places and work"]
