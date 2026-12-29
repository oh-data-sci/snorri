"""the command-bar dialect (story s5.2; prd "terminal interface": play).

the play screen's command bar accepts the same text as the cli's dialect —
`update <aspect> --option value`, `session start`, `session end`, `undo <id>`
and `show <query>` — parsed here into the structures the play service already
understands. the front end parses; the semantics stay in `services.play`.
"""

from __future__ import annotations

import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from snorri.services.play import Common


class DialectError(Exception):
    """the command bar text is not a command snorri understands."""


def _empty_refs() -> dict[str, Any]:
    """a typed empty refs mapping; pyright cannot infer `default_factory=dict` here."""
    return {}


@dataclass(frozen=True)
class UpdateCommand:
    """one `update <aspect>` line: the aspect, its resolved options, the common ones."""

    aspect: str
    refs: dict[str, Any] = field(default_factory=_empty_refs)
    common: Common = field(default_factory=Common)


@dataclass(frozen=True)
class SessionStartCommand:
    """`session start`, optionally with `--day N`."""

    day: int | None = None


@dataclass(frozen=True)
class SessionEndCommand:
    """`session end`."""


@dataclass(frozen=True)
class UndoCommand:
    """`undo <event-id> [--day N]`: retract one logged event."""

    event_id: str
    day: int | None = None


@dataclass(frozen=True)
class ShowCommand:
    """`show <query>`: look one entity up."""

    query: str


type Command = UpdateCommand | SessionStartCommand | SessionEndCommand | UndoCommand | ShowCommand


@dataclass(frozen=True)
class _Option:
    """one option of one aspect: where it lands, and how it behaves."""

    dest: str
    required: bool = False
    repeatable: bool = False
    integer: bool = False


#: the aspect vocabulary, mirroring `docs/command-dialect.md` and the cli.
ASPECTS: dict[str, dict[str, _Option]] = {
    "visit": {
        "--location": _Option("location", required=True),
        "--with": _Option("with", repeatable=True),
    },
    "meet": {
        "--npc": _Option("npc", required=True),
        "--summary": _Option("summary"),
        "--with": _Option("with", repeatable=True),
    },
    "interact": {
        "--entity": _Option("entity", required=True),
        "--summary": _Option("summary", required=True),
        "--with": _Option("with", repeatable=True),
    },
    "attitude": {
        "--npc": _Option("npc", required=True),
        "--toward": _Option("toward", required=True),
        "--to": _Option("to", required=True),
        "--why": _Option("why"),
    },
    "knowledge": {
        "--pc": _Option("pcs", required=True, repeatable=True),
        "--fact": _Option("fact", required=True),
    },
    "owner": {
        "--item": _Option("item", required=True),
        "--from": _Option("from"),
        "--to": _Option("to"),
        "--at": _Option("at"),
    },
    "position": {
        "--npc": _Option("npc", required=True),
        "--to": _Option("to", required=True),
    },
    "state": {
        "--entity": _Option("entity", required=True),
        "--text": _Option("text", required=True),
    },
    "clock": {
        "--situation": _Option("situation", required=True),
        "--to": _Option("to", required=True, integer=True),
    },
    "status": {
        "--situation": _Option("situation", required=True),
        "--set": _Option("set", required=True),
        "--resolution": _Option("resolution"),
    },
    "note": {
        "--text": _Option("text", required=True),
        "--about": _Option("about"),
    },
}

#: the options every update understands (prd "the logging dialect").
COMMON_OPTIONS: dict[str, _Option] = {
    "--day": _Option("day", integer=True),
    "--world-time": _Option("world_time"),
    "--present": _Option("present", repeatable=True),
    "--note": _Option("note"),
}


def _tokens(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError as exc:
        raise DialectError(f"cannot parse the command: {exc}") from exc


def _value(option: _Option, raw: str, what: str) -> Any:
    if option.integer:
        try:
            return int(raw)
        except ValueError as exc:
            raise DialectError(f"{what} needs a whole number, got {raw!r}") from exc
    return raw


def _scan_options(
    rest: list[str], options: dict[str, _Option], aspect: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """walk `--option value` pairs into aspect refs and common options."""
    refs: dict[str, Any] = {}
    common: dict[str, Any] = {}
    index = 0
    while index < len(rest):
        word = rest[index]
        if not word.startswith("--"):
            raise DialectError(f"{aspect} takes no positionals; every value is a named option (got {word!r})")
        option = options.get(word) or COMMON_OPTIONS.get(word)
        if option is None:
            raise DialectError(f"{word!r} is not an option of update {aspect}")
        if index + 1 >= len(rest):
            raise DialectError(f"{word} needs a value")
        raw = rest[index + 1]
        index += 2
        target = refs if word in options else common
        if option.repeatable:
            target.setdefault(option.dest, []).append(_value(option, raw, word))
        else:
            target[option.dest] = _value(option, raw, word)
    return refs, common


def _parse_update(tokens: list[str]) -> UpdateCommand:
    if not tokens:
        raise DialectError("usage: update <aspect> [options] — run `snorri update --help` for the vocabulary")
    aspect, *rest = tokens
    options = ASPECTS.get(aspect)
    if options is None:
        named = ", ".join(sorted(ASPECTS))
        raise DialectError(f"unknown aspect {aspect!r}; the vocabulary is: {named}")
    refs, common = _scan_options(rest, options, aspect)
    missing = [
        name for name, option in options.items() if option.required and not _given(options, refs, name)
    ]
    if missing:
        raise DialectError(f"update {aspect} needs {' '.join(missing)}")
    for option in options.values():
        if not option.repeatable and option.dest not in refs:
            refs[option.dest] = ""  # the cli's default for an optional option: empty means unset
    day = common.get("day")
    present: list[str] = list(common.get("present", []))
    return UpdateCommand(
        aspect=aspect,
        refs=refs,
        common=Common(
            day=None if day is None else int(day),
            world_time=str(common.get("world_time", "")),
            present=tuple(present),
            note=str(common.get("note", "")),
        ),
    )


def _given(options: dict[str, _Option], refs: dict[str, Any], name: str) -> bool:
    """whether a required option was actually provided."""
    option = options[name]
    if option.repeatable:
        return bool(refs.get(option.dest))
    return option.dest in refs


def _parse_session(tokens: list[str]) -> SessionStartCommand | SessionEndCommand:
    if not tokens:
        raise DialectError("usage: session start [--day N] or session end")
    head, *rest = tokens
    if head == "end":
        if rest:
            raise DialectError(f"session end takes no options (got {rest[0]!r})")
        return SessionEndCommand()
    if head == "start":
        day: int | None = None
        index = 0
        while index < len(rest):
            word = rest[index]
            if word != "--day":
                raise DialectError(f"session start only understands --day N (got {word!r})")
            if index + 1 >= len(rest):
                raise DialectError("--day needs a value")
            try:
                day = int(rest[index + 1])
            except ValueError as exc:
                raise DialectError(f"--day needs a whole number, got {rest[index + 1]!r}") from exc
            index += 2
        return SessionStartCommand(day=day)
    raise DialectError(f"unknown session subcommand {head!r}; try `session start` or `session end`")


def _parse_undo(tokens: list[str]) -> UndoCommand:
    positional: list[str] = []
    day: int | None = None
    index = 0
    while index < len(tokens):
        word = tokens[index]
        if word == "--day":
            if index + 1 >= len(tokens):
                raise DialectError("--day needs a value")
            try:
                day = int(tokens[index + 1])
            except ValueError as exc:
                raise DialectError(f"--day needs a whole number, got {tokens[index + 1]!r}") from exc
            index += 2
            continue
        positional.append(word)
        index += 1
    if len(positional) != 1:
        raise DialectError("usage: undo <event-id> [--day N] — the event id is the only positional")
    return UndoCommand(event_id=positional[0], day=day)


def _parse_show(tokens: list[str]) -> ShowCommand:
    query = " ".join(tokens).strip()
    if not query:
        raise DialectError("usage: show <query> — a name, alias, id or slug")
    return ShowCommand(query=query)


def parse_command(text: str) -> Command:
    """parse one command-bar line into the command the services execute."""
    tokens = _tokens(text)
    if not tokens:
        raise DialectError(
            "empty command; try `show <query>`, `update <aspect> ...`, `session start`, `undo <id>`"
        )
    head, *rest = tokens
    match head:
        case "update":
            return _parse_update(rest)
        case "session":
            return _parse_session(rest)
        case "undo":
            return _parse_undo(rest)
        case "show":
            return _parse_show(rest)
        case _:
            raise DialectError(
                f"unknown command {head!r}; the command bar understands update, session, show and undo"
            )


# -- completion and hints (the bar's tab key and its always-visible reminder) ----

#: the command vocabulary; the head of every line the bar understands.
COMMAND_NAMES: tuple[str, ...] = ("session", "show", "undo", "update")

#: the attitude values `--to` accepts (docs/command-dialect.md "attitude").
ATTITUDE_VALUES: tuple[str, ...] = ("hostile", "wary", "neutral", "friendly", "devoted")

#: which entity types each option's value may reference, by (aspect, option).
#: options absent here take free text or numbers and are never completed.
VALUE_TYPES: Mapping[tuple[str, str], tuple[str, ...]] = {
    ("visit", "--location"): ("location",),
    ("visit", "--with"): ("pc",),
    ("meet", "--npc"): ("npc",),
    ("meet", "--with"): ("pc",),
    ("interact", "--entity"): ("npc", "location", "item", "situation", "faction", "culture", "history"),
    ("attitude", "--npc"): ("npc",),
    ("knowledge", "--pc"): ("pc",),
    ("owner", "--item"): ("item",),
    ("owner", "--from"): ("pc", "npc"),
    ("owner", "--to"): ("pc", "npc"),
    ("owner", "--at"): ("location",),
    ("position", "--npc"): ("npc",),
    ("position", "--to"): ("location",),
    ("state", "--entity"): ("npc", "location", "item", "situation", "faction", "culture", "history"),
    ("clock", "--situation"): ("situation",),
    ("status", "--situation"): ("situation",),
    ("note", "--about"): ("npc", "location", "item", "situation", "faction", "culture", "history"),
}


def _no_names() -> dict[str, Sequence[str]]:
    """a typed empty mapping; pyright cannot infer `default_factory=dict` here."""
    return {}


@dataclass(frozen=True)
class Vocabulary:
    """what the screen knows about this world, for value completion.

    the dialect stays pure: it never reads the world itself, the play screen
    hands it the candidate names and the recent event ids.
    """

    #: entity type → the names it may complete to (locations, npcs, pcs, …)
    by_type: Mapping[str, Sequence[str]] = field(default_factory=_no_names)
    #: recent event ids, newest first — the `undo` positional
    event_ids: Sequence[str] = ()


def _tokens_and_partial(text: str) -> tuple[list[str], str]:
    """split *text* into whole tokens and the token being typed (possibly "")."""
    if text and not text[-1].isspace():
        parts = text.split()
        return parts[:-1], parts[-1]
    return text.split(), ""


def partial_token(text: str) -> str:
    """the token at the cursor's word: what tab would complete."""
    return _tokens_and_partial(text)[1]


def _matching(candidates: Sequence[str], partial: str) -> list[str]:
    """candidates starting with *partial* (an opening quote is the gm's, not theirs)."""
    needle = partial.lstrip('"')
    return [candidate for candidate in candidates if candidate.startswith(needle)]


def _value_candidates(aspect: str, option: str, vocabulary: Vocabulary) -> list[str]:
    """what an option's value may be, from the world the screen passed in."""
    if (aspect, option) == ("attitude", "--to"):
        return list(ATTITUDE_VALUES)
    if (aspect, option) == ("attitude", "--toward"):
        return ["party", *vocabulary.by_type.get("pc", ())]
    types = VALUE_TYPES.get((aspect, option))
    if types is None:
        return []
    names = [name for type_name in types for name in vocabulary.by_type.get(type_name, ())]
    return sorted(names)


def completions(text: str, vocabulary: Vocabulary | None = None) -> list[str]:
    """sensible completions for the token being typed, in completion order.

    pure text work: the head of the line picks the vocabulary (commands,
    aspects, options), the token before it picks value candidates. an empty
    list means there is nothing to complete — the hint bar says what is
    understood instead.
    """
    known = vocabulary if vocabulary is not None else Vocabulary()
    tokens, partial = _tokens_and_partial(text)
    if not tokens:
        return _matching(COMMAND_NAMES, partial)
    head, rest = tokens[0], tokens[1:]
    if head == "update":
        return _update_completions(rest, partial, known)
    if head == "session":
        return _session_completions(rest, partial)
    if head == "undo":
        return _undo_completions(rest, partial, known)
    return []


def _session_completions(rest: list[str], partial: str) -> list[str]:
    """`session start`, `session end` and the one option start takes."""
    if not rest:
        return _matching(("start", "end"), partial)
    if rest == ["start"]:
        return _matching(("--day",), partial)
    return []


def _undo_completions(rest: list[str], partial: str, vocabulary: Vocabulary) -> list[str]:
    """the recent event ids; `--day` takes a number, nothing to complete."""
    if rest and rest[-1] == "--day":
        return []
    if partial.startswith("--"):
        return _matching(("--day",), partial)
    return _matching(vocabulary.event_ids, partial)


def _update_completions(rest: list[str], partial: str, vocabulary: Vocabulary) -> list[str]:
    """aspects, then that aspect's options, then the values its options take."""
    if not rest:
        return _matching(sorted(ASPECTS), partial)
    aspect = rest[0]
    options = ASPECTS.get(aspect, {})
    if aspect not in ASPECTS:
        return []
    last = rest[-1]
    if not partial.startswith("--") and (last in options or last in COMMON_OPTIONS):
        # the token before the one being typed is an option: complete its value
        return _value_candidates(aspect, last, vocabulary)
    named = {**options, **COMMON_OPTIONS}
    return _matching(sorted(named), partial)


DEFAULT_HINT = (
    "show <query> · update <aspect> --option value · session start|end · undo <id>"
    " — tab completes, ↑/↓ recall"
)


def hint_for(text: str) -> str:
    """the one-line syntax reminder for whatever *text* says so far."""
    tokens, _partial = _tokens_and_partial(text)
    if not tokens:
        return DEFAULT_HINT
    head, rest = tokens[0], tokens[1:]
    match head:
        case "update":
            return _update_hint(rest)
        case "session":
            return "session start [--day N] · session end"
        case "undo":
            return "undo <event-id> [--day N] — the id from the log line"
        case "show":
            return "show <name, alias, id or slug>"
        case _:
            return DEFAULT_HINT


def _update_hint(rest: list[str]) -> str:
    """the update reminder: the aspect list, or one aspect's options."""
    named = ", ".join(sorted(ASPECTS))
    if not rest:
        return f"update <aspect>: {named}"
    aspect = rest[0]
    if aspect not in ASPECTS:
        return f"update: no aspect {aspect!r}; try: {named}"
    parts: list[str] = []
    for name, option in ASPECTS[aspect].items():
        piece = f"{name} <value>"
        parts.append(piece if option.required else f"[{piece}]")
    common = " ".join(COMMON_OPTIONS)
    return f"update {aspect}: {' '.join(parts)} · common: {common}"
