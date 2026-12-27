"""tests for `snorri init` (story s1.7)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.repo import WORLD_DIRS, AlreadyAWorldError, NotEmptyError, init_repository

runner = CliRunner()


def test_init_creates_full_layout(tmp_path: Path) -> None:
    root = tmp_path / "myworld"
    result = init_repository(root)

    assert result == root.resolve()
    assert (root / "snorri.toml").exists()
    assert (root / "style.md").exists()
    for entity_dir in WORLD_DIRS:
        assert (root / "world" / entity_dir).is_dir(), entity_dir
    for top in ("party", "sessions", "drafts", "drafts/.accepted", "drafts/.rejected", ".snorri"):
        assert (root / top).is_dir(), top
    assert (root / ".gitignore").read_text(encoding="utf-8").strip() == ".snorri/"


def test_init_is_guarded_against_existing_world(tmp_path: Path) -> None:
    init_repository(tmp_path)
    with pytest.raises(AlreadyAWorldError):
        init_repository(tmp_path)


def test_init_refuses_non_empty_directory(tmp_path: Path) -> None:
    (tmp_path / "loot.md").write_text("gold", encoding="utf-8")
    with pytest.raises(NotEmptyError):
        init_repository(tmp_path)
    # ... and succeeds with --force, without touching the existing file
    init_repository(tmp_path, force=True)
    assert (tmp_path / "loot.md").read_text(encoding="utf-8") == "gold"
    assert (tmp_path / "snorri.toml").exists()


def test_init_never_overwrites_existing_files(tmp_path: Path) -> None:
    (tmp_path / "style.md").write_text("my own style", encoding="utf-8")
    init_repository(tmp_path, force=True)
    assert (tmp_path / "style.md").read_text(encoding="utf-8") == "my own style"


def test_init_appends_to_existing_gitignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    init_repository(tmp_path)
    lines = (tmp_path / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert ".venv/" in lines
    assert ".snorri/" in lines


def test_cli_init_json(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path / "w"), "--json"])
    assert result.exit_code == 0
    import json

    payload = json.loads(result.stdout)
    assert payload["ok"] is True
    assert payload["data"]["root"].endswith("/w")


def test_cli_init_existing_world_exits_1(tmp_path: Path) -> None:
    init_repository(tmp_path)
    result = runner.invoke(app, ["init", str(tmp_path), "--json"])
    assert result.exit_code == 1
    import json

    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert "error" in payload
