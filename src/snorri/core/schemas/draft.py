"""the draft proposal manifest (story s3.2; events block s4.3; arch §3.2).

a proposal under `drafts/<proposal-id>/` carries full world files plus one
`manifest.yaml` describing what each file would create or replace, with the
sha256 of the content it replaces. accept verifies every `expected_sha256`
against the current disk before writing anything (invariant 4).

the optional `events:` block (gm-approved format extension, 2026-12-28)
carries proposed events — clock advances and situation statuses — that
accepting appends to a session log with a recomputed `event_seq`. it is
additive: manifests without it stay valid.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from snorri.core.schemas.events import EventType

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


class EventProposal(BaseModel):
    """one proposed event: appended to a session log when the proposal accepts."""

    model_config = ConfigDict(extra="forbid")

    type: EventType
    target: str | None = None
    actors: list[str] = []
    data: dict[str, Any] = {}
    note: str = ""


class EventProposals(BaseModel):
    """the manifest's optional `events:` block: one session's worth of proposals."""

    model_config = ConfigDict(extra="forbid")

    session: int = Field(ge=1, description="the session log these events append to")
    day: int | None = Field(default=None, description="in-world day; default: the session's current day")
    events: list[EventProposal] = Field(min_length=1)


class ProposalManifest(BaseModel):
    """`drafts/<proposal-id>/manifest.yaml`."""

    model_config = ConfigDict(extra="forbid")

    proposal: str = Field(pattern=rf"^{PROPOSAL_ID}$")
    created: str = Field(min_length=1, description="ISO-8601 utc timestamp")
    kind: str = Field(min_length=1, description="the entity type generated, e.g. npc")
    count: int = Field(default=1, ge=0, description="the number of proposed files")
    warnings: list[str] = []
    files: list[ManifestFile] = []
    events: EventProposals | None = None

    @model_validator(mode="after")
    def _needs_content(self) -> ProposalManifest:
        if not self.files and self.events is None:
            raise ValueError("a proposal needs files, events, or both")
        return self


def is_proposal_id(value: str) -> bool:
    """whether *value* is a well-formed proposal id (a safe directory name)."""
    return re.fullmatch(PROPOSAL_ID, value) is not None
