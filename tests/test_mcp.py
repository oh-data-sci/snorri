"""tests for the mcp server (milestone 6; prd a1, a2).

the gate this milestone lives by: an npc role cannot read facts it does
not know. the client is fastmcp's in-memory `Client`, so these run
offline and without a transport; the pattern mirrors the tui pilot tests
(`asyncio.run` around a sync test).
"""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from fastmcp.exceptions import ToolError
from typer.testing import CliRunner

from snorri.cli import app
from snorri.core.events import start_session
from snorri.core.roles import parse_role
from snorri.mcp.server import build_server
from snorri.services.play import Common, record_update

VILLAGE = Path(__file__).resolve().parents[1] / "examples" / "village"
runner = CliRunner()


@pytest.fixture
def village(tmp_path: Path) -> Path:
    copy = tmp_path / "village"
    shutil.copytree(VILLAGE, copy, ignore=shutil.ignore_patterns("sessions", "drafts", ".snorri"))
    return copy


async def _call(village: Path, role: str, tool: str, **arguments: Any) -> Any:
    """one tool call against a server reading the world as *role*."""
    async with Client(build_server(village, role=parse_role(role))) as client:
        result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.data  # the structured content: the tool's return value


def test_tools_are_registered(village: Path) -> None:
    async def body() -> None:
        async with Client(build_server(village)) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == {"find", "show"}

    asyncio.run(body())


def test_an_npc_role_cannot_read_a_fact_it_does_not_know(village: Path) -> None:
    """the milestone-6 done condition, through the tool surface."""

    async def body() -> None:
        gorm = await _call(village, "npc.gorm-codline", "show", reference="bram")
        assert gorm["facts"] == []  # the cellar smuggling is bram's secret
        bram = await _call(village, "npc.bram-aleson", "show", reference="bram")
        assert [fact["id"] for fact in bram["facts"]] == ["fact.cellar-smuggling"]
        assert "truth" not in bram["facts"][0]  # the ledger metadata is redacted
        assert "known_by" not in bram["facts"][0]

    asyncio.run(body())


def test_the_gm_role_reads_the_ledger(village: Path) -> None:
    async def body() -> None:
        view = await _call(village, "gm", "show", reference="bram")
        assert view["facts"][0]["truth"] is True
        assert view["facts"][0]["known_by"] == ["npc.bram-aleson"]
        assert "attitude" in view["state"]

    asyncio.run(body())


def test_a_role_reads_location_state_only(village: Path) -> None:
    async def body() -> None:
        view = await _call(village, "npc.gorm-codline", "show", reference="bram")
        assert view["state"] == {"location": "location.tarred-barrel"}

    asyncio.run(body())


def test_a_pc_reads_a_fact_after_learning_it(village: Path) -> None:
    """a `learned` event reaches the gate: knowledge is `known_by` plus events."""

    async def body() -> None:
        before = await _call(village, "pc.asa", "show", reference="bram")
        assert before["facts"] == []
        start_session(village, day=1)
        record_update(village, "knowledge", {"pcs": ("pc.asa",), "fact": "fact.cellar-smuggling"}, Common())
        after = await _call(village, "pc.asa", "show", reference="bram")
        assert [fact["id"] for fact in after["facts"]] == ["fact.cellar-smuggling"]

    asyncio.run(body())


def test_find_hits_are_public_text(village: Path) -> None:
    async def body() -> None:
        hits = await _call(village, "npc.gorm-codline", "find", query="barman")
        assert any(hit["id"] == "npc.bram-aleson" for hit in hits)

    asyncio.run(body())


def test_an_unknown_reference_is_a_tool_error(village: Path) -> None:
    async def body() -> None:
        async with Client(build_server(village)) as client:
            with pytest.raises(ToolError, match="no canon entity matches"):
                await client.call_tool("show", {"reference": "nobody-here"})

    asyncio.run(body())


def test_cli_mcp_rejects_a_bad_role_before_serving(village: Path) -> None:
    """the role fails fast at start-up; a serving run would block on stdio."""
    result = runner.invoke(app, ["mcp", "--root", str(village), "--as", "npc.nobody"])
    assert result.exit_code == 1
    assert "names no npc" in result.stdout + result.stderr


def test_cli_mcp_needs_a_world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    result = runner.invoke(app, ["mcp"])
    assert result.exit_code == 1
    assert "not a snorri world" in result.stdout + result.stderr


def test_cli_mcp_help(village: Path) -> None:
    result = runner.invoke(app, ["mcp", "--help"])
    assert result.exit_code == 0
    assert "--as" in result.stdout
