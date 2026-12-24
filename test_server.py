"""Calls the MCP tools through a real MCP client, the way Claude Code does."""
import asyncio
import json

import pytest
from mcp import Client

from server import mcp

THIN_WIRE = {"rule": "width", "limit_nm": 100, "metal1": [[0, 0, 99, 1000]]}
WIDE_WIRE = {"rule": "width", "limit_nm": 100, "metal1": [[0, 0, 120, 1000]]}
VIA_OUTSIDE = {"rule": "enclosure", "limit_nm": 50, "metal1": [[0, 0, 300, 300]],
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


@pytest.mark.parametrize("layout, passes, violation_count, measured_nm, vias_outside", [
    pytest.param(WIDE_WIRE, True, 0, None, 0, id="passing"),
    pytest.param(THIN_WIRE, False, 1, 99, 0, id="failing"),
    pytest.param(VIA_OUTSIDE, False, 1, None, 1, id="via-outside"),
])
def test_run_then_inspect(layout, passes, violation_count, measured_nm, vias_outside):
    summary = json.loads(call("run_drc", layout).content[0].text)
    assert summary["passes"] == passes
    assert summary["violation_count"] == violation_count
    details = json.loads(call("list_violations", {"run_id": summary["run_id"]}).content[0].text)
    assert details["passes"] == passes
    assert details["measured_nm"] == measured_nm
    assert details["vias_outside_metal"] == vias_outside


@pytest.mark.parametrize("tool, arguments, message", [
    pytest.param("run_drc", {**THIN_WIRE, "rule": "colour"}, "unknown rule: colour", id="unknown-rule"),
    pytest.param("run_drc", {**THIN_WIRE, "limit_nm": -5}, "limit must be a positive", id="bad-limit"),
    pytest.param("list_violations", {"run_id": "run-999"}, "unknown run_id: run-999", id="unknown-run-id"),
])
def test_errors_are_readable(tool, arguments, message):
    result = call(tool, arguments)
    assert result.is_error
    assert message in result.content[0].text
