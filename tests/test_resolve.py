"""tests for loose name resolution (story s2.2; prd "command line")."""

from __future__ import annotations

from pathlib import Path

import pytest

from snorri.core.load import LoadedWorld
from snorri.core.resolve import (
    AmbiguousReferenceError,
    UnknownReferenceError,
    find_draft_matches,
    resolve_fact,
    resolve_reference,
)
from snorri.core.schemas.entity import EntityStatus, Item, Location, Npc, Pc

BRAM = Npc(id="npc.bram-aleson", name="Bram Aleson", type="npc", aliases=["the innkeeper"])
BAKER = Npc(id="npc.bram-the-baker", name="Bram the Baker", type="npc")
BARREL = Location(id="location.tarred-barrel", name="The Tarred Barrel", type="location")
KEY = Item(id="item.silver-key", name="Silver Key", type="item")
ASA = Pc(id="pc.asa", name="Asa", type="pc", player="anna")
RETIRED = Npc(id="npc.old-bram", name="Old Bram", type="npc", status=EntityStatus.RETIRED)

WORLDS = [BRAM, BAKER, BARREL, KEY, ASA, RETIRED]


def _world() -> LoadedWorld:
    return LoadedWorld(
        root=Path(),
        entities={entity.id: entity for entity in WORLDS},
        sources={},
        bodies={},
        extras={},
        config={},
        style=None,
        session_dirs=[],
    )


@pytest.fixture
def world() -> LoadedWorld:
    return _world()


# -- tiers --------------------------------------------------------------------


def test_an_exact_id_wins(world: LoadedWorld) -> None:
    assert resolve_reference(world, "npc.bram-aleson", ("npc",)) == "npc.bram-aleson"


def test_names_match_case_insensitively_and_ignore_a_leading_the(world: LoadedWorld) -> None:
    assert resolve_reference(world, "tarred barrel", ("location",)) == "location.tarred-barrel"
    assert resolve_reference(world, "THE TARRED BARREL", ("location",)) == "location.tarred-barrel"


def test_aliases_match(world: LoadedWorld) -> None:
    assert resolve_reference(world, "the innkeeper", ("npc",)) == "npc.bram-aleson"


def test_id_local_parts_match(world: LoadedWorld) -> None:
    assert resolve_reference(world, "tarred-barrel", ("location",)) == "location.tarred-barrel"
    assert resolve_reference(world, "silver-key", ("item",)) == "item.silver-key"


def test_prefixes_match(world: LoadedWorld) -> None:
    assert resolve_reference(world, "silver", ("item",)) == "item.silver-key"


def test_the_first_tier_that_yields_something_decides(world: LoadedWorld) -> None:
    # "bram the baker" is an exact name; a prefix search for "bram" stays ambiguous
    assert resolve_reference(world, "bram the baker", ("npc",)) == "npc.bram-the-baker"
    with pytest.raises(AmbiguousReferenceError) as excinfo:
        resolve_reference(world, "bram", ("npc",))
    assert excinfo.value.candidates == ["npc.bram-aleson", "npc.bram-the-baker"]


# -- kinds and status ----------------------------------------------------------


def test_kind_filters_reject_other_types(world: LoadedWorld) -> None:
    with pytest.raises(UnknownReferenceError):
        resolve_reference(world, "bram-aleson", ("location",))
    with pytest.raises(UnknownReferenceError):
        resolve_reference(world, "asa", ("npc",))


def test_retired_entities_are_not_targets(world: LoadedWorld) -> None:
    with pytest.raises(UnknownReferenceError):
        resolve_reference(world, "old bram", ("npc",))


def test_any_accepts_every_type(world: LoadedWorld) -> None:
    assert resolve_reference(world, "silver key", ("any",)) == "item.silver-key"
    assert resolve_reference(world, "asa", ("any",)) == "pc.asa"


# -- facts ----------------------------------------------------------------------


def test_facts_resolve_by_id_or_local_part(world: LoadedWorld) -> None:
    secret = Npc(
        id="npc.greta-halvard",
        name="Greta Halvard",
        type="npc",
        facts=[{"id": "fact.cellar-smuggling", "text": "smuggled goods", "truth": True}],  # type: ignore[dict-item]
    )
    with_facts = LoadedWorld(
        root=Path(),
        entities={entity.id: entity for entity in [*WORLDS, secret]},
        sources={},
        bodies={},
        extras={},
        config={},
        style=None,
        session_dirs=[],
    )
    assert resolve_fact(with_facts, "fact.cellar-smuggling") == "fact.cellar-smuggling"
    assert resolve_fact(with_facts, "cellar-smuggling") == "fact.cellar-smuggling"
    with pytest.raises(UnknownReferenceError):
        resolve_fact(with_facts, "no-such-fact")


# -- pending drafts ---------------------------------------------------------------


def test_a_pending_draft_is_named_when_it_matches(tmp_path: Path, world: LoadedWorld) -> None:
    draft = tmp_path / "drafts" / "proposal-001" / "world" / "npcs"
    draft.mkdir(parents=True)
    (draft / "old-bram.md").write_text(
        "---\nid: npc.old-bram\nname: Old Bram\ntype: npc\n---\na retired rehire.\n",
        encoding="utf-8",
    )
    with pytest.raises(UnknownReferenceError) as excinfo:
        resolve_reference(world, "old bram", ("npc",), root=tmp_path)
    assert excinfo.value.drafts == ["proposal-001"]
    assert "drafts/proposal-001/" in str(excinfo.value)
    assert "snorri drafts accept" in str(excinfo.value)


def test_find_draft_matches_skips_archives_and_hidden_dirs(tmp_path: Path) -> None:
    accepted = tmp_path / "drafts" / ".accepted" / "old"
    accepted.mkdir(parents=True)
    (accepted / "x.md").write_text("---\nid: npc.x\nname: X\n---\n", encoding="utf-8")
    assert find_draft_matches(tmp_path, "x") == []
    assert find_draft_matches(tmp_path / "nowhere", "x") == []


def test_unknown_reference_without_a_root_has_no_draft_hint(world: LoadedWorld) -> None:
    with pytest.raises(UnknownReferenceError) as excinfo:
        resolve_reference(world, "nobody", ("npc",))
    assert excinfo.value.drafts == []
