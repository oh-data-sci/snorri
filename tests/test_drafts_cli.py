"""the `snorri drafts list | diff | accept | reject` workflow (story s3.6).

proposals are staged directly with `write_proposal` — no model involved — so
these tests cover the decision workflow on its own: listing, diffing, the
drift refusal (invariant 4) and the archives.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.drafts import (
    ProposalFile,
    ProposalRequest,
    list_proposals,
    new_proposal_id,
    write_proposal,
)
from snorri.core.validate import check_world

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"

NEW_NPC = """---
id: npc.hako-salter
type: npc
name: hako salter
status: canon
---
the salt merchant's daughter, who counts gulls instead of stars.
"""


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def _stage(
    village: Path, rel_path: str, content: str, *, kind: str = "npc", proposal_id: str | None = None
) -> str:
    proposal_id = proposal_id or new_proposal_id(village, kind)
    write_proposal(
        village,
        proposal_id=proposal_id,
        kind=kind,
        request=ProposalRequest(files=[ProposalFile(rel_path=rel_path, content=content)]),
    )
    return proposal_id


def test_drafts_list_shows_pending(village: Path) -> None:
    first = _stage(village, "world/npcs/hako-salter.md", NEW_NPC, proposal_id="aaa-one")
    second = _stage(
        village,
        "world/locations/the-gull-roost.md",
        "---\nid: location.the-gull-roost\ntype: location\nname: the gull-roost\nstatus: canon\n---\na lean-to of driftwood.\n",
        kind="location",
        proposal_id="bbb-two",
    )
    result = runner.invoke(app, ["drafts", "list", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert [entry["id"] for entry in payload["data"]] == [first, second]
    assert payload["data"][0]["kind"] == "npc"
    assert payload["data"][0]["files"] == ["world/npcs/hako-salter.md"]
    human = runner.invoke(app, ["drafts", "list", "--root", str(village)])
    assert human.exit_code == 0, human.output
    assert first in human.output
    assert "world/npcs/hako-salter.md" in human.output


def test_drafts_list_on_an_empty_world(village: Path) -> None:
    result = runner.invoke(app, ["drafts", "list", "--root", str(village)])
    assert result.exit_code == 0, result.output
    assert result.output.strip() == "no pending proposals"


def test_drafts_diff_shows_the_change(village: Path) -> None:
    proposal_id = _stage(village, "world/npcs/bram-aleson.md", NEW_NPC)
    result = runner.invoke(app, ["drafts", "diff", proposal_id, "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["events"] == []
    entry = payload["data"]["files"][0]
    assert entry["path"] == "world/npcs/bram-aleson.md"
    assert entry["action"] == "replace"
    assert entry["drifted"] is False
    assert "bulging biceps" in entry["diff"]
    human = runner.invoke(app, ["drafts", "diff", proposal_id, "--root", str(village)])
    assert human.exit_code == 0, human.output
    assert "replace: world/npcs/bram-aleson.md" in human.output


def test_accept_refuses_when_the_target_drifted(village: Path) -> None:
    proposal_id = _stage(village, "world/npcs/bram-aleson.md", NEW_NPC)
    bram = village / "world" / "npcs" / "bram-aleson.md"
    bram.write_text(
        bram.read_text(encoding="utf-8") + "\nthe gm edited this after drafting.\n", encoding="utf-8"
    )
    diff = runner.invoke(app, ["drafts", "diff", proposal_id, "--root", str(village), "--json"])
    assert json.loads(diff.output)["data"]["files"][0]["drifted"] is True
    result = runner.invoke(app, ["drafts", "accept", proposal_id, "--root", str(village), "--json"])
    assert result.exit_code == 1
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert "changed since drafting" in payload["error"]["message"]
    # nothing was written: the gm's edit survives
    assert "the gm edited this after drafting." in bram.read_text(encoding="utf-8")
    assert list_proposals(village)[0].proposal == proposal_id  # still pending


def test_accept_writes_all_and_archives(village: Path) -> None:
    proposal_id = _stage(village, "world/npcs/hako-salter.md", NEW_NPC)
    result = runner.invoke(app, ["drafts", "accept", proposal_id, "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["written"] == ["world/npcs/hako-salter.md"]
    assert (village / "world" / "npcs" / "hako-salter.md").is_file()
    assert check_world(village) == []
    assert not (village / "drafts" / proposal_id).exists()
    assert (village / "drafts" / ".accepted" / proposal_id / "manifest.yaml").is_file()
    human = runner.invoke(app, ["drafts", "accept", proposal_id, "--root", str(village)])
    assert human.exit_code == 1  # already archived: no such proposal
    assert "no such proposal" in human.output


def test_reject_archives_and_touches_nothing(village: Path) -> None:
    proposal_id = _stage(village, "world/npcs/hako-salter.md", NEW_NPC)
    result = runner.invoke(app, ["drafts", "reject", proposal_id, "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["archived"] == f"drafts/.rejected/{proposal_id}"
    assert not (village / "world" / "npcs" / "hako-salter.md").exists()
    assert list_proposals(village) == []
    assert (village / "drafts" / ".rejected" / proposal_id / "manifest.yaml").is_file()


def test_unknown_or_malformed_proposal_exits_1(village: Path) -> None:
    result = runner.invoke(app, ["drafts", "diff", "no-such-proposal", "--root", str(village), "--json"])
    assert result.exit_code == 1
    assert "no such proposal" in json.loads(result.output)["error"]["message"]
    bad = runner.invoke(app, ["drafts", "accept", "Bad Id", "--root", str(village), "--json"])
    assert bad.exit_code == 1
    assert "invalid proposal id" in json.loads(bad.output)["error"]["message"]
