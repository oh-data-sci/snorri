"""tests for entity lifecycle operations (story s1.3; w1 "by hand or through snorri").

lifecycle commands are gm edits to canon files, not events (arch §3.2):
they write `world/` directly and preserve the prose body.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.lifecycle import LifecycleError, create_entity, edit_entity, link_entity, retire_entity
from snorri.core.load import load_world
from snorri.core.repo import init_repository

runner = CliRunner()


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    return init_repository(tmp_path / "w")


def test_create_npc_writes_a_canon_file(root: Path) -> None:
    path = create_entity(root, "npc", "bram aleson", attitude="wary", wants="quiet evenings")
    assert path.exists()
    assert path.parent == root / "world" / "npcs"
    world, issues = load_world(root)
    assert issues == []
    entity = world.entities["npc.bram-aleson"]
    assert entity is not None
    assert entity.name == "bram aleson"
    assert entity.status.value == "canon"


def test_create_refuses_duplicate_id(root: Path) -> None:
    create_entity(root, "npc", "bram aleson")
    with pytest.raises(LifecycleError, match="already exists"):
        create_entity(root, "npc", "Bram Aleson")


def test_create_refuses_unusable_name(root: Path) -> None:
    with pytest.raises(LifecycleError, match="slug"):
        create_entity(root, "npc", "???")


def test_create_validates_fields(root: Path) -> None:
    with pytest.raises(LifecycleError, match="attitude"):
        create_entity(root, "npc", "x", attitude="furious")


def test_edit_preserves_body_and_updates_fields(root: Path) -> None:
    path = create_entity(root, "npc", "bram aleson")
    path.write_text(
        path.read_text(encoding="utf-8") + "rolls barrels every morning.\n",
        encoding="utf-8",
    )
    edit_entity(root, "npc.bram-aleson", {"attitude": "friendly"})
    world, issues = load_world(root)
    assert issues == []
    entity = world.entities["npc.bram-aleson"]
    assert entity is not None
    assert entity.attitude is not None and entity.attitude.value == "friendly"  # type: ignore[attr-defined]
    assert world.bodies["npc.bram-aleson"] == "rolls barrels every morning.\n"


def test_edit_refuses_id_change(root: Path) -> None:
    create_entity(root, "npc", "bram aleson")
    with pytest.raises(LifecycleError, match="id"):
        edit_entity(root, "npc.bram-aleson", {"id": "npc.other"})


def test_edit_of_missing_entity_is_an_error(root: Path) -> None:
    with pytest.raises(LifecycleError, match="not found"):
        edit_entity(root, "npc.nobody", {"name": "x"})


def test_retire_sets_status_retired(root: Path) -> None:
    create_entity(root, "npc", "old timer")
    retire_entity(root, "npc.old-timer")
    world, issues = load_world(root)
    assert issues == []
    entity = world.entities["npc.old-timer"]
    assert entity is not None
    assert entity.status.value == "retired"


def test_link_appends_and_validates_target(root: Path) -> None:
    create_entity(root, "npc", "bram aleson")
    create_entity(root, "location", "tarred barrel")
    link_entity(root, "npc.bram-aleson", "works_at", "location.tarred-barrel")
    world, _ = load_world(root)
    entity = world.entities["npc.bram-aleson"]
    assert entity is not None
    links = entity.links  # type: ignore[attr-defined]
    assert [(link.relation, link.target) for link in links] == [("works_at", "location.tarred-barrel")]


def test_link_refuses_missing_target(root: Path) -> None:
    create_entity(root, "npc", "bram aleson")
    with pytest.raises(LifecycleError, match="not found"):
        link_entity(root, "npc.bram-aleson", "works_at", "location.nowhere")


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------


def test_cli_create_edit_retire_link(root: Path) -> None:
    import json

    root_arg = ["--root", str(root)]
    result = runner.invoke(
        app,
        ["create", "npc", "--name", "bram aleson", "--set", "attitude=wary", *root_arg, "--json"],
    )
    assert result.exit_code == 0, result.stdout
    assert json.loads(result.stdout)["ok"] is True

    result = runner.invoke(
        app, ["edit", "npc.bram-aleson", "--set", "attitude=friendly", *root_arg, "--json"]
    )  # noqa: E501
    assert result.exit_code == 0, result.stdout

    result = runner.invoke(app, ["create", "location", "--name", "tarred barrel", *root_arg, "--json"])
    assert result.exit_code == 0, result.stdout

    result = runner.invoke(
        app,
        [
            "link",
            "npc.bram-aleson",
            "--relation",
            "works_at",
            "--target",
            "location.tarred-barrel",
            *root_arg,
            "--json",
        ],
    )
    assert result.exit_code == 0, result.stdout

    result = runner.invoke(app, ["retire", "npc.bram-aleson", *root_arg, "--json"])
    assert result.exit_code == 0, result.stdout

    world, issues = load_world(root)
    assert issues == []
    entity = world.entities["npc.bram-aleson"]
    assert entity is not None
    assert entity.status.value == "retired"


def test_cli_create_unknown_type_exits_1(root: Path) -> None:
    import json

    result = runner.invoke(app, ["create", "wizard", "--name", "x", "--root", str(root), "--json"])
    assert result.exit_code == 1
    assert json.loads(result.stdout)["ok"] is False


def test_cli_edit_missing_exits_1(root: Path) -> None:
    result = runner.invoke(app, ["edit", "npc.nobody", "--set", "name=x", "--root", str(root), "--json"])
    assert result.exit_code == 1
