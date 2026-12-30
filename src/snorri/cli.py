"""snorri command line interface.

front end only: parse input, call services/core, show output (arch d6).
contracts: --json envelope {"ok": bool, ...}; exit 0 ok, 1 user error,
2 ambiguity, 3 validation/world error (prd "cli contracts").
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Annotated, Any

import typer
import yaml
from click.exceptions import Abort as ClickAbort

from snorri.core.drafts import (
    DraftError,
    accept_proposal,
    diff_proposal,
    list_proposals,
    load_manifest,
    reject_proposal,
)
from snorri.core.events import (
    DamagedEventLogError,
    EventLogError,
    SessionInfo,
    end_session,
    retract_event,
    start_session,
)
from snorri.core.lifecycle import LifecycleError, create_entity, edit_entity, link_entity, retire_entity
from snorri.core.load import load_world
from snorri.core.repo import AlreadyAWorldError, NotEmptyError, init_repository
from snorri.core.resolve import AmbiguousReferenceError, UnknownReferenceError
from snorri.core.roles import RoleError
from snorri.core.schemas.events import EventValidationError
from snorri.core.schemas.seq import SeqOverflowError
from snorri.core.search import SearchIndex
from snorri.core.validate import check_world
from snorri.model_access import ModelClient, NotConfiguredError, load_model_config
from snorri.model_access.provider import PydanticAiClient
from snorri.services.generation import MAX_COUNT, GenerationError, Request, generate
from snorri.services.improvise import ImproviseError, improvise_npc
from snorri.services.lookup import find_entities, resolve_role, show_entity
from snorri.services.play import Common, PlayError, record_update
from snorri.services.review import ReviewError, ReviewResult, review_session

app = typer.Typer(add_completion=False, help="snorri — the lore keeper.")

session_app = typer.Typer(add_completion=False, help="open and close sessions.")
app.add_typer(session_app, name="session")

update_app = typer.Typer(add_completion=False, help="log one event per aspect: `snorri update <aspect>`.")
app.add_typer(update_app, name="update")

new_app = typer.Typer(
    add_completion=False,
    help="generate draft entities with the model; nothing becomes canon until `snorri drafts accept`.",
)
app.add_typer(new_app, name="new")

drafts_app = typer.Typer(
    add_completion=False,
    help="review and decide on draft proposals: `snorri drafts list | diff | accept | reject`.",
)
app.add_typer(drafts_app, name="drafts")

_ROOT_HELP = "path to the world repository (default: discovered from the working directory)."


@app.callback()
def _root() -> None:
    """snorri — the lore keeper for tabletop role-playing game masters."""


def _emit(
    *,
    json_out: bool,
    ok: bool,
    data: object = None,
    message: str = "",
    code: str = "user_error",
    candidates: list[str] | None = None,
) -> None:
    if json_out:
        payload: dict[str, object] = {"ok": ok}
        if ok:
            payload["data"] = data
        else:
            error: dict[str, object] = {"code": code, "message": message}
            if candidates is not None:
                error["candidates"] = candidates
            payload["error"] = error
        typer.echo(json.dumps(payload))
    elif not ok:
        typer.echo(f"error: {message}", err=True)
        if candidates:
            typer.echo("candidates: " + ", ".join(candidates), err=True)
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


def _session_data(root: Path, info: SessionInfo) -> dict[str, Any]:
    return {"session": info.number, "day": info.day, "path": str(info.path.relative_to(root))}


@session_app.command("start")
def session_start(
    day: int = typer.Option(1, "--day", help="in-world day the session opens on (1..365)."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """open a new session."""
    try:
        world_root = _resolve_root(root)
        info = start_session(world_root, day=day)
    except (LifecycleError, EventLogError, SeqOverflowError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data=_session_data(world_root, info),
        message=f"session {info.number} opened on day {info.day}",
    )


@session_app.command("end")
def session_end(
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """close the active session."""
    try:
        world_root = _resolve_root(root)
        info = end_session(world_root)
    except (LifecycleError, EventLogError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data=_session_data(world_root, info),
        message=f"session {info.number} ended",
    )


@app.command()
def undo(
    event_id: str = typer.Argument(help="id of the event to retract."),
    day: int | None = typer.Option(
        None, "--day", help="in-world day for the retraction (default: the target session's current day)."
    ),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
    json_out: bool = typer.Option(False, "--json", help="machine-readable output."),
) -> None:
    """retract an event; the log is never edited, only appended to."""
    try:
        world_root = _resolve_root(root)
        event = retract_event(world_root, event_id, day=day)
    except (LifecycleError, EventLogError, SeqOverflowError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data={
            "id": event.id,
            "retracts": event.data.retracts[0],
            "session": event.session,
            "day": event.day,
        },
        message=f"retracted {event_id} in session {event.session}",
    )


@app.command()
def init(
    path: Path = typer.Argument(Path.cwd(), help="directory to initialise; created if missing."),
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
    set_field: list[str] = typer.Option([], "--set", help="frontmatter field as key=value (yaml scalar)."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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
    set_field: list[str] = typer.Option([], "--set", help="frontmatter field as key=value (yaml scalar)."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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
    rebuild: bool = typer.Option(False, "--rebuild", help="force a full rebuild of the index."),
    root: Path | None = typer.Option(None, "--root", help=_ROOT_HELP),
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


DayOpt = Annotated[
    int | None, typer.Option("--day", help="in-world day (default: the session's current day).")
]
WorldTimeOpt = Annotated[str, typer.Option("--world-time", help="free-text in-world time, for display only.")]
PresentOpt = Annotated[
    list[str] | None, typer.Option("--present", help="who witnessed the event; pc or npc, repeatable.")
]
NoteOpt = Annotated[str, typer.Option("--note", help="free text stored in the event's note field.")]
RootOpt = Annotated[Path | None, typer.Option("--root", help=_ROOT_HELP)]
JsonOpt = Annotated[bool, typer.Option("--json", help="machine-readable output.")]


def _confirm_promotion(proposal_id: str) -> bool:
    """ask whether a pending draft should become canon so the event can log.

    the players have now seen the entity, so snorri asks to promote it (prd
    "generation"); a no, an abort or a non-interactive run keeps the refusal.
    """
    try:
        return typer.confirm(f"promote proposal {proposal_id} to canon and log?", default=False)
    except (typer.Abort, ClickAbort):
        return False


def _run_update(
    aspect: str,
    refs: dict[str, Any],
    *,
    day: int | None,
    world_time: str,
    present: list[str] | None,
    note: str,
    root: Path | None,
    json_out: bool,
) -> None:
    """resolve, log and report one `snorri update <aspect>`."""
    common = Common(day=day, world_time=world_time, present=tuple(present or ()), note=note)
    try:
        world_root = _resolve_root(root)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    may_promote = not json_out
    while True:
        try:
            event = record_update(world_root, aspect, refs, common)
            break
        except AmbiguousReferenceError as exc:
            _emit(
                json_out=json_out,
                ok=False,
                message=str(exc),
                code="ambiguous_name",
                candidates=exc.candidates,
            )
            raise typer.Exit(code=2) from exc
        except DamagedEventLogError as exc:
            _emit(json_out=json_out, ok=False, message=str(exc), code="world_error")
            raise typer.Exit(code=3) from exc
        except UnknownReferenceError as exc:
            if may_promote and len(exc.drafts) == 1 and _confirm_promotion(exc.drafts[0]):
                try:
                    accept_proposal(world_root, exc.drafts[0])
                except DraftError as draft_exc:
                    _emit(json_out=json_out, ok=False, message=str(draft_exc))
                    raise typer.Exit(code=1) from draft_exc
                may_promote = False
                continue
            _emit(json_out=json_out, ok=False, message=str(exc))
            raise typer.Exit(code=1) from exc
        except (
            LifecycleError,
            PlayError,
            EventValidationError,
            EventLogError,
            SeqOverflowError,
        ) as exc:
            _emit(json_out=json_out, ok=False, message=str(exc))
            raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data={
            "id": event.id,
            "event_seq": event.event_seq,
            "type": event.type.value,
            "session": event.session,
            "day": event.day,
        },
        message=f"logged {event.type.value} {event.id} (seq {event.event_seq})",
    )


@update_app.command("visit")
def update_visit(
    location: str = typer.Option(..., "--location", help="where the party went."),
    with_pc: list[str] = typer.Option([], "--with", help="specific pcs; default: every canon pc."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """the party goes somewhere (visited)."""
    _run_update(
        "visit",
        {"location": location, "with": with_pc},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("meet")
def update_meet(
    npc: str = typer.Option(..., "--npc", help="who the party met."),
    summary: str = typer.Option("", "--summary", help="what happened, briefly."),
    with_pc: list[str] = typer.Option([], "--with", help="specific pcs; default: every canon pc."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """the party meets an npc (met)."""
    _run_update(
        "meet",
        {"npc": npc, "summary": summary, "with": with_pc},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("interact")
def update_interact(
    entity: str = typer.Option(..., "--entity", help="the npc or location interacted with."),
    summary: str = typer.Option(..., "--summary", help="the recorded exchange or occurrence."),
    with_pc: list[str] = typer.Option([], "--with", help="specific pcs; default: every canon pc."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """any recorded exchange or occurrence (interaction)."""
    _run_update(
        "interact",
        {"entity": entity, "summary": summary, "with": with_pc},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("attitude")
def update_attitude(
    npc: str = typer.Option(..., "--npc", help="the npc whose attitude changed."),
    toward: str = typer.Option(..., "--toward", help="'party', or the pc this applies to."),
    to: str = typer.Option(..., "--to", help="hostile, wary, neutral, friendly or devoted."),
    why: str = typer.Option("", "--why", help="the short reason; stored in the event's note field."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """how an npc feels toward the party or one pc (attitude_changed)."""
    _run_update(
        "attitude",
        {"npc": npc, "toward": toward, "to": to, "why": why},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("knowledge")
def update_knowledge(
    pc: list[str] = typer.Option([], "--pc", help="a pc who learned the fact; repeatable."),
    fact: str = typer.Option(..., "--fact", help="the fact's id or local part."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """who learned a fact (learned)."""
    _run_update(
        "knowledge",
        {"pcs": pc, "fact": fact},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("owner")
def update_owner(
    item: str = typer.Option(..., "--item", help="the item that changed hands."),
    from_pc: str = typer.Option("", "--from", help="the pc who gave or dropped it."),
    to_pc: str = typer.Option("", "--to", help="who received it (took: a pc; gave: a pc or npc)."),
    at: str = typer.Option("", "--at", help="where it was dropped (dropped form only)."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """who holds an item: --to (took), --from --to (gave), --from (dropped)."""
    _run_update(
        "owner",
        {"item": item, "from": from_pc, "to": to_pc, "at": at},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("position")
def update_position(
    npc: str = typer.Option(..., "--npc", help="the npc that moved."),
    to: str = typer.Option(..., "--to", help="the destination location."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """where an npc is (npc_moved)."""
    _run_update(
        "position",
        {"npc": npc, "to": to},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("state")
def update_state(
    entity: str = typer.Option(..., "--entity", help="any entity the world changed around."),
    text: str = typer.Option(..., "--text", help="what changed, in free text."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """a free-text world change (state_changed)."""
    _run_update(
        "state",
        {"entity": entity, "text": text},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("clock")
def update_clock(
    situation: str = typer.Option(..., "--situation", help="the situation whose clock advances."),
    to: int = typer.Option(..., "--to", help="the new clock position; must be at least the current one."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """a situation's clock advances (clock_advanced)."""
    _run_update(
        "clock",
        {"situation": situation, "to": to},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("status")
def update_status(
    situation: str = typer.Option(..., "--situation", help="the situation."),
    set_to: str = typer.Option(..., "--set", help="open, resolved or abandoned."),
    resolution: str = typer.Option("", "--resolution", help="required when the status is resolved."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """a situation is open, resolved or abandoned (situation_status)."""
    _run_update(
        "status",
        {"situation": situation, "set": set_to, "resolution": resolution},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


@update_app.command("note")
def update_note(
    text: str = typer.Option(..., "--text", help="the remark."),
    about: str = typer.Option("", "--about", help="what the remark is about; any entity."),
    day: DayOpt = None,
    world_time: WorldTimeOpt = "",
    present: PresentOpt = None,
    note: NoteOpt = "",
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """a remark about anything (note)."""
    _run_update(
        "note",
        {"text": text, "about": about},
        day=day,
        world_time=world_time,
        present=present,
        note=note,
        root=root,
        json_out=json_out,
    )


def _generation_client(world_root: Path) -> ModelClient:
    """build the real model client from `snorri.toml` `[model]`.

    the only place the cli touches a model library; tests monkeypatch this
    to inject a scripted fake.
    """
    world, _issues = load_world(world_root)
    return PydanticAiClient(world_root, load_model_config(world.config))


def _run_new(
    kind: str,
    *,
    anchor: str,
    count: int,
    scale: str | None,
    root: Path | None,
    json_out: bool,
) -> None:
    """run one generation and report the proposal honestly."""
    try:
        world_root = _resolve_root(root)
        client = _generation_client(world_root)
        result = generate(
            world_root,
            Request(kind=kind, anchor=anchor or None, count=count, scale=scale),
            client,
        )
    except AmbiguousReferenceError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc), code="ambiguous_name", candidates=exc.candidates)
        raise typer.Exit(code=2) from exc
    except (UnknownReferenceError, GenerationError, NotConfiguredError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    message = (
        f"proposal {result.proposal_id}: {len(result.files)} draft file(s) staged in "
        f"drafts/{result.proposal_id}/"
    )
    if result.failures:
        message += f"; {len(result.failures)} draft(s) rejected: {'; '.join(result.failures)}"
    if result.warnings:
        message += f"; {len(result.warnings)} review warning(s): {'; '.join(result.warnings)}"
    message += " — review with `snorri drafts diff`, then `snorri drafts accept`"
    _emit(
        json_out=json_out,
        ok=True,
        data={
            "proposal": result.proposal_id,
            "kind": kind,
            "files": [{"id": generated.entity_id, "path": generated.rel_path} for generated in result.files],
            "failures": result.failures,
            "warnings": result.warnings,
        },
        message=message,
    )


@new_app.command("npc")
def new_npc(
    at: str = typer.Option("", "--at", help="location the npc belongs to (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate npc drafts fitting a location (writes a proposal only)."""
    _run_new("npc", anchor=at, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("location")
def new_location(
    near: str = typer.Option("", "--near", help="location the new place nests under (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate place drafts linked to what exists (writes a proposal only)."""
    _run_new("location", anchor=near, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("culture")
def new_culture(
    at: str = typer.Option("", "--at", help="location the culture lives around (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate culture drafts (writes a proposal only)."""
    _run_new("culture", anchor=at, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("faction")
def new_faction(
    at: str = typer.Option("", "--at", help="location the faction operates in (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate faction drafts (writes a proposal only)."""
    _run_new("faction", anchor=at, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("item")
def new_item(
    at: str = typer.Option("", "--at", help="location the item is associated with (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate item drafts, never with a holder (writes a proposal only)."""
    _run_new("item", anchor=at, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("history")
def new_history(
    at: str = typer.Option("", "--at", help="location the past event concerns (loose reference)."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate history drafts (writes a proposal only)."""
    _run_new("history", anchor=at, count=count, scale=None, root=root, json_out=json_out)


@new_app.command("quest")
def new_quest(
    near: str = typer.Option("", "--near", help="location the situation unfolds around (loose reference)."),
    side: bool = typer.Option(False, "--side", help="generate a side situation instead of a main one."),
    count: int = typer.Option(
        1, "--count", help=f"how many drafts to produce (1..{MAX_COUNT}), into one proposal."
    ),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """generate situation drafts (writes a proposal only); no resolution is forced."""
    _run_new(
        "situation", anchor=near, count=count, scale="side" if side else "main", root=root, json_out=json_out
    )


@drafts_app.command("list")
def drafts_list(
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """list pending proposals, oldest first."""
    try:
        world_root = _resolve_root(root)
        manifests = list_proposals(world_root)
    except (DraftError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    if json_out:
        _emit(
            json_out=True,
            ok=True,
            data=[
                {
                    "id": manifest.proposal,
                    "kind": manifest.kind,
                    "count": manifest.count,
                    "created": manifest.created,
                    "warnings": manifest.warnings,
                    "events": len(manifest.events.events) if manifest.events else 0,
                    "files": [proposed.path for proposed in manifest.files],
                }
                for manifest in manifests
            ],
        )
        return
    if not manifests:
        typer.echo("no pending proposals")
        return
    for manifest in manifests:
        notes = f"  ({len(manifest.warnings)} review warning(s))" if manifest.warnings else ""
        events = f"  +{len(manifest.events.events)} event(s)" if manifest.events else ""
        typer.echo(
            f"{manifest.proposal}  {manifest.kind} x{manifest.count}{events}  {manifest.created}{notes}"
        )
        for proposed in manifest.files:
            typer.echo(f"    {proposed.path}")


@drafts_app.command("diff")
def drafts_diff(
    proposal_id: str = typer.Argument(help="the proposal id, from `snorri drafts list`."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """show what a proposal would change, file by file; marks stale targets."""
    try:
        world_root = _resolve_root(root)
        proposal_diff = diff_proposal(world_root, proposal_id)
    except (DraftError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    if json_out:
        _emit(
            json_out=True,
            ok=True,
            data={
                "files": [
                    {"path": diff.path, "action": diff.action, "drifted": diff.drifted, "diff": diff.text}
                    for diff in proposal_diff.files
                ],
                "events": proposal_diff.events,
            },
        )
        return
    for diff in proposal_diff.files:
        stale = "  [STALE: target changed since drafting]" if diff.drifted else ""
        typer.echo(f"--- {diff.action}: {diff.path}{stale}")
        typer.echo(diff.text)
    for line in proposal_diff.events:
        typer.echo(line)


@drafts_app.command("accept")
def drafts_accept(
    proposal_id: str = typer.Argument(help="the proposal id, from `snorri drafts list`."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """apply a proposal: verify every hash, write every file, append events, archive it."""
    try:
        world_root = _resolve_root(root)
        manifest = load_manifest(world_root, proposal_id)
        written = accept_proposal(world_root, proposal_id)
    except (DraftError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    event_count = len(manifest.events.events) if manifest.events is not None else 0
    message = f"accepted {proposal_id}: {len(written)} file(s) written"
    if event_count:
        message += f", {event_count} event(s) appended to the session log"
    _emit(
        json_out=json_out,
        ok=True,
        data={"written": written, "events_appended": event_count},
        message=message,
    )


@drafts_app.command("reject")
def drafts_reject(
    proposal_id: str = typer.Argument(help="the proposal id, from `snorri drafts list`."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """archive a proposal under `drafts/.rejected/`; nothing reaches `world/`."""
    try:
        world_root = _resolve_root(root)
        archived = reject_proposal(world_root, proposal_id)
    except (DraftError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    _emit(
        json_out=json_out,
        ok=True,
        data={"archived": str(archived.relative_to(world_root))},
        message=f"rejected {proposal_id}",
    )


def _review_client(world_root: Path) -> ModelClient | None:
    """the model client for review, or None when `[model]` is unset.

    the recap is the one part of review that needs a model (quality
    requirements); everything else works offline, so a missing config skips
    the recap with a note instead of failing the run.
    """
    world, _issues = load_world(world_root)
    try:
        config = load_model_config(world.config)
    except NotConfiguredError:
        return None
    return PydanticAiClient(world_root, config)


def _print_review(result: ReviewResult) -> None:
    """the human-readable review report: what happened and what review proposes."""
    typer.echo(f"session {result.session:03d} — {result.events} event(s), day {result.day}")
    if result.recap_path:
        typer.echo(f"recap: staged as {result.recap_path}")
    open_ends = [thread for thread in result.threads if thread.kind == "open-situation"]
    thin = [thread for thread in result.threads if thread.kind == "thin-spot"]
    if open_ends:
        typer.echo("loose ends:")
        for thread in open_ends:
            typer.echo(f"  - {thread.text}")
    if thin:
        typer.echo("thin spots:")
        for thread in thin:
            typer.echo(f"  - {thread.text}")
    if result.event_proposals:
        typer.echo("clock proposals:")
        for proposal in result.event_proposals:
            typer.echo(f"  - {proposal.target} → clock position {proposal.data.get('position')}")
    if result.attitude_files:
        typer.echo("attitude baselines:")
        for path in result.attitude_files:
            typer.echo(f"  - {path}")
    for warning in result.warnings:
        typer.echo(f"note: {warning}")
    if result.proposal_id:
        typer.echo(
            f"proposal {result.proposal_id} staged — review with `snorri drafts diff`, "
            "then `snorri drafts accept`"
        )
    else:
        typer.echo("nothing to propose")


@app.command()
def review(
    session: int = typer.Option(None, "--session", help="session number to review (default: the latest)."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """post-session review: recap, loose ends, clocks and proposals."""
    try:
        world_root = _resolve_root(root)
        result = review_session(world_root, session=session, client=_review_client(world_root))
    except (ReviewError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    if json_out:
        _emit(
            json_out=True,
            ok=True,
            data={
                "session": result.session,
                "day": result.day,
                "events": result.events,
                "recap": result.recap_path,
                "proposal": result.proposal_id,
                "warnings": result.warnings,
                "threads": [
                    {"kind": thread.kind, "entity_id": thread.entity_id, "text": thread.text}
                    for thread in result.threads
                ],
                "proposed_events": [
                    {"type": proposal.type.value, "target": proposal.target, "data": proposal.data}
                    for proposal in result.event_proposals
                ],
                "attitude_files": result.attitude_files,
            },
        )
        return
    _print_review(result)


@app.command()
def improvise(
    at: str = typer.Option("", "--at", help="location the npc fits (loose reference)."),
    seed: int | None = typer.Option(None, "--seed", help="draw deterministically from this seed."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """improvise a named npc from world/tables: offline, instant, prints only."""
    try:
        world_root = _resolve_root(root)
        rng: random.Random = (
            random.Random(seed)  # noqa: S311  # seeded for reproducibility, not crypto
            if seed is not None
            else random.SystemRandom()
        )
        result = improvise_npc(world_root, at=at or None, rng=rng)
    except AmbiguousReferenceError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc), code="ambiguous_name", candidates=exc.candidates)
        raise typer.Exit(code=2) from exc
    except (ImproviseError, UnknownReferenceError, LifecycleError) as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    header = result.name
    if result.location_name:
        header += f" — fits {result.location_name}"
    if json_out:
        _emit(
            json_out=True,
            ok=True,
            data={
                "name": result.name,
                "traits": [{"section": section, "item": item} for section, item in result.traits],
                "location": (
                    {"id": result.location_id, "name": result.location_name} if result.location_id else None
                ),
            },
        )
        return
    typer.echo(header)
    for section, item in result.traits:
        typer.echo(f"  {section}: {item}")
    if not result.traits:
        typer.echo("  (no trait tables to draw from)")


@app.command()
def find(
    query: str = typer.Argument(help="what to look for; names, aliases, tags and prose, typos tolerated."),
    limit: int = typer.Option(10, "--limit", help="most hits to show."),
    retired: bool = typer.Option(False, "--retired", help="include retired entities."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """search the world (names, aliases, tags, prose)."""
    try:
        world_root = _resolve_root(root)
    except LifecycleError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    hits = find_entities(world_root, query, limit=limit, include_retired=retired)
    if json_out:
        _emit(
            json_out=True,
            ok=True,
            data=[{"score": hit.score, "id": hit.id, "name": hit.name, "path": hit.path} for hit in hits],
        )
        return
    if not hits:
        typer.echo("no matches")
        return
    for hit in hits:
        typer.echo(f"{hit.id}  {hit.name}  ({hit.path})")


@app.command()
def show(
    reference: str = typer.Argument(help="the entity: id, name, alias or slug, matched loosely."),
    retired: bool = typer.Option(False, "--retired", help="resolve retired entities too."),
    root: RootOpt = None,
    json_out: JsonOpt = False,
) -> None:
    """one entity, with its replayed state."""
    try:
        world_root = _resolve_root(root)
        view = show_entity(world_root, reference, include_retired=retired)
    except AmbiguousReferenceError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc), code="ambiguous_name", candidates=exc.candidates)
        raise typer.Exit(code=2) from exc
    except UnknownReferenceError as exc:
        _emit(json_out=json_out, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    if json_out:
        data = {
            "id": view.entity_id,
            "type": view.type,
            "name": view.name,
            "aliases": view.aliases,
            "tags": view.tags,
            "status": view.status,
            "links": view.links,
            "facts": view.facts,
            "body": view.body,
            "state": view.state,
        }
        _emit(json_out=True, ok=True, data=data)
        return
    typer.echo(f"{view.entity_id} — {view.name} ({view.status})")
    if view.aliases:
        typer.echo("aliases: " + ", ".join(view.aliases))
    if view.tags:
        typer.echo("tags: " + ", ".join(view.tags))
    for link in view.links:
        typer.echo(f"link: {link['relation']} -> {link['target']}")
    for fact in view.facts:
        known = ", ".join(str(who) for who in fact["known_by"]) or "nobody"
        typer.echo(f"fact: {fact['id']} ({'true' if fact['truth'] else 'rumor'}) — known by {known}")
    if view.body.strip():
        typer.echo("")
        typer.echo(view.body.strip())
    if view.state:
        typer.echo("")
        typer.echo("state (replayed):")
        for key, value in view.state.items():
            typer.echo(f"  {key}: {value}")


@app.command()
def tui(
    root: RootOpt = None,
) -> None:
    """the terminal interface: prep, play and review screens (milestone 5)."""
    try:
        world_root = _resolve_root(root)
    except LifecycleError as exc:
        _emit(json_out=False, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    # textual is imported only when the tui starts: the cli stays fast for scripting
    from snorri.tui.app import run_tui  # noqa: PLC0415

    run_tui(world_root)


@app.command()
def mcp(
    root: RootOpt = None,
    as_role: str = typer.Option(
        "gm",
        "--as",
        help="the role this server reads as: gm, an npc id (npc.bram-aleson) or a pc id (pc.asa).",
    ),
) -> None:
    """the mcp server: role-filtered world reads over stdio (milestone 6)."""
    try:
        world_root = _resolve_root(root)
        role = resolve_role(world_root, as_role)
    except (LifecycleError, RoleError) as exc:
        _emit(json_out=False, ok=False, message=str(exc))
        raise typer.Exit(code=1) from exc
    # fastmcp is imported only when the server starts: the cli stays fast for scripting
    from snorri.mcp.server import build_server  # noqa: PLC0415

    build_server(world_root, role=role).run()


def main() -> None:
    """console-script entry point."""
    app()


if __name__ == "__main__":
    main()
