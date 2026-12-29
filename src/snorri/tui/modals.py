"""the modals the screens push (story s5.2; prd "terminal interface").

each modal is a small front end over one service call: search results, an
entity view, a file editor, a generation request, a session sheet or a diff.
they return values through `dismiss`; every behaviour stays in the services.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar, cast

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Label, Markdown, Select, Static, TextArea

from snorri.core.search import SearchHit
from snorri.services.generation import KINDS


@dataclass(frozen=True)
class GenerateRequest:
    """one prep-screen generation request, ready for `services.generation`."""

    kind: str
    anchor: str | None
    count: int
    scale: str | None


class TextModal(ModalScreen[None]):
    """a scrollable markdown panel: entity views, the session sheet, diffs."""

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [("escape", "close", "close")]

    def __init__(self, title: str, body: str) -> None:
        self._title = title
        self._body = body
        super().__init__()

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(self._title, id="modal-title")
            yield Markdown(self._body, id="modal-body")
            yield Button("close", id="modal-close", variant="primary")

    @on(Button.Pressed, "#modal-close")
    def _close_button(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        # textual does not resolve `@on`-decorated methods as binding actions
        self.dismiss(None)


class SearchModal(ModalScreen[str | None]):
    """search hits; selecting one dismisses with its entity id."""

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [("escape", "close", "close")]

    def __init__(self, hits: list[SearchHit]) -> None:
        self._hits = hits
        super().__init__()

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(f"{len(self._hits)} result(s) — enter to open, escape to close", id="modal-title")
            table: DataTable[str] = DataTable(id="search-results", cursor_type="row")
            table.add_columns("name", "id", "path")
            for hit in self._hits:
                table.add_row(hit.name, hit.id, hit.path, key=hit.id)
            yield table

    @on(DataTable.RowSelected, "#search-results")
    def chosen(self, event: DataTable.RowSelected) -> None:
        # row_key is a RowKey wrapper, not a str — str() would hand on the object repr
        self.dismiss(event.row_key.value)

    def action_close(self) -> None:
        self.dismiss(None)


class EditorModal(ModalScreen[str | None]):
    """edits one world file in place; save returns the edited text, cancel None.

    the prd says "edit in $editor"; a textual app cannot hand the terminal to
    an external process, so the editing happens here and the core's
    frontmatter round-trip keeps prose and unknown fields intact (gm decision,
    2026-12-28).
    """

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [("escape", "cancel", "cancel")]

    def __init__(self, title: str, text: str) -> None:
        self._title = title
        self._text = text
        super().__init__()

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Static(self._title, id="modal-title")
            yield TextArea(self._text, id="editor-body", soft_wrap=False)
            with Horizontal(id="modal-buttons"):
                yield Button("save", id="editor-save", variant="success")
                yield Button("cancel", id="editor-cancel")

    @on(Button.Pressed, "#editor-save")
    def save(self) -> None:
        self.dismiss(self.query_one("#editor-body", TextArea).text)

    @on(Button.Pressed, "#editor-cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class GenerateModal(ModalScreen[GenerateRequest | None]):
    """a `snorri new <kind>` request: kind, anchor, count and (for situations) scale."""

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [("escape", "cancel", "cancel")]

    def __init__(self) -> None:
        super().__init__()

    def compose(self) -> ComposeResult:
        kinds = sorted(KINDS)
        with Vertical(id="modal-box"):
            yield Static("request generation (writes a draft; the gm decides)", id="modal-title")
            kind_select: Select[str] = Select(
                [(kind, kind) for kind in kinds], prompt="kind", id="generate-kind"
            )
            yield kind_select
            yield Input(placeholder="anchor: a location the draft fits (optional)", id="generate-anchor")
            yield Input(placeholder="count (1..20, default 1)", id="generate-count")
            scale_select: Select[str] = Select(
                [(scale, scale) for scale in ("", "main", "side")],
                prompt="scale (situations only)",
                id="generate-scale",
            )
            yield scale_select
            with Horizontal(id="modal-buttons"):
                yield Button("generate", id="generate-run", variant="success")
                yield Button("cancel", id="generate-cancel")

    @on(Button.Pressed, "#generate-run")
    def run(self) -> None:
        kind_select = cast("Select[str]", self.query_one("#generate-kind", Select))
        kind = kind_select.value
        if kind is Select.NULL or kind == "":
            self.notify("pick a kind", severity="error")
            return
        anchor = self.query_one("#generate-anchor", Input).value.strip()
        count_raw = self.query_one("#generate-count", Input).value.strip()
        count = 1
        if count_raw:
            if not count_raw.isdigit() or not 1 <= int(count_raw) <= 20:
                self.notify("count must be a whole number between 1 and 20", severity="error")
                return
            count = int(count_raw)
        scale_select = cast("Select[str]", self.query_one("#generate-scale", Select))
        scale_value = scale_select.value
        scale: str | None = None if scale_value is Select.NULL or scale_value == "" else str(scale_value)
        self.dismiss(GenerateRequest(kind=str(kind), anchor=anchor or None, count=count, scale=scale))

    @on(Button.Pressed, "#generate-cancel")
    def cancel(self) -> None:
        self.dismiss(None)

    def action_cancel(self) -> None:
        self.dismiss(None)


class SheetModal(ModalScreen[None]):
    """the session sheet, as markdown, with a hint about saving it."""

    BINDINGS: ClassVar[list[tuple[str, str, str]]] = [("escape", "close", "close")]

    def __init__(self, markdown: str) -> None:
        self._markdown = markdown
        super().__init__()

    def compose(self) -> ComposeResult:
        with Vertical(id="modal-box"):
            yield Label("session sheet — `save plan.md` on the prep screen writes it", id="modal-title")
            yield Markdown(self._markdown, id="modal-body")
            yield Button("close", id="modal-close", variant="primary")

    @on(Button.Pressed, "#modal-close")
    def _close_button(self) -> None:
        self.dismiss(None)

    def action_close(self) -> None:
        # textual does not resolve `@on`-decorated methods as binding actions
        self.dismiss(None)
