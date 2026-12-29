"""the prep screen (story s5.3; prd "terminal interface": prep).

browse the world, request generation, improvise an npc, edit a file in the
in-tui editor and build the session sheet — everything before the session.
the screens only parse input and show output; the work is the prep, lookup,
generation, improvise and lifecycle services'.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

from pydantic import ValidationError
from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Input, Markdown

from snorri.core.frontmatter import FrontmatterError, parse_frontmatter, write_document
from snorri.core.load import load_world
from snorri.core.resolve import AmbiguousReferenceError, UnknownReferenceError
from snorri.core.schemas.entity import parse_entity_frontmatter
from snorri.model_access import ModelCallError, ModelClient
from snorri.services.generation import GenerationError, Request, generate
from snorri.services.improvise import ImproviseError, improvise_npc
from snorri.services.lookup import show_entity
from snorri.services.prep import PrepError, build_session_sheet, render_sheet, save_plan
from snorri.tui.common import model_client, render_entity
from snorri.tui.modals import EditorModal, GenerateModal, GenerateRequest, SheetModal, TextModal
from snorri.tui.screens_base import SnorriScreen

if TYPE_CHECKING:
    from snorri.tui.app import SnorriApp


class PrepScreen(SnorriScreen):
    """world browser, generation requests, the file editor and the session sheet."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._selected: str | None = None
        super().__init__()

    def compose(self) -> ComposeResult:
        with Horizontal(id="prep-row"):
            with Vertical(id="prep-browse"):
                yield Input(placeholder="filter by name, id or tag", id="prep-filter")
                yield DataTable(id="prep-entities", cursor_type="row")
            with Vertical(id="prep-side"):
                yield Markdown("", id="prep-detail")
                with Horizontal(id="prep-buttons"):
                    yield Button("edit file", id="prep-edit")
                    yield Button("improvise npc", id="prep-improvise")
                    yield Button("new … (model)", id="prep-generate")
                    yield Button("session sheet", id="prep-sheet")
                    yield Button("save plan.md", id="prep-save")

    def on_mount(self) -> None:
        self._fill_table("")

    # -- browsing ------------------------------------------------------------------------

    def _fill_table(self, query: str) -> None:
        world, _issues = load_world(self._root)
        needle = query.strip().casefold()
        table = cast("DataTable[str]", self.query_one("#prep-entities", DataTable))
        table.clear()
        table.add_columns("type", "name", "id")
        rows = sorted(
            (
                entity
                for entity in world.entities.values()
                if not needle
                or needle in entity.name.casefold()
                or needle in entity.id.casefold()
                or any(needle in tag.casefold() for tag in entity.tags)
            ),
            key=lambda entity: (entity.id.split(".", 1)[0], entity.name.casefold()),
        )
        for entity in rows:
            table.add_row(entity.id.split(".", 1)[0], entity.name, entity.id, key=entity.id)

    @on(Input.Changed, "#prep-filter")
    def filtered(self, event: Input.Changed) -> None:
        self._fill_table(event.value)

    @on(DataTable.RowSelected, "#prep-entities")
    def chosen(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if key is None:
            return
        self._selected = key
        try:
            view = show_entity(self._root, self._selected)
        except (UnknownReferenceError, AmbiguousReferenceError) as exc:
            self.notify(str(exc), title="prep", severity="error")
            return
        self.query_one("#prep-detail", Markdown).update(render_entity(view))

    # -- editing (in-tui; the prd's `$editor` cannot take over a textual terminal) -------

    @on(Button.Pressed, "#prep-edit")
    def edit_selected(self) -> None:
        source = self._selected_source()
        if source is None:
            return
        text = source.read_text(encoding="utf-8")
        self.tui.push_screen(
            EditorModal(f"editing {source} — the id never changes", text),
            callback=self._save_edit,
        )

    def _selected_source(self) -> Path | None:
        if self._selected is None:
            self.notify("pick an entity first", title="edit", severity="error")
            return None
        world, _issues = load_world(self._root)
        source = world.sources.get(self._selected)
        if source is None:
            self.notify(f"no file found for {self._selected}", title="edit", severity="error")
            return None
        return source

    def _save_edit(self, text: str | None) -> None:
        """validate the edited document, then write it; prose and unknown fields survive."""
        if text is None or self._selected is None:
            return
        try:
            front, _body = parse_frontmatter(text)
            entity, _extras = parse_entity_frontmatter(front)
        except (FrontmatterError, ValidationError) as exc:
            self.notify(f"not saved: {exc}", title="edit", severity="error")
            return
        if entity.id != self._selected:
            self.notify(
                f"not saved: the id must stay {self._selected} (ids never change)",
                title="edit",
                severity="error",
            )
            return
        world, _issues = load_world(self._root)
        source = world.sources[self._selected]
        write_document(source, text)
        self.notify(f"saved {source.relative_to(self._root)}", title="edit")
        self._fill_table(self.query_one("#prep-filter", Input).value)
        self.query_one("#prep-detail", Markdown).update(
            render_entity(show_entity(self._root, self._selected))
        )

    # -- improvising (offline, prd p7) ----------------------------------------------------

    @on(Button.Pressed, "#prep-improvise")
    def improvise_selected(self) -> None:
        at = self._selected if self._selected is not None and self._selected.startswith("location.") else None
        try:
            result = improvise_npc(self._root, at=at)
        except (ImproviseError, AmbiguousReferenceError, UnknownReferenceError) as exc:
            self.notify(str(exc), title="improvise", severity="error")
            return
        lines = [f"# {result.name}"]
        if result.location_name:
            lines.append(f"fits {result.location_name}")
        for section, item in result.traits:
            lines.append(f"- **{section or 'general'}:** {item}")
        lines.append("")
        lines.append("(a sketch, printed only — nothing was written; `new npc` drafts a file)")
        self.tui.push_screen(TextModal("improvised npc", "\n".join(lines)))

    # -- generation (model-backed; a proposal, never canon) --------------------------------

    @on(Button.Pressed, "#prep-generate")
    def request_generation(self) -> None:
        self.tui.push_screen(GenerateModal(), callback=self._generate)

    def _generate(self, request: GenerateRequest | None) -> None:
        if request is None:
            return
        client = model_client(self._root)
        if client is None:
            self.notify(
                "no [model] configured in snorri.toml; generation needs a model "
                "(improvise and the review report work offline)",
                title="generate",
                severity="error",
            )
            return
        # the app reference goes into the thread explicitly: worker threads do not
        # inherit the event loop's context
        self.run_worker(
            partial(self._generate_job, request, client, self.tui),
            thread=True,
            exclusive=True,
        )

    def _generate_job(self, request: GenerateRequest, client: ModelClient, app: SnorriApp) -> None:
        """runs in a worker thread: the model call must not freeze the interface."""
        try:
            result = generate(
                self._root,
                Request(kind=request.kind, anchor=request.anchor, count=request.count, scale=request.scale),
                client,
            )
        except (GenerationError, ModelCallError) as exc:
            app.call_from_thread(self.notify, str(exc), title="generate", severity="error")
            return
        app.call_from_thread(
            self.notify,
            f"proposal {result.proposal_id} staged — review and accept it on the review screen",
            title="generate",
        )

    # -- the session sheet (prd w6) ---------------------------------------------------------

    @on(Button.Pressed, "#prep-sheet")
    def show_sheet(self) -> None:
        try:
            sheet = build_session_sheet(self._root)
        except PrepError as exc:
            self.notify(str(exc), title="session sheet", severity="error")
            return
        self.tui.push_screen(SheetModal(render_sheet(sheet)))

    @on(Button.Pressed, "#prep-save")
    def save_plan_file(self) -> None:
        try:
            sheet = build_session_sheet(self._root)
            path = save_plan(self._root, sheet)
        except PrepError as exc:
            self.notify(str(exc), title="plan", severity="error")
            return
        self.notify(f"wrote {path.relative_to(self._root)}", title="plan")
