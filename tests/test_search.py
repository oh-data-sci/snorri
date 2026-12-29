"""golden typo-query set against the sample village (story s1.5; arch d9).

plain fts5 does not do fuzzy; the trigram index plus the edit-distance
post-filter must find these. the set is the milestone-1 gate for search.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from snorri.core.load import load_world
from snorri.core.search import SearchIndex

VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    # work on a copy: the index must never write into the fixture itself.
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


@pytest.fixture
def index(village: Path) -> Iterator[SearchIndex]:
    world, issues = load_world(village)
    assert issues == []
    with SearchIndex.open(village) as search_index:
        search_index.rebuild(world)
        yield search_index


# (query, expected entity id) — the golden set.
GOLDEN: list[tuple[str, str]] = [
    ("bram aleson", "npc.bram-aleson"),
    ("bram", "npc.bram-aleson"),
    ("bram alesn", "npc.bram-aleson"),  # transposition
    ("braam", "npc.bram-aleson"),  # doubled letter
    ("the barman", "npc.bram-aleson"),  # alias
    ("tarred barrel", "location.tarred-barrel"),
    ("tarred barrell", "location.tarred-barrel"),  # doubled letter
    ("tarred barre", "location.tarred-barrel"),  # truncated
    ("harbour", "location.harbour"),
    ("harbrour", "location.harbour"),  # transposition
    ("the old mill", "location.mill"),
    ("greta halvard", "npc.greta-halvard"),
    ("greeta", "npc.greta-halvard"),  # transposition
    ("the harbourmaster", "npc.greta-halvard"),  # alias
    ("harbourfolk", "culture.harbourfolk"),
    ("the watch", "faction.the-watch"),
    ("silver key", "item.silver-key"),
    ("silver ky", "item.silver-key"),  # missing letter
    ("the old lantern", "item.lantern"),
    ("lanturn", "item.lantern"),  # transposition
    ("the smuggling", "situation.smuggling"),
    ("smugling", "situation.smuggling"),  # missing letter
    ("barrels", "location.tarred-barrel"),  # prose body (name-prefix outranks it, correctly)
    ("biceps", "npc.bram-aleson"),  # prose body, distinctive
    ("jetties", "location.harbour"),  # prose body, distinctive
    ("tavern", "location.tarred-barrel"),  # tag
]


@pytest.mark.parametrize(("query", "expected"), GOLDEN)
def test_golden_typo_queries(index: SearchIndex, query: str, expected: str) -> None:
    hits = index.search(query)
    assert hits, f"no hits for {query!r}"
    # the golden set is a recall gate: the expected entity must be found.
    # top-rank is not asserted here — with the 24-entity cast, aliases and
    # tags tie legitimately ("the barman" matches bram aleson and hal stoup
    # alike); ranking is gated by test_find_ranks_the_best_hit_first.
    assert any(hit.id == expected for hit in hits), (
        f"{query!r} did not find {expected}; top hits: {[h.id for h in hits[:3]]}"
    )


def test_nonsense_query_finds_nothing(index: SearchIndex) -> None:
    assert index.search("zzzqqx") == []
    assert index.search("") == []


def test_ranking_prefers_exact_matches(index: SearchIndex) -> None:
    hits = index.search("harbour")
    assert hits[0].id == "location.harbour"
    # the harbour is also the best hit for a query naming the culture's home
    assert any(hit.id == "location.harbour" for hit in index.search("harbrour"))


def test_index_is_disposable_and_rebuildable(village: Path) -> None:
    world, _ = load_world(village)
    with SearchIndex.open(village) as search_index:
        search_index.rebuild(world)
        assert search_index.search("bram")[0].id == "npc.bram-aleson"
    # delete the db: it must be recreatable from the files alone (invariant 1)
    (village / ".snorri" / "index.db").unlink()
    with SearchIndex.open(village) as search_index:
        search_index.sync(world)
        assert search_index.search("bram")[0].id == "npc.bram-aleson"


def test_sync_picks_up_edits(village: Path) -> None:
    world, _ = load_world(village)
    with SearchIndex.open(village) as search_index:
        search_index.rebuild(world)
        assert search_index.search("bram")[0].id == "npc.bram-aleson"
        # edit the file behind the index's back, then re-load and sync
        path = village / "world" / "npcs" / "bram-aleson.md"
        text = path.read_text(encoding="utf-8").replace("bram aleson", "bram the-barman")
        path.write_text(text, encoding="utf-8")
        world2, issues = load_world(village)
        assert issues == []
        search_index.sync(world2)
        assert search_index.search("the-barman")[0].id == "npc.bram-aleson"


def test_sync_drops_deleted_entities(village: Path) -> None:
    world, _ = load_world(village)
    with SearchIndex.open(village) as search_index:
        search_index.rebuild(world)
        (village / "world" / "items" / "lantern.md").unlink()
        world2, _ = load_world(village)
        search_index.sync(world2)
        assert all(hit.id != "item.lantern" for hit in search_index.search("lantern"))
