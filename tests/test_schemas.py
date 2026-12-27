"""tests for entity and event schemas (story s1.2; prd "field schemas", "event schemas").

written before the implementation, per the prd build instructions.
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from pydantic import ValidationError

from snorri.core.schemas.entity import (
    Attitude,
    Culture,
    EntityStatus,
    Fact,
    Item,
    Link,
    Location,
    Npc,
    Pc,
    Situation,
    SituationActor,
    entity_model_for,
    parse_entity_frontmatter,
    slugify,
)
from snorri.core.schemas.events import (
    AttitudeChangedData,
    EventType,
    EventValidationError,
    validate_event_line,
    validate_event_lines,
)
from snorri.core.schemas.seq import (
    MAX_DAY,
    MAX_EVENTS_PER_DAY,
    MAX_SESSION,
    SeqOverflowError,
    SeqVersionError,
    make_seq,
    next_event_seq,
    seq_parts,
)
from snorri.core.ulid import ULID_PATTERN, is_ulid, new_ulid

# --------------------------------------------------------------------------
# entity models
# --------------------------------------------------------------------------


def test_npc_full_round_trip_of_fields() -> None:
    npc = Npc.model_validate(
        {
            "id": "npc.bram-aleson",
            "type": "npc",
            "name": "bram aleson",
            "status": "canon",
            "location": "location.tarred-barrel",
            "attitude": "wary",
            "wants": "to keep the watch out of his cellar",
            "facts": [
                {
                    "id": "fact.cellar-smuggling",
                    "text": "bram hides smuggled goods under the tavern.",
                    "truth": True,
                    "known_by": ["npc.bram-aleson"],
                }
            ],
        }
    )
    assert npc.attitude is Attitude.WARY
    assert npc.facts[0].known_by == ["npc.bram-aleson"]
    assert npc.aliases == []


def test_attitude_enum_values() -> None:
    assert {a.value for a in Attitude} == {"hostile", "wary", "neutral", "friendly", "devoted"}


def test_status_excludes_draft() -> None:
    # prd "draft semantics": world/ holds canon|retired only; draft is an error.
    assert {s.value for s in EntityStatus} == {"canon", "retired"}
    with pytest.raises(ValidationError):
        Npc.model_validate({"id": "npc.x", "type": "npc", "name": "x", "status": "draft"})


def test_id_must_match_type_prefix() -> None:
    with pytest.raises(ValidationError):
        Npc.model_validate({"id": "location.tarred-barrel", "type": "npc", "name": "x"})
    with pytest.raises(ValidationError):
        Location.model_validate({"id": "location.Tarred Barrel", "type": "location", "name": "x"})


def test_typed_id_fields_reject_wrong_type() -> None:
    with pytest.raises(ValidationError):
        Location.model_validate(
            {"id": "location.x", "type": "location", "name": "x", "parent": "npc.someone"}
        )
    with pytest.raises(ValidationError):
        Item.model_validate({"id": "item.x", "type": "item", "name": "x", "holder": "npc.bram"})


def test_item_unique_defaults_true() -> None:
    item = Item.model_validate({"id": "item.lantern", "type": "item", "name": "lantern"})
    assert item.unique is True
    assert item.holder is None


def test_pc_requires_player() -> None:
    pc = Pc.model_validate({"id": "pc.asa", "type": "pc", "name": "asa", "player": "anna"})
    assert pc.player == "anna"
    with pytest.raises(ValidationError):
        Pc.model_validate({"id": "pc.asa", "type": "pc", "name": "asa"})


def test_unknown_fields_rejected() -> None:
    with pytest.raises(ValidationError):
        Npc.model_validate({"id": "npc.x", "type": "npc", "name": "x", "sneaky": True})


def test_every_entity_type_is_registered() -> None:
    for type_name in ("location", "npc", "pc", "culture", "faction", "item", "history", "situation"):
        model = entity_model_for(type_name)
        assert model is not None, type_name
    assert entity_model_for("tables") is None


def test_parse_entity_frontmatter_dispatches_on_type() -> None:
    entity, extras = parse_entity_frontmatter(
        {
            "id": "culture.harbourfolk",
            "type": "culture",
            "name": "harbourfolk",
            "custom_field": "kept",
        }
    )
    assert isinstance(entity, Culture)
    assert extras == {"custom_field": "kept"}


# --------------------------------------------------------------------------
# situations
# --------------------------------------------------------------------------


def _situation(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "situation.smuggling",
        "type": "situation",
        "name": "the smuggling",
        "scale": "side",
        "conclusions": ["bram-smuggles", "watch-paid-off"],
        "actors": [{"actor": "npc.bram-aleson", "goal": "keep the cellar stocked"}],
        "clock": ["more barrels come ashore", "the watch looks away", "a rival notices"],
        "clues": [
            {
                "text": "scratches on the cellar door",
                "conclusion": "bram-smuggles",
                "found_at": "location.tarred-barrel",
            },
            {
                "text": "a ledger with false names",
                "conclusion": "bram-smuggles",
                "found_at": "location.harbour",
            },
            {"text": "bram counts coins twice", "conclusion": "bram-smuggles", "found_at": "location.mill"},
        ],
    }
    base.update(overrides)
    return base


def test_situation_valid() -> None:
    situation = Situation.model_validate(_situation())
    assert situation.scale == "side"
    assert len(situation.clues) == 3


def test_situation_requires_scale_conclusions_actors_clock() -> None:
    for field in ("scale", "conclusions", "actors", "clock"):
        data = _situation()
        del data[field]
        with pytest.raises(ValidationError, match=field):
            Situation.model_validate(data)


def test_situation_rejects_malformed_conclusion_slug() -> None:
    data = _situation(conclusions=["Bram Smuggles", "watch-paid-off"])
    with pytest.raises(ValidationError):
        Situation.model_validate(data)
    data = _situation(conclusions=["bram--smuggles"])
    with pytest.raises(ValidationError):
        Situation.model_validate(data)


def test_clue_conclusion_must_be_enumerated() -> None:
    data = _situation()
    data["clues"][0]["conclusion"] = "bram-smuggle"  # typo, not enumerated
    with pytest.raises(ValidationError, match="conclusion"):
        Situation.model_validate(data)


def test_clue_found_at_must_be_location() -> None:
    data = _situation()
    data["clues"][0]["found_at"] = "npc.bram-aleson"
    with pytest.raises(ValidationError):
        Situation.model_validate(data)


def test_situation_needs_three_clues_per_conclusion() -> None:
    data = _situation()
    data["clues"] = data["clues"][:2]
    with pytest.raises(ValidationError, match="three clues"):
        Situation.model_validate(data)


def test_clues_for_one_conclusion_need_distinct_locations() -> None:
    data = _situation()
    data["clues"][1]["found_at"] = "location.tarred-barrel"
    with pytest.raises(ValidationError, match="different locations"):
        Situation.model_validate(data)


def test_situation_actor_shape() -> None:
    with pytest.raises(ValidationError):
        SituationActor.model_validate({"actor": "pc.asa", "goal": "x"})  # pc is not an actor
    actor = SituationActor.model_validate({"actor": "faction.the-watch", "goal": "look away"})
    assert actor.goal == "look away"


# --------------------------------------------------------------------------
# facts and links
# --------------------------------------------------------------------------


def test_fact_shape() -> None:
    fact = Fact.model_validate(
        {"id": "fact.r-meaning", "text": "the bell means flood", "truth": False, "known_by": []}
    )
    assert fact.truth is False
    with pytest.raises(ValidationError):
        Fact.model_validate({"id": "fact.x", "text": "x", "known_by": []})  # truth required


def test_link_shape() -> None:
    link = Link.model_validate({"relation": "guarded_by", "target": "npc.bram-aleson"})
    assert link.relation == "guarded_by"
    with pytest.raises(ValidationError):
        Link.model_validate({"target": "npc.x"})  # relation required


def test_slugify() -> None:
    assert slugify("Bram Aleson") == "bram-aleson"
    assert slugify("The Tarred Barrel — inn") == "the-tarred-barrel-inn"
    assert slugify("  lots   of__space  ") == "lots-of-space"


# --------------------------------------------------------------------------
# ulid
# --------------------------------------------------------------------------


def test_ulid_shape_and_order() -> None:
    first = new_ulid()
    assert len(first) == 26
    assert is_ulid(first)
    assert not is_ulid("not-a-ulid")
    assert re.match(ULID_PATTERN, first)
    # many are unique and lexicographically non-decreasing within a process
    many = [new_ulid() for _ in range(500)]
    assert len(set(many)) == 500
    assert many == sorted(many)


# --------------------------------------------------------------------------
# event models (prd "event schemas" table is authoritative)
# --------------------------------------------------------------------------


def _line(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": new_ulid(),
        "event_seq": 1003012007,
        "session": 3,
        "day": 12,
        "ts": "2026-12-27T14:03:00Z",
        "world_time": "day 12, evening",
        "type": "attitude_changed",
        "actors": ["pc.asa"],
        "target": "npc.bram-aleson",
        "data": {"to": "friendly"},
        "present": ["pc.asa", "pc.ulf"],
        "note": "returned his ledger",
    }
    base.update(overrides)
    return base


def test_event_round_trip() -> None:
    event = validate_event_line(_line())
    assert event.type is EventType.ATTITUDE_CHANGED
    assert event.target == "npc.bram-aleson"
    assert isinstance(event.data, AttitudeChangedData)
    assert event.data.to == "friendly"
    dumped = event.to_line()
    assert dumped["type"] == "attitude_changed"
    assert dumped["data"]["to"] == "friendly"
    again = validate_event_line(dumped)
    assert again == event


def test_all_sixteen_types_validate() -> None:
    cases: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
        ("session_started", {"target": None, "data": {}}, {}),
        ("session_ended", {"target": None, "data": {}}, {}),
        ("visited", {"target": "location.harbour", "data": {}, "actors": ["pc.asa"]}, {}),
        (
            "met",
            {"target": "npc.bram-aleson", "data": {}, "actors": ["pc.asa"]},
            {"data": {"summary": "haggled"}},
        ),
        (
            "interaction",
            {"target": "npc.bram-aleson", "data": {"summary": "an exchange"}},
            {"target": "location.harbour"},
        ),
        ("attitude_changed", {"target": "npc.bram-aleson", "data": {"to": "wary"}}, {}),
        ("learned", {"target": "fact.cellar-smuggling", "data": {}, "actors": ["pc.asa"]}, {}),
        ("took", {"target": "item.silver-key", "data": {}, "actors": ["pc.asa"]}, {}),
        (
            "gave",
            {"target": "item.silver-key", "data": {"to": "pc.ulf"}, "actors": ["pc.asa"]},
            {"data": {"to": "npc.bram-aleson"}},
        ),
        (
            "dropped",
            {"target": "item.lantern", "data": {}, "actors": ["pc.asa"]},
            {"data": {"at": "location.harbour"}},
        ),
        ("npc_moved", {"target": "npc.bram-aleson", "data": {"to": "location.harbour"}}, {}),
        (
            "state_changed",
            {"target": "location.tarred-barrel", "data": {"change": "cellar busted"}},
            {"target": "npc.bram-aleson"},
        ),
        ("clock_advanced", {"target": "situation.smuggling", "data": {"position": 2}}, {}),
        (
            "situation_status",
            {
                "target": "situation.smuggling",
                "data": {"status": "resolved", "resolution": "bram turned in"},
            },
            {"data": {"status": "open"}},
        ),
        ("note", {"target": "npc.bram-aleson", "data": {}, "note": "the harbourmaster limps"}, {}),
        ("retracted", {"target": None, "data": {"retracts": [new_ulid()]}}, {}),
    ]
    assert len(EventType) == 16
    for type_name, overrides, more in cases:
        line = _line(type=type_name, **overrides)
        for key, value in more.items():
            if isinstance(value, dict):
                line["data"] = {**line["data"], **value}
            else:
                line[key] = value
        event = validate_event_line(line)
        assert event.type.value == type_name


def test_unknown_data_field_is_error() -> None:
    with pytest.raises(EventValidationError, match="unknown"):
        validate_event_line(_line(data={"to": "friendly", "sneaky": True}))


def test_missing_required_data_is_error() -> None:
    with pytest.raises(EventValidationError):
        validate_event_line(_line(type="interaction", data={}))  # summary required
    with pytest.raises(EventValidationError):
        # resolution is required when status is resolved
        validate_event_line(_line(type="situation_status", data={"status": "resolved"}))


def test_target_rules() -> None:
    # required target
    with pytest.raises(EventValidationError, match="target"):
        validate_event_line(_line(type="took", target=None))
    # forbidden target
    with pytest.raises(EventValidationError, match="target"):
        validate_event_line(_line(type="session_started", target="npc.bram-aleson"))
    # wrong target type
    with pytest.raises(EventValidationError, match="target"):
        validate_event_line(_line(type="took", target="npc.bram-aleson"))
    # learned targets a fact id
    validate_event_line(_line(type="learned", target="fact.cellar-smuggling", actors=["pc.asa"], data={}))


def test_retraction_rules() -> None:
    with pytest.raises(EventValidationError, match="retracts"):
        validate_event_line(_line(type="retracted", target=None, data={"retracts": []}))
    with pytest.raises(EventValidationError, match="retracts"):
        validate_event_line(_line(type="retracted", target=None, data={"retracts": [new_ulid(), new_ulid()]}))
    with pytest.raises(EventValidationError, match="retracts"):
        validate_event_line(_line(type="retracted", target=None, data={"retracts": ["npc.bram-aleson"]}))


def test_present_holds_pc_and_npc_ids_only() -> None:
    with pytest.raises(EventValidationError, match="present"):
        validate_event_line(_line(present=["location.harbour"]))


def test_event_seq_must_be_consistent_with_session_and_day() -> None:
    with pytest.raises(EventValidationError, match="seq"):
        validate_event_line(_line(session=4))  # seq says session 3


def test_damaged_line_reports_position() -> None:
    first = json.dumps(_line(type="note", target=None, data={}))
    with pytest.raises(EventValidationError, match="line 2"):
        validate_event_lines(f"{first}\nnot json at all\n")


def test_day_bounds() -> None:
    with pytest.raises(EventValidationError):
        validate_event_line(_line(day=0))
    with pytest.raises(EventValidationError):
        validate_event_line(_line(day=366))


# --------------------------------------------------------------------------
# seq assignment (prd "seq assignment")
# --------------------------------------------------------------------------


def test_make_seq_layout() -> None:
    assert make_seq(3, 12, 7) == 1003012007
    assert seq_parts(1003012007) == (1, 3, 12, 7)
    assert make_seq(1, 1, 1) == 1001001001


def test_seq_bounds() -> None:
    with pytest.raises(ValueError, match="session must be"):
        make_seq(0, 1, 1)
    with pytest.raises(ValueError, match="session must be"):
        make_seq(MAX_SESSION + 1, 1, 1)
    with pytest.raises(ValueError, match="day must be"):
        make_seq(1, 0, 1)
    with pytest.raises(ValueError, match="day must be"):
        make_seq(1, MAX_DAY + 1, 1)
    with pytest.raises(ValueError, match="event number must be"):
        make_seq(1, 1, 0)
    with pytest.raises(ValueError, match="event number must be"):
        make_seq(1, 1, MAX_EVENTS_PER_DAY + 1)


def test_next_event_seq_derives_from_scan() -> None:
    seqs = [make_seq(3, 12, 1), make_seq(3, 12, 4), make_seq(3, 13, 2)]
    assert seq_parts(next_event_seq(seqs, 3, 12))[3] == 5
    assert seq_parts(next_event_seq(seqs, 3, 13))[3] == 3
    assert seq_parts(next_event_seq([], 1, 1))[3] == 1


def test_next_event_seq_overflow_is_hard_error() -> None:
    seqs = [make_seq(3, 12, n) for n in range(1, MAX_EVENTS_PER_DAY + 1)]
    with pytest.raises(SeqOverflowError, match="day 12"):
        next_event_seq(seqs, 3, 12)


def test_unknown_version_prefix_is_a_version_error() -> None:
    with pytest.raises(SeqVersionError):
        seq_parts(2001001001)
