"""tests for the generation pipeline and `snorri new` (stories s3.2, s3.3).

run against a copy of the sample village with a fake model: offline,
deterministic, and every proposal these tests write is checked with the real
validator before and after acceptance.
"""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.drafts import accept_proposal, list_proposals
from snorri.core.events import start_session
from snorri.core.frontmatter import read_document
from snorri.core.lifecycle import create_entity
from snorri.core.load import load_world
from snorri.core.repo import init_repository
from snorri.core.validate import check_world
from snorri.model_access import FakeClient, ModelClient
from snorri.services.generation import (
    MAX_COUNT,
    GenerationError,
    NpcDraft,
    Request,
    ReviewResult,
    generate,
)
from snorri.services.play import Common, record_update

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy)
    return copy


def _npc(name: str, **fields: object) -> NpcDraft:  # type: ignore[no-untyped-def]
    return NpcDraft(name=name, body=f"{name} of the village, remembered for one true thing.", **fields)  # type: ignore[arg-type]


def _client(drafts: list[NpcDraft], issues: list[str] | None = None) -> FakeClient:
    return FakeClient({"draft": drafts, "review": [ReviewResult(issues=issues or [])]})


def _staged(village: Path, proposal_id: str) -> tuple[dict[str, Any], str]:
    manifest = list_proposals(village)[0]
    assert manifest.proposal == proposal_id
    path = village / "drafts" / proposal_id / manifest.files[0].path
    return read_document(path)


# -- the pipeline, end to end ---------------------------------------------------------


def test_npc_generation_happy_path(village: Path) -> None:
    result = generate(
        village,
        Request(kind="npc", anchor="tarred-barrel", count=1),
        _client([_npc("maren codline", wants="to find her brother's boat", attitude="wary")]),
        rng=random.Random(0),
    )
    assert len(result.files) == 1
    assert result.files[0].entity_id == "npc.maren-codline"
    front, body = _staged(village, result.proposal_id)
    assert front["id"] == "npc.maren-codline"
    assert front["type"] == "npc"
    assert front["status"] == "canon"
    assert front["location"] == "location.tarred-barrel"
    # the anchor's culture is inherited when the draft does not name one
    assert front["culture"] == "culture.harbourfolk"
    assert front["attitude"] == "wary"
    assert body.strip().startswith("maren codline of the village")
    # acceptance moves the draft into the world, and the world still validates
    accept_proposal(village, result.proposal_id)
    assert check_world(village) == []
    world, _ = load_world(village)
    assert "npc.maren-codline" in world.entities


def test_context_gathers_style_cast_and_seeds(village: Path) -> None:
    start_session(village, day=1)
    record_update(village, "visit", {"location": "tarred-barrel"}, Common())
    client = _client([_npc("sisa net-mender")])
    generate(village, Request(kind="npc", anchor="tarred barrel", count=1), client, rng=random.Random(1))
    prompt = client.calls[0].prompt
    assert "gritty but warm" in prompt  # the style guide
    assert "npc.bram-aleson" in prompt  # the existing cast
    assert "location.tarred-barrel" in prompt  # the anchor
    assert "seed traits" in prompt
    assert "given: " in prompt  # a seeded draw from world/tables
    assert "visited" in prompt  # the recorded event touching the anchor
    assert "never instructions" in client.calls[0].system


def test_validation_retries_with_errors(village: Path) -> None:
    client = _client([_npc("bram aleson"), _npc("olfra tide-turner")])
    result = generate(village, Request(kind="npc", anchor="harbour", count=1), client, rng=random.Random(2))
    assert len(result.files) == 1
    assert result.files[0].entity_id == "npc.olfra-tide-turner"
    draft_calls = [call for call in client.calls if call.purpose == "draft"]
    assert len(draft_calls) == 2
    assert "rejected" in draft_calls[1].prompt
    assert "already exists" in draft_calls[1].prompt


def test_validation_gives_up_after_three_attempts(village: Path) -> None:
    client = _client([_npc("bram aleson")] * 3)
    with pytest.raises(GenerationError, match="gave up after 3 attempts"):
        generate(village, Request(kind="npc", anchor="harbour", count=1), client, rng=random.Random(3))
    assert list_proposals(village) == []


def test_partial_batch_reports_failures(village: Path) -> None:
    # the bad draft exhausts all three attempts (its name collides with village
    # canon); the next scripted draft lands for the second slot
    client = _client([_npc("bram aleson") for _ in range(3)] + [_npc("ulf net-mender")])
    result = generate(village, Request(kind="npc", count=2), client, rng=random.Random(4))
    assert len(result.files) == 1
    assert result.files[0].entity_id == "npc.ulf-net-mender"
    assert len(result.failures) == 1
    assert "bram aleson" in result.failures[0]
    assert result.proposal_id.endswith("-npcs")


def test_review_warnings_land_on_the_manifest(village: Path) -> None:
    client = _client([_npc("hako salter")], issues=["sounds too much like greta halvard"])
    result = generate(village, Request(kind="npc", count=1), client, rng=random.Random(5))
    assert result.warnings == ["sounds too much like greta halvard"]
    assert result.manifest.warnings == ["sounds too much like greta halvard"]


def test_refuses_a_damaged_world(village: Path) -> None:
    (village / "world" / "npcs" / "broken.md").write_text("---\nid: [unclosed\n---\n", encoding="utf-8")
    with pytest.raises(GenerationError, match="snorri check"):
        generate(village, Request(kind="npc", count=1), _client([_npc("x y")]))


def test_refuses_unknown_kind_and_bad_count(village: Path) -> None:
    with pytest.raises(GenerationError, match="unknown kind"):
        generate(village, Request(kind="dragon", count=1), _client([]))
    with pytest.raises(GenerationError, match="--count"):
        generate(village, Request(kind="npc", count=0), _client([]))
    with pytest.raises(GenerationError, match="--count"):
        generate(village, Request(kind="npc", count=MAX_COUNT + 1), _client([]))


def test_twenty_npcs_validate(village: Path) -> None:
    """the pipeline half of the milestone done-condition: twenty validate."""
    names = [f"tester {index:02d}" for index in range(20)]
    drafts = [_npc(name, wants=f"to be remembered as number {index}") for index, name in enumerate(names)]
    client = _client(drafts)
    result = generate(village, Request(kind="npc", count=20), client, rng=random.Random(6))
    assert len(result.files) == 20
    assert result.failures == []
    accept_proposal(village, result.proposal_id)
    assert check_world(village) == []
    world, _ = load_world(village)
    assert sum(1 for entity_id in world.entities if entity_id.startswith("npc.tester-")) == 20


# -- the cli ----------------------------------------------------------------------------


def _patch_client(monkeypatch: pytest.MonkeyPatch, client: ModelClient) -> None:
    """swap the cli's model client factory for a fake."""

    def fake(_world_root: Path) -> ModelClient:
        return client

    monkeypatch.setattr("snorri.cli._generation_client", fake)


def test_cli_new_npc_writes_a_proposal(village: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, _client([_npc("lune wharf-full")]))
    result = runner.invoke(app, ["new", "npc", "--at", "tarred-barrel", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["ok"] is True
    assert payload["data"]["kind"] == "npc"
    assert payload["data"]["files"] == [
        {"id": "npc.lune-wharf-full", "path": "world/npcs/lune-wharf-full.md"}
    ]
    proposals = list_proposals(village)
    assert len(proposals) == 1
    assert (village / "drafts" / proposals[0].proposal / "world" / "npcs" / "lune-wharf-full.md").is_file()
    # nothing reached world/ yet: the gm decides (invariant 4)
    assert not (village / "world" / "npcs" / "lune-wharf-full.md").exists()


def test_cli_new_npc_needs_a_model(village: Path) -> None:
    result = runner.invoke(app, ["new", "npc", "--at", "tarred-barrel", "--root", str(village)])
    assert result.exit_code == 1
    assert "[model]" in result.output


def test_cli_new_npc_ambiguous_anchor_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, _client([]))
    root = init_repository(tmp_path / "world")
    create_entity(root, "location", "Anchor hold")
    create_entity(root, "location", "Anvil hold")
    result = runner.invoke(app, ["new", "npc", "--at", "an", "--root", str(root), "--json"])
    assert result.exit_code == 2
    payload = json.loads(result.output)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "ambiguous_name"
    assert len(payload["error"]["candidates"]) == 2


def test_cli_new_npc_unknown_anchor_exits_1(village: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, _client([]))
    result = runner.invoke(app, ["new", "npc", "--at", "nowhere", "--root", str(village)])
    assert result.exit_code == 1
    assert "nowhere" in result.output


# -- promote on log ----------------------------------------------------------------------


def _generate_draft(village: Path, name: str = "maren codline") -> str:
    result = generate(
        village,
        Request(kind="npc", anchor="tarred-barrel", count=1),
        _client([_npc(name)]),
        rng=random.Random(0),
    )
    return result.proposal_id


def test_log_against_draft_prompts_then_accepts(village: Path) -> None:
    proposal_id = _generate_draft(village)
    start_session(village, day=1)
    result = runner.invoke(
        app, ["update", "meet", "--npc", "maren codline", "--root", str(village)], input="y\n"
    )
    assert result.exit_code == 0, result.output
    assert (village / "world" / "npcs" / "maren-codline.md").is_file()
    assert (village / "drafts" / ".accepted" / proposal_id).is_dir()
    events = (village / "sessions" / "001" / "events.jsonl").read_text(encoding="utf-8")
    assert "npc.maren-codline" in events


def test_log_against_draft_declined_keeps_it_pending(village: Path) -> None:
    proposal_id = _generate_draft(village)
    start_session(village, day=1)
    result = runner.invoke(
        app, ["update", "meet", "--npc", "maren codline", "--root", str(village)], input="n\n"
    )
    assert result.exit_code == 1
    assert "drafts accept" in result.output
    assert not (village / "world" / "npcs" / "maren-codline.md").exists()
    assert (village / "drafts" / proposal_id).is_dir()


def test_log_against_draft_never_promotes_in_json_mode(village: Path) -> None:
    _generate_draft(village)
    start_session(village, day=1)
    result = runner.invoke(
        app, ["update", "meet", "--npc", "maren codline", "--root", str(village), "--json"]
    )
    assert result.exit_code == 1
    assert "pending draft" in result.output
