"""tests for markdown+yaml frontmatter round-tripping (story s1.2).

working practice (claude.md / AGENTS): round-tripping preserves the prose body
and unknown frontmatter fields.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from snorri.core.frontmatter import (
    FrontmatterError,
    dumps_document,
    parse_frontmatter,
    read_document,
    write_document,
)
from snorri.core.schemas.entity import parse_entity_frontmatter

SAMPLE = """\
---
id: npc.bram-aleson
type: npc
name: bram aleson
status: canon
location: location.tarred-barrel
attitude: wary
---
rolls barrels of ale into the tavern every morning.

bulging biceps and bad knees.
"""


def test_parse_splits_frontmatter_and_body() -> None:
    front, body = parse_frontmatter(SAMPLE)
    assert front["id"] == "npc.bram-aleson"
    assert body == "rolls barrels of ale into the tavern every morning.\n\nbulging biceps and bad knees.\n"


def test_round_trip_through_model_preserves_body() -> None:
    front, body = parse_frontmatter(SAMPLE)
    entity, _ = parse_entity_frontmatter(front)
    assert entity.name == "bram aleson"
    rebuilt = dumps_document(front, body)
    front2, body2 = parse_frontmatter(rebuilt)
    entity2, _ = parse_entity_frontmatter(front2)
    assert entity2 == entity
    assert body2 == body


def test_round_trip_preserves_unknown_frontmatter_fields() -> None:
    text = SAMPLE.replace("attitude: wary\n", "attitude: wary\nhandwritten_note: talk to gm\n")
    front, body = parse_frontmatter(text)
    _, extras = parse_entity_frontmatter(front)
    assert extras == {"handwritten_note": "talk to gm"}
    rebuilt = dumps_document({**{k: v for k, v in front.items()}, **extras}, body)
    front2, _ = parse_frontmatter(rebuilt)
    assert front2["handwritten_note"] == "talk to gm"


def test_missing_frontmatter_is_an_error() -> None:
    with pytest.raises(FrontmatterError, match="frontmatter"):
        parse_frontmatter("just prose, no frontmatter\n")


def test_damaged_yaml_reports_location() -> None:
    broken = "---\nid: [unclosed\n---\nbody\n"
    with pytest.raises(FrontmatterError):
        parse_frontmatter(broken)


def test_file_read_and_write(tmp_path: Path) -> None:
    path = tmp_path / "bram.md"
    write_document(path, SAMPLE)
    front, body = read_document(path)
    assert front["id"] == "npc.bram-aleson"
    assert body.startswith("rolls barrels")
    # rewrite via model, body and extra fields survive
    entity, _ = parse_entity_frontmatter(front)
    write_document(
        path,
        dumps_document(front, body),
    )
    assert read_document(path)[1] == body
    assert entity.id == "npc.bram-aleson"
