"""markdown + yaml frontmatter: parse and serialize entity files (story s1.2).

working practice: round-tripping preserves the prose body and unknown
frontmatter fields. damaged yaml is reported with its location, never
silently repaired (invariant 10).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import yaml


class FrontmatterError(Exception):
    """a file has no, or damaged, frontmatter."""


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """split a document into its frontmatter mapping and prose body."""
    if not text.startswith("---"):
        raise FrontmatterError("missing frontmatter: file must start with a --- line")
    lines = text.splitlines(keepends=True)
    for index in range(1, len(lines)):
        if lines[index].strip() in ("---", "..."):
            raw = "".join(lines[1:index])
            body = "".join(lines[index + 1 :])
            try:
                front = yaml.safe_load(raw)
            except yaml.YAMLError as exc:
                mark = getattr(exc, "problem_mark", None)
                where = f" at line {mark.line + 2}" if mark is not None else ""
                reason = getattr(exc, "problem", str(exc))
                raise FrontmatterError(f"damaged yaml{where}: {reason}") from exc
            if not isinstance(front, dict):
                raise FrontmatterError("frontmatter must be a yaml mapping")
            return cast(dict[str, Any], front), body
    raise FrontmatterError("unterminated frontmatter: no closing --- line")


def dumps_document(front: Mapping[str, Any], body: str) -> str:
    """serialize frontmatter and body back to a document."""
    raw = yaml.safe_dump(dict(front), sort_keys=False, allow_unicode=True, default_flow_style=False)
    return f"---\n{raw}---\n{body}"


def read_document(path: Path) -> tuple[dict[str, Any], str]:
    """read and parse a document file; errors name the file."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FrontmatterError(f"cannot read {path}: {exc}") from exc
    try:
        return parse_frontmatter(text)
    except FrontmatterError as exc:
        raise FrontmatterError(f"{path}: {exc}") from exc


def write_document(path: Path, text: str) -> None:
    """write a document file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
