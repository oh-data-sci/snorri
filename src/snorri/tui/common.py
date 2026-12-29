"""shared front-end helpers (story s5.2; prd "terminal interface").

the screens are a thin front end: everything here is presentation — turning
service results into text, and reaching the configured model client the same
way the cli does. no behaviour lives in this package (arch §"architecture").
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

from snorri.core.events import Event
from snorri.core.load import load_world
from snorri.model_access import ModelClient, NotConfiguredError, load_model_config
from snorri.model_access.provider import PydanticAiClient
from snorri.services.lookup import EntityView


def model_client(root: Path) -> ModelClient | None:
    """the model client for this world, or None when `[model]` is unset.

    generation and the review recap need a model; everything else works
    offline, so a missing config is a note, never a failure.
    """
    world, _issues = load_world(root)
    try:
        config = load_model_config(world.config)
    except NotConfiguredError:
        return None
    return PydanticAiClient(root, config)


def event_detail(event: Event) -> str:
    """the one line of an event worth showing: its note, summary or payload."""
    if event.note:
        return event.note
    data: Any = event.data
    if data is not None:
        summary = getattr(data, "summary", None)
        if isinstance(summary, str) and summary:
            return summary
        change = getattr(data, "change", None)
        if isinstance(change, str) and change:
            return change
    return ""


def format_event(event: Event) -> str:
    """one running-log line: seq, type, target and the detail."""
    line = f"#{event.event_seq} {event.type.value}"
    if event.target:
        line += f" → {event.target}"
    detail = event_detail(event)
    if detail:
        line += f": {detail}"
    return line


def _state_lines(view: EntityView) -> list[str]:
    """the replayed state slice as `key: value` lines."""
    lines: list[str] = []
    for key, value in view.state.items():
        if isinstance(value, dict):
            inner = ", ".join(f"{k}={v}" for k, v in cast("dict[str, object]", value).items())
            lines.append(f"- {key}: {inner or '-'}")
        else:
            lines.append(f"- {key}: {value}")
    return lines


def render_entity(view: EntityView) -> str:
    """one entity as markdown: fields, replayed state, facts and prose."""
    lines = [f"# {view.name}", f"`{view.entity_id}` — {view.type}, {view.status}", ""]
    if view.aliases:
        lines.append(f"**aliases:** {', '.join(view.aliases)}")
    if view.tags:
        lines.append(f"**tags:** {', '.join(view.tags)}")
    if view.links:
        linked = ", ".join(f"{link['relation']} → {link['target']}" for link in view.links)
        lines.append(f"**links:** {linked}")
    if view.facts:
        lines.append("")
        lines.append("## facts")
        for fact in view.facts:
            truth = "" if fact["truth"] else " (rumour)"
            knowers = ", ".join(str(k) for k in fact["known_by"]) or "no one yet"
            lines.append(f"- {fact['text']}{truth} — known by: {knowers}")
    if view.state:
        lines.append("")
        lines.append("## state (replayed)")
        lines.extend(_state_lines(view))
    if view.body.strip():
        lines.append("")
        lines.append("## prose")
        lines.append(view.body.strip())
    return "\n".join(lines)
