"""the draft proposal manifest (story s3.2; arch §3.2).

a proposal under `drafts/<proposal-id>/` carries full world files plus one
`manifest.yaml` describing what each file would create or replace, with the
sha256 of the content it replaces. accept verifies every `expected_sha256`
against the current disk before writing anything (invariant 4).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

#: a proposal id is a directory name: lowercase, dashes, no separators.
PROPOSAL_ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"


class ManifestFile(BaseModel):
    """one proposed file: its repo-relative target and the hashes around it."""

    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="repo-relative target path, e.g. world/npcs/bram.md")
    action: Literal["create", "replace"]
    expected_sha256: str | None = Field(
        default=None, description="sha256 of the current target; null when creating"
    )
    new_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @field_validator("path")
    @classmethod
    def _safe_path(cls, value: str) -> str:
        if not value or value.startswith("/") or ".." in value.split("/"):
            raise ValueError(f"unsafe target path: {value!r}")
        return value


class ProposalManifest(BaseModel):
    """`drafts/<proposal-id>/manifest.yaml`."""

    model_config = ConfigDict(extra="forbid")

    proposal: str = Field(pattern=rf"^{PROPOSAL_ID}$")
    created: str = Field(min_length=1, description="ISO-8601 utc timestamp")
    kind: str = Field(min_length=1, description="the entity type generated, e.g. npc")
    count: int = Field(default=1, ge=1)
    warnings: list[str] = []
    files: list[ManifestFile] = Field(min_length=1)


def is_proposal_id(value: str) -> bool:
    """whether *value* is a well-formed proposal id (a safe directory name)."""
    return re.fullmatch(PROPOSAL_ID, value) is not None
