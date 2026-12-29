"""the review screen (story s5.4; prd "terminal interface": review).

recap, loose ends, clocks and the proposal queue: run the review service,
read its report, then diff, accept or reject what it staged. the review and
drafts services do the work; this screen only shows and asks.
"""

from __future__ import annotations

from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, cast

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Button, DataTable, Input, RichLog

from snorri.core.drafts import (
    DraftError,
    accept_proposal,
    diff_proposal,
    list_proposals,
    reject_proposal,
)
from snorri.model_access import ModelCallError
from snorri.services.review import ReviewError, ReviewResult, review_session
from snorri.tui.common import model_client
from snorri.tui.modals import TextModal
from snorri.tui.screens_base import SnorriScreen

if TYPE_CHECKING:
    from snorri.tui.app import SnorriApp


class ReviewScreen(SnorriScreen):
    """the after-session screen: the review report and the proposal queue."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._selected: str | None = None
        super().__init__()

    def compose(self) -> ComposeResult:
        with Horizontal(id="review-top"):
            yield Input(placeholder="session number (default: the latest)", id="review-session")
            yield Button("run review", id="review-run", variant="primary")
        yield RichLog(id="review-report", markup=False, wrap=True)
        yield DataTable(id="review-drafts", cursor_type="row")
        with Horizontal(id="review-buttons"):
            yield Button("diff", id="review-diff")
            yield Button("accept", id="review-accept", variant="success")
            yield Button("reject", id="review-reject", variant="error")

    def on_mount(self) -> None:
        self._fill_drafts()

    # -- the proposal queue ------------------------------------------------------------------

    def _fill_drafts(self) -> None:
        table = cast("DataTable[str]", self.query_one("#review-drafts", DataTable))
        table.clear()
        table.add_columns("proposal", "kind", "created", "files", "events")
        for manifest in list_proposals(self._root):
            table.add_row(
                manifest.proposal,
                manifest.kind,
                manifest.created,
                str(len(manifest.files)),
                "yes" if manifest.events is not None else "",
                key=manifest.proposal,
            )

    @on(DataTable.RowSelected, "#review-drafts")
    def chosen(self, event: DataTable.RowSelected) -> None:
        key = event.row_key.value
        if key is None:
            return
        self._selected = key

    def _require_selection(self) -> str | None:
        if self._selected is None:
            self.notify("pick a proposal first", title="drafts", severity="error")
            return None
        return self._selected

    @on(Button.Pressed, "#review-diff")
    def show_diff(self) -> None:
        proposal_id = self._require_selection()
        if proposal_id is None:
            return
        try:
            diff = diff_proposal(self._root, proposal_id)
        except DraftError as exc:
            self.notify(str(exc), title="diff", severity="error")
            return
        parts: list[str] = []
        for file_diff in diff.files:
            drift = " — target drifted since drafting; accept will refuse" if file_diff.drifted else ""
            parts.append(f"## {file_diff.action} {file_diff.path}{drift}\n\n```diff\n{file_diff.text}\n```")
        if diff.events:
            parts.append("## proposed events\n\n" + "\n".join(f"- {line}" for line in diff.events))
        body = "\n\n".join(parts) if parts else "(this proposal changes nothing)"
        self.tui.push_screen(TextModal(f"proposal {proposal_id}", body))

    @on(Button.Pressed, "#review-accept")
    def accept_selected(self) -> None:
        proposal_id = self._require_selection()
        if proposal_id is None:
            return
        try:
            written = accept_proposal(self._root, proposal_id)
        except DraftError as exc:
            self.notify(str(exc), title="accept", severity="error")
            return
        self._selected = None
        self._fill_drafts()
        self.notify(f"accepted {proposal_id}: " + ", ".join(written), title="accept")

    @on(Button.Pressed, "#review-reject")
    def reject_selected(self) -> None:
        proposal_id = self._require_selection()
        if proposal_id is None:
            return
        try:
            archived = reject_proposal(self._root, proposal_id)
        except DraftError as exc:
            self.notify(str(exc), title="reject", severity="error")
            return
        self._selected = None
        self._fill_drafts()
        self.notify(f"rejected {proposal_id} (archived to {archived})", title="reject")

    # -- running the review --------------------------------------------------------------------

    @on(Button.Pressed, "#review-run")
    def run_review(self) -> None:
        raw = self.query_one("#review-session", Input).value.strip()
        session: int | None = None
        if raw:
            if not raw.isdigit():
                self.notify("the session number must be a whole number", title="review", severity="error")
                return
            session = int(raw)
        # the app reference goes into the thread explicitly: worker threads do not
        # inherit the event loop's context
        self.run_worker(partial(self._review_job, session, self.tui), thread=True, exclusive=True)

    def _review_job(self, session: int | None, app: SnorriApp) -> None:
        """runs in a worker thread: the recap may call a model."""
        try:
            result = review_session(self._root, session=session, client=model_client(self._root))
        except (ReviewError, ModelCallError) as exc:
            app.call_from_thread(self.notify, str(exc), title="review", severity="error")
            return
        app.call_from_thread(self._show_review, result)

    def _show_review(self, result: ReviewResult) -> None:
        """the report, mirroring `snorri review`'s human output."""
        report = self.query_one("#review-report", RichLog)
        report.clear()
        report.write(f"session {result.session:03d} — {result.events} event(s), day {result.day}")
        if result.recap_path:
            report.write(f"recap: staged as {result.recap_path}")
        for thread in result.threads:
            label = "loose end" if thread.kind == "open-situation" else "thin spot"
            report.write(f"{label}: {thread.text}")
        for proposal in result.event_proposals:
            report.write(f"clock proposal: {proposal.target} → position {proposal.data.get('position')}")
        for path in result.attitude_files:
            report.write(f"attitude baseline: {path}")
        for warning in result.warnings:
            report.write(f"note: {warning}")
        if result.proposal_id:
            report.write(f"proposal {result.proposal_id} staged — diff it, then accept or reject")
        else:
            report.write("nothing to propose")
        self._fill_drafts()
        self.notify("review done", title="review")
