"""tests for the lookup commands (story s2.5; prd "command line").

`snorri find` searches the fts index over canon and retired entities, with
retired excluded by default; `snorri show` resolves a loose reference and
prints the entity plus its replayed state slice.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.events import start_session
from snorri.core.resolve import AmbiguousReferenceError, UnknownReferenceError
from snorri.core.roles import GM, Role, RoleError
from snorri.services.lookup import find_entities, resolve_role, show_entity
from snorri.services.play import Common, record_update

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"

RETIRED_NPC = """---
id: npc.old-bram
name: Old Bram
type: npc
status: retired
---
bram's father, long retired from the road.
"""


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    start_session(copy, day=1)
    return copy


def _update(root: Path, aspect: str, refs: dict[str, object]) -> None:
    record_update(root, aspect, refs, Common())


# -- find ------------------------------------------------------------------------


def test_find_matches_names_aliases_tags_and_prose(village: Path) -> None:
    assert find_entities(village, "tarred barrel")[0].id == "location.tarred-barrel"
    # "the barman" ties legitimately: hal stoup's alias is "barman" too.
    assert any(hit.id == "npc.bram-aleson" for hit in find_entities(village, "the barman"))
    assert any(hit.id == "location.tarred-barrel" for hit in find_entities(village, "tavern"))


def test_find_tolerates_typos(village: Path) -> None:
    # a golden typo query from the milestone-1 suite
    assert any(hit.id == "location.harbour" for hit in find_entities(village, "harbrour"))


def test_find_ranks_the_best_hit_first(village: Path) -> None:
    hits = find_entities(village, "tarred barrell")
    assert hits[0].id == "location.tarred-barrel"


def test_find_excludes_retired_by_default(village: Path) -> None:
    (village / "world" / "npcs" / "old-bram.md").write_text(RETIRED_NPC, encoding="utf-8")
    assert all(hit.id != "npc.old-bram" for hit in find_entities(village, "old bram"))
    assert any(hit.id == "npc.old-bram" for hit in find_entities(village, "old bram", include_retired=True))


def test_find_a_query_that_matches_nothing_returns_no_hits(village: Path) -> None:
    assert find_entities(village, "qqzzxx") == []


# -- show --------------------------------------------------------------------------


def test_show_prints_the_entity_and_its_body(village: Path) -> None:
    view = show_entity(village, "bram-aleson")
    assert view.entity_id == "npc.bram-aleson"
    assert view.name == "bram aleson"
    assert view.status == "canon"
    assert "rolls barrels of ale" in view.body  # the prose body


def test_show_includes_replayed_attitude_and_location(village: Path) -> None:
    _update(village, "attitude", {"npc": "bram", "toward": "party", "to": "friendly"})
    _update(village, "position", {"npc": "bram", "to": "harbour"})
    view = show_entity(village, "bram")
    assert view.state["attitude"] == {"baseline": "wary", "party": "friendly", "per_pc": {}}
    assert view.state["location"] == "location.harbour"


def test_show_resolves_a_pc_specific_attitude(village: Path) -> None:
    _update(village, "attitude", {"npc": "bram", "toward": "asa", "to": "wary"})
    view = show_entity(village, "bram")
    attitude = view.state["attitude"]
    assert isinstance(attitude, dict)
    assert attitude["per_pc"] == {"pc.asa": "wary"}


def test_show_an_item_shows_who_holds_it(village: Path) -> None:
    _update(village, "owner", {"item": "silver-key", "to": "asa"})
    view = show_entity(village, "silver-key")
    assert view.state["holder"] == "pc.asa"


def test_show_a_situation_shows_clock_and_status(village: Path) -> None:
    _update(village, "clock", {"situation": "smuggling", "to": 2})
    view = show_entity(village, "smuggling")
    assert view.state["clock_position"] == 2
    assert view.state["status"] is None


def test_show_facts_list_who_knows_them(village: Path) -> None:
    _update(village, "knowledge", {"pcs": ("asa",), "fact": "cellar-smuggling"})
    view = show_entity(village, "bram")
    facts = {fact["id"]: fact for fact in view.facts}
    assert facts["fact.cellar-smuggling"]["known_by"] == ["npc.bram-aleson", "pc.asa"]


def test_show_a_location_shows_the_party_when_they_are_there(village: Path) -> None:
    _update(village, "visit", {"location": "mill"})
    assert show_entity(village, "mill").state["party_here"] is True
    assert show_entity(village, "harbour").state["party_here"] is False


def test_show_is_ambiguous_with_candidates(village: Path) -> None:
    with pytest.raises(AmbiguousReferenceError) as excinfo:
        show_entity(village, "the")
    assert "item.silver-key" in excinfo.value.candidates


def test_show_an_unknown_entity_names_a_pending_draft(village: Path) -> None:
    draft = village / "drafts" / "proposal-001" / "world" / "npcs"
    draft.mkdir(parents=True)
    (draft / "old-bram.md").write_text(RETIRED_NPC.replace("retired", "canon"), encoding="utf-8")
    with pytest.raises(UnknownReferenceError) as excinfo:
        show_entity(village, "old bram")
    assert excinfo.value.drafts == ["proposal-001"]


def test_show_can_include_retired(village: Path) -> None:
    (village / "world" / "npcs" / "old-bram.md").write_text(RETIRED_NPC, encoding="utf-8")
    with pytest.raises(UnknownReferenceError):
        show_entity(village, "old bram")
    view = show_entity(village, "old bram", include_retired=True)
    assert view.entity_id == "npc.old-bram"
    assert view.status == "retired"


# -- cli ----------------------------------------------------------------------------


def test_cli_find(village: Path) -> None:
    result = runner.invoke(app, ["find", "tarred barrel", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["data"][0]["id"] == "location.tarred-barrel"


def test_cli_find_human_readable(village: Path) -> None:
    result = runner.invoke(app, ["find", "silver key", "--root", str(village)])
    assert result.exit_code == 0, result.stdout
    assert "item.silver-key" in result.stdout


def test_cli_show_with_replayed_state(village: Path) -> None:
    _update(village, "owner", {"item": "silver-key", "to": "asa"})
    result = runner.invoke(app, ["show", "silver-key", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload["data"]["state"]["holder"] == "pc.asa"


def test_cli_show_ambiguity_exits_two(village: Path) -> None:
    result = runner.invoke(app, ["show", "the", "--root", str(village), "--json"])
    assert result.exit_code == 2
    payload = json.loads(result.stdout)
    assert payload["error"]["code"] == "ambiguous_name"


def test_cli_show_unknown_exits_one(village: Path) -> None:
    result = runner.invoke(app, ["show", "nobody", "--root", str(village), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["ok"] is False


def test_cli_find_needs_a_query(village: Path) -> None:
    result = runner.invoke(app, ["find", "--root", str(village)])
    assert result.exit_code != 0


def test_cli_find_outside_a_world_reports_cleanly(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["find", "anything"])
    assert result.exit_code == 1
    assert "Traceback" not in result.stdout + result.stderr  # a clean message, not a traceback
    assert "not a snorri world" in result.stderr + result.stdout


def test_cli_find_outside_a_world_json_exits_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["find", "anything", "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "not a snorri world" in payload["error"]["message"]


def test_show_entity_through_an_npc_role_filters_facts(village: Path) -> None:
    """the role gate (invariant 9): show reads as its role, gm by default."""
    gorm = Role(kind="npc", id="npc.gorm-codline")
    bram = Role(kind="npc", id="npc.bram-aleson")
    assert show_entity(village, "bram", role=gorm).facts == []
    assert show_entity(village, "bram", role=bram).facts == [
        {"id": "fact.cellar-smuggling", "text": "bram hides smuggled goods under the tavern."}
    ]
    ledger = show_entity(village, "bram").facts  # the default gm sees everything
    assert ledger[0]["truth"] is True
    assert ledger[0]["known_by"] == ["npc.bram-aleson"]


def test_show_entity_through_an_npc_role_redacts_the_ledger_state(village: Path) -> None:
    view = show_entity(village, "bram", role=Role(kind="npc", id="npc.gorm-codline"))
    assert view.state == {"location": "location.tarred-barrel"}
    assert "attitude" in show_entity(village, "bram").state


def test_resolve_role_accepts_real_roles(village: Path) -> None:
    assert resolve_role(village, "gm") == GM
    assert resolve_role(village, "npc.bram-aleson") == Role(kind="npc", id="npc.bram-aleson")
    assert resolve_role(village, "pc.asa") == Role(kind="pc", id="pc.asa")


@pytest.mark.parametrize("text", ["npc.nobody", "pc.bram-aleson", "wizard"])
def test_resolve_role_rejects_unknown_or_mismatched(village: Path, text: str) -> None:
    with pytest.raises(RoleError, match=r"not a role|names no"):
        resolve_role(village, text)
