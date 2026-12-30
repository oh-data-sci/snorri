"""role-aware reads: the one gate every role-filtered read passes (invariant 9; prd a1).

a world is read by *roles*: the gm sees the whole ledger, while an npc or pc
role sees only what that character knows. knowledge is a fact's `known_by`
plus the `learned` events replay resolved. everything else the gm tracks —
which facts are true or rumour, who else knows them, attitudes, holders,
clock positions, situation status — is redacted for every other role (prd
principle 6: truth and knowledge are recorded apart).

`find` needs no gate: the search index covers names, aliases, tags and
prose bodies only, never facts, so its hits are public text.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

from snorri.core.schemas.entity import Fact

RoleKind = Literal["gm", "npc", "pc"]

#: state keys a non-gm role may read: where a thing is, is public; the
#: rest of the state slice is gm ledger (attitudes, holders, clocks, status).
_PUBLIC_STATE = frozenset({"location", "dropped_at", "party_here"})


class RoleError(ValueError):
    """a role string snorri cannot parse or does not find in the world."""


@dataclass(frozen=True)
class Role:
    """a reader of the world: the gm, one npc, or one pc."""

    kind: RoleKind
    id: str | None = None
    """the entity id for npc and pc roles; none for the gm."""

    @property
    def is_gm(self) -> bool:
        """true for the gm role, which reads the whole ledger."""
        return self.kind == "gm"


GM = Role(kind="gm")
"""the gm role: the only role that sees everything."""


def parse_role(text: str) -> Role:
    """parse "gm", "npc.bram-aleson" or "pc.asa" into a role; strict, lower-case."""
    stripped = text.strip()
    if stripped == "gm":
        return GM
    kind, sep, rest = stripped.partition(".")
    if sep and kind in ("npc", "pc") and rest and "." not in rest:
        return Role(kind=cast("RoleKind", kind), id=stripped)
    raise RoleError(f"{text!r} is not a role: use gm, an npc id (npc.bram-aleson) or a pc id (pc.asa)")


@dataclass(frozen=True)
class RoleView:
    """what one role may read of an entity's facts and its replayed state."""

    facts: list[dict[str, Any]]
    state: dict[str, object]


def read(
    role: Role,
    *,
    facts: Sequence[Fact],
    knowledge: Mapping[str, set[str]],
    state: Mapping[str, object],
) -> RoleView:
    """the role-aware read gate: facts and state as *role* sees them.

    a fact the role does not know is dropped — knowledge is `known_by`
    plus `learned` events, as replay resolved them. for the facts a
    non-gm role does know, the gm-only ledger metadata (`truth`,
    `known_by`) is redacted: a character reads what is known, not what is
    so. the state slice keeps only its public location keys off the gm role.
    """
    if role.is_gm:
        return RoleView(
            facts=[
                {
                    "id": fact.id,
                    "text": fact.text,
                    "truth": fact.truth,
                    "known_by": sorted(knowledge.get(fact.id, set(fact.known_by))),
                }
                for fact in facts
            ],
            state=dict(state),
        )
    visible = [
        {"id": fact.id, "text": fact.text}
        for fact in facts
        if role.id in knowledge.get(fact.id, set(fact.known_by))
    ]
    return RoleView(
        facts=visible,
        state={key: value for key, value in state.items() if key in _PUBLIC_STATE},
    )
