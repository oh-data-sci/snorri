"""draft proposal storage: write, list, diff, accept, reject (story s3.2).

proposals live only under `drafts/<proposal-id>/` until accepted (prd "draft
semantics"): full world files mirroring their repo-relative target paths,
plus a `manifest.yaml` with the sha256 of each file it would create or
replace. acceptance is verify-then-write-all: every `expected_sha256` is
checked against the current disk first, so a proposal whose target drifted
since drafting aborts before any write and names the file that drifted
(invariant 4). accepting archives the proposal under `drafts/.accepted/`;
rejecting moves it to `drafts/.rejected/`. nothing here touches `world/`
except through a completed accept.
"""

from __future__ import annotations

import difflib
import hashlib
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from snorri.core.events import EventLogError, all_events, append_event, read_events
from snorri.core.load import load_world
from snorri.core.replay import replay
from snorri.core.resolve import find_draft_matches
from snorri.core.schemas.draft import (
    EventProposals,
    ManifestFile,
    ProposalManifest,
    is_proposal_id,
)
from snorri.core.schemas.entity import slugify
from snorri.core.schemas.events import EventType, EventValidationError, validate_event_line
from snorri.core.schemas.seq import SeqOverflowError, next_event_seq
from snorri.core.ulid import new_ulid

#: proposal directories (relative to the repository root).
DRAFTS_DIR = Path("drafts")
ACCEPTED_DIR = DRAFTS_DIR / ".accepted"
REJECTED_DIR = DRAFTS_DIR / ".rejected"
MANIFEST_NAME = "manifest.yaml"


class DraftError(Exception):
    """a draft operation was refused: unknown, stale or malformed proposal."""


@dataclass(frozen=True)
class ProposalFile:
    """one proposed file: its repo-relative target path and full content."""

    rel_path: str
    content: str


@dataclass(frozen=True)
class FileDiff:
    """what one manifest file would change on disk."""

    path: str
    action: str
    drifted: bool
    text: str


@dataclass(frozen=True)
class ProposalDiff:
    """what a whole proposal would change: its files and its proposed events."""

    files: list[FileDiff]
    events: list[str]


def utc_now() -> str:
    """the current time as an ISO-8601 utc timestamp (seconds precision)."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    """the sha256 hex digest of *text*."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str | None:
    """the sha256 of a file's content, or None when the file does not exist."""
    if not path.is_file():
        return None
    return sha256_text(path.read_text(encoding="utf-8"))


def proposal_dir(root: Path, proposal_id: str) -> Path:
    """the directory of a proposal; the id must be a well-formed directory name."""
    if not is_proposal_id(proposal_id):
        raise DraftError(f"invalid proposal id: {proposal_id!r}")
    directory = root / DRAFTS_DIR / proposal_id
    if not directory.is_dir():
        raise DraftError(f"no such proposal: {proposal_id!r} (nothing under drafts/{proposal_id}/)")
    return directory


_PLURALS = {"history": "histories"}


def _plural(kind: str) -> str:
    if kind in _PLURALS:
        return _PLURALS[kind]
    return kind if kind.endswith("s") else f"{kind}s"


def new_proposal_id(root: Path, kind: str, anchor: str | None = None) -> str:
    """a fresh, unique proposal id: `<date>[-<anchor>]-<kind>s`, suffixed on clash."""
    parts = [datetime.now(UTC).strftime("%Y%m%d")]
    if anchor:
        parts.append(anchor)
    parts.append(_plural(kind))
    base = slugify("-".join(parts))
    candidate = base
    counter = 2
    while (root / DRAFTS_DIR / candidate).exists():
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def load_manifest(root: Path, proposal_id: str) -> ProposalManifest:
    """read a proposal's manifest; a missing or malformed one is an error."""
    directory = proposal_dir(root, proposal_id)
    manifest_path = directory / MANIFEST_NAME
    if not manifest_path.is_file():
        raise DraftError(f"proposal {proposal_id!r} has no {MANIFEST_NAME}; it is damaged")
    try:
        raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError) as exc:
        raise DraftError(f"proposal {proposal_id!r} has a damaged {MANIFEST_NAME}: {exc}") from exc
    if not isinstance(raw, dict):
        raise DraftError(f"proposal {proposal_id!r} has a damaged {MANIFEST_NAME}: not a mapping")
    try:
        return ProposalManifest.model_validate(raw)
    except ValidationError as exc:
        detail = "; ".join(f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors())
        raise DraftError(f"proposal {proposal_id!r} has an invalid {MANIFEST_NAME}: {detail}") from exc


def list_proposals(root: Path) -> list[ProposalManifest]:
    """every pending proposal, oldest first; a damaged one is an error, never skipped."""
    drafts_dir = root / DRAFTS_DIR
    if not drafts_dir.is_dir():
        return []
    manifests = [
        load_manifest(root, entry.name)
        for entry in sorted(drafts_dir.iterdir())
        if entry.is_dir() and not entry.name.startswith(".")
    ]
    return sorted(manifests, key=lambda manifest: (manifest.created, manifest.proposal))


def read_proposed(root: Path, proposal_id: str, manifest_file: ManifestFile) -> str:
    """the full content one manifest file proposes for its target path."""
    path = proposal_dir(root, proposal_id) / manifest_file.path
    if not path.is_file():
        raise DraftError(f"proposal {proposal_id!r} is damaged: {manifest_file.path} is missing")
    return path.read_text(encoding="utf-8")


def _unified_diff(current: str | None, proposed: str, path: str) -> str:
    """a unified diff, or the full proposed content when the target is new."""
    old = (current or "").splitlines()
    new = proposed.splitlines()
    lines = difflib.unified_diff(
        old,
        new,
        fromfile="/dev/null" if current is None else f"a/{path}",
        tofile=f"b/{path}",
        lineterm="",
    )
    return "\n".join(lines)


def _event_lines(block: EventProposals) -> list[str]:
    """one human-readable line per proposed event, for the diff."""
    lines: list[str] = []
    for event in block.events:
        detail = ""
        if event.type is EventType.CLOCK_ADVANCED:
            detail = f" — position {event.data.get('position')}"
        elif event.type is EventType.SITUATION_STATUS:
            detail = f" — status {event.data.get('status')}"
        provenance = f" ({event.note})" if event.note else ""
        lines.append(
            f"event: {event.type.value} → {event.target or '-'}{detail} "
            f"[session {block.session}, day {block.day if block.day is not None else 'session day'}]{provenance}"
        )
    return lines


def diff_proposal(root: Path, proposal_id: str) -> ProposalDiff:
    """what a proposal would change; `drifted` marks a stale file target."""
    manifest = load_manifest(root, proposal_id)
    diffs: list[FileDiff] = []
    for manifest_file in manifest.files:
        target = root / manifest_file.path
        current = target.read_text(encoding="utf-8") if target.is_file() else None
        expected = sha256_text(current) if current is not None else None
        drifted = expected != manifest_file.expected_sha256
        proposed = read_proposed(root, proposal_id, manifest_file)
        diffs.append(
            FileDiff(
                path=manifest_file.path,
                action=manifest_file.action,
                drifted=drifted,
                text=_unified_diff(current, proposed, manifest_file.path),
            )
        )
    events = _event_lines(manifest.events) if manifest.events is not None else []
    return ProposalDiff(files=diffs, events=events)


def _verify_all(root: Path, proposal_id: str, manifest: ProposalManifest) -> None:
    """phase one of accept, files: every expected hash must still hold; nothing writes."""
    problems: list[str] = []
    for manifest_file in manifest.files:
        target = root / manifest_file.path
        if manifest_file.action == "create":
            if target.exists():
                problems.append(f"{manifest_file.path} now exists; the proposal is stale")
        else:
            current = sha256_file(target)
            if current != manifest_file.expected_sha256:
                found = current if current is not None else "missing"
                problems.append(
                    f"{manifest_file.path} changed since drafting (expected "
                    f"{manifest_file.expected_sha256}, found {found})"
                )
    if problems:
        raise DraftError(
            f"proposal {proposal_id!r} not accepted; nothing was written: " + "; ".join(problems)
        )


def _verify_events(root: Path, block: EventProposals) -> None:
    """phase one of accept, events: every proposed event must still be applicable.

    each event is validated against its type contract (via a synthetic log
    line with the sequence number accepting would give it), its target must
    still exist in the world, and a clock advance must not regress a clock
    the gm moved on since drafting (clocks move forward or not at all).
    """
    world, issues = load_world(root)
    if issues:
        raise DraftError(f"world has issues; run `snorri check` first ({len(issues)})")
    try:
        session_events = read_events(root, block.session)
    except EventLogError as exc:
        raise DraftError(str(exc)) from exc
    day = block.day
    if day is None:
        if not session_events:
            raise DraftError(f"session {block.session} has no events to take a day from")
        day = max(session_events, key=lambda event: event.event_seq).day
    state = replay(world, all_events(root))
    used = [event.event_seq for event in session_events]
    problems: list[str] = []
    for proposal in block.events:
        try:
            seq = next_event_seq(used, block.session, day)
        except SeqOverflowError as exc:
            problems.append(str(exc))
            continue
        used.append(seq)
        payload: dict[str, Any] = {
            "id": new_ulid(),
            "event_seq": seq,
            "session": block.session,
            "day": day,
            "ts": datetime.now(UTC),
            "world_time": "",
            "type": proposal.type.value,
            "actors": proposal.actors,
            "target": proposal.target,
            "data": proposal.data,
            "present": [],
            "note": proposal.note,
        }
        try:
            validate_event_line(payload)
        except EventValidationError as exc:
            problems.append(f"{proposal.type.value} → {proposal.target or '-'}: {exc}")
            continue
        if proposal.target is not None and proposal.target not in world.entities:
            problems.append(f"{proposal.type.value} → {proposal.target}: the target is not in the world")
        if proposal.type is EventType.CLOCK_ADVANCED and proposal.target is not None:
            position = proposal.data.get("position")
            current = state.clock_position(proposal.target) or 0
            if isinstance(position, int) and position < current:
                problems.append(
                    f"clock regression: {proposal.target} is already at position {current}; "
                    f"the proposal says {position}"
                )
    if problems:
        raise DraftError("proposal not accepted; nothing was written: " + "; ".join(problems))


def _apply_events(root: Path, block: EventProposals) -> None:
    """phase two of accept, events: append each proposed event, seq derived by append_event."""
    for proposal in block.events:
        append_event(
            root,
            event_type=proposal.type,
            target=proposal.target,
            actors=proposal.actors,
            data=proposal.data,
            note=proposal.note,
            day=block.day,
            session=block.session,
        )


def _archive(root: Path, proposal_id: str, archive_dir: Path) -> Path:
    source = proposal_dir(root, proposal_id)
    destination = root / archive_dir / proposal_id
    if destination.exists():
        counter = 2
        while destination.exists():
            destination = root / archive_dir / f"{proposal_id}-{counter}"
            counter += 1
    shutil.move(str(source), str(destination))
    return destination


def accept_proposal(root: Path, proposal_id: str) -> list[str]:
    """apply a proposal: verify all hashes and events, write all files, append events, archive.

    returns the repo-relative paths written. any hash mismatch, stale event
    target or clock regression aborts before the first write (invariant 4).
    """
    manifest = load_manifest(root, proposal_id)
    _verify_all(root, proposal_id, manifest)
    if manifest.events is not None:
        _verify_events(root, manifest.events)
    for manifest_file in manifest.files:
        content = read_proposed(root, proposal_id, manifest_file)
        target = root / manifest_file.path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    if manifest.events is not None:
        _apply_events(root, manifest.events)
    _archive(root, proposal_id, ACCEPTED_DIR)
    return [manifest_file.path for manifest_file in manifest.files]


def reject_proposal(root: Path, proposal_id: str) -> Path:
    """archive a proposal under `drafts/.rejected/`; nothing reaches `world/`."""
    return _archive(root, proposal_id, REJECTED_DIR)


def pending_matches(root: Path, query: str) -> list[str]:
    """proposal ids whose draft files match *query* by id or name (loose)."""
    return find_draft_matches(root, query)


@dataclass(frozen=True)
class ProposalRequest:
    """what a proposal would stage: its files, warnings and optional event block."""

    files: Sequence[ProposalFile]
    warnings: Sequence[str] = ()
    events: EventProposals | None = None


def write_proposal(
    root: Path,
    *,
    proposal_id: str,
    kind: str,
    request: ProposalRequest,
) -> ProposalManifest:
    """write a proposal: full files under `drafts/<id>/` plus its manifest.

    each file's action and hashes are derived from the current disk state of
    its target path; the proposal directory mirrors repo-relative paths so
    accept can copy files straight into place. `request.events` is the
    optional event block (s4.3): accepted events are appended to a session
    log. a proposal may carry events with no files (an events-only review).
    """
    files = request.files
    if not files and request.events is None:
        raise DraftError("a proposal needs at least one file or an event block")
    directory = root / DRAFTS_DIR / proposal_id
    if directory.exists():
        raise DraftError(f"proposal {proposal_id!r} already exists")
    directory.mkdir(parents=True)
    manifest_files: list[ManifestFile] = []
    for proposal_file in files:
        target = root / proposal_file.rel_path
        expected = sha256_file(target)
        manifest_files.append(
            ManifestFile(
                path=proposal_file.rel_path,
                action="replace" if expected is not None else "create",
                expected_sha256=expected,
                new_sha256=sha256_text(proposal_file.content),
            )
        )
        staged = directory / proposal_file.rel_path
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_text(proposal_file.content, encoding="utf-8")
    manifest = ProposalManifest(
        proposal=proposal_id,
        created=utc_now(),
        kind=kind,
        count=len(files),
        warnings=list(request.warnings),
        files=manifest_files,
        events=request.events,
    )
    (directory / MANIFEST_NAME).write_text(
        yaml.safe_dump(manifest.model_dump(mode="json"), sort_keys=False), encoding="utf-8"
    )
    return manifest
