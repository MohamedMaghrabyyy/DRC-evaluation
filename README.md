# DRC-Eval

Does an LLM really understand chip design rules? DRC-Eval asks an LLM to explain a rule and predict whether a layout passes it, then checks the answer against [KLayout](https://www.klayout.de)'s DRC (design rule check) engine.

**`rules.drc` is the source of truth.** KLayout runs this file to get the correct answer for every layout, and the LLM is tested on the same rules. No rule or limit is rewritten in Python, and no LLM scores anything.

## Main result

450 answers from `gpt-6-luna`, collected on 25 December 2026:

| Metric | Result |
| --- | --- |
| Prediction accuracy | **96.4%** (434 / 450) |
| Explanation accuracy | 100% (450 / 450), [with a caveat](#explanation-accuracy) |
| Measurement accuracy | 96.2% (202 / 210) |
| Consistency | 99.3% |
| Robustness | 100% (30 / 30), [with a caveat](#robustness) |

23 answers contain a mistake, and **20 of them share one root cause: the LLM treats touching or overlapping boxes as separate shapes, while KLayout merges them into one.**

## How it works

```
                 +--> KLayout runs rules.drc --> correct answer --+
rule + layout ---+                                                +--> compare --> metrics, root causes
                 +--> LLM explains and predicts (no tools) -------+
```

1. **KLayout** runs `rules.drc` on the layout and reports every violation.
2. **The LLM** gets the same rule and the same layout, as box coordinates. It has no tools, and never sees the layout's ID or the correct answer.
3. **The two are compared.**

Each answer uses structured output, so it always has the same fields: an explanation, three claims about the rule (its type, its limit, and whether a distance exactly at the limit passes), a pass/fail prediction, and the measured distance.

### The rules

| Rule | Meaning | Limit |
| --- | --- | --- |
| Width | How thin a piece of metal may be | 100 nm |
| Spacing | How close two pieces of metal may be | 100 nm |
| Enclosure | How much metal must surround a via (a connection between layers) | 50 nm |

The limits are invented for this project. They don't come from a real factory.

### The layouts

There are 30 small layouts, 10 per rule. KLayout passes 14 and fails 16. They cover distances exactly at the limit and 1 nm below it, touching boxes, L-shapes, diagonal gaps, a gap inside a U-shape, and vias that are partly or fully outside the metal.

### The questions

30 layouts × 3 wordings × 5 runs = **450 questions**.

The three wordings say the same thing in different ways. For the width rule:

| Wording | What the LLM reads |
| --- | --- |
| 1. Code | `metal1.width(0.1.um).output("M1.W.1")` |
| 2. English | The minimum width of metal1 is 100 nm. |
| 3. English | Report any metal1 that is narrower than 100 nm. |

No wording gives hints such as "touching boxes merge".

## The metrics

### Prediction accuracy

**Question:** how often is the LLM's pass/fail answer right?

**Calculation:** answers where pass/fail matches KLayout ÷ all answers.

**Example:** a wire is 99 nm wide and the limit is 100 nm. KLayout says fail. If the LLM says fail, the answer is correct.

**Result:** 434 / 450 = **96.4%**

| Split | Accuracy |
| --- | --- |
| Layouts that pass | 92.9% (195 / 210) |
| Layouts that fail | 99.6% (239 / 240) |
| Wording 1 (code) | 97.3% (146 / 150) |
| Wording 2 (English) | 96.0% (144 / 150) |
| Wording 3 (English) | 96.0% (144 / 150) |

The split matters because one number can mislead: always answering "fail" would already score 53%. Here, nearly all the wrong predictions are false alarms, where the LLM fails a layout that is fine.

### Explanation accuracy

**Question:** does the LLM describe the rule correctly?

**Calculation:** answers where all three claims are right ÷ all answers. The claims are:

- **Rule type:** width, spacing or enclosure.
- **Limit:** KLayout checks two new layouts, one at the claimed limit and one 1 nm smaller. The claim is right only if the first passes and the second fails.
- **Exact limit:** whether a distance exactly equal to the limit passes, compared with KLayout.

**Example:** if the LLM says the width limit is 90 nm, KLayout checks a 90 nm wire. It fails, so the claim is wrong.

**Result:** 450 / 450 = **100%**

**Caveat:** this covers only those three claims, not every sentence in the explanation. In layout `s08`, the LLM names the right rule and limit but wrongly explains that touching boxes have a 0 nm gap. That mistake is caught by the pass/fail prediction, not by this metric.

### Measurement accuracy

**Question:** when a layout fails, does the LLM find the right distance?

**Calculation:** answers within 1 nm of KLayout ÷ answers for failing layouts that have a distance to measure. Layouts with a via outside the metal are left out, because they have no such distance.

**Example:** two 40 nm boxes touch and form one 80 nm wire. The right answer is 80. Answering 40 is wrong, even though "fail" is right.

**Result:** 202 / 210 = **96.2%**

This catches answers that are right for the wrong reason.

### Consistency

**Question:** does the LLM give the same answer when asked exactly the same thing again?

**Calculation:** every layout and wording is asked 5 times. Take the share of those 5 runs that gave the most common pass/fail answer, then average it over all 90 layout and wording pairs.

**Example:** fail, fail, fail, fail, pass → 4 of 5 agree → 80%.

**Result:** **99.3%**. In 87 of the 90 pairs, all 5 runs agreed. In the other 3, 4 of 5 did.

Consistent doesn't mean correct: being wrong the same way 5 times scores 100%.

### Robustness

**Question:** does the LLM's answer stay the same when the rule is worded differently?

**Calculation:** for each layout, take the most common pass/fail answer for each of the 3 wordings. The layout is robust if all 3 are the same. The score is robust layouts ÷ 30.

**Example:** fail for the code, fail for the first English wording, pass for the second → not robust.

**Result:** 30 / 30 = **100%**

**Caveat:** robust doesn't mean correct either. `s08` counts as robust because its usual answer is wrong in all three wordings. The metric also looks only at the usual pass/fail answer, so it hides smaller effects: wording 3 produced 11 of the 23 answers with a mistake, against 5 for wording 1 and 7 for wording 2.

## What went wrong

Every answer with a wrong prediction, claim or measurement gets one root cause:

| Root cause | Answers | Layouts |
| --- | --- | --- |
| Didn't merge touching boxes | 20 | `s08` (14), `w07` (3), `s09` (2), `w06` (1) |
| Missed a gap inside one shape | 1 | `s09` |
| Wrong geometry | 1 | `e04` |
| Left out the measurement | 1 | `e05` |

**`s08`, spacing, wrong in 14 of 15 answers.** Two metal boxes share an edge. KLayout merges them into one shape, so there is no gap and the layout passes. The LLM: *"The two boxes touch at x = 200 nm, so their spacing is 0 nm and violates the rule."*

**`w07`, width, wrong measurement in 3 of 15 answers.** Two touching 40 nm boxes form one 80 nm wire. The LLM: *"Both metal1 boxes are 40 nm wide, so the layout violates the rule."* It predicts "fail" correctly, but measures the wrong thing.

**`s09`, spacing, wrong prediction in 1 of 15 answers.** A U-shape has an 80 nm gap between its arms. The LLM merged the boxes correctly, then decided there was *"no spacing between separate metal1 regions to check"*. The English wording is partly to blame, because it doesn't say that gaps inside one shape count.

All 23 are in `results/failures.csv`, with the LLM's explanation, the cause and the evidence. The raw answers are in `results/answers.jsonl`.

## Limits of this evaluation

- One model, tested with its default settings.
- Small layouts and invented limits, so the scores say nothing about real chip designs.
- Only 30 layouts. One difficult layout (`s08`) accounts for 14 of the 16 wrong predictions.
- The explanation text isn't scored automatically, only its three claims.
- The root causes were drafted with an AI assistant from the LLM's explanations. They don't affect any of the scores.

## Setup

1. Install the [KLayout desktop app](https://www.klayout.de) (tested with 0.30.14). The Python package alone can't run `.drc` files.
2. Install the Python packages (tested with Python 3.10):

   ```
   python -m pip install -r requirements.txt
   ```

3. Create a `.env` file. Git ignores it, so the key stays private.

   ```
   KLAYOUT_APP=<path to klayout_app.exe>
   LLM_API_KEY=<your OpenAI API key>
   LLM_MODEL=<the OpenAI model to test>
   ```

## Usage

| Command | What it does |
| --- | --- |
| `python -m pytest` | Runs the 61 tests. They need KLayout but make no API calls |
| `python run_eval.py` | Shows an example prompt for each wording. No API calls |
| `python run_eval.py --trial` | Asks 30 questions: every layout once, with the rule code |
| `python run_eval.py --full` | Asks all 450 questions |
| `python report.py` | Prints the metrics and updates `results/failures.csv` |

The trial and the full run use paid API calls. Answers that are already saved are not asked for again.

### Use it from Claude Code

`server.py` is an MCP server, so Claude Code can run checks itself:

| Tool | What it does |
| --- | --- |
| `run_drc` | Runs a rule on any layout and returns pass or fail |
| `list_violations` | Shows what went wrong in that run, and where |

```
claude mcp add drc-eval -- <path to python> <path to server.py>
```

Then ask: *"Use drc-eval to check the width rule on the metal1 box [0, 0, 99, 1000], then list the violations."* It fails, with 99 nm measured.

This is a separate developer tool. The LLM being tested can't use it.

## Files

| File | Purpose |
| --- | --- |
| `rules.drc` | The rules, and the source of truth |
| `checker.py` | Runs `rules.drc` in KLayout and reads back the violations |
| `layouts.py` | The 30 layouts |
| `prompts.py` | The three wordings and the answer format |
| `run_eval.py` | Asks the LLM and saves its answers |
| `explain.py` | Checks the claims in the explanations |
| `report.py` | Calculates the metrics and lists the failures |
| `server.py` | The MCP server |
| `export_layouts.py` | Saves the layouts as a file the KLayout app can open |
