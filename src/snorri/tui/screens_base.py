"""the shared screen base (story s5.2; prd "terminal interface").

textual's `app` getter is loosely typed upstream; every snorri tab gets a
typed handle on the running app through here. the tabs are plain widgets, not
screens: a `Screen` auto-focuses its first focusable child on compose, and
three screens composed inside one tabbed view fight over focus forever.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from textual.widget import Widget

if TYPE_CHECKING:
    from snorri.tui.app import SnorriApp


class SnorriScreen(Widget):
    """a snorri tab with a typed handle on the running app."""

    DEFAULT_CSS = """
    SnorriScreen {
        height: 100%;
    }
    """

    @property
    def tui(self) -> SnorriApp:
        """the running snorri app."""
        # textual's `app` getter is typed as App[Unknown]; the cast is the escape hatch
        return cast("SnorriApp", self.app)  # pyright: ignore[reportUnknownMemberType]
