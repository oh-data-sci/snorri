"""pydantic models for the eight entity types (prd "data model", "field schemas").

ids look like `npc.bram-aleson` and never change. `status` is canon|retired
only — a draft status in `world/` is an error (prd "draft semantics"), which
the enum here enforces. ids in typed fields carry their entity-type prefix;
existence of the target is checked by `snorri check`, not here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

#: a conclusion slug / id local part: `[a-z0-9]+(-[a-z0-9]+)*`
SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"

type FactId = Annotated[str, Field(pattern=rf"^fact\.{SLUG}$")]
type LocationId = Annotated[str, Field(pattern=rf"^location\.{SLUG}$")]
type NpcId = Annotated[str, Field(pattern=rf"^npc\.{SLUG}$")]
type PcId = Annotated[str, Field(pattern=rf"^pc\.{SLUG}$")]
type CultureId = Annotated[str, Field(pattern=rf"^culture\.{SLUG}$")]
type FactionId = Annotated[str, Field(pattern=rf"^faction\.{SLUG}$")]
type ItemId = Annotated[str, Field(pattern=rf"^item\.{SLUG}$")]
type HistoryId = Annotated[str, Field(pattern=rf"^history\.{SLUG}$")]
type SituationId = Annotated[str, Field(pattern=rf"^situation\.{SLUG}$")]
type ConclusionSlug = Annotated[str, Field(pattern=rf"^{SLUG}$")]
type AnyEntityId = Annotated[
    str, Field(pattern=rf"^(?:location|npc|pc|culture|faction|item|history|situation)\.{SLUG}$")
]
type KnownById = Annotated[str, Field(pattern=rf"^(?:npc|pc)\.{SLUG}$")]


class EntityStatus(StrEnum):
    """lifecycle state of a world file; a draft never lives in world/."""

    CANON = "canon"
    RETIRED = "retired"


class Attitude(StrEnum):
    """how an npc feels about the party (prd "state rules")."""

    HOSTILE = "hostile"
    WARY = "wary"
    NEUTRAL = "neutral"
    FRIENDLY = "friendly"
    DEVOTED = "devoted"


class UnknownEntityTypeError(Exception):
    """a world file declares a type snorri does not know."""


class Fact(BaseModel):
    """something that can be secret, disputed or learned; a rumour is truth: false."""

    model_config = ConfigDict(extra="forbid")

    id: FactId
    text: str = Field(min_length=1)
    truth: bool
    known_by: list[KnownById] = []


class Link(BaseModel):
    """a named relation from this entity to another."""

    model_config = ConfigDict(extra="forbid")

    relation: str = Field(min_length=1)
    target: AnyEntityId


class EntityBase(BaseModel):
    """fields shared by all entity types."""

    model_config = ConfigDict(extra="forbid")

    id: AnyEntityId
    name: str = Field(min_length=1)
    aliases: list[str] = []
    tags: list[str] = []
    status: EntityStatus = EntityStatus.CANON
    links: list[Link] = []
    facts: list[Fact] = []


class Location(EntityBase):
    """a place; may nest under a parent location."""

    id: LocationId
    type: Literal["location"]
    parent: LocationId | None = None
    culture: CultureId | None = None


class Npc(EntityBase):
    """a non-player character with a baseline attitude and personality."""

    id: NpcId
    type: Literal["npc"]
    location: LocationId | None = None
    culture: CultureId | None = None
    attitude: Attitude | None = None
    wants: str | None = None
    fears: str | None = None
    voice: str | None = None
    quirk: str | None = None
    will_not: str | None = None


class Pc(EntityBase):
    """a player character, played by a person at the table."""

    id: PcId
    type: Literal["pc"]
    player: str = Field(min_length=1)


class Culture(EntityBase):
    """a people and their customs."""

    id: CultureId
    type: Literal["culture"]


class Faction(EntityBase):
    """an organised group with goals."""

    id: FactionId
    type: Literal["faction"]


class Item(EntityBase):
    """a thing; a unique item has exactly one holder."""

    id: ItemId
    type: Literal["item"]
    unique: bool = True
    holder: PcId | None = None


class History(EntityBase):
    """a dated past event."""

    id: HistoryId
    type: Literal["history"]
    when: str | None = None


class SituationActor(BaseModel):
    """who works on a situation and what they want."""

    model_config = ConfigDict(extra="forbid")

    actor: NpcId | FactionId
    goal: str = Field(min_length=1)


class Clue(BaseModel):
    """evidence for one conclusion, found at one location."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    conclusion: ConclusionSlug
    found_at: LocationId


class Situation(EntityBase):
    """a problem in play: conclusions, actors, clues and a clock."""

    id: SituationId
    type: Literal["situation"]
    scale: Literal["main", "side"]
    conclusions: list[ConclusionSlug] = Field(min_length=1)
    actors: list[SituationActor] = Field(min_length=1)
    hooks: list[str] = []
    clues: list[Clue] = []
    clock: list[str] = Field(min_length=1)
    resolutions: list[str] = []

    @model_validator(mode="after")
    def _check_conclusions_and_clues(self) -> Situation:
        if len(set(self.conclusions)) != len(self.conclusions):
            raise ValueError("conclusions must be unique")
        by_conclusion: dict[str, list[Clue]] = {}
        for clue in self.clues:
            if clue.conclusion not in self.conclusions:
                raise ValueError(f"clue conclusion {clue.conclusion!r} is not in conclusions")
            by_conclusion.setdefault(clue.conclusion, []).append(clue)
        for slug, clues in by_conclusion.items():
            if len(clues) < 3:
                raise ValueError(f"conclusion {slug!r} needs at least three clues (has {len(clues)})")
            locations = [clue.found_at for clue in clues]
            if len(set(locations)) != len(locations):
                raise ValueError(f"clues for conclusion {slug!r} must be found at different locations")
        return self


_ENTITY_MODELS: dict[str, type[EntityBase]] = {
    "location": Location,
    "npc": Npc,
    "pc": Pc,
    "culture": Culture,
    "faction": Faction,
    "item": Item,
    "history": History,
    "situation": Situation,
}


def entity_model_for(type_name: str) -> type[EntityBase] | None:
    """the model for a declared entity type, or None if unknown."""
    return _ENTITY_MODELS.get(type_name)


def parse_entity_frontmatter(front: Mapping[str, Any]) -> tuple[EntityBase, dict[str, Any]]:
    """build the typed entity from frontmatter; unknown fields come back as extras."""
    type_name = front.get("type")
    model = entity_model_for(type_name) if isinstance(type_name, str) else None
    if model is None:
        raise UnknownEntityTypeError(f"unknown entity type: {type_name!r}")
    known = set(model.model_fields)
    data = {key: value for key, value in front.items() if key in known}
    extras = {key: value for key, value in front.items() if key not in known}
    return model.model_validate(data), extras


def slugify(name: str) -> str:
    """derive an id local part from a name: lowercase, alphanumerics and dashes."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
