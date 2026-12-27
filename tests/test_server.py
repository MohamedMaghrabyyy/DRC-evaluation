"""Calls the MCP tools through a real MCP client, the way Claude Code does."""
import asyncio
import json

import pytest
from mcp import Client

from server import mcp

THIN_WIRE = {"rule": "width", "metal1": [[0, 0, 99, 1000]]}
WIDE_WIRE = {"rule": "width", "metal1": [[0, 0, 120, 1000]]}
VIA_OUTSIDE = {"rule": "enclosure", "metal1": [[0, 0, 300, 300]],
               "via1": [[1000, 1000, 1100, 1100]]}


def call(tool, arguments):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, arguments)
    return asyncio.run(run())


def test_both_tools_are_offered():
    async def run():
        async with Client(mcp) as client:
            return await client.list_tools()
    assert {t.name for t in asyncio.run(run()).tools} == {"run_drc", "list_violations"}


@pytest.fixture(scope="module")
def inspected():
    """Run each layout, then list its violations. All at once: KLayout is slow to start."""
    async def run_one(client, layout):
        ran = await client.call_tool("run_drc", layout)
        summary = json.loads(ran.content[0].text)
        listed = await client.call_tool("list_violations", {"run_id": summary["run_id"]})
        return summary, json.loads(listed.content[0].text)

    async def run():
        async with Client(mcp) as client:
            layouts = WIDE_WIRE, THIN_WIRE, VIA_OUTSIDE
            return await asyncio.gather(*(run_one(client, l) for l in layouts))
    return dict(zip(("passing", "failing", "via-outside"), asyncio.run(run())))


@pytest.mark.parametrize("name, passes, violation_count, measured_nm, vias_outside", [
    ("passing", True, 0, None, 0),
    ("failing", False, 1, 99, 0),
    ("via-outside", False, 1, None, 1),
])
def test_run_then_inspect(inspected, name, passes, violation_count, measured_nm, vias_outside):
    summary, details = inspected[name]
    assert summary["passes"] == passes
    assert summary["violation_count"] == violation_count
    assert details["passes"] == passes
    assert details["measured_nm"] == measured_nm
    assert details["vias_outside_metal"] == vias_outside


@pytest.mark.parametrize("tool, arguments, message", [
    pytest.param("run_drc", {**THIN_WIRE, "rule": "colour"}, "unknown rule: colour", id="unknown-rule"),
    pytest.param("run_drc", {**THIN_WIRE, "metal1": [[0, 0, 99]]}, "each box needs 4 numbers", id="bad-box"),
    pytest.param("list_violations", {"run_id": "run-999"}, "unknown run_id: run-999", id="unknown-run-id"),
])
def test_errors_are_readable(tool, arguments, message):
    result = call(tool, arguments)
    assert result.is_error
    assert message in result.content[0].text
