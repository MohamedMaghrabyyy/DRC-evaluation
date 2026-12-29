# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Most important: `rules.drc` is the source of truth

KLayout runs `rules.drc` to get every correct answer, and the LLM is tested on the same rules. This is the entire point of the project. Never re-implement a rule or limit in Python (for example with `Region.width_check`), and never replace the KLayout app with the pip package: only the app can run `.drc` files.

## Status

DRC-Eval checks LLM explanations and pass/fail predictions about chip design rules (width, spacing, enclosure) against KLayout's DRC engine.

As of 2026-12-25, `checker.py`, `layouts.py`, `tests/test_checker.py`, `rules.drc`, `export_layouts.py`, `server.py`, `prompts.py`, `explain.py`, `run_eval.py` and their tests are built. `report.py` is built too. The full run of 450 answers is saved in `results/test1_one_rule/answers.jsonl`, and every row of `results/test1_one_rule/failures.csv` has a root cause drafted by Claude and reviewed by the user on 2026-12-26. The all-rules test (every rule in each question) is built and run too: 450 answers in `results/test2_all_rules/answers.jsonl`, and `results/test2_all_rules/failures.csv` has no root causes yet. The other-rules test (the two rules per layout the first run left out, one per question) is run too: 900 answers in `results/test2_all_rules/answers_other_rules.jsonl`. `sky130A_mr.drc`, a community rule file for the real SkyWater 130 process, is in `skywater/` but gitignored (GPLv3); `.gitignore` has its download link. `rule2drc.py` is the current SkyWater test (50 real rules from the Rule2DRC dataset in every question, 120 layouts, 2 wordings, 1 run): 240 answers in `results/test3_skywater_rules/answers.jsonl`, and `results/test3_skywater_rules/failures.csv` has no root causes yet. `sky130.py` is the earlier SkyWater test, kept as one short part of the README: 162 layouts were asked about once each with all 261 checks (`code`), a mixed 30 (`code30`) and an easy 30 (`easy30`). `results/test4_chip_parts/answers.jsonl` also holds a few leftover pilot answers, which `--report` leaves out unless they are in the sample. KLayout's results for all 796 layouts are saved in `results/test4_chip_parts/klayout.json`. Its explanation and measurement accuracy come from the limits and distances quoted in the explanations (`quoted` in `sky130.py`), compared with `results/test4_chip_parts/distances.json`. The server is registered with Claude Code at local scope (this computer only), and both tools have been called successfully from inside Claude Code. Everything else is still only designed. Update this section as pieces land.

The spec is `docs/DRC-Eval design document.md` (deliberately gitignored, so it exists only on the author's computer; never commit it): read it before implementing anything. The code replaces it in two places:

- **Layouts:** `layouts.py` has the document's 30 layouts without their expected results, because KLayout decides those. The hand-worked results for all 30 are in `tests/test_checker.py`, which checks that KLayout agrees.
- **Measured distance:** `checker.py` computes it from the edges KLayout reports, because KLayout's `EdgePair.distance()` returns 0 for corners only just too close.

## Commands

Windows, Python 3.10, virtual environment in `.venv`. `requirements.txt` pins the packages; the LLM being tested is an OpenAI model, called with the `openai` package. `.env` (gitignored) holds `LLM_API_KEY`, `LLM_MODEL` and `KLAYOUT_APP` (path to the KLayout desktop app, which is required). Always read the model name from `LLM_MODEL`; never hardcode it.

```powershell
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Development (run from the repository root):

```powershell
python -m pytest                        # all tests
python -m pytest tests/test_checker.py  # one file
python -m pytest tests/test_checker.py -k notch # tests whose name contains "notch"
python invented_rules/run_eval.py                      # show the prompts, no API calls
python invented_rules/run_eval.py --trial              # 30 paid calls; ask the user first
python invented_rules/run_eval.py --full               # 450 paid calls; ask the user first
python invented_rules/run_eval.py --full --all-rules   # 450 paid calls, all rules in each; ask the user first
python invented_rules/run_eval.py --full --other-rules # 900 paid calls, one rule in each; ask the user first
python invented_rules/report.py                        # metrics; keeps the causes in failures.csv
python invented_rules/report_all_rules.py              # all-rules metrics, next to the one-rule ones
python skywater/rule2drc.py                      # SkyWater: show an example question, no API calls
python skywater/rule2drc.py --trial              # 10 paid calls; ask the user first
python skywater/rule2drc.py --full               # 240 paid calls; ask the user first
python skywater/rule2drc.py --report             # SkyWater results
python skywater/sky130.py --report               # earlier SkyWater test's results
python playground/check.py               # check my_layouts.json against my_rules.drc, no API calls
python core/export_layouts.py                # write layouts.gds for the KLayout desktop app
claude mcp add drc-eval -- python <full path to core/server.py>
```

Use the venv's `python.exe` in the `claude mcp add` command so the server finds its packages.

## Architecture

`core/` holds the shared modules, `rules.drc` and `server.py`; `invented_rules/` runs and scores README tests 1 and 2; `skywater/` holds README tests 3 (`rule2drc.py`) and 4 (`sky130.py`); `playground/` checks the user's own layouts against their own rules (`my_rules.drc`, which no test uses); `results/` has one folder per README test. The scripts outside `core/` add it to `sys.path` before importing the shared modules, and `pytest.ini` does the same for `tests/`. `checker.py` holds no rules: it runs `rules.drc` in the KLayout app and reads back the violations. There are two separate paths into it:

- **Evaluation:** `run_eval.py` sends one rule (`prompts.py`) and one layout (`layouts.py`) per call to the LLM being tested and saves raw answers in `results/`, in the folder of that test. The prediction is compared with `checker.py`; `explain.py` scores the explanation's claims by probing the checker with layouts at the claimed limit and 1 nm below. `report.py` computes the metrics.
- **Developer tool:** Claude Code → `server.py` (MCP tools `run_drc`, `list_violations`) → `checker.py`. The server holds no DRC logic.

`--all-rules` puts every rule in one question and saves to its own file. `checker.check_all_rules` gives KLayout's result for every rule, and `report_all_rules.py` scores it. Its headline number is "All rules right"; the first table covers only the one rule per layout that the first run asked about, and the second puts the separate answers together to compare every rule on every layout. The SkyWater test must only use all-in-one questions (the user's decision).

To change a limit, change it only in `rules.drc`: `prompts.py` reads the rule code and the limits from there.

`run_eval.py` skips answers already in `results/test1_one_rule/answers.jsonl`, so the trial's answers count towards the full run. If a prompt or rule changes, move that file away first, or old and new answers get mixed.

**SkyWater:** `rule2drc.py` reads its rules and layouts from `rule2drc_sample.json`, whose rule code is the source of truth there: KLayout runs the same lines that the LLM reads. `pick_rule2drc.py` made that file from the dataset; don't run it again, or the saved answers no longer match. The main score is the rule each layout was made for, because most of the 50 rules pass trivially.

**Earlier SkyWater test:** `sky130.py` is separate from the modules above. Its source of truth is `sky130A_mr.drc`, not `rules.drc`. `cut_code` shortens that file to some checks using its original lines, and a test has KLayout confirm that the results stay the same. The layouts are in `skywater/layouts/` (gitignored). Never run `--full`: it is about 1,600 calls and 12 million output tokens, and the user stopped it because of the cost.

## Constraints

- No LLM scores anything.
- The English wordings must read like a real design manual. Don't tell the LLM in any wording that touching boxes merge or that diagonals and notches count; real rules don't say so.
- The LLM being tested gets no tools and no hint about the expected result. MCP output must never reach it.
- Keep it simple: the user chose a fixed, handwritten layout list over a generator. Don't add answers to `layouts.py`, and send the LLM only the rule and boxes, not the comments.
- Don't change the layouts once the LLM has been run. Report results as they are, and quote none until the design's "Definition of done" is met.
- Out of scope for now: Calibre/SVRF, an LLM judge, a web interface, a database, comparing the LLM with and without tools.

## Gotchas

- All coordinates are whole nanometres; boxes are `[x1, y1, x2, y2]`.
- A distance exactly at the limit passes.
- `enclosed` misses vias outside the metal, so `rules.drc` also needs `not_inside`.
- The KLayout app takes about 10 seconds to start. Use `check_many` for several layouts (one start), not `check` in a loop.
- `measured_nm` is null when a layout passes or when the only problem is a via outside the metal.
- `mcp` version 2 renamed `FastMCP` to `MCPServer` (`from mcp.server.mcpserver import MCPServer`); older tutorials fail on import.
- Raise `ToolError` in MCP tools. With a plain `ValueError`, the client only sees "Error executing tool".
- The answer shape is enforced with structured output (`ANSWER_FORMAT` in `prompts.py`), not by asking for JSON in the prompt. A refusal or cut-off answer still counts as wrong, not as skipped.
