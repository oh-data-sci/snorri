"""milestone 1 acceptance (story s1.6; prd build plan).

`snorri check` passes on the sample village and catches every seeded error;
`snorri init && snorri check` passes on a fresh skeleton; the golden
typo-query set runs against this village (tests/test_search.py).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.load import Issue
from snorri.core.repo import init_repository
from snorri.core.validate import check_world

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village_copy(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def _seed(copy: Path, relative: str, old: str, new: str) -> None:
    path = copy / relative
    text = path.read_text(encoding="utf-8")
    assert old in text, f"seed target missing in {relative}: {old!r}"
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def _rules(copy: Path) -> set[str]:
    return {issue.rule for issue in check_world(copy)}


def test_check_passes_on_the_village() -> None:
    assert check_world(VILLAGE) == []


def test_cli_check_passes_on_the_village() -> None:
    result = runner.invoke(app, ["check", "--root", str(VILLAGE), "--json"])
    assert result.exit_code == 0, result.stdout


@pytest.mark.parametrize(
    ("relative", "old", "new", "rule"),
    [
        # schema rules
        ("world/npcs/bram-aleson.md", "status: canon", "status: draft", "schema"),
        (
            "world/situations/smuggling.md",
            "conclusions:\n  - bram-smuggles",
            "conclusions:\n  - Bram Smuggles",
            "schema",
        ),
        ("world/situations/smuggling.md", "conclusion: bram-smuggles", "conclusion: bram-smuggle", "schema"),
        (
            "world/situations/smuggling.md",
            "  - text: bram counts coins twice before paying\n"
            "    conclusion: bram-smuggles\n"
            "    found_at: location.mill\n",
            "",
            "schema",
        ),
        (
            "world/situations/smuggling.md",
            "    found_at: location.mill\n",
            "    found_at: location.harbour\n",
            "schema",
        ),
        # structural rules
        ("world/npcs/asa.md", "type: pc", "type: pcg", "unknown_type"),
        ("world/npcs/greta-halvard.md", "---\nid:", "---\nid: [unclosed", "unreadable"),
        # reference rules
        ("world/cultures/harbourfolk.md", "type: culture", "type: cultures", "unknown_type"),
        (
            "world/locations/tarred-barrel.md",
            "culture: culture.harbourfolk",
            "culture: culture.gone",
            "broken_reference",
        ),
        (
            "world/factions/the-watch.md",
            "target: location.harbour",
            "target: location.nowhere",
            "broken_link",
        ),
        # identity rule
        ("world/npcs/bram-aleson.md", "id: npc.bram-aleson", "id: npc.bram", "id_filename"),
    ],
)
def test_seeded_errors_are_caught(village_copy: Path, relative: str, old: str, new: str, rule: str) -> None:
    _seed(village_copy, relative, old, new)
    assert rule in _rules(village_copy), f"expected rule {rule!r}"


def test_seeded_duplicate_id_is_caught(village_copy: Path) -> None:
    text = (village_copy / "world" / "npcs" / "bram-aleson.md").read_text(encoding="utf-8")
    (village_copy / "world" / "npcs" / "bram-copy.md").write_text(text, encoding="utf-8")
    assert "duplicate_id" in _rules(village_copy)


def test_seeded_reused_name_is_caught(village_copy: Path) -> None:
    twin = village_copy / "world" / "npcs" / "bram-twin.md"
    text = (village_copy / "world" / "npcs" / "bram-aleson.md").read_text(encoding="utf-8")
    twin.write_text(
        text.replace("id: npc.bram-aleson", "id: npc.bram-twin").replace("status: canon", "status: canon"),
        encoding="utf-8",
    )
    assert "reused_name" in _rules(village_copy)


def test_init_then_check_passes(tmp_path: Path) -> None:
    # s1.7 acceptance completes here: a fresh skeleton validates.
    root = init_repository(tmp_path / "fresh")
    assert check_world(root) == []
    result = runner.invoke(app, ["check", "--root", str(root), "--json"])
    assert result.exit_code == 0


def test_index_command_on_the_village(village_copy: Path) -> None:
    result = runner.invoke(app, ["index", "--root", str(village_copy), "--json"])
    assert result.exit_code == 0, result.stdout
    result = runner.invoke(app, ["index", "--rebuild", "--root", str(village_copy), "--json"])
    assert result.exit_code == 0, result.stdout
    assert (village_copy / ".snorri" / "index.db").exists()


def test_issue_format_is_human_readable(village_copy: Path) -> None:
    _seed(village_copy, "world/npcs/bram-aleson.md", "status: canon", "status: draft")
    issues: list[Issue] = check_world(village_copy)
    assert issues
    assert all(issue.format() for issue in issues)


def test_village_ships_no_disposable_state() -> None:
    # .snorri/ is disposable and gitignored: a gm who plays in the sample world
    # may leave one in the working tree, but it must never be committable, and
    # every fixture copies the world without it (see the copytree ignores).
    gitignore = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(encoding="utf-8")
    assert ".snorri/" in gitignore
