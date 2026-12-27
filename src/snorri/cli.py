"""snorri command line interface.

front end only: parse input, call services/core, show output (arch d6).
contracts: --json envelope {"ok": bool, ...}; exit 0 ok, 1 user error,
2 ambiguity, 3 validation/world error (prd "cli contracts").
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer
import yaml

from snorri.core.lifecycle import LifecycleError, create_entity, edit_entity, link_entity, retire_entity
from snorri.core.load import load_world
from snorri.core.repo import AlreadyAWorldError, NotEmptyError, init_repository
from snorri.core.search import SearchIndex
from snorri.core.validate import check_world

app = typer.Typer(add_completion=False, help="snorri — the lore keeper.")

_ROOT_HELP = "path to the world repository (default: discovered from the working directory)."  # noqa: E501


@app.callback()
def _root() -> None:
    """snorri — the lore keeper for tabletop role-playing game masters."""


def _emit(
    *, json_out: bool, ok: bool, data: object = None, message: str = "", code: str = "user_error"
) -> None:  # noqa: E501
    if json_out:
        payload: dict[str, object] = {"ok": ok}
        if ok:
            payload["data"] = data
        else:
            payload["error"] = {"code": code, "message": message}
        typer.echo(json.dumps(payload))
    elif not ok:
        typer.echo(f"error: {message}", err=True)
    elif message:
        typer.echo(message)


def _resolve_root(root: Path | None) -> Path:
    if root is not None:
        resolved = root.resolve()
        if not resolved.is_dir():
            raise LifecycleError(f"{root} is not a directory")
        return resolved
    for candidate in (Path.cwd(), *Path.cwd().parents):
        if (candidate / "snorri.toml").exists():
            return candidate
    raise LifecycleError("not a snorri world (no snorri.toml found); pass --root")


def _parse_sets(pairs: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise LifecycleError(f"--set expects key=value, got {pair!r}")
        fields[key] = yaml.safe_load(value)
    return fields


@app.command()
def init(
    path: Path = typer.Argument(Path("."), help="directory to initialise; created if missing."),  # noqa: B008
    force: bool = typer.Option(False, "--force", help="allow a non-empty directory."),
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """create a snorri world repository."""
    try:
        root = init_repository(path, force=force)
    except (AlreadyAWorldError, NotEmptyError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(json_out=json_out, ok=True, data={"root": str(root)}, message=f"world initialised at {root}")


@app.command()
def create(
    type_name: str = typer.Argument(
        help="entity type: location, npc, pc, culture, faction, item, history, situation."
    ),
    name: str = typer.Option(..., "--name", help="entity name; the id slug is derived from it."),
    set_field: list[str] = typer.Option([], "--set", help="frontmatter field as key=value (yaml scalar)."),  # noqa: B008
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """create a canon entity by hand (a gm edit, not an event)."""
    try:
        fields = _parse_sets(set_field)
        world_root = _resolve_root(root)
        path = create_entity(world_root, type_name, name, **fields)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    relative = path.relative_to(world_root)
    _emit(json_out=json_out, ok=True, data={"path": str(relative)}, message=f"created {relative}")


@app.command()
def edit(
    entity_id: str = typer.Argument(help="entity id, e.g. npc.bram-aleson."),
    set_field: list[str] = typer.Option([], "--set", help="frontmatter field as key=value (yaml scalar)."),  # noqa: B008
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """edit an entity's frontmatter; the prose body is preserved."""
    try:
        fields = _parse_sets(set_field)
        world_root = _resolve_root(root)
        entity = edit_entity(world_root, entity_id, fields)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(json_out=json_out, ok=True, data={"id": entity.id}, message=f"edited {entity.id}")


@app.command()
def retire(
    entity_id: str = typer.Argument(help="entity id to retire."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """retire an entity (status: retired); it stays in the file."""
    try:
        world_root = _resolve_root(root)
        entity = retire_entity(world_root, entity_id)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(json_out=json_out, ok=True, data={"id": entity.id}, message=f"retired {entity.id}")


@app.command()
def link(
    entity_id: str = typer.Argument(help="entity id the link starts from."),
    relation: str = typer.Option(..., "--relation", help="name of the relation, e.g. works_at."),
    target: str = typer.Option(..., "--target", help="entity id the link points at; must exist."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """link one entity to another."""
    try:
        world_root = _resolve_root(root)
        entity = link_entity(world_root, entity_id, relation, target)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data={"id": entity.id, "relation": relation, "target": target},
        message=f"linked {entity.id} --{relation}--> {target}",
    )


@app.command()
def check(
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """validate the world; report errors with file and rule."""
    try:
        world_root = _resolve_root(root)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    issues = check_world(world_root)
    if issues:
        messages = [issue.format() for issue in issues]
        if json_out:
            typer.echo(
                json.dumps(
                    {
                        "ok": False,
                        "error": {
                            "code": "validation",
                            "message": f"{len(issues)} issue(s)",
                            "issues": messages,
                        },
                    }
                )
            )
        else:
            for message in messages:
                typer.echo(message, err=True)
        raise typer.Exit(code=3)
    _emit(json_out=json_out, ok=True, data={"issues": 0}, message="world is valid")


@app.command()
def index(
    rebuild: bool = typer.Option(  # noqa: B008
        False, "--rebuild", help="force a full rebuild of the index."
    ),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),  # noqa: B008
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """build or refresh .snorri/index.db (a disposable cache; invariant 1)."""
    try:
        world_root = _resolve_root(root)
        world, issues = load_world(world_root)
        if issues:
            raise LifecycleError(f"world has issues; run `snorri check` first ({len(issues)})")
        with SearchIndex.open(world_root) as search_index:
            if rebuild:
                search_index.rebuild(world)
                action = "rebuilt"
            else:
                search_index.sync(world)
                action = "synced"
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data={"entities": len(world.entities)},
        message=f"index {action}: {len(world.entities)} entities",
    )


def main() -> None:
    app()


if __name__ == "__main__":
    main()
