"""tests for `snorri review` (stories s4.1, s4.2, s4.4).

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
from snorri.core.drafts import accept_proposal, list_proposals
from snorri.core.events import end_session, start_session
from snorri.core.validate import check_world
from snorri.model_access import FakeClient, ModelCallError
from snorri.services.play import Common, record_update
from snorri.services.review import RECAP_SYSTEM, RecapDraft, ReviewError, review_session

runner = CliRunner()
VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy)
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
    assert result.proposal_id is None
    assert any("offline" in warning for warning in result.warnings)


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


# -- the cli ------------------------------------------------------------------------------


def test_review_cli_reports_offline(village: Path) -> None:
    _scripted_session(village)
    result = runner.invoke(app, ["review", "--root", str(village), "--json"])
    assert result.exit_code == 0, result.output
    payload = result.output
    assert '"ok": true' in payload
    assert '"session": 1' in payload
    assert '"recap": null' in payload
    assert "nothing to propose" in runner.invoke(app, ["review", "--root", str(village)]).output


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
