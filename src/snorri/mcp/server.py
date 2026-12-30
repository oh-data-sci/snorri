"""the mcp server (milestone 6; prd a1, a2): role-filtered reads over mcp.

one server run embodies exactly one role — the gm by default, or one npc
or pc given with `snorri mcp --as`. every tool answers through the
role-aware read gate in `core/roles.py` (via the lookup service), so an
npc role cannot read facts it does not know: the done condition of this
milestone. the tools are read-only — writes have no role semantics yet,
and a future ai gm will log through a reviewed surface, not a raw one.

the server speaks stdio, the transport local mcp clients expect; guide:
`docs/mcp.md`.
"""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from snorri.core.roles import GM, Role
from snorri.services.lookup import find_entities, show_entity

_INSTRUCTIONS = (
    "snorri reads one tabletop-rpg world for one role. `find` searches the "
    "world by name, alias, tag or prose; `show` opens one entity with its "
    "prose body and replayed state. what you may read depends on the role "
    "this server was started with: the gm sees the whole ledger, an npc or "
    "pc sees only what that character knows. reads never change anything."
)


def build_server(root: Path, *, role: Role = GM) -> FastMCP:
    """an mcp server reading *root* through *role*'s eyes."""
    server = FastMCP(name="snorri", instructions=_INSTRUCTIONS)

    @server.tool(name="find")
    def find(query: str, limit: int = 10) -> list[dict[str, Any]]:
        """search the world by name, alias, tag or prose; ranked hits, best first.

        the index covers public text only — names, aliases, tags and prose
        bodies — never facts, so hits are safe to read under any role.
        """
        hits = find_entities(root, query, limit=limit)
        return [{"id": hit.id, "name": hit.name, "score": round(hit.score, 3)} for hit in hits]

    @server.tool(name="show")
    def show(reference: str) -> dict[str, Any]:
        """open one entity: fields, prose body and replayed state, role-filtered.

        takes an id, name, alias or slug. what you may read depends on the
        role this server was started with: an npc or pc role sees the facts
        its character knows — without the gm's truth ledger — and location
        state only.
        """
        return asdict(show_entity(root, reference, role=role))

    return server
