"""tests for draft proposal storage (story s3.2; invariant 4).

every test runs against a temporary initialised world; proposals are written
through `write_proposal` and the accept/reject protocol is checked against
the disk, including the verify-then-write-all abort on a stale target.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
import yaml

from snorri.core.drafts import (
    ACCEPTED_DIR,
    REJECTED_DIR,
    DraftError,
    ProposalFile,
    ProposalManifest,
    ProposalRequest,
    accept_proposal,
    diff_proposal,
    list_proposals,
    load_manifest,
    new_proposal_id,
    pending_matches,
    reject_proposal,
    sha256_text,
    write_proposal,
)
from snorri.core.repo import init_repository
from snorri.core.schemas.draft import ManifestFile

NPC_CONTENT = """---
id: npc.hal-bram
type: npc
name: hal bram
status: canon
---
a brine-soaked fisherman who counts his coins twice.
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return init_repository(tmp_path / "world")


def _stage(
    root: Path,
    files: Mapping[str, str],
    proposal_id: str = "20261228-test-npcs",
    warnings: Sequence[str] = (),
) -> ProposalManifest:
    return write_proposal(
        root,
        proposal_id=proposal_id,
        kind="npc",
        request=ProposalRequest(
            files=[ProposalFile(rel_path=path, content=content) for path, content in files.items()],
            warnings=warnings,
        ),
    )


# -- write -----------------------------------------------------------------------


def test_write_proposal_stages_files_and_manifest(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    staged = root / "drafts" / manifest.proposal / "world" / "npcs" / "hal-bram.md"
    assert staged.read_text(encoding="utf-8") == NPC_CONTENT
    loaded = load_manifest(root, manifest.proposal)
    assert loaded.proposal == manifest.proposal
    assert loaded.kind == "npc"
    assert loaded.count == 1
    only = loaded.files[0]
    assert only.action == "create"
    assert only.expected_sha256 is None
    assert only.new_sha256 == sha256_text(NPC_CONTENT)


def test_write_proposal_rejects_duplicate_id(root: Path) -> None:
    _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    with pytest.raises(DraftError, match="already exists"):
        _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})


def test_write_proposal_rejects_empty(root: Path) -> None:
    with pytest.raises(DraftError, match="at least one file or an event block"):
        write_proposal(
            root,
            proposal_id="20261228-x-npcs",
            kind="npc",
            request=ProposalRequest(files=[]),
        )
    assert not (root / "drafts" / "20261228-x-npcs").exists()


def test_manifest_rejects_unsafe_paths() -> None:
    with pytest.raises(ValueError, match="unsafe"):
        ManifestFile(path="world/../escape.md", action="create", new_sha256="0" * 64)


def test_new_proposal_id_is_unique_and_plural(root: Path) -> None:
    first = new_proposal_id(root, "npc", anchor="tarred-barrel")
    assert first.endswith("-tarred-barrel-npcs")
    (root / "drafts" / first).mkdir(parents=True)
    assert new_proposal_id(root, "npc", anchor="tarred-barrel") == f"{first}-2"
    assert new_proposal_id(root, "history").endswith("-histories")


# -- list ------------------------------------------------------------------------


def test_list_proposals_is_sorted_and_never_silent(root: Path) -> None:
    _stage(root, {"world/npcs/a.md": NPC_CONTENT}, proposal_id="20260101-a-npcs")
    _stage(root, {"world/npcs/b.md": NPC_CONTENT}, proposal_id="20260102-b-npcs")
    listed = list_proposals(root)
    assert [manifest.proposal for manifest in listed] == ["20260101-a-npcs", "20260102-b-npcs"]
    (root / "drafts" / "20260101-a-npcs" / "manifest.yaml").unlink()
    with pytest.raises(DraftError, match="damaged"):
        list_proposals(root)


# -- accept ----------------------------------------------------------------------


def test_accept_writes_files_and_archives(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    written = accept_proposal(root, manifest.proposal)
    assert written == ["world/npcs/hal-bram.md"]
    assert (root / "world" / "npcs" / "hal-bram.md").read_text(encoding="utf-8") == NPC_CONTENT
    assert not (root / "drafts" / manifest.proposal).exists()
    assert (root / ACCEPTED_DIR / manifest.proposal / "manifest.yaml").is_file()


def test_accept_create_aborts_when_target_appeared(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    (root / "world" / "npcs" / "hal-bram.md").write_text("---\nid: npc.hal-bram\n---\n", encoding="utf-8")
    with pytest.raises(DraftError, match="stale"):
        accept_proposal(root, manifest.proposal)
    assert (root / "drafts" / manifest.proposal).is_dir()


def test_accept_replace_aborts_on_drift_and_writes_nothing(root: Path) -> None:
    target = root / "world" / "npcs" / "old.md"
    target.write_text("---\nid: npc.old\n---\noriginal\n", encoding="utf-8")
    manifest = _stage(
        root,
        {
            "world/npcs/first.md": NPC_CONTENT,
            "world/npcs/old.md": NPC_CONTENT.replace("hal-bram", "old-replaced"),
        },
    )
    # the manifest marks first.md as create and old.md as replace
    assert [mf.action for mf in manifest.files] == ["create", "replace"]
    # drift the replace target after drafting
    target.write_text("---\nid: npc.old\n---\nedited behind snorri's back\n", encoding="utf-8")
    with pytest.raises(DraftError, match="changed since drafting"):
        accept_proposal(root, manifest.proposal)
    # verify-then-write-all: the valid create must not have landed
    assert not (root / "world" / "npcs" / "first.md").exists()
    assert (root / "drafts" / manifest.proposal).is_dir()


def test_reject_archives_without_touching_world(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    reject_proposal(root, manifest.proposal)
    assert not (root / "drafts" / manifest.proposal).exists()
    assert (root / REJECTED_DIR / manifest.proposal / "manifest.yaml").is_file()
    assert not (root / "world" / "npcs" / "hal-bram.md").exists()


# -- diff ------------------------------------------------------------------------


def test_diff_proposal_shows_create_and_drift(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    proposal_diff = diff_proposal(root, manifest.proposal)
    assert proposal_diff.events == []  # no event block: nothing proposed as events
    assert len(proposal_diff.files) == 1
    only = proposal_diff.files[0]
    assert only.action == "create"
    assert only.drifted is False
    assert "hal bram" in only.text
    # after accept the same content diffs cleanly as an untouched replace
    accept_proposal(root, manifest.proposal)
    second = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT}, proposal_id="20260102-b-npcs")
    untouched = diff_proposal(root, second.proposal).files
    assert untouched[0].drifted is False
    (root / "world" / "npcs" / "hal-bram.md").write_text(NPC_CONTENT + "edited\n", encoding="utf-8")
    drifted = diff_proposal(root, second.proposal).files
    assert drifted[0].drifted is True


def test_manifest_without_an_events_block_stays_valid(root: Path) -> None:
    # the events block is additive (gm decision 2026-12-28): manifests written
    # before s4.3 have no such key and must keep loading.
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    path = root / "drafts" / manifest.proposal / "manifest.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw.pop("events", None)
    path.write_text(yaml.safe_dump(raw), encoding="utf-8")
    loaded = load_manifest(root, manifest.proposal)
    assert loaded.events is None
    assert loaded.files[0].path == "world/npcs/hal-bram.md"


def test_manifest_yaml_round_trips(root: Path) -> None:
    manifest = _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT}, warnings=["a warning"])
    raw = yaml.safe_load((root / "drafts" / manifest.proposal / "manifest.yaml").read_text(encoding="utf-8"))
    assert raw["proposal"] == manifest.proposal
    assert raw["warnings"] == ["a warning"]


# -- pending matches (promote-on-log lookup) -------------------------------------


def test_pending_matches_finds_proposal_by_id_and_name(root: Path) -> None:
    _stage(root, {"world/npcs/hal-bram.md": NPC_CONTENT})
    assert pending_matches(root, "hal-bram") == ["20261228-test-npcs"]
    assert pending_matches(root, "hal bram") == ["20261228-test-npcs"]
    assert pending_matches(root, "nobody") == []
