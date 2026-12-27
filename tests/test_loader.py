"""tests for the repository loader (story s1.3; arch §4.3)."""

from __future__ import annotations

from pathlib import Path

from snorri.core.load import Issue, load_world
from snorri.core.repo import init_repository
from snorri.core.schemas.entity import Npc, Situation

NPC_FILE = """\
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


def _repo(tmp_path: Path) -> Path:
    return init_repository(tmp_path / "world-repo")


def _write(root: Path, relative: str, text: str) -> Path:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_load_world_reads_entities_config_and_style(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/bram-aleson.md", NPC_FILE)
    world, issues = load_world(root)
    assert issues == []
    entity = world.entities["npc.bram-aleson"]
    assert isinstance(entity, Npc)
    assert entity.attitude is not None
    assert entity.attitude.value == "wary"
    assert world.sources["npc.bram-aleson"].name == "bram-aleson.md"
    assert world.bodies["npc.bram-aleson"].startswith("rolls barrels")
    assert "name" in world.config["world"]
    assert world.style is not None
    assert "style guide" in world.style
    assert world.session_dirs == []


def test_loader_reports_damaged_file_with_location(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/broken.md", "---\nid: [unclosed\n---\n")
    world, issues = load_world(root)
    assert world.entities == {}
    assert len(issues) == 1
    issue = issues[0]
    assert issue.rule == "unreadable"
    assert "world/npcs/broken.md" in str(issue.path)


def test_loader_reports_schema_errors(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/bad.md", NPC_FILE.replace("attitude: wary", "attitude: furious"))
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["schema"]
    assert issues[0].path is not None
    assert str(issues[0].path).endswith("bad.md")


def test_loader_rejects_draft_status_in_world(tmp_path: Path) -> None:
    # prd "draft semantics": a draft status in world/ is an error.
    root = _repo(tmp_path)
    _write(root, "world/npcs/drafty.md", NPC_FILE.replace("status: canon", "status: draft"))
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["schema"]


def test_loader_reports_unknown_type(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/mystery.md", NPC_FILE.replace("type: npc", "type: wizard"))
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["unknown_type"]


def test_loader_reports_duplicate_ids(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/bram-aleson.md", NPC_FILE)
    _write(root, "world/npcs/bram-aleson-copy.md", NPC_FILE)
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["duplicate_id"]
    assert issues[0].entity_id == "npc.bram-aleson"


def test_loader_ignores_tables_dir(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/tables/names.md", "# names\n\n- bram\n- greta\n")
    world, issues = load_world(root)
    assert issues == []
    assert world.entities == {}


def test_loader_reads_situation_with_rules(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(
        root,
        "world/situations/smuggling.md",
        """\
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
""",
    )
    world, issues = load_world(root)
    assert issues == []
    situation = world.entities["situation.smuggling"]
    assert isinstance(situation, Situation)
    assert situation.conclusions == ["bram-smuggles"]


def test_issue_format_names_file_entity_and_rule(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "world/npcs/bad.md", NPC_FILE.replace("attitude: wary", "attitude: furious"))
    _, issues = load_world(root)
    text = issues[0].format()
    assert "schema" in text
    assert "bad.md" in text


def test_malformed_toml_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(root, "snorri.toml", "[world\nname = broken\n")
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["config"]


def test_missing_config_is_reported(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    (root / "snorri.toml").unlink()
    _, issues = load_world(root)
    assert [issue.rule for issue in issues] == ["config"]


def test_extras_are_kept_for_round_trip(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    _write(
        root,
        "world/npcs/bram-aleson.md",
        NPC_FILE.replace("attitude: wary", "attitude: wary\nnote_to_gm: chat"),
    )
    world, issues = load_world(root)
    assert issues == []
    assert world.extras["npc.bram-aleson"] == {"note_to_gm": "chat"}


def test_load_world_on_empty_repo_has_no_issues(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    world, issues = load_world(root)
    assert issues == []
    assert world.entities == {}
    assert isinstance(world.config, dict)


def test_issue_dataclass_shape() -> None:
    issue: Issue = Issue(rule="schema", path=Path("a/b.md"), entity_id="npc.x", message="boom")
    assert issue.rule == "schema"
    assert "boom" in issue.format()


def test_the_load_cache_rereads_changed_files(tmp_path: Path) -> None:
    root = _repo(tmp_path)
    path = _write(root, "world/npcs/bram-aleson.md", NPC_FILE)
    first, _ = load_world(root)
    assert "npc.bram-aleson" in first.entities
    # a changed file invalidates the cache: the next load re-reads from disk
    path.write_text(NPC_FILE.replace("attitude: wary", "attitude: friendly"), encoding="utf-8")
    second, _ = load_world(root)
    assert second.entities["npc.bram-aleson"].attitude == "friendly"  # type: ignore[union-attr]
    # an untouched world comes back from the cache, identical
    third, _ = load_world(root)
    assert third is second
