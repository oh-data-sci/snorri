"""tests for the role-aware read gate (milestone 6; prd a1; invariant 9).

the gate decides what a role may read of an entity's facts and replayed
state: the gm sees the whole ledger; an npc or pc role sees the facts its
character knows — without the truth metadata — and public location state.
"""

from __future__ import annotations

import pytest

from snorri.core.roles import GM, Role, RoleError, parse_role, read
from snorri.core.schemas.entity import Fact


def _fact(fact_id: str, *, truth: bool = True, known_by: tuple[str, ...] = ()) -> Fact:
    return Fact(id=fact_id, text=f"the fact {fact_id}", truth=truth, known_by=list(known_by))


def test_parse_role_accepts_the_three_shapes() -> None:
    assert parse_role("gm") == GM
    assert parse_role(" gm ") == GM
    assert parse_role("npc.bram-aleson") == Role(kind="npc", id="npc.bram-aleson")
    assert parse_role("pc.asa") == Role(kind="pc", id="pc.asa")


@pytest.mark.parametrize("text", ["", "npc", "pc.", "npc.a.b", "item.lantern", "wizard", "GM"])
def test_parse_role_rejects_junk(text: str) -> None:
    with pytest.raises(RoleError, match="not a role"):
        parse_role(text)


def test_gm_reads_the_whole_ledger() -> None:
    facts = [_fact("fact.a", known_by=("npc.bram-aleson",)), _fact("fact.b", truth=False)]
    view = read(
        GM,
        facts=facts,
        knowledge={"fact.a": {"npc.bram-aleson", "pc.asa"}},
        state={"attitude": "wary", "location": "location.harbour"},
    )
    assert view.facts == [
        {"id": "fact.a", "text": "the fact fact.a", "truth": True, "known_by": ["npc.bram-aleson", "pc.asa"]},
        {"id": "fact.b", "text": "the fact fact.b", "truth": False, "known_by": []},
    ]
    assert view.state == {"attitude": "wary", "location": "location.harbour"}


def test_gm_knowers_fall_back_to_the_file() -> None:
    """with no replayed knowledge, the gm still sees the file's `known_by`."""
    view = read(GM, facts=[_fact("fact.a", known_by=("npc.bram-aleson",))], knowledge={}, state={})
    assert view.facts[0]["known_by"] == ["npc.bram-aleson"]


def test_npc_role_reads_only_known_facts_and_no_ledger() -> None:
    facts = [_fact("fact.a", known_by=("npc.bram-aleson",)), _fact("fact.b")]
    view = read(
        Role(kind="npc", id="npc.bram-aleson"),
        facts=facts,
        knowledge={"fact.a": {"npc.bram-aleson"}},
        state={"attitude": "wary", "location": "location.harbour", "party_here": True},
    )
    assert view.facts == [{"id": "fact.a", "text": "the fact fact.a"}]
    assert view.state == {"location": "location.harbour", "party_here": True}


def test_a_role_outside_the_knowers_reads_no_facts() -> None:
    view = read(
        Role(kind="npc", id="npc.gorm-codline"),
        facts=[_fact("fact.a", known_by=("npc.bram-aleson",))],
        knowledge={"fact.a": {"npc.bram-aleson"}},
        state={"location": "location.harbour"},
    )
    assert view.facts == []


def test_learned_knowledge_counts_as_known() -> None:
    """a `learned` event's actors reach the gate through replay's knowledge map."""
    view = read(
        Role(kind="pc", id="pc.asa"),
        facts=[_fact("fact.a")],
        knowledge={"fact.a": {"pc.asa"}},
        state={},
    )
    assert [fact["id"] for fact in view.facts] == ["fact.a"]
