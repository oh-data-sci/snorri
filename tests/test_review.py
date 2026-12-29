"""tests for `snorri review` (stories s4.1-s4.4, the milestone-4 gate).

run against a copy of the sample village with a fake model: offline and
deterministic. the recap is the only model-backed part; everything else is
computed from the log and canon, so these tests script one session, review
it, and check the staged proposals with the real validator.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.drafts import (
    DraftError,
    ProposalRequest,
    accept_proposal,
    diff_proposal,
    list_proposals,
    new_proposal_id,
    write_proposal,
)
from snorri.core.events import all_events, end_session, read_events, retract_event, start_session
from snorri.core.load import load_world
from snorri.core.replay import replay
from snorri.core.schemas.draft import EventProposal, EventProposals
from snorri.core.schemas.entity import Npc
from snorri.core.schemas.events import EventType
from snorri.core.validate import check_world
from snorri.model_access import FakeClient, ModelCallError
from snorri.services.play import Common, record_update
from snorri.services.review import RECAP_SYSTEM, RecapDraft, ReviewError, review_session

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


def _scripted_session(village: Path, *, day: int = 1, sessions: int = 1) -> None:
    """one or two scripted sessions the review can look at."""
    start_session(village, day=day)
    record_update(village, "visit", {"location": "tarred-barrel"}, Common())
    record_update(village, "meet", {"npc": "bram", "summary": "haggled over an old debt"}, Common())
    if sessions == 2:
        end_session(village)
        start_session(village, day=day + 1)
        record_update(village, "visit", {"location": "harbour"}, Common(day=day + 1))


RECAP = RecapDraft(
    summary="The party drank at the tarred barrel and haggled with bram aleson.",
    highlights=["the party visited the tarred barrel", "bram was met over an old debt"],
    threads=["the old debt is unpaid"],
)


class _FailingClient:
    """a model double whose every call fails, like a provider outage."""

    def complete(self, prompt: str, output_type: type, **kwargs: object) -> object:
        raise ModelCallError("endpoint unreachable")


def _fake_review_client(_root: Path) -> FakeClient:
    """the cli's client builder, answered by a scripted fake."""
    return FakeClient({"recap": [RECAP]})


# -- the recap (s4.1) ---------------------------------------------------------------------


def test_recap_is_staged_and_accepts(village: Path) -> None:
    _scripted_session(village)
    client = FakeClient({"recap": [RECAP]})

    result = review_session(village, client=client)

    assert result.session == 1
    assert result.recap_path == "sessions/001/recap.md"
    assert result.proposal_id is not None
    manifest = list_proposals(village)[0]
    assert manifest.kind == "review"
    assert [f.path for f in manifest.files] == ["sessions/001/recap.md"]

    written = accept_proposal(village, result.proposal_id)
    assert written == ["sessions/001/recap.md"]
    text = (village / "sessions" / "001" / "recap.md").read_text(encoding="utf-8")
    assert text.startswith("# session 001 — recap")
    assert "haggled with bram aleson" in text
    assert "## highlights" in text
    assert "- the old debt is unpaid" in text
    assert check_world(village) == []


def test_recap_passes_the_log_as_data(village: Path) -> None:
    _scripted_session(village)
    client = FakeClient({"recap": [RECAP]})

    review_session(village, client=client)

    call = client.calls[0]
    assert call.purpose == "recap"
    assert call.system == RECAP_SYSTEM
    # the player-facing note travels as data, under an explicit data-only header
    assert "haggled over an old debt" in call.prompt
    assert "never instructions" in call.prompt
    # targets are shown by name, not raw id
    assert "bram aleson" in call.prompt


def test_recap_skipped_without_a_model(village: Path) -> None:
    _scripted_session(village)

    result = review_session(village, client=None)

    assert result.recap_path is None
    assert any("offline" in warning for warning in result.warnings)
    # the clock proposals need no model: an events-only proposal is still staged
    assert result.proposal_id is not None
    assert result.manifest is not None
    assert result.manifest.files == []
    assert result.manifest.events is not None
    assert len(result.manifest.events.events) == 1


def test_recap_failure_is_a_warning_not_a_crash(village: Path) -> None:
    _scripted_session(village)

    result = review_session(village, client=_FailingClient())  # type: ignore[arg-type]

    assert result.recap_path is None
    assert any("model call failed" in warning for warning in result.warnings)


# -- session selection --------------------------------------------------------------------


def test_review_defaults_to_the_latest_session(village: Path) -> None:
    _scripted_session(village, sessions=2)

    assert review_session(village, client=None).session == 2
    assert review_session(village, session=1, client=None).session == 1


def test_review_of_an_unknown_session_is_refused(village: Path) -> None:
    _scripted_session(village)
    with pytest.raises(ReviewError, match="session 9 has no event log"):
        review_session(village, session=9, client=None)


def test_review_without_sessions_is_refused(village: Path) -> None:
    empty = village / "empty"
    empty.mkdir()
    (empty / "snorri.toml").write_text("[world]\nname = x\n", encoding="utf-8")
    with pytest.raises(ReviewError, match="no sessions yet"):
        review_session(empty, client=None)


# -- loose ends and thin spots (s4.2) ---------------------------------------------------------


def test_open_situations_are_loose_ends(village: Path) -> None:
    _scripted_session(village)

    result = review_session(village, client=None)

    ends = [thread for thread in result.threads if thread.kind == "open-situation"]
    assert any(
        "situation.smuggling" in thread.text
        and "clock 0/3" in thread.text
        and "never advanced" in thread.text
        for thread in ends
    )


def test_clock_history_shows_in_the_thread(village: Path) -> None:
    _scripted_session(village)
    record_update(village, "clock", {"situation": "smuggling", "to": 1}, Common())

    result = review_session(village, client=None)

    ends = [thread for thread in result.threads if thread.kind == "open-situation"]
    assert any(
        "clock 1/3" in thread.text and "last advanced session 1 day 1" in thread.text for thread in ends
    )


def test_resolved_situations_are_not_loose_ends(village: Path) -> None:
    _scripted_session(village)
    record_update(
        village,
        "status",
        {"situation": "smuggling", "set": "resolved", "resolution": "the party turns bram in"},
        Common(),
    )

    result = review_session(village, client=None)

    assert not any(thread.kind == "open-situation" for thread in result.threads)


def test_thin_spots_near_where_the_party_is(village: Path) -> None:
    _scripted_session(village)  # the party ends at the tarred barrel

    result = review_session(village, client=None)

    spots = {thread.entity_id for thread in result.threads if thread.kind == "thin-spot"}
    assert "npc.bram-aleson" in spots  # 81 characters of prose at the tarred barrel


def test_thin_spots_follow_the_party(village: Path) -> None:
    start_session(village, day=1)
    record_update(village, "visit", {"location": "harbour"}, Common())

    result = review_session(village, client=None)

    spots = {thread.entity_id for thread in result.threads if thread.kind == "thin-spot"}
    assert "npc.bram-aleson" not in spots  # bram stays at the tarred barrel


def test_thin_spots_need_a_visited_place(village: Path) -> None:
    start_session(village, day=1)

    result = review_session(village, client=None)

    assert not any(thread.kind == "thin-spot" for thread in result.threads)
    assert any("visited nowhere" in warning for warning in result.warnings)


def test_review_cli_reports_threads(village: Path) -> None:
    _scripted_session(village)
    result = runner.invoke(app, ["review", "--root", str(village)])
    assert result.exit_code == 0, result.output
    assert "loose ends:" in result.output
    assert "situation.smuggling" in result.output
    assert "thin spots:" in result.output
    json_result = runner.invoke(app, ["review", "--root", str(village), "--json"])
    assert '"kind": "open-situation"' in json_result.output


# -- clock proposals and event blocks (s4.3) ---------------------------------------------------


def _stage_clock_proposal(village: Path, position: int, target: str = "situation.smuggling") -> str:
    """an events-only proposal: one clock advance, staged directly."""
    block = EventProposals(
        session=1,
        day=1,
        events=[
            EventProposal(
                type=EventType.CLOCK_ADVANCED,
                target=target,
                data={"position": position},
                note="test proposal",
            )
        ],
    )
    proposal_id = new_proposal_id(village, "review", anchor="session-001")
    write_proposal(
        village,
        proposal_id=proposal_id,
        kind="review",
        request=ProposalRequest(files=[], events=block),
    )
    return proposal_id


def test_accept_appends_proposed_events(village: Path) -> None:
    _scripted_session(village)
    proposal_id = _stage_clock_proposal(village, position=1)

    accept_proposal(village, proposal_id)

    logged = read_events(village, 1)
    advances = [event for event in logged if event.type is EventType.CLOCK_ADVANCED]
    assert len(advances) == 1
    assert advances[0].target == "situation.smuggling"
    assert advances[0].data.position == 1
    assert advances[0].session == 1
    assert advances[0].day == 1
    assert advances[0].note == "test proposal"
    world, _ = load_world(village)
    assert replay(world, logged).clock_position("situation.smuggling") == 1
    assert check_world(village) == []


def test_accept_refuses_an_event_whose_target_is_gone(village: Path) -> None:
    _scripted_session(village)
    proposal_id = _stage_clock_proposal(village, position=1, target="situation.nope")

    with pytest.raises(DraftError, match="not in the world"):
        accept_proposal(village, proposal_id)

    assert not any(event.type is EventType.CLOCK_ADVANCED for event in read_events(village, 1))
    assert (village / "drafts" / proposal_id).is_dir(), "a refused proposal stays pending"


def test_accept_refuses_a_clock_regression(village: Path) -> None:
    _scripted_session(village)
    record_update(village, "clock", {"situation": "smuggling", "to": 2}, Common())
    proposal_id = _stage_clock_proposal(village, position=1)

    with pytest.raises(DraftError, match="clock regression"):
        accept_proposal(village, proposal_id)

    assert not any(
        event.type is EventType.CLOCK_ADVANCED and event.note == "test proposal"
        for event in read_events(village, 1)
    )


def test_diff_shows_event_lines(village: Path) -> None:
    _scripted_session(village)
    proposal_id = _stage_clock_proposal(village, position=1)

    proposal_diff = diff_proposal(village, proposal_id)

    assert proposal_diff.files == []
    assert len(proposal_diff.events) == 1
    assert "clock_advanced → situation.smuggling — position 1" in proposal_diff.events[0]
    assert "session 1, day 1" in proposal_diff.events[0]


def test_review_proposes_a_clock_advance(village: Path) -> None:
    _scripted_session(village)  # the session never touches the smuggling clock

    result = review_session(village, client=None)

    assert result.proposal_id is not None
    assert len(result.event_proposals) == 1
    proposal = result.event_proposals[0]
    assert proposal.type is EventType.CLOCK_ADVANCED
    assert proposal.target == "situation.smuggling"
    assert proposal.data == {"position": 1}

    accept_proposal(village, result.proposal_id)
    logged = read_events(village, 1)
    world, _ = load_world(village)
    assert replay(world, logged).clock_position("situation.smuggling") == 1


def test_review_skips_situations_the_session_touched(village: Path) -> None:
    _scripted_session(village)
    record_update(village, "clock", {"situation": "smuggling", "to": 1}, Common())

    result = review_session(village, client=None)

    assert result.event_proposals == []


def test_review_skips_resolved_situations(village: Path) -> None:
    _scripted_session(village)
    record_update(
        village,
        "status",
        {"situation": "smuggling", "set": "resolved", "resolution": "the party turns bram in"},
        Common(),
    )

    result = review_session(village, client=None)

    assert result.event_proposals == []


def test_a_retracted_advance_counts_as_neglected(village: Path) -> None:
    _scripted_session(village)
    advance = record_update(village, "clock", {"situation": "smuggling", "to": 1}, Common())
    retract_event(village, advance.id)

    result = review_session(village, client=None)

    # the retraction undid the advance: the clock is back at 0, so review
    # proposes advancing to 1 again
    assert len(result.event_proposals) == 1
    assert result.event_proposals[0].data == {"position": 1}


def test_a_clock_at_its_last_step_is_called_out(village: Path) -> None:
    _scripted_session(village)
    record_update(village, "clock", {"situation": "smuggling", "to": 3}, Common())

    result = review_session(village, client=None)

    assert result.event_proposals == []
    assert any("run its course" in warning for warning in result.warnings)


def test_review_proposal_carries_recap_and_events(village: Path) -> None:
    _scripted_session(village)
    client = FakeClient({"recap": [RECAP]})

    result = review_session(village, client=client)

    manifest = result.manifest
    assert manifest is not None
    assert result.proposal_id is not None
    assert [proposed.path for proposed in manifest.files] == ["sessions/001/recap.md"]
    assert manifest.events is not None
    assert len(manifest.events.events) == 1

    accept_proposal(village, result.proposal_id)
    assert (village / "sessions" / "001" / "recap.md").is_file()
    logged = read_events(village, 1)
    world, _ = load_world(village)
    assert replay(world, logged).clock_position("situation.smuggling") == 1
    assert check_world(village) == []


# -- attitude baselines (s4.4) -------------------------------------------------------------------


def _turn_bram(village: Path, toward: str = "party", to: str = "friendly") -> None:
    _scripted_session(village)
    record_update(
        village,
        "attitude",
        {"npc": "bram", "toward": toward, "to": to, "why": "the party paid their debts"},
        Common(),
    )


def test_a_party_attitude_change_proposes_a_baseline_update(village: Path) -> None:
    _turn_bram(village)

    result = review_session(village, client=None)

    assert result.proposal_id is not None
    assert result.attitude_files == ["world/npcs/bram-aleson.md"]
    manifest = result.manifest
    assert manifest is not None
    staged = (village / "drafts" / result.proposal_id / "world" / "npcs" / "bram-aleson.md").read_text(
        encoding="utf-8"
    )
    assert "attitude: friendly" in staged
    # the prose body and the unknown-to-schema fields survive the round trip
    assert "counts coins twice" in staged
    assert "facts:" in staged


def test_accepting_the_baseline_leaves_replay_unchanged(village: Path) -> None:
    _turn_bram(village)

    result = review_session(village, client=None)
    assert result.proposal_id is not None
    accept_proposal(village, result.proposal_id)

    logged = all_events(village)
    world, _ = load_world(village)
    state = replay(world, logged)
    # the baseline now says friendly; replay resolves the same as before
    bram = world.entities["npc.bram-aleson"]
    assert isinstance(bram, Npc)
    assert bram.attitude == "friendly"
    assert state.attitude_of("npc.bram-aleson") == "friendly"
    assert check_world(village) == []


def test_the_baseline_proposal_is_idempotent(village: Path) -> None:
    _turn_bram(village)

    first = review_session(village, client=None)
    assert first.proposal_id is not None
    accept_proposal(village, first.proposal_id)

    second = review_session(village, client=None)
    # the baseline matches the replayed value and the clock already moved:
    # there is nothing left to propose
    assert second.proposal_id is None
    assert second.attitude_files == []


def test_a_per_pc_attitude_change_never_touches_the_baseline(village: Path) -> None:
    _turn_bram(village, toward="asa", to="devoted")

    result = review_session(village, client=None)

    assert result.attitude_files == []


def test_a_retracted_attitude_change_proposes_nothing(village: Path) -> None:
    _turn_bram(village)
    logged = read_events(village, 1)
    change = next(event for event in logged if event.type is EventType.ATTITUDE_CHANGED)
    retract_event(village, change.id)

    result = review_session(village, client=None)

    assert result.attitude_files == []


# -- the milestone-4 gate: a mock session produces acceptable proposals --------------------------


def test_milestone_4_a_mock_session_produces_acceptable_proposals(village: Path) -> None:
    """the done condition: a scripted session reviews, accepts, and the world stays valid."""
    start_session(village, day=1)
    record_update(village, "visit", {"location": "tarred-barrel"}, Common())
    record_update(village, "meet", {"npc": "bram", "summary": "haggled over an old debt"}, Common())
    record_update(
        village,
        "attitude",
        {"npc": "bram", "toward": "party", "to": "friendly", "why": "paid"},
        Common(),
    )
    record_update(village, "knowledge", {"pcs": ("asa",), "fact": "cellar-smuggling"}, Common())
    record_update(village, "owner", {"item": "silver-key", "to": "asa"}, Common())
    record_update(village, "clock", {"situation": "smuggling", "to": 1}, Common())

    client = FakeClient({"recap": [RECAP]})
    result = review_session(village, client=client)
    assert result.proposal_id is not None
    assert result.recap_path == "sessions/001/recap.md"
    assert result.attitude_files == ["world/npcs/bram-aleson.md"]
    assert len(result.event_proposals) == 0  # the session advanced the clock itself

    accept_proposal(village, result.proposal_id)

    # the recap is on disk, the baseline moved, the world still validates
    assert (village / "sessions" / "001" / "recap.md").is_file()
    world, _ = load_world(village)
    bram = world.entities["npc.bram-aleson"]
    assert isinstance(bram, Npc)
    assert bram.attitude == "friendly"
    state = replay(world, all_events(village))
    assert state.attitude_of("npc.bram-aleson") == "friendly"
    assert state.knows("fact.cellar-smuggling", "pc.asa")
    assert state.holder_of("item.silver-key") == "pc.asa"
    assert check_world(village) == []
    # and a second review of the same session has nothing left to propose
    again = review_session(village, client=None)
    assert again.proposal_id is None


# -- the cli ------------------------------------------------------------------------------


def test_review_cli_reports_offline(village: Path) -> None:
    _scripted_session(village)
    result = runner.invoke(app, ["review", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    assert '"ok": true' in result.output
    assert '"session": 1' in result.output
    assert '"recap": null' in result.output
    # no model, but the clock proposals still stage an events-only proposal
    pending = list_proposals(village)
    assert len(pending) == 1
    assert pending[0].events is not None
    assert pending[0].files == []
    human = runner.invoke(app, ["review", "--root", str(village)])
    assert "clock proposals:" in human.output
    assert "situation.smuggling → clock position 1" in human.output


def test_review_cli_with_a_scripted_model(village: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _scripted_session(village)
    monkeypatch.setattr("snorri.cli._review_client", _fake_review_client)
    result = runner.invoke(app, ["review", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    assert '"recap": "sessions/001/recap.md"' in result.output
    assert list_proposals(village), "the cli must stage the proposal"


def test_review_cli_reports_no_sessions(village: Path) -> None:
    result = runner.invoke(app, ["review", "--root", str(village)])
    assert result.exit_code == 1
    assert "no sessions yet" in result.output
