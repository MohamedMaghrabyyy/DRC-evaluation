# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Status

DRC-Eval checks LLM explanations and pass/fail predictions about chip design rules (width, spacing, enclosure) against KLayout's DRC engine.

As of 2026-12-25, `checker.py`, `layouts.py`, `test_checker.py`, `rules.drc`, `export_layouts.py`, `server.py` and `test_server.py` are built. The server is registered with Claude Code at local scope (this computer only), and both tools have been called successfully from inside Claude Code. `rules.drc` has not yet been run in the KLayout desktop app to confirm it agrees with the checker. Everything else is still only designed. Update this section as pieces land.

The spec is `docs/DRC-Eval design document.md` (deliberately gitignored, so it exists only on the author's computer; never commit it): read it before implementing anything. The code replaces it in two places:

- **Layouts:** `layouts.py` has the document's 30 layouts without their expected results, because KLayout decides those. A few hand-solved cases live in `test_checker.py`.
- **Measured distance:** `checker.py` computes it itself, because KLayout's `EdgePair.distance()` returns 0 for corners only just too close.

## Commands

Windows, Python 3.10, virtual environment in `.venv`. `requirements.txt` pins the packages; the API client for the LLM being tested is not chosen yet.

```powershell
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Development:

```powershell
python -m pytest                        # all tests
python -m pytest test_checker.py        # one file
python -m pytest test_checker.py -k notch # tests whose name contains "notch"
python export_layouts.py                # write layouts.gds for the KLayout desktop app
claude mcp add drc-eval -- python <full path to server.py>
```

Use the venv's `python.exe` in the `claude mcp add` command so the server finds its packages.

## Architecture

Modules are planned flat in the repository root. `checker.py` is the only source of truth, and there are two separate paths into it:

- **Evaluation:** `run_eval.py` sends one rule (`prompts.py`) and one layout (`layouts.py`) per call to the LLM being tested and saves raw answers in `results/`. The prediction is compared with `checker.py`; `explain.py` scores the explanation's claims by probing the checker with layouts at the claimed limit and 1 nm below. `report.py` computes the metrics.
- **Developer tool:** Claude Code → `server.py` (MCP tools `run_drc`, `list_violations`) → `checker.py`. The server holds no DRC logic.

`rules.drc` is the rule code shown to the LLM. `checker.py` runs the equivalent checks through KLayout's Python package, so a change to one must be mirrored in the other.

## Constraints

- No LLM scores anything.
- The LLM being tested gets no tools and no hint about the expected result. MCP output must never reach it.
- Keep it simple: the user chose a fixed, handwritten layout list over a generator. Don't add answers to `layouts.py`, and send the LLM only the rule and boxes, not the comments.
- Don't change the layouts once the LLM has been run. Report results as they are, and quote none until the design's "Definition of done" is met.
- Out of scope: Calibre/SVRF, real factory rules, an LLM judge, a web interface, a database, comparing the LLM with and without tools.

## Gotchas

- All coordinates are whole nanometres; boxes are `[x1, y1, x2, y2]`.
- A distance exactly at the limit passes.
- `enclosed_check` misses vias outside the metal, so the checker also needs `not_inside`.
- `measured_nm` is null when a layout passes or when the only problem is a via outside the metal.
- `mcp` version 2 renamed `FastMCP` to `MCPServer` (`from mcp.server.mcpserver import MCPServer`); older tutorials fail on import.
- Raise `ToolError` in MCP tools. With a plain `ValueError`, the client only sees "Error executing tool".
- Invalid JSON from the LLM counts as a wrong answer, not as a skipped one.
