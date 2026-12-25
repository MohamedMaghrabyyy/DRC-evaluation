# DRC-Eval

Can an LLM apply chip design rules correctly? DRC-Eval gives an LLM a rule and a layout, asks whether the layout passes and what distance it measured, then checks both against [KLayout](https://www.klayout.de)'s DRC (design rule check) engine.

**`rules.drc` is the source of truth.** KLayout runs this file to get the correct answer for every layout, and the LLM is tested on the same rules. No rule or limit is rewritten in Python, and no LLM scores anything.

## Main result

450 answers from `gpt-6-luna`, collected on 25 December 2026:

| Metric | Result |
| --- | --- |
| Prediction accuracy | **96.4%** (434 / 450) |
| Measurement accuracy | 96.2% (202 / 210) |
| Consistency | 99.3% |
| Robustness | 100% (30 / 30), [with a caveat](#robustness) |

23 answers contain a mistake, and **20 of them share one root cause: the LLM treats touching or overlapping boxes as separate shapes, while KLayout merges them into one.**

On real SkyWater 130 layouts, the same LLM does much worse. With all 261 checks of a real rule file, it got only **23.5%** of the layouts exactly right, mostly because it reported problems that aren't there. See [the SkyWater tests](#skywater-tests-real-rules-and-real-layouts).

## How it works

```
                 +--> KLayout runs rules.drc --> correct answer --+
rule + layout ---+                                                +--> compare --> metrics, root causes
                 +--> LLM predicts pass or fail (no tools) -------+
```

1. **The LLM** gets the rule and the layout's box coordinates as text. It has no tools, and never sees the layout's ID or the correct answer. `run_eval.py` saves what it answers.
2. **KLayout** gets the same boxes as a drawing and runs `rules.drc` on it. It returns a list of violations, each marking the two edges that are too close, or a via outside the metal. If nothing breaks the rule, the list is empty.
3. **`checker.py`** turns that list into the correct answer. An empty list means pass, anything else means fail. The correct distance is the distance between the two marked edges, or the smallest one if there are several violations.
4. **`report.py`** compares the two answers and calculates the metrics.

The LLM's answer always has the same fields:

| Field | What the LLM fills in | How it is used |
| --- | --- | --- |
| `explanation` | What the rule requires, in a sentence or two | Saved, not graded |
| `rule_type` | Width, spacing or enclosure | Checked, but not a metric |
| `limit_nm` | The rule's limit | Checked, but not a metric |
| `exact_limit_passes` | Whether a distance exactly at the limit passes | Checked, but not a metric |
| `passes` | Whether the layout passes the rule | Prediction accuracy, consistency, robustness |
| `measured_nm` | The smallest distance that breaks the rule. Empty if the layout passes or a via is not fully covered by metal | Measurement accuracy |

The LLM got the three checked fields right in all 450 answers.

### The rules

| Rule | Meaning | Limit |
| --- | --- | --- |
| Width | How thin a piece of metal may be | 100 nm |
| Spacing | How close two pieces of metal may be | 100 nm |
| Enclosure | How much metal must surround a via (a connection between layers) | 50 nm |

The limits are invented for this project. They don't come from a real factory. The [SkyWater tests](#skywater-tests-real-rules-and-real-layouts) use real ones.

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

### Measurement accuracy

**Question:** when a layout breaks the rule, does the LLM also find the right distance?

A layout can fail for the right or the wrong reason, so "fail" alone is not enough. In layout `w07`, two 40 nm wide boxes touch and form one 80 nm wide wire. The limit is 100 nm:

| Answer | Pass or fail | Width | Measurement |
| --- | --- | --- | --- |
| KLayout | Fail | 80 nm | |
| LLM, most runs | Fail | 80 nm | Right |
| LLM, some runs | Fail | 40 nm | Wrong: it measured one box, not the whole wire |

- **Answer:** who gave the answer.
- **Pass or fail:** the verdict. It is right in all three rows.
- **Width:** the distance reported with the verdict.
- **Measurement:** whether that distance matches KLayout's.

KLayout's 80 nm comes from the two edges it marks, at x = 0 and x = 80. The LLM's number is what it wrote in `measured_nm`.

**Calculation:** answers with the right distance (at most 1 nm off) ÷ all answers about layouts that have a distance to find. Those are 14 of the 30 layouts, asked 15 times each: 14 × 15 = 210 answers. The other 16 are left out because KLayout gives no distance for them: 14 pass, so its list is empty, and in 2 the problem is a via outside the metal.

**Result:** 202 / 210 = **96.2%**

### Consistency

**Question:** does the LLM give the same answer when asked exactly the same thing again?

**Calculation:** every layout and wording is asked 5 times. Take the share of those 5 runs that gave the most common pass/fail answer, then average it over all 90 layout and wording pairs.

**Example:** fail, fail, fail, fail, pass → 4 of 5 agree → 80%.

**Result:** **99.3%**. In 87 of the 90 pairs, all 5 runs agreed. In the other 3, 4 of 5 did.

Consistent doesn't mean correct: being wrong the same way 5 times scores 100%.

### Robustness

**Question:** does the LLM's *usual* answer stay the same when the rule is worded differently?

The usual answer is the most common pass/fail answer in the 5 runs of one wording. Single answers can change by chance even when the wording doesn't, so one odd answer is not blamed on the wording.

**Calculation:** a layout is robust if its usual answer is the same for all 3 wordings. The score is robust layouts ÷ 30.

**Result:** 30 / 30 = **100%**

This doesn't mean that every answer was the same. In 3 of the 30 layouts, one answer was different, but the other 4 runs of that wording outvoted it:

| Layout | Correct answer | Wording 1 (code) | Wording 2 (English) | Wording 3 (English) | Usual answers |
| --- | --- | --- | --- | --- | --- |
| `s08` | Pass | 4 fail, 1 pass | 5 fail | 5 fail | Fail, fail, fail |
| `s09` | Fail | 5 fail | 4 fail, 1 pass | 5 fail | Fail, fail, fail |
| `w06` | Pass | 5 pass | 5 pass | 4 pass, 1 fail | Pass, pass, pass |

- **Correct answer:** KLayout's result.
- **Wording 1, 2 and 3:** the LLM's 5 answers to that wording.
- **Usual answers:** the most common answer for each wording. All three are the same in every row, so all three layouts are robust.

Prediction accuracy counts every single answer. That is why it differs between the wordings (97.3%, 96.0% and 96.0%) while robustness is 100%.

**Caveat:** robust doesn't mean correct. `s08` is robust, but its usual answer is wrong in all three wordings. Robustness also ignores the measured distance: counting those mistakes too, wording 3 produced 11 of the 23 answers with a mistake, against 5 for wording 1 and 7 for wording 2.

## What went wrong

Every answer with a wrong prediction or measurement gets one root cause:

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

## SkyWater tests: real rules and real layouts

The tests above use invented rules and tiny layouts. These use the public [SkyWater 130](https://github.com/google/skywater-pdk) chip process:

- **Rules:** `sky130A_mr.drc`, a KLayout rule file from the open-source community with 261 named checks. Here it is the source of truth instead of `rules.drc`. It doesn't cover the whole SkyWater rulebook.
- **Layouts:** 796 files: 795 from three SkyWater libraries, and `test_violators`, a community layout drawn with mistakes on purpose. The I/O library is not included.
- **Question:** all the rules as code and one layout as coordinates. The LLM lists every check the layout breaks. Rules are never asked one at a time.

KLayout ran all 261 checks on all 796 layouts: 715 pass everything and 81 break at least one check. Asking the LLM about all of them was too expensive, so the tests use a sample of **162 layouts**: all 81 that break something, and 81 that pass, spread evenly over the list. Each layout was asked about once per test, on 25 December 2026.

"Breaks a check" means that the layout doesn't follow the rule. A **false alarm** is a check the LLM reports as broken although it passes.

### Result with all 261 checks

| Metric | All 261 checks | Without floating metal |
| --- | --- | --- |
| **Layouts exactly right** | **23.5%** (38 / 162) | 25.3% (41 / 162) |
| Always saying "passes" | 50.0% (81 / 162) | 74.1% (120 / 162) |
| Broken checks found | 84.7% (111 / 131) | 75.9% (60 / 79) |
| False alarms | 366 | 363 |

What each column shows:

- **Metric:** *layouts exactly right* means that the LLM's list of broken checks is the same as KLayout's, with nothing missing or extra. *Always saying "passes"* is the score of a fake LLM that never reports anything, for comparison. *Broken checks found* is how many of the checks KLayout reports are also in the LLM's list. *False alarms* is a count over all 162 layouts.
- **All 261 checks:** the full result.
- **Without floating metal:** the same answers, ignoring five checks for metal that isn't connected to anything. The rule file has them off by default, and a single cell breaks them easily because it only gets connected inside a chip.

### Is it the number of rules, or their difficulty?

Two more tests used the same 162 layouts, but showed only 30 checks. KLayout confirmed that the shortened rule files give the same results as the full one.

- **Mixed 30:** the 28 checks that at least one of the 796 layouts breaks (without floating metal), plus `poly.1a` and `licon.17`, which no layout breaks but which caused many false alarms in the first test.
- **Easy 30:** minimum width, spacing and area of the five metals, and minimum width, spacing and enclosure of the vias.

| Checks counted | Checks shown | Layouts exactly right | Always "passes" | Broken checks found | False alarms |
| --- | --- | --- | --- | --- | --- |
| Mixed 30 | 261 | 36.4% (59 / 162) | 74.1% | 60 / 79 | 212 |
| Mixed 30 | 30 | 29.6% (48 / 162) | 74.1% | 74 / 79 | 264 |
| Easy 30 | 261 | 79.6% (129 / 162) | 98.1% | 18 / 18 | 37 |
| Easy 30 | 30 | 69.1% (112 / 162) | 98.1% | 18 / 18 | 89 |

What each column shows:

- **Checks counted:** the only checks that count for the score in that row.
- **Checks shown:** how many checks were in the question. The rows with 261 rescore the answers of the first test, so each pair of rows differs only in how many rules the LLM had to read.
- **Layouts exactly right:** layouts where the LLM's list matches KLayout's for the counted checks.
- **Always "passes":** the score of never reporting anything.
- **Broken checks found:** real problems the LLM reported ÷ all real problems.
- **False alarms:** checks reported as broken that pass, over all 162 layouts.

What this suggests:

- **Showing fewer rules did not raise the score.** With the mixed 30 the LLM missed fewer real problems, but false alarms went up in both tests.
- **Easier rules did,** from 29.6% to 69.1% with 30 rules shown. That is still below always saying "passes", because only 3 of the 162 layouts break an easy check.

### Does the size of the layout matter?

Yes, clearly, once the rules are easy. These are the 162 layouts of the easy 30 test (30 shown), split into three equal groups by size:

| Shapes in the layout | Layouts exactly right | Always "passes" | False alarms |
| --- | --- | --- | --- |
| 11 to 112 | 90.7% (49 / 54) | 94.4% | 7 |
| 113 to 281 | 81.5% (44 / 54) | 100% | 12 |
| 282 to 11,981 | 35.2% (19 / 54) | 100% | 70 |

What each column shows:

- **Shapes in the layout:** how many shapes the question listed, over all layers.
- **Layouts exactly right**, **Always "passes"** and **False alarms:** as above, for the 54 layouts in that group.

For comparison, the layouts in the first three tests have 1 to 3 shapes. With the harder checks there is no such clear pattern: the middle group did worst.

### Limits of the SkyWater tests

- One run per question, so small differences may be luck.
- Half the sample breaks something, against about 10% of all 796 layouts, so the scores don't carry over to the full set.
- 16 of the 18 real problems in the easy 30 test are in `test_violators`, so "18 / 18" says little.
- The false alarm for `791_m1.4` on `test_violators` in the easy 30 test is debatable: the contact is outside the metal, which KLayout reports under `m1.4`, a check that question didn't show.
- The scores can't be compared directly with the first three tests: the rules, the layouts and the form of the answer all differ.

## Limits of this evaluation

- One model, tested with its default settings.
- The first three tests use small layouts and invented limits, so their scores say nothing about real chip designs.
- Only 30 layouts in the first three tests. In the first test, one difficult layout (`s08`) accounts for 14 of the 16 wrong predictions.
- The LLM's written explanations are not graded, so a right answer can still come with a wrong explanation.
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

4. Only for the SkyWater tests: download the rules and layouts. They belong to others, so they are not in this repository.
   - `sky130A_mr.drc` goes in the project folder. Its exact download link is in `.gitignore`.
   - The `.gds` files go in `skywater/<library>/`, without subfolders, for the libraries [`sky130_fd_sc_hd`](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd), [`sky130_fd_sc_hvl`](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hvl) and [`sky130_fd_pr`](https://github.com/google/skywater-pdk-libs-sky130_fd_pr).
   - `test_violators.gds` from [open_pdks](https://github.com/fossi-foundation/open-pdks/tree/main/sky130/klayout) goes in `skywater/open_pdks/`.

## Usage

| Command | What it does |
| --- | --- |
| `python -m pytest` | Runs the 77 tests. They need KLayout but make no API calls. The 7 SkyWater tests are skipped without `sky130A_mr.drc` |
| `python run_eval.py` | Shows an example prompt for each wording. No API calls |
| `python run_eval.py --trial` | Asks 30 questions: every layout once, with the rule code |
| `python run_eval.py --full` | Asks all 450 questions |
| `python run_eval.py --full --all-rules` | Asks the 450 questions with all three rules in each |
| `python run_eval.py --full --other-rules` | Asks the 900 questions of the third test |
| `python report.py` | Prints the metrics and updates `results/failures.csv` |
| `python report_all_rules.py` | Prints the second and third tests' results and updates their lists of wrong answers in `results/` |
| `python sky130.py --sample --version code` | Asks the 162 SkyWater questions with all 261 checks |
| `python sky130.py --sample --version code30` | The same with the mixed 30 checks (`easy30` for the easy ones) |
| `python sky130.py --report` | Prints the SkyWater results |

The trial, the full runs and the SkyWater samples use paid API calls. Answers that are already saved are not asked for again.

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
