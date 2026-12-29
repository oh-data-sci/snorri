"""tests for the generation pipeline and `snorri new` (stories s3.2, s3.3).

run against a copy of the sample village with a fake model: offline,
deterministic, and every proposal these tests write is checked with the real
validator before and after acceptance.
"""

from __future__ import annotations

import json
import random
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.drafts import accept_proposal, list_proposals
from snorri.core.events import start_session
from snorri.core.frontmatter import read_document
from snorri.core.lifecycle import create_entity
from snorri.core.load import load_world
from snorri.core.repo import init_repository
from snorri.core.schemas.entity import Item, Situation
from snorri.core.tables import load_tables
from snorri.core.validate import check_world
from snorri.model_access import FakeClient, ModelClient
from snorri.services.generation import (
    MAX_COUNT,
    CultureDraft,
    FactionDraft,
    GenerationError,
    HistoryDraft,
    ItemDraft,
    LocationDraft,
    NpcDraft,
    Request,
    ReviewResult,
    SituationDraft,
    generate,
)
from snorri.services.play import Common, record_update

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def _npc(name: str, **fields: object) -> NpcDraft:  # type: ignore[no-untyped-def]
    return NpcDraft(name=name, body=f"{name} of the village, remembered for one true thing.", **fields)  # type: ignore[arg-type]


def _client(drafts: Sequence[BaseModel], issues: list[str] | None = None) -> FakeClient:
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


def test_location_generation_nests_under_the_anchor(village: Path) -> None:
    result = generate(
        village,
        Request(kind="location", anchor="tarred-barrel", count=1),
        _client(
            [LocationDraft(name="the gull-roost", body="A lean-to of driftwood above the tavern's roof.")]
        ),
        rng=random.Random(7),
    )
    assert result.files[0].entity_id == "location.the-gull-roost"
    assert result.files[0].rel_path == "world/locations/the-gull-roost.md"
    front, _body = _staged(village, result.proposal_id)
    assert front["parent"] == "location.tarred-barrel"  # linked to what exists
    assert front["culture"] == "culture.harbourfolk"  # inherited from the anchor
    accept_proposal(village, result.proposal_id)
    assert check_world(village) == []


@pytest.mark.parametrize(
    ("kind", "draft", "entity_id", "rel_path"),
    [
        (
            "culture",
            CultureDraft(name="the salt-kin", body="Folk of the outer isles who greet each other by name."),
            "culture.the-salt-kin",
            "world/cultures/the-salt-kin.md",
        ),
        (
            "faction",
            FactionDraft(
                name="the rope-makers guild", body="Keep the harbour's rigging honest, for a price."
            ),
            "faction.the-rope-makers-guild",
            "world/factions/the-rope-makers-guild.md",
        ),
        (
            "item",
            ItemDraft(name="the tide-clock", body="A brass clock that runs on the sea, not the sun."),
            "item.the-tide-clock",
            "world/items/the-tide-clock.md",
        ),
        (
            "history",
            HistoryDraft(
                name="the great mending",
                when="nine winters ago",
                body="The jetty broke; the village rebuilt it together.",
            ),
            "history.the-great-mending",
            "world/history/the-great-mending.md",
        ),
    ],
)
def test_other_kinds_validate_and_accept(
    village: Path, kind: str, draft: BaseModel, entity_id: str, rel_path: str
) -> None:
    result = generate(village, Request(kind=kind, count=1), _client([draft]), rng=random.Random(8))
    assert result.files[0].entity_id == entity_id
    assert result.files[0].rel_path == rel_path
    accept_proposal(village, result.proposal_id)
    assert check_world(village) == []
    world, _ = load_world(village)
    assert entity_id in world.entities


def test_history_draft_keeps_its_date(village: Path) -> None:
    draft = HistoryDraft(name="the bell-flood", when="one long summer", body="The sea took the bell tower.")
    result = generate(village, Request(kind="history", count=1), _client([draft]), rng=random.Random(9))
    front, _body = _staged(village, result.proposal_id)
    assert front["when"] == "one long summer"


def test_item_drafts_never_bring_a_holder(village: Path) -> None:
    # invariant 6: a unique item starts unheld; the gm assigns one via `update owner`
    with pytest.raises(ValidationError, match="holder"):
        ItemDraft.model_validate({"name": "the tide-clock", "body": "x", "holder": "pc.someone"})
    draft = ItemDraft(name="the tide-clock", body="A brass clock that runs on the sea.")
    result = generate(village, Request(kind="item", count=1), _client([draft]), rng=random.Random(10))
    front, _body = _staged(village, result.proposal_id)
    assert "holder" not in front
    accept_proposal(village, result.proposal_id)
    world, _ = load_world(village)
    item = world.entities["item.the-tide-clock"]
    assert isinstance(item, Item)
    assert item.unique is True  # the schema default: drafts never hand items out


def _situation(**overrides: Any) -> SituationDraft:
    """a valid side-situation draft: one conclusion, three clues, three spots."""
    data: dict[str, Any] = {
        "name": "the smugglers' ledger",
        "body": "Barrel ships keep a ledger of what passes at night.",
        "conclusions": ["the-smugglers-route"],
        "actors": [
            {"actor": "npc.bram-aleson", "goal": "keep the ledger out of the watch's hands"},
        ],
        "hooks": ["a sailor asks after a missing barrel"],
        "clues": [
            {
                "text": "fresh tar on the mill door",
                "conclusion": "the-smugglers-route",
                "found_at": "location.mill",
            },
            {
                "text": "a mooring rope worn at night tide",
                "conclusion": "the-smugglers-route",
                "found_at": "location.harbour",
            },
            {
                "text": "a spilled cask with the wrong stamp",
                "conclusion": "the-smugglers-route",
                "found_at": "location.tarred-barrel",
            },
        ],
        "clock": ["a night shipment is planned", "the ledger moves to the mill"],
    }
    data.update(overrides)
    return SituationDraft.model_validate(data)


def test_situation_generation_needs_a_scale(village: Path) -> None:
    with pytest.raises(GenerationError, match="scale"):
        generate(
            village,
            Request(kind="situation", count=1, scale=None),
            _client([_situation()]),
            rng=random.Random(11),
        )


def test_situation_generation_carries_scale_and_validates(village: Path) -> None:
    result = generate(
        village,
        Request(kind="situation", anchor="tarred-barrel", count=1, scale="side"),
        _client([_situation()]),
        rng=random.Random(12),
    )
    assert result.files[0].entity_id == "situation.the-smugglers-ledger"
    assert result.files[0].rel_path == "world/situations/the-smugglers-ledger.md"
    front, _body = _staged(village, result.proposal_id)
    assert front["scale"] == "side"
    assert front["conclusions"] == ["the-smugglers-route"]
    assert len(front["actors"]) == 1
    assert len(front["clues"]) == 3
    # a situation has no location field: the anchor is context only
    assert "location" not in front
    assert "parent" not in front
    accept_proposal(village, result.proposal_id)
    assert check_world(village) == []
    world, _ = load_world(village)
    situation = world.entities["situation.the-smugglers-ledger"]
    assert isinstance(situation, Situation)
    assert situation.scale == "side"


def test_situation_bad_clues_exhaust_the_retries(village: Path) -> None:
    # a clue naming an unknown conclusion fails the schema every time
    client = _client([_situation(conclusions=["two-routes"]) for _ in range(3)])
    with pytest.raises(GenerationError, match="gave up after 3 attempts"):
        generate(
            village,
            Request(kind="situation", count=1, scale="side"),
            client,
            rng=random.Random(13),
        )
    assert list_proposals(village) == []


def test_cli_new_quest_side(village: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(monkeypatch, _client([_situation()]))
    result = runner.invoke(
        app,
        ["new", "quest", "--near", "tarred-barrel", "--side", "--root", str(village), "--json"],
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["kind"] == "situation"
    assert payload["data"]["files"] == [
        {"id": "situation.the-smugglers-ledger", "path": "world/situations/the-smugglers-ledger.md"}
    ]
    assert not (village / "world" / "situations" / "the-smugglers-ledger.md").exists()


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
    # the seeded draw comes from world/tables: every drawn item exists in one
    tables = load_tables(village)
    seed_block = prompt.split("## seed traits", 1)[1].split("## rules", 1)[0]
    drawn = [line for line in seed_block.splitlines() if line.startswith("- ")]
    assert drawn
    for line in drawn:
        section, _, item = line.removeprefix("- ").partition(": ")
        assert item in tables.get(section, [])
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


def test_batch_drafts_see_their_earlier_batchmates(village: Path) -> None:
    # distinctness within a batch: the second draft's prompt lists the first
    client = _client([_npc("ulf net-mender"), _npc("sisa tide-turner")])
    generate(village, Request(kind="npc", count=2), client, rng=random.Random(14))
    prompts = [call.prompt for call in client.calls if call.purpose == "draft"]
    assert len(prompts) == 2
    assert "drafts already made in this batch" not in prompts[0]
    assert "drafts already made in this batch" in prompts[1]
    assert "ulf net-mender" in prompts[1]  # the first draft's name and opening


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


def test_cli_new_location_near_anchor(village: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_client(
        monkeypatch, _client([LocationDraft(name="the gull-roost", body="A lean-to of driftwood.")])
    )
    result = runner.invoke(
        app, ["new", "location", "--near", "tarred-barrel", "--root", str(village), "--json"]
    )
    assert result.exit_code == 0, result.output
    payload = json.loads(result.output)
    assert payload["data"]["kind"] == "location"
    assert payload["data"]["files"] == [
        {"id": "location.the-gull-roost", "path": "world/locations/the-gull-roost.md"}
    ]
    assert not (village / "world" / "locations" / "the-gull-roost.md").exists()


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
