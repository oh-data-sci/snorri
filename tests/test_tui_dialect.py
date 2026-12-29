"""tests for the command-bar dialect (story s5.2; prd "terminal interface").

the parser is the front end's share of the logging dialect: it turns one line
of text into the structures `services.play` already understands, and refuses
everything else with a message the gm can act on.
"""

from __future__ import annotations

import pytest

from snorri.services.play import Common
from snorri.tui.dialect import (
    DialectError,
    SessionEndCommand,
    SessionStartCommand,
    ShowCommand,
    UndoCommand,
    UpdateCommand,
    parse_command,
)

# -- update ----------------------------------------------------------------------


def test_update_visit_minimal() -> None:
    command = parse_command("update visit --location tarred-barrel")
    assert isinstance(command, UpdateCommand)
    assert command.aspect == "visit"
    assert command.refs == {"location": "tarred-barrel"}
    assert command.common == Common()


def test_update_repeatable_options_collect() -> None:
    command = parse_command("update meet --npc bram --with asa --with ulf --summary haggled")
    assert isinstance(command, UpdateCommand)
    assert command.refs["npc"] == "bram"
    assert command.refs["with"] == ["asa", "ulf"]
    assert command.refs["summary"] == "haggled"


def test_update_common_options() -> None:
    command = parse_command(
        "update visit --location mill --day 3 --world-time 'day 3, dusk' --present asa --note quiet"
    )
    assert isinstance(command, UpdateCommand)
    assert command.common.day == 3
    assert command.common.world_time == "day 3, dusk"
    assert command.common.present == ("asa",)
    assert command.common.note == "quiet"


def test_update_quoted_values() -> None:
    command = parse_command('update interact --entity "tarred barrel" --summary "cleaned the taproom"')
    assert isinstance(command, UpdateCommand)
    assert command.refs["entity"] == "tarred barrel"
    assert command.refs["summary"] == "cleaned the taproom"


def test_update_clock_takes_a_whole_number() -> None:
    command = parse_command("update clock --situation smuggling --to 2")
    assert isinstance(command, UpdateCommand)
    assert command.refs["to"] == 2


def test_update_unknown_aspect_lists_the_vocabulary() -> None:
    with pytest.raises(DialectError, match="vocabulary"):
        parse_command("update dance --where here")


def test_update_missing_required_option() -> None:
    with pytest.raises(DialectError, match="--location"):
        parse_command("update visit")


def test_update_unknown_option() -> None:
    with pytest.raises(DialectError, match="--where"):
        parse_command("update visit --location mill --where indoors")


def test_update_option_without_a_value() -> None:
    with pytest.raises(DialectError, match="needs a value"):
        parse_command("update visit --location")


def test_update_positionals_are_refused() -> None:
    with pytest.raises(DialectError, match="no positionals"):
        parse_command("update visit tarred-barrel")


def test_update_bad_integer() -> None:
    with pytest.raises(DialectError, match="whole number"):
        parse_command("update clock --situation smuggling --to soon")


# -- session ---------------------------------------------------------------------


def test_session_start() -> None:
    assert parse_command("session start") == SessionStartCommand(day=None)
    assert parse_command("session start --day 2") == SessionStartCommand(day=2)


def test_session_end() -> None:
    assert parse_command("session end") == SessionEndCommand()


def test_session_bad_subcommand() -> None:
    with pytest.raises(DialectError, match="unknown session subcommand"):
        parse_command("session resume")


def test_session_end_takes_no_options() -> None:
    with pytest.raises(DialectError, match="no options"):
        parse_command("session end --day 3")


# -- undo and show ----------------------------------------------------------------


def test_undo() -> None:
    assert parse_command("undo ev-20261229-1") == UndoCommand(event_id="ev-20261229-1", day=None)
    assert parse_command("undo ev-1 --day 2") == UndoCommand(event_id="ev-1", day=2)


def test_undo_needs_exactly_one_positional() -> None:
    with pytest.raises(DialectError, match="only positional"):
        parse_command("undo ev-1 ev-2")


def test_show_joins_the_query() -> None:
    assert parse_command("show tarred barrel") == ShowCommand(query="tarred barrel")


def test_show_needs_a_query() -> None:
    with pytest.raises(DialectError, match="query"):
        parse_command("show")


# -- the bar itself ----------------------------------------------------------------


def test_empty_command() -> None:
    with pytest.raises(DialectError, match="empty command"):
        parse_command("   ")


def test_unknown_command() -> None:
    with pytest.raises(DialectError, match="unknown command"):
        parse_command("brew ale")


def test_unbalanced_quotes() -> None:
    with pytest.raises(DialectError, match="cannot parse"):
        parse_command('show "unclosed')
