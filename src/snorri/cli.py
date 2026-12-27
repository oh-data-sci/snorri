"""snorri command line interface.

front end only: parse input, call services/core, show output (arch d6).
contracts: --json envelope {"ok": bool, ...}; exit 0 ok, 1 user error,
2 ambiguity, 3 validation/world error (prd "cli contracts").
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from snorri.core.repo import AlreadyAWorldError, NotEmptyError, init_repository

app = typer.Typer(add_completion=False, help="snorri — the lore keeper.")


@app.callback()
def _root() -> None:
    """snorri — the lore keeper for tabletop role-playing game masters."""


def _emit(*, json_out: bool, ok: bool, data: object = None, message: str = "") -> None:
    if json_out:
        payload: dict[str, object] = {"ok": ok}
        if ok:
            payload["data"] = data
        else:
            payload["error"] = {"code": "user_error", "message": message}
        typer.echo(json.dumps(payload))
    elif not ok:
        typer.echo(f"error: {message}", err=True)
    elif message:
        typer.echo(message)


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


def main() -> None:
    app()


if __name__ == "__main__":
    main()
