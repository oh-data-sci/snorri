"""the play screen (story s5.2; prd "terminal interface": play).

one search and command bar, the current location with who and what is there,
and a running log — the table-facing third of the tui. the command bar speaks
the cli's dialect (parsed by `tui.dialect`) and every command runs through the
same services the cli uses; nothing here decides anything.
"""

from __future__ import annotations

from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.widgets import Input, RichLog, Static

from snorri.core.events import (
    EventLogError,
    active_session,
    all_events,
    end_session,
    read_events,
    retract_event,
    session_numbers,
    start_session,
)
from snorri.core.load import load_world
from snorri.core.replay import replay
from snorri.core.resolve import AmbiguousReferenceError, UnknownReferenceError
from snorri.core.schemas.entity import Item
from snorri.core.schemas.events import EventValidationError
from snorri.core.schemas.seq import SeqOverflowError
from snorri.services.lookup import find_entities, show_entity
from snorri.services.play import PlayError, record_update
from snorri.services.prep import people_at
from snorri.tui.common import format_event, render_entity
from snorri.tui.dialect import (
    Command,
    DialectError,
    SessionEndCommand,
    SessionStartCommand,
    ShowCommand,
    UndoCommand,
    UpdateCommand,
    parse_command,
)
from snorri.tui.modals import SearchModal, TextModal
from snorri.tui.screens_base import SnorriScreen


class PlayScreen(SnorriScreen):
    """the screen to run a session from: scene, log, search and command bar."""

    def __init__(self, root: Path) -> None:
        self._root = root
        super().__init__()

    def compose(self) -> ComposeResult:
        yield Static("", id="scene")
        yield RichLog(id="log", markup=False, wrap=True)
        yield Input(placeholder="find — name, alias, tag or text", id="search")
        yield Input(placeholder="command — update visit --location tarred-barrel", id="command")

    def on_mount(self) -> None:
        self.refresh_world()
        # widgets do not auto-focus; the command bar is where a session starts
        self.query_one("#command", Input).focus()

    # -- scene and log ----------------------------------------------------------------

    def _scene_text(self) -> str:
        """the current location with who and what is there (prd "play")."""
        world, issues = load_world(self._root)
        if issues:
            return f"the world has {len(issues)} issue(s); run `snorri check` first"
        try:
            info = active_session(self._root)
        except EventLogError as exc:
            return f"event log problem: {exc}"
        lines: list[str] = []
        if info is None:
            lines.append("no session is open — `session start` to open one")
        else:
            lines.append(f"session {info.number:03d} — day {info.day} (open)")
        state = replay(world, all_events(self._root))
        if state.party_location is None:
            lines.append("now: the party has visited nowhere yet")
            return "\n".join(lines)
        location = world.entities.get(state.party_location)
        name = location.name if location is not None else state.party_location
        lines.append(f"now: {name} ({state.party_location})")
        people = people_at(world, state, state.party_location)
        if people:
            who = ", ".join(f"{person.name} ({person.attitude or 'baseline'})" for person in people)
            lines.append(f"there: {who}")
        items = [
            entity.name
            for entity in world.entities.values()
            if isinstance(entity, Item)
            and state.holder_of(entity.id) is None
            and state.item_location_of(entity.id) == state.party_location
        ]
        if items:
            lines.append("items here: " + ", ".join(items))
        return "\n".join(lines)

    def _log_lines(self) -> list[str]:
        """the running log: every event of the active (or latest) session."""
        numbers = session_numbers(self._root)
        if not numbers:
            return ["(no sessions yet — `session start` to open one)"]
        try:
            info = active_session(self._root)
        except EventLogError:
            info = None
        session = info.number if info is not None else numbers[-1]
        try:
            events = read_events(self._root, session)
        except EventLogError as exc:
            return [f"the event log is damaged: {exc}"]
        return [format_event(event) for event in events]

    def refresh_world(self) -> None:
        """re-read world and events; the scene and log always follow the files."""
        self.query_one("#scene", Static).update(self._scene_text())
        log = self.query_one("#log", RichLog)
        log.clear()
        for line in self._log_lines():
            log.write(line)

    # -- the command bar ----------------------------------------------------------------

    @on(Input.Submitted, "#command")
    def run_command(self, event: Input.Submitted) -> None:
        text = event.input.value.strip()
        event.input.clear()
        if not text:
            return
        try:
            command = parse_command(text)
        except DialectError as exc:
            self.notify(str(exc), title="command bar", severity="error")
            return
        try:
            self._execute(command)
        except AmbiguousReferenceError as exc:
            candidates = ", ".join(exc.candidates)
            self.notify(f"{exc}\ncandidates: {candidates}", title="command bar", severity="error")
        except (
            PlayError,
            EventLogError,
            EventValidationError,
            SeqOverflowError,
            UnknownReferenceError,
        ) as exc:
            self.notify(str(exc), title="command bar", severity="error")

    def _execute(self, command: Command) -> None:
        match command:
            case UpdateCommand(aspect=aspect, refs=refs, common=common):
                written = record_update(self._root, aspect, refs, common)
                self.notify(f"logged {written.type.value} (seq {written.event_seq})", title="play")
                self.refresh_world()
            case SessionStartCommand(day=day):
                info = start_session(self._root) if day is None else start_session(self._root, day=day)
                self.notify(f"session {info.number} opened on day {info.day}", title="play")
                self.refresh_world()
            case SessionEndCommand():
                ended = end_session(self._root)
                self.notify(f"session {ended.number} ended", title="play")
                self.refresh_world()
            case UndoCommand(event_id=event_id, day=day):
                retracted = retract_event(self._root, event_id, day=day)
                self.notify(f"retracted {event_id} (seq {retracted.event_seq})", title="play")
                self.refresh_world()
            case ShowCommand(query=query):
                view = show_entity(self._root, query)
                self.tui.push_screen(TextModal(view.name, render_entity(view)))

    # -- the search bar ------------------------------------------------------------------

    @on(Input.Submitted, "#search")
    def run_search(self, event: Input.Submitted) -> None:
        query = event.input.value.strip()
        if not query:
            return
        hits = find_entities(self._root, query, limit=10)
        if not hits:
            self.notify(f"nothing matches {query!r}", title="find")
            return
        self.tui.push_screen(SearchModal(hits), callback=self._open_hit)

    def _open_hit(self, entity_id: str | None) -> None:
        """open the selected search hit as an entity view."""
        if entity_id is None:
            return
        try:
            view = show_entity(self._root, entity_id)
        except (UnknownReferenceError, AmbiguousReferenceError) as exc:
            self.notify(str(exc), title="find", severity="error")
            return
        self.tui.push_screen(TextModal(view.name, render_entity(view)))
