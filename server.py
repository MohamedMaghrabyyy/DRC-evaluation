"""MCP server: lets Claude Code run DRC checks and inspect the violations."""
from itertools import count

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from checker import check

mcp = MCPServer("drc-eval")
runs, ids = {}, count(1)  # results are kept only while the server is running


@mcp.tool()
def run_drc(rule: str, limit_nm: int, metal1: list[list[int]],
            via1: list[list[int]] | None = None) -> dict:
    """Run one rule (width, spacing or enclosure) on boxes [x1, y1, x2, y2] in nm."""
    try:
        result = check(rule, limit_nm, metal1, via1 or [])
    except ValueError as error:
        raise ToolError(str(error)) from error
    run_id = f"run-{next(ids)}"
    runs[run_id] = result
    return {"run_id": run_id, "passes": result["passes"],
            "violation_count": len(result["violations"]) + result["vias_outside_metal"]}


@mcp.tool()
def list_violations(run_id: str) -> dict:
    """Show the violations found by an earlier run_drc call."""
    if run_id not in runs:
        raise ToolError(f"unknown run_id: {run_id}")
    return runs[run_id]


if __name__ == "__main__":
    mcp.run()
