"""offline improvisation (story s3.7; prd p7): a named npc, instant and offline."""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.drafts import list_proposals
from snorri.core.repo import init_repository
from snorri.core.tables import load_tables, name_sections
from snorri.core.validate import check_world
from snorri.services.improvise import ImproviseError, improvise_npc

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def test_improvise_draws_a_name_and_three_traits(village: Path) -> None:
    result = improvise_npc(village, rng=random.Random(0))
    assert result.name
    assert len(result.traits) == 3
    tables = load_tables(village)
    given, surname = name_sections(tables)
    # traits never come from the name tables, and every drawn item exists
    assert all(section not in given + surname for section, _item in result.traits)
    assert all(item in tables[section] for section, item in result.traits)
    # the name is built from the name sections
    parts = result.name.split(" ")
    given_items = {item for section in given for item in tables[section]}
    surname_items = {item for section in surname for item in tables[section]}
    assert parts[0] in given_items
    assert len(parts) == 1 or parts[1] in surname_items


def test_improvise_is_reproducible_with_the_same_seed(village: Path) -> None:
    first = improvise_npc(village, rng=random.Random(42))
    second = improvise_npc(village, rng=random.Random(42))
    assert first == second


def test_cli_improvise_prints_only(village: Path) -> None:
    result = runner.invoke(
        app, ["improvise", "--seed", "7", "--at", "harbour", "--root", str(village), "--json"]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["data"]["name"]
    assert len(payload["data"]["traits"]) == 3
    assert payload["data"]["location"] == {"id": "location.harbour", "name": "the harbour"}
    # improvisation writes nothing: no proposals, world still valid
    assert list_proposals(village) == []
    assert check_world(village) == []


def test_cli_improvise_human_output(village: Path) -> None:
    result = runner.invoke(app, ["improvise", "--seed", "3", "--root", str(village)])
    assert result.exit_code == 0, result.output
    lines = result.output.strip().splitlines()
    assert lines[0]  # the name, no location anchor
    assert all(line.startswith("  ") for line in lines[1:])
    assert len(lines) == 4  # name + three traits


def test_cli_improvise_unknown_location_exits_1(village: Path) -> None:
    result = runner.invoke(app, ["improvise", "--at", "nowhere", "--root", str(village), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.output)["ok"] is False


def test_cli_improvise_ambiguous_location_exits_2(tmp_path: Path) -> None:
    init_repository(tmp_path)
    locations = tmp_path / "world" / "locations"
    locations.mkdir(parents=True, exist_ok=True)
    for slug, name in (("the-grey-mill", "the grey mill"), ("the-grey-harbour", "the grey harbour")):
        (locations / f"{slug}.md").write_text(
            f"---\nid: location.{slug}\ntype: location\nname: {name}\nstatus: canon\n---\na place.\n",
            encoding="utf-8",
        )
    tables = tmp_path / "world" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    (tables / "names.md").write_text("## given\n\nbram, greta\n", encoding="utf-8")
    result = runner.invoke(app, ["improvise", "--at", "the grey", "--root", str(tmp_path), "--json"])
    assert result.exit_code == 2
    error = json.loads(result.output)["error"]
    assert error["code"] == "ambiguous_name"
    assert len(error["candidates"]) == 2


def test_improvise_without_tables_is_refused(tmp_path: Path) -> None:
    init_repository(tmp_path)
    with pytest.raises(ImproviseError, match="no tables"):
        improvise_npc(tmp_path)


def test_improvise_without_name_sections_is_refused(tmp_path: Path) -> None:
    init_repository(tmp_path)
    tables = tmp_path / "world" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    (tables / "traits.md").write_text("## quirks\n\n- hums while working\n", encoding="utf-8")
    with pytest.raises(ImproviseError, match="no name sections"):
        improvise_npc(tmp_path)
