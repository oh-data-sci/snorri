"""tests for `snorri check` (story s1.4; prd w2). all rules are code, no model.

the rules: broken links, duplicate ids, schema errors, reused names, draft
status in world/, malformed conclusion slugs, clues outside `conclusions`,
situation rules (>=3 clues per conclusion, distinct found_at), and the
id/filename identity rule that keeps ids immutable.
"""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.load import Issue
from snorri.core.repo import init_repository
from snorri.core.validate import check_world

runner = CliRunner()

CULTURE = """\
---
id: culture.harbourfolk
type: culture
name: harbourfolk
status: canon
---
salt in the wind, loud in the hall.
"""

LOCATION = """\
---
id: location.tarred-barrel
type: location
name: the tarred barrel
status: canon
culture: culture.harbourfolk
---
a tavern that smells of tar and ale.
"""

NPC = """\
---
id: npc.bram-aleson
type: npc
name: bram aleson
status: canon
location: location.tarred-barrel
attitude: wary
---
rolls barrels of ale into the tavern every morning.
"""


def _repo(tmp_path: Path, *files: tuple[str, str]) -> Path:
    root = init_repository(tmp_path / "w")
    for relative, text in files:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _rules(issues: list[Issue]) -> list[str]:
    return sorted(issue.rule for issue in issues)


def test_clean_world_passes(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        ("world/cultures/harbourfolk.md", CULTURE),
        ("world/locations/tarred-barrel.md", LOCATION),
        ("world/npcs/bram-aleson.md", NPC),
    )
    assert check_world(root) == []


def test_broken_link_target(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        ("world/npcs/bram-aleson.md", NPC),
        (
            "world/locations/tarred-barrel.md",
            LOCATION.replace("culture: culture.harbourfolk", "culture: culture.gone"),
        ),
    )
    issues = check_world(root)
    assert "broken_reference" in _rules(issues)
    assert any("culture.gone" in issue.message for issue in issues)


def test_broken_link_relation(tmp_path: Path) -> None:
    linked = NPC.replace(
        "status: canon",
        "status: canon\nlinks:\n  - relation: works_at\n    target: location.nowhere\n",
    )
    root = _repo(tmp_path, ("world/npcs/bram-aleson.md", linked))
    issues = check_world(root)
    assert "broken_link" in _rules(issues)


def test_broken_typed_reference(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        (
            "world/npcs/bram-aleson.md",
            NPC.replace("location: location.tarred-barrel", "location: location.gone"),
        ),
    )
    assert "broken_reference" in _rules(check_world(root))


def test_broken_known_by_reference(tmp_path: Path) -> None:
    npc = NPC.replace(
        "status: canon",
        "status: canon\nfacts:\n  - id: fact.secret\n    text: something\n"
        "    truth: true\n    known_by: [npc.gone]\n",
    )
    root = _repo(tmp_path, ("world/npcs/bram-aleson.md", npc))
    assert "broken_reference" in _rules(check_world(root))


def test_reused_names_are_reported(tmp_path: Path) -> None:
    other = NPC.replace("npc.bram-aleson", "npc.bram-aleson-twin").replace(
        "rolls barrels of ale into the tavern every morning.", "his twin brother."
    )
    root = _repo(
        tmp_path,
        ("world/npcs/bram-aleson.md", NPC),
        ("world/npcs/bram-aleson-twin.md", other),
    )
    issues = check_world(root)
    assert "reused_name" in _rules(issues)
    assert len([issue for issue in issues if issue.rule == "reused_name"]) == 2


def test_retired_name_may_be_reused(tmp_path: Path) -> None:
    # a retired entity frees its name for a new one; only canon names collide.
    retired = NPC.replace("id: npc.bram-aleson", "id: npc.old-bram").replace(
        "status: canon", "status: retired"
    )
    root = _repo(
        tmp_path,
        ("world/npcs/old-bram.md", retired),
        ("world/npcs/bram-aleson.md", NPC),
    )
    assert "reused_name" not in _rules(check_world(root))


def test_duplicate_ids_are_reported(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        ("world/npcs/bram-aleson.md", NPC),
        ("world/npcs/bram-copy.md", NPC),
    )
    assert "duplicate_id" in _rules(check_world(root))


def test_draft_status_in_world_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path, ("world/npcs/bram-aleson.md", NPC.replace("status: canon", "status: draft")))
    assert "schema" in _rules(check_world(root))


def test_malformed_conclusion_slug_is_reported(tmp_path: Path) -> None:
    situation = _situation().replace("conclusions: [bram-smuggles]", "conclusions: [Bram Smuggles]")
    root = _repo(tmp_path, _situation_files(situation))
    assert "schema" in _rules(check_world(root))


def test_clue_outside_conclusions_is_reported(tmp_path: Path) -> None:
    situation = _situation().replace("conclusion: bram-smuggles", "conclusion: bram-smuggle", 1)
    root = _repo(tmp_path, _situation_files(situation))
    assert "schema" in _rules(check_world(root))


def test_too_few_clues_is_reported(tmp_path: Path) -> None:
    situation = _situation()
    situation = situation.replace(
        "  - text: coins\n    conclusion: bram-smuggles\n    found_at: location.mill\n", ""
    )
    root = _repo(tmp_path, _situation_files(situation))
    issues = check_world(root)
    assert "schema" in _rules(issues)
    assert any("three clues" in issue.message for issue in issues)


def test_clues_need_distinct_locations(tmp_path: Path) -> None:
    situation = _situation().replace("found_at: location.mill", "found_at: location.tarred-barrel")
    root = _repo(tmp_path, _situation_files(situation))
    issues = check_world(root)
    assert "schema" in _rules(issues)
    assert any("different locations" in issue.message for issue in issues)


def test_filename_must_match_id(tmp_path: Path) -> None:
    root = _repo(tmp_path, ("world/npcs/bram.md", NPC))
    issues = check_world(root)
    assert "id_filename" in _rules(issues)


def test_situation_found_at_must_exist(tmp_path: Path) -> None:
    situation = _situation().replace("found_at: location.mill", "found_at: location.gone")
    root = _repo(tmp_path, _situation_files(situation))
    assert "broken_reference" in _rules(check_world(root))


def _situation() -> str:
    return """\
---
id: situation.smuggling
type: situation
name: the smuggling
status: canon
scale: side
conclusions: [bram-smuggles]
actors:
  - actor: npc.bram-aleson
    goal: keep the cellar stocked
clock:
  - more barrels come ashore
clues:
  - text: scratches
    conclusion: bram-smuggles
    found_at: location.tarred-barrel
  - text: ledger
    conclusion: bram-smuggles
    found_at: location.harbour
  - text: coins
    conclusion: bram-smuggles
    found_at: location.mill
---
barrels move at night.
"""


def _situation_files(situation: str) -> tuple[str, str]:
    return ("world/situations/smuggling.md", situation)


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------


def test_cli_check_clean_exits_0(tmp_path: Path) -> None:
    root = _repo(
        tmp_path,
        ("world/cultures/harbourfolk.md", CULTURE),
        ("world/locations/tarred-barrel.md", LOCATION),
        ("world/npcs/bram-aleson.md", NPC),
    )
    result = runner.invoke(app, ["check", "--root", str(root), "--json"])
    assert result.exit_code == 0, result.stdout
    assert json.loads(result.stdout)["ok"] is True


def test_cli_check_errors_exit_3(tmp_path: Path) -> None:
    root = _repo(tmp_path, ("world/npcs/bram.md", NPC))
    result = runner.invoke(app, ["check", "--root", str(root), "--json"])
    assert result.exit_code == 3
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "validation"
    assert any("id_filename" in issue for issue in payload["error"]["issues"])


def test_cli_check_human_output_names_file_and_rule(tmp_path: Path) -> None:
    root = _repo(tmp_path, ("world/npcs/bram.md", NPC))
    result = runner.invoke(app, ["check", "--root", str(root)])
    assert result.exit_code == 3
    assert "id_filename" in result.stderr + result.stdout


def test_cli_check_without_world_exits_1(tmp_path: Path) -> None:
    result = runner.invoke(app, ["check", "--root", str(tmp_path / "nothing"), "--json"])
    assert result.exit_code == 1
