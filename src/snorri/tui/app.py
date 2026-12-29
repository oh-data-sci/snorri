"""the terminal interface (milestone 5; prd "terminal interface").

one app, three tabs — prep, play and review — over the same services the cli
uses. the front end parses input and presents results; every behaviour stays
in core and services (arch §"architecture"). entry point: `snorri tui`.
"""

from __future__ import annotations

from pathlib import Path

from textual.app import App, ComposeResult
from textual.widgets import Footer, Header, TabbedContent, TabPane

from snorri.tui.play_screen import PlayScreen
from snorri.tui.prep_screen import PrepScreen
from snorri.tui.review_screen import ReviewScreen


class SnorriTabbedContent(TabbedContent):
    """tabbed content that ignores focus arriving in a hidden pane.

    switching tabs blurs the outgoing pane's focused widget; textual's focus
    reset then re-focuses a sibling *inside the pane that was just hidden*,
    and the stock handler would snap the active tab back to it. a pane that
    is not displayed cannot own the focus, so those events are dropped.
    """

    def _on_tab_pane_focused(self, event: TabPane.Focused) -> None:
        if event.tab_pane.styles.display == "none":
            # stop() only halts bubbling; prevent_default() also skips the
            # base-class handler, which would snap the active tab back
            event.prevent_default().stop()
            return
        super()._on_tab_pane_focused(event)


CSS = """
Screen {
    layers: base;
}

/* the tab strip owns the window below the header; the switcher and panes
   must be told their height — textual defaults them all to `auto` */
TabbedContent {
    height: 1fr;
}
TabbedContent ContentSwitcher {
    height: 1fr;
}
TabbedContent TabPane {
    height: 1fr;
}

/* play: scene on top, running log, then the two bars */
#scene {
    height: auto;
    max-height: 10;
    padding: 0 1;
    background: $panel;
}
#log {
    height: 1fr;
    border-top: round $primary;
    border-bottom: round $primary;
}
#search,
#command {
    height: 3;
    margin: 0 1;
}
#hint {
    height: auto;
    min-height: 1;
    margin: 0 1 1 1;
    color: $secondary;
}

/* prep: browser left, detail and actions right */
#prep-row {
    height: 1fr;
}
#prep-browse {
    width: 40%;
    border-right: round $primary;
}
#prep-side {
    width: 60%;
}
#prep-detail {
    height: 1fr;
    overflow-y: auto;
    padding: 0 1;
}
#prep-buttons {
    height: auto;
    padding: 0 1;
}
#prep-buttons Button {
    margin-right: 1;
}

/* review: controls, report, queue */
#review-top {
    height: auto;
    padding: 0 1;
}
#review-top Input {
    width: 1fr;
    margin-right: 1;
}
#review-report {
    height: 1fr;
    border-top: round $primary;
    border-bottom: round $primary;
}
#review-drafts {
    height: 10;
}
#review-buttons {
    height: auto;
    padding: 0 1;
}
#review-buttons Button {
    margin-right: 1;
}

/* shared modal chrome */
ModalScreen {
    align: center middle;
}
#modal-box {
    width: 92%;
    height: 92%;
    border: round $primary;
    padding: 0 1;
    background: $panel;
}
#modal-title {
    height: auto;
    padding: 1 0 0 0;
}
#modal-body {
    height: 1fr;
    overflow-y: auto;
}
#modal-buttons {
    height: auto;
    padding: 1 0;
}
#modal-buttons Button {
    margin-right: 1;
}
#editor-body {
    height: 1fr;
    border: round $secondary;
}
#search-results {
    height: 1fr;
}
"""


class SnorriApp(App[None]):
    """snorri at a glance: prep, play and review in tabs (prd "terminal interface")."""

    TITLE = "snorri"
    CSS = CSS

    def __init__(self, root: Path) -> None:
        self._root = root
        super().__init__()

    @property
    def root(self) -> Path:
        """the world repository this interface runs over."""
        return self._root

    def compose(self) -> ComposeResult:
        yield Header()
        with SnorriTabbedContent(initial="play"):
            with TabPane("Prep", id="prep"):
                yield PrepScreen(self._root)
            with TabPane("Play", id="play"):
                yield PlayScreen(self._root)
            with TabPane("Review", id="review"):
                yield ReviewScreen(self._root)
        yield Footer()


def run_tui(root: Path) -> None:
    """run the terminal interface over the world at *root*; blocks until exit."""
    SnorriApp(root).run()
