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

## Second test: all three rules at once

The main result above comes from questions about **one** rule: width layouts were only asked about width, and so on. In this test, every question shows **all three** rules with one layout, and the LLM gives a pass/fail answer for each rule. KLayout also checks every layout against all three. The model, layouts, wordings and number of runs are the same: 30 × 3 × 5 = 450 questions, collected on 25 December 2026.

**The LLM got all three rules right in 88.0% of its answers (396 / 450).**

### Results by wording

| Wording | All three right | Share |
| --- | --- | --- |
| 1. Code | 149 / 150 | 99.3% |
| 2. English | 129 / 150 | 86.0% |
| 3. English | 118 / 150 | 78.7% |
| Total | 396 / 450 | **88.0%** |

What each column shows:

- **Wording:** how the three rules were written in the question.
- **All three right:** answers where width, spacing and enclosure all match KLayout ÷ all answers with that wording. One wrong rule makes the whole answer wrong.
- **Share:** the same result as a percentage.

### Results by rule

Each answer has three verdicts, one per rule, so there are 450 × 3 = 1350 verdicts.

| Rule | Correct verdicts | Share |
| --- | --- | --- |
| Width | 443 / 450 | 98.4% |
| Spacing | 400 / 450 | 88.9% |
| Enclosure | 447 / 450 | 99.3% |
| Total | 1290 / 1350 | 95.6% |

What each column shows:

- **Rule:** the rule the verdict is about.
- **Correct verdicts:** pass/fail verdicts that match KLayout ÷ all verdicts about that rule.
- **Share:** the same result as a percentage. The total is higher than 88.0% because an answer with one wrong rule still has two correct verdicts here.

Of the 60 wrong verdicts, 55 are false alarms (the rule passes, the LLM says it is broken) and 5 are missed problems (the rule is broken, the LLM says it passes).

### Which layouts went wrong

54 answers have at least one wrong verdict:

| Layout | Wrong answers | What the LLM got wrong |
| --- | --- | --- |
| `s08` | 10 / 15 | False spacing alarm |
| `e10` | 9 / 15 | False spacing alarm |
| `w07` | 9 / 15 | False spacing alarm |
| `w06` | 7 / 15 | False width alarm, 6 of them with a false spacing alarm too |
| `w08` | 7 / 15 | False spacing alarm |
| `w09` | 7 / 15 | False spacing alarm |
| `s09` | 2 / 15 | Missed the 80 nm gap |
| `e03`, `e05`, `e09` | 1 / 15 each | Missed the enclosure problem |

What each column shows:

- **Layout:** the layout's ID in `layouts.py`. The LLM never sees it.
- **Wrong answers:** answers with at least one wrong verdict ÷ the 15 answers about that layout (3 wordings × 5 runs).
- **What the LLM got wrong:** which verdicts differ from KLayout.

All the false alarms are on layouts with touching boxes, the same weak spot as in the first test. The answers are listed in `results/failures_all_rules.csv`, without root causes yet.

### Compared with the first test

The first test asked about only one rule per layout, so only that rule can be compared:

| Metric | One rule asked | All rules asked |
| --- | --- | --- |
| Prediction accuracy | 96.4% (434 / 450) | 95.1% (428 / 450) |
| Explanation accuracy | 100% (450 / 450) | 100% (450 / 450) |
| Measurement accuracy | 96.2% (202 / 210) | 92.4% (194 / 210) |
| Consistency | 99.3% | 98.4% |
| Robustness | 100% (30 / 30) | 93.3% (28 / 30) |

What each column shows:

- **Metric:** calculated as explained in [The metrics](#the-metrics).
- **One rule asked:** the first test, where the question had one rule.
- **All rules asked:** this test, counting only the answer about the rule the first test asked about on that layout.

This table can't compare the other two rules, because the first test never asked about them. The third test does.

## Third test: one rule at a time, on every layout

Does asking about all the rules together make it harder? To find out, the LLM was also asked the questions the first test left out: the other two rules for each layout, one per question. That is 30 layouts × 2 rules × 3 wordings × 5 runs = 900 more questions, collected on 25 December 2026.

With the first test's 450 answers, every layout now has a separate answer for every rule. The three answers with the same layout, wording and run number are put together into one set, which gives 450 sets. A set is right only if all three answers are right, the same as in the second test.

**Asking about the rules together was not harder: 88.0% together, against 84.2% one at a time.**

| Metric | One at a time | All in one question |
| --- | --- | --- |
| **All three rules right** | **84.2%** (379 / 450) | **88.0%** (396 / 450) |
| Wording 1 (code) | 93.3% (140 / 150) | 99.3% (149 / 150) |
| Wording 2 (English) | 79.3% (119 / 150) | 86.0% (129 / 150) |
| Wording 3 (English) | 80.0% (120 / 150) | 78.7% (118 / 150) |
| Correct verdicts | 94.7% (1278 / 1350) | 95.6% (1290 / 1350) |
| Width | 99.8% (449 / 450) | 98.4% (443 / 450) |
| Spacing | 84.2% (379 / 450) | 88.9% (400 / 450) |
| Enclosure | 100% (450 / 450) | 99.3% (447 / 450) |
| False alarms | 6.4% (71 / 1110) | 5.0% (55 / 1110) |
| Missed problems | 0.4% (1 / 240) | 2.1% (5 / 240) |

What each column shows:

- **Metric:** what is counted. The three wording rows are the share of sets or answers with all three rules right. The width, spacing and enclosure rows are the share of correct verdicts about that rule. False alarms are counted among the 1110 verdicts where the rule passes, and missed problems among the 240 where it is broken.
- **One at a time:** three separate questions, with their answers put together afterwards.
- **All in one question:** the second test, where one answer covers all three rules.

**Touching boxes cause most of the mistakes either way:** 70 of the 71 wrong sets one at a time, and 49 of the 54 wrong answers in the second test. When asked separately, the LLM even contradicts itself. In 7 of the 15 sets for `w07`, it merges the two boxes into one 80 nm wire for the width rule, then fails the spacing rule because of a 0 nm gap between them.

**Caveat:** the difference is 17 answers out of 450, and nearly all of it comes from the same 6 layouts with touching boxes. It supports "not harder", but not "better". Also, no layout breaks more than one rule, so none of the tests show whether the LLM can find several problems at once. The wrong sets are listed in `results/failures_one_at_a_time.csv`, without root causes yet.

## Limits of this evaluation

- One model, tested with its default settings.
- Small layouts and invented limits, so the scores say nothing about real chip designs.
- Only 30 layouts. In the first test, one difficult layout (`s08`) accounts for 14 of the 16 wrong predictions.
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
| `python -m pytest` | Runs the 70 tests. They need KLayout but make no API calls |
| `python run_eval.py` | Shows an example prompt for each wording. No API calls |
| `python run_eval.py --trial` | Asks 30 questions: every layout once, with the rule code |
| `python run_eval.py --full` | Asks all 450 questions |
| `python run_eval.py --full --all-rules` | Asks the 450 questions with all three rules in each |
| `python run_eval.py --full --other-rules` | Asks the 900 questions of the third test |
| `python report.py` | Prints the metrics and updates `results/failures.csv` |
| `python report_all_rules.py` | Prints the second and third tests' results and updates their lists of wrong answers in `results/` |

The trial and the full runs use paid API calls. Answers that are already saved are not asked for again.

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
| `report_all_rules.py` | The same for the second and third tests |
| `server.py` | The MCP server |
| `export_layouts.py` | Saves the layouts as a file the KLayout app can open |
