# DRC-Eval

DRC-Eval catches wrong LLM explanations of chip design rules. It gives an LLM a rule and a layout, asks it to explain the rule and predict whether the layout passes, then checks the answer with [KLayout](https://www.klayout.de)'s DRC (design rule check) engine, not with another LLM.

**`rules.drc` is the source of truth.** KLayout runs this file to get the correct answer for every layout, and the LLM is tested on the same rules. Tests 3 and 4 work the same way, with their own rule files. No rule or limit is rewritten in Python, and no LLM scores anything.

## Contents

- [Results at a glance](#results-at-a-glance)
- [Where to find everything](#where-to-find-everything): the files and folders
- [How it works](#how-it-works): the rules, layouts and questions
- [The metrics](#the-metrics): what each score means
- The tests
  - [Test 1: one rule at a time](#test-1-one-rule-at-a-time)
  - [Test 2: all three rules at once](#test-2-all-three-rules-at-once)
  - [Test 3: real SkyWater rules](#test-3-real-skywater-rules)
  - [Test 4: finished chip parts](#test-4-finished-chip-parts)
- [Limits of this evaluation](#limits-of-this-evaluation)
- [Setup](#setup)
- [Usage](#usage)
- [Credits](#credits)

## Results at a glance

Four tests of the same model, `gpt-6-luna`, all run on 25 December 2026. KLayout gives the correct answers in all of them.

| Test | Rules in each question | Layouts | Questions | What counts as right | Right |
| --- | --- | --- | --- | --- | --- |
| [1. One rule at a time](#test-1-one-rule-at-a-time) | 1 invented rule | 30 tiny ones | 450 | Pass or fail for that rule | **96.4%** |
| [2. All three rules at once](#test-2-all-three-rules-at-once) | 3 invented rules | The same 30 | 450 | Pass or fail for all 3 rules | **88.0%** |
| [3. Real SkyWater rules](#test-3-real-skywater-rules) | 50 real rules | 120 small ones, 1 to 5 shapes | 240 | Pass or fail for the rule the layout was made for | **97.1%** |
| | | | | Pass or fail for all 50 rules | **94.2%** |
| [4. Finished chip parts](#test-4-finished-chip-parts) | 261 real rules | 162 finished chip parts, 11 to 11,981 shapes | 162 | The exact list of broken rules | **23.5%** |

**What the tests show together:**

- **It knows the rules.** In tests 1 and 3, it got the facts about the rule right every time but once.
- **It misreads some shapes.** In tests 1 to 3, a repeated mistake is treating touching or overlapping boxes as separate shapes, while KLayout merges them into one.
- **Code works better than English.** This is clearest in test 2: 99.3% with the code, and 86.0% and 78.7% with the two English wordings.
- **It did badly on finished chip parts.** In test 4, it mostly reported problems that aren't there.

The scores can't be ranked against each other, because the rules, layouts and scoring differ between the tests.

## Where to find everything

| Folder | What is in it |
| --- | --- |
| `core/` | What the tests share: the invented rules (`rules.drc`), the 30 layouts, the question wordings, the KLayout checker and the scoring of explanations. Also the server for Claude Code |
| `invented_rules/` | The scripts that run and score tests 1 and 2 |
| `skywater/` | The scripts for test 3 (`rule2drc.py`) and test 4 (`sky130.py`), and test 3's rules and layouts |
| `playground/` | A script to check your own layouts against your own rules, with example files to change |
| `results/` | One folder per test, with every raw answer in `answers.jsonl`. Tests 1 to 3 also have the wrong answers in `failures.csv` |
| `tests/` | Automated tests of the code. These are not the four LLM tests |
| `licenses/` | The license of the Rule2DRC data |

## How it works

```
                 +--> KLayout runs rules.drc --> correct answer --+
rule + layout ---+                                                +--> compare --> metrics, root causes
                 +--> LLM explains and predicts (no tools) -------+
```

1. **The LLM** gets the rule and the layout's box coordinates as text. It has no tools, and never sees the layout's ID or the correct answer. `run_eval.py` saves what it answers.
2. **KLayout** gets the same boxes as a drawing and runs `rules.drc` on it. It returns a list of violations, each marking the two edges that are too close, or a via outside the metal. If nothing breaks the rule, the list is empty.
3. **`checker.py`** turns that list into the correct answer. An empty list means pass, anything else means fail. The correct distance is the distance between the two marked edges, or the smallest one if there are several violations.
4. **`explain.py`** checks the LLM's explanation of the rule, by running `rules.drc` on small test layouts.
5. **`report.py`** compares the LLM's answers with KLayout's and calculates the metrics.

This is how tests 1 and 2 run. Tests 3 and 4 use the same idea with their own rule files and scripts (`rule2drc.py` and `sky130.py` in `skywater/`).

In tests 1 and 3, the LLM's answer has these fields for each rule. Test 2 asks for one explanation of all three rules, and for each rule every other field except `rule_type`. Test 4 only asked for a list of broken rules, with a sentence for each.

| Field | What the LLM fills in | How it is used |
| --- | --- | --- |
| `explanation` | What the rule requires, in a sentence or two | Read to find the cause of a mistake, not graded |
| `rule_type` | Width, spacing or enclosure | Explanation accuracy |
| `limit_nm` | The rule's limit | Explanation accuracy |
| `exact_limit_passes` | Whether a distance exactly at the limit passes | Explanation accuracy |
| `passes` | Whether the layout passes the rule | Prediction accuracy, consistency, robustness |
| `measured_nm` | The smallest distance that breaks the rule. Empty if the layout passes or a via is not fully covered by metal | Measurement accuracy |

### The rules

Tests 1 and 2 use three rules:

| Rule | Meaning | Limit |
| --- | --- | --- |
| Width | How thin a piece of metal may be | 100 nm |
| Spacing | How close two pieces of metal may be | 100 nm |
| Enclosure | How much metal must surround a via (a connection between layers) | 50 nm |

The limits are invented for this project. They don't come from a real factory. [Test 3](#test-3-real-skywater-rules) and [test 4](#test-4-finished-chip-parts) use real ones.

### The layouts

Tests 1 and 2 use the same 30 small layouts. In test 1, each is tested against one rule, 10 per rule. KLayout passes 14 and fails 16. They cover distances exactly at the limit and 1 nm below it, touching boxes, L-shapes, diagonal gaps, a gap inside a U-shape, and vias that are partly or fully outside the metal.

### The questions

Tests 1 and 2 each ask 30 layouts × 3 wordings × 5 runs = **450 questions**.

The three wordings say the same thing in different ways. For the width rule:

| Wording | What the LLM reads |
| --- | --- |
| 1. Code | `metal1.width(0.1.um).output("M1.W.1")` |
| 2. English | The minimum width of metal1 is 100 nm. |
| 3. English | Report any metal1 that is narrower than 100 nm. |

No wording gives hints such as "touching boxes merge".

## The metrics

The examples here come from test 1. Each test has its own results section, which says so if a metric is counted differently.

### Explanation accuracy

**Question:** does the LLM explain the rule correctly?

KLayout can't check a sentence, so the LLM also has to put its explanation into three facts that can be checked. For the width rule:

| Fact | Right answer | How it is checked |
| --- | --- | --- |
| What does the rule measure? | Width | It must match the rule in the question |
| What is the limit? | 100 nm | KLayout runs the rule on a wire exactly as wide as the LLM's limit, which must pass, and on one 1 nm thinner, which must fail |
| Does a distance exactly at the limit pass? | Yes | KLayout runs the rule on a wire exactly 100 nm wide |

**Example:** if the LLM says the limit is 90 nm, KLayout checks a 90 nm wire. It fails, so the explanation is wrong.

**Calculation:** answers with all three facts right ÷ all answers.

In test 1, the LLM got no fact wrong, so the check itself was tested with facts that are wrong on purpose. `tests/test_explain.py` has 8 of them, such as a limit of 99 nm instead of 100, and all 8 are caught.

This score is only about the **rule**. An answer can explain the rule correctly and still be wrong about the **layout**. KLayout caught that in 22 answers in test 1: see [what it got wrong](#what-it-got-wrong).

### Prediction accuracy

**Question:** how often is the LLM's pass/fail answer right?

**Calculation:** answers where pass/fail matches KLayout ÷ all answers.

**Example:** a wire is 99 nm wide and the limit is 100 nm. KLayout says fail. If the LLM says fail, the answer is correct.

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

**Calculation:** answers with the right distance (at most 1 nm off) ÷ all answers about layouts that have a distance to find.

### Consistency

**Question:** does the LLM give the same answer when asked exactly the same thing again?

**Calculation:** every layout and wording is asked 5 times. Take the share of those 5 runs that gave the most common pass/fail answer, then average it over all 90 layout and wording pairs.

**Example:** fail, fail, fail, fail, pass → 4 of 5 agree → 80%.

Consistent doesn't mean correct: being wrong the same way 5 times scores 100%.

### Robustness

**Question:** does the LLM's *usual* answer stay the same when the rule is worded differently?

The usual answer is the most common pass/fail answer in the 5 runs of one wording. Single answers can change by chance even when the wording doesn't, so one odd answer is not blamed on the wording.

**Calculation:** a layout is robust if its usual answer is the same for all 3 wordings. The score is robust layouts ÷ 30.

Robust doesn't mean correct: a layout with the same wrong usual answer in all three wordings is still robust. Robustness also ignores the measured distance.

## Test 1: one rule at a time

### What was asked

450 answers. **Each layout is tested against one rule only:** 10 layouts for width, 10 for spacing and 10 for enclosure.

### Results

| Metric | What it asks | Result |
| --- | --- | --- |
| Explanation accuracy | Does the LLM explain the rule correctly? | **100%** (450 / 450) |
| Prediction accuracy | Is its pass or fail right? | **96.4%** (434 / 450) |
| Measurement accuracy | Does it find the right distance? | 96.2% (202 / 210) |
| Consistency | Same question again: same answer? | 99.3% |
| Robustness | Same rule in other words: same answer? | 100% (30 / 30) |

**The LLM knows the rules, but misreads some layouts.** It explained every rule correctly, yet KLayout caught 22 answers with a wrong explanation of the layout. 20 of them share one root cause: the LLM treats touching or overlapping boxes as separate shapes, while KLayout merges them into one.

**Prediction accuracy, split up:**

| Split | Accuracy |
| --- | --- |
| Layouts that pass | 92.9% (195 / 210) |
| Layouts that fail | 99.6% (239 / 240) |
| Wording 1 (code) | 97.3% (146 / 150) |
| Wording 2 (English) | 96.0% (144 / 150) |
| Wording 3 (English) | 96.0% (144 / 150) |

The split matters because one number can mislead: always answering "fail" would already score 53%. Here, nearly all the wrong predictions are false alarms, where the LLM fails a layout that is fine.

**Measurement accuracy** covers 14 of the 30 layouts, asked 15 times each: 14 × 15 = 210 answers. The other 16 are left out because KLayout gives no distance for them: 14 pass, so its list is empty, and in 2 the problem is a via outside the metal.

**Consistency:** in 87 of the 90 layout and wording pairs, all 5 runs agreed. In the other 3, 4 of 5 did.

**Robustness:** 100% doesn't mean that every answer was the same. In 3 of the 30 layouts, one answer was different, but the other 4 runs of that wording outvoted it:

| Layout | Correct answer | Wording 1 (code) | Wording 2 (English) | Wording 3 (English) | Usual answers |
| --- | --- | --- | --- | --- | --- |
| `s08` | Pass | 4 fail, 1 pass | 5 fail | 5 fail | Fail, fail, fail |
| `s09` | Fail | 5 fail | 4 fail, 1 pass | 5 fail | Fail, fail, fail |
| `w06` | Pass | 5 pass | 5 pass | 4 pass, 1 fail | Pass, pass, pass |

- **Correct answer:** KLayout's result.
- **Wording 1, 2 and 3:** the LLM's 5 answers to that wording.
- **Usual answers:** the most common answer for each wording. All three are the same in every row, so all three layouts are robust.

Prediction accuracy counts every single answer. That is why it differs between the wordings (97.3%, 96.0% and 96.0%) while robustness is 100%.

`s08` is robust, but its usual answer is wrong in all three wordings. Robustness also ignores the measured distance: counting those mistakes too, wording 3 produced 11 of the 23 answers with a mistake, against 5 for wording 1 and 7 for wording 2.

### What it got wrong

Every answer with a wrong prediction or measurement gets one root cause:

| Root cause | Answers | Layouts |
| --- | --- | --- |
| Didn't merge touching boxes | 20 | `s08` (14), `w07` (3), `s09` (2), `w06` (1) |
| Missed a gap inside one shape | 1 | `s09` |
| Wrong geometry | 1 | `e04` |
| Left out the measurement | 1 | `e05` |

In 22 of these 23 answers, the LLM's explanation is wrong about the layout. The exception is `e05`: its explanation is right, but it left out the distance. Three examples:

**`s08`, spacing, wrong in 14 of 15 answers.** Two metal boxes share an edge. KLayout merges them into one shape, so there is no gap and the layout passes. The LLM: *"The two boxes touch at x = 200 nm, so their spacing is 0 nm and violates the rule."*

**`w07`, width, wrong measurement in 3 of 15 answers.** Two touching 40 nm boxes form one 80 nm wire. The LLM: *"Both metal1 boxes are 40 nm wide, so the layout violates the rule."* It predicts "fail" correctly, but measures the wrong thing.

**`s09`, spacing, wrong prediction in 1 of 15 answers.** A U-shape has an 80 nm gap between its arms. The LLM merged the boxes correctly, then decided there was *"no spacing between separate metal1 regions to check"*. The English wording is partly to blame, because it doesn't say that gaps inside one shape count.

All 23 are in `results/test1_one_rule/failures.csv`, with the LLM's explanation, the cause and the evidence. The raw answers are in `results/test1_one_rule/answers.jsonl`.

## Test 2: all three rules at once

### What was asked

In test 1, each question had **one** rule. Here, each question has **all three** rules and one layout, and the LLM gives a pass/fail answer for each rule. The model, layouts, wordings and number of runs are the same: 30 layouts × 3 wordings × 5 runs = 450 questions, collected on 25 December 2026.

A layout counts as right only if the LLM's answers for width, spacing and enclosure **all** match KLayout. One wrong answer makes it wrong.

### Results

| Wording | Layouts asked about | Layouts right | Share |
| --- | --- | --- | --- |
| 1. Code | 150 | 149 | 99.3% |
| 2. English | 150 | 129 | 86.0% |
| 3. English | 150 | 118 | 78.7% |
| Total | 450 | 396 | **88.0%** |

- **Wording:** how the three rules were written in the question.
- **Layouts asked about:** the 30 layouts, 5 times each.
- **Layouts right:** how many of those times all three answers were right.
- **Share:** layouts right ÷ layouts asked about.

**The wording matters here:** the LLM does much better with the code than with plain English.

**Robustness drops to 80% (24 / 30)**, from 100% in test 1.

**Compared with one rule at a time:** the LLM was also asked about each rule in a separate question, for the same layouts, wordings and runs. With the three answers put together, 84.2% (379 / 450) of the layouts were right. The difference comes mostly from six layouts with touching boxes, so it doesn't show that asking together is better in general.

### What it got wrong

20 of the 30 layouts were right all 15 times. The other 10 were wrong at least once.

The usual answer changes with the wording for 6 layouts: `w06`, `w07`, `w08`, `w09`, `s08` and `e10`. All 6 have touching boxes. With the code, the usual answer is right for all of them. With one or both English wordings it is wrong, because the LLM reports a 0 nm gap between boxes that touch.

## Test 3: real SkyWater rules

### What was asked

Tests 1 and 2 use three invented rules. This one uses 50 real ones, from the public [SkyWater 130](https://github.com/google/skywater-pdk) chip process. The rules and layouts come from [Rule2DRC](https://huggingface.co/datasets/jusjinuk/Rule2DRC), a public dataset that gives every rule as KLayout code and in English, with small layouts that pass or break it.

| | What was used |
| --- | --- |
| Rules | 50: 25 easy and 25 complex, from 5 areas of the chip |
| Layouts | 120, with 1 to 5 shapes each. Each is made for one of the rules: 60 pass it and 60 break it |
| Wordings | 2: the KLayout code and the dataset's English |
| Runs | 1 |
| Questions | 120 layouts × 2 wordings = **240** |

- **Easy** rules measure the drawn shapes directly, such as "the minimum width of MET5 is 1.6 µm".
- **Complex** rules first pick out or build the shapes to measure, such as "via2 that touches met2, except inside areaid:mt".

**Every question has all 50 rules** and one layout. For each rule, the LLM explains it and predicts pass or fail, with the same fields as in test 1. A script picked the rules and layouts before the LLM was asked anything. KLayout runs the same code that the LLM reads, and its results agree with the dataset's own pass/fail labels for all 120 layouts. KLayout confirmed the limit of all 50 rules: a layout exactly at the limit passes, and one 1 nm below it fails.

### Results

240 answers from `gpt-6-luna`, collected on 25 December 2026:

| Metric | What it asks | Result |
| --- | --- | --- |
| Explanation accuracy | Are the three facts about each rule right? | **100.0%** (11,999 / 12,000) |
| Prediction accuracy | Is pass or fail right for the rule the layout was made for? | **97.1%** (233 / 240) |
| All 50 rules right | Is pass or fail right for every rule in the question? | **94.2%** (226 / 240) |
| Measurement accuracy | Does it find the right distance when a rule is broken? | 95.4% (103 / 108) |
| Robustness | Is the prediction equally right or wrong in both wordings? | 95.8% (115 / 120) |

**Why prediction accuracy counts only one rule per layout:** most of the 50 rules are about layers that the layout doesn't have, so they pass easily. For the rule a layout was made for, half the layouts pass and half fail, so always answering "pass" would score only 50%.

**All 50 rules right** is the stricter score: one wrong prediction makes the whole answer wrong. Always answering "pass" would score 46.7% here, because 56 of the 120 layouts break none of the 50 rules.

Prediction accuracy, split up:

| Split | Accuracy |
| --- | --- |
| Easy rules | **100%** (112 / 112) |
| Complex rules | **94.5%** (121 / 128) |
| Layouts that pass | 97.5% (117 / 120) |
| Layouts that break the rule | 96.7% (116 / 120) |
| Code | 98.3% (118 / 120) |
| English | 95.8% (115 / 120) |

### What it got wrong

15 of the 12,000 predictions are wrong, in 14 of the 240 answers. 11 are false alarms and 4 are missed problems.

- **Overlapping shapes, again:** 4 of the false alarms are about two overlapping metal boxes. KLayout merges them into one shape, so there is no gap to check. The LLM reported a spacing problem, but only with the English wording. This is the same weakness as in the first two tests.
- **Off by 2 nm:** one via has 38 nm of diffusion around it and needs 40. The LLM said it has at least 40 on every side.
- **Unclear English:** 2 of the 4 missed problems are for one rule, "Spacing between NWELL and DNW that is not interacting with NWELL". The sentence doesn't make clear which of the two layers to skip. With the code, the LLM got the same two layouts right. They still count as wrong.

All the wrong answers are in `results/test3_skywater_rules/failures.csv`. The raw answers are in `results/test3_skywater_rules/answers.jsonl`.

## Test 4: finished chip parts

### What was asked

This test ran before test 3. It used 162 finished chip parts with 11 to 11,981 shapes each, and all 261 rules of a community rule file for the same SkyWater process. The LLM had to list every broken rule.

### Results

| Metric | What it asks | Result |
| --- | --- | --- |
| Explanation accuracy | When the explanation quotes a length for a rule, does it give the rule's limit? | **100%** (294 / 294) |
| Prediction accuracy | Is the list of broken rules exactly right? | **23.5%** (38 / 162) |
| Measurement accuracy | When a rule is really broken and the explanation gives a distance, is it the right one? | **64.9%** (24 / 37) |

This test had no separate fields for the limit and the distance, so a script reads both from the sentences that name a rule. The distance must be the worst one KLayout finds for that rule, within 1 nm. The sentences also give 161 distances for rules that aren't broken. Those count as wrong predictions, not wrong measurements.

**Size matters:** in a smaller version with 30 simple rules, the LLM got 90.7% of the smallest layouts right and 35.2% of the largest.

### What it got wrong

It got the exact list for only 38 of the 162 layouts. Mostly, it reported problems that aren't there.

### Compared with test 3

**The two results can't be compared directly.** Test 4 asked "which rules does this layout break?". Test 3 asks "for each rule, does this layout pass, and why?":

| | Test 4 | Test 3 |
| --- | --- | --- |
| The LLM reads | 1 layout and 261 rules (30 in two smaller versions), as code | 1 layout and 50 rules, as code or in English |
| Kinds of rules | Everything in the rule file, including minimum area and grid checks | Only width, spacing and enclosure |
| The LLM returns | One list of broken rule names, with a sentence for each | An answer for every rule: the explanation, its three facts, pass or fail, and the distance |
| KLayout returns | The names of the broken rules | Pass or fail for every rule, and the distance if there is one to measure |
| What is compared | Whether the two lists are identical | Pass or fail, the distance, and the facts about the rule |

The layouts are also much smaller in test 3, so its higher score doesn't mean the LLM got better.

## Limits of this evaluation

**All tests**

- One model, tested with its default settings.

**Tests 1 and 2**

- They use small layouts and invented limits, so their scores say nothing about real chip designs.
- There are only 30 layouts, and none of them breaks more than one rule, so these tests don't show whether the LLM can find several problems at once. In test 1, one difficult layout (`s08`) accounts for 14 of the 16 wrong predictions.

**Tests 1 and 3**

- Explanation accuracy grades only the three facts about the rule, not the whole text. A wrong sentence can slip through when the result is right. One was found by reading: for `e05`, an answer says the via has 0 nm of metal at the bottom, when it has 100 nm.

**Test 3**

- The layouts have only 1 to 5 shapes. The score says nothing about full-size chip designs.
- Each question was asked once, so consistency wasn't measured, and small differences between the splits may be luck.
- The 50 rules are not a random sample of the process: rules with several limits, and two whose English and code disagree, were left out.
- The dataset is public, so the LLM may have seen it during training.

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

4. Only for test 4: download the rules and layouts. They belong to others, so they are not in this repository.
   - `sky130A_mr.drc` goes in `skywater/`. Its exact download link is in `.gitignore`.
   - The `.gds` files go in `skywater/layouts/<library>/`, without subfolders, for the libraries [`sky130_fd_sc_hd`](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd), [`sky130_fd_sc_hvl`](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hvl) and [`sky130_fd_pr`](https://github.com/google/skywater-pdk-libs-sky130_fd_pr).
   - `test_violators.gds` from [open_pdks](https://github.com/fossi-foundation/open-pdks/tree/main/sky130/klayout) goes in `skywater/layouts/open_pdks/`.

## Usage

Run every command from the project folder.

| Command | What it does |
| --- | --- |
| `python -m pytest` | Runs the 113 tests in `tests/`. They need KLayout but make no API calls. The 9 for test 4 are skipped without `sky130A_mr.drc` |
| `python invented_rules/run_eval.py` | Shows an example prompt for each wording. No API calls |
| `python invented_rules/run_eval.py --trial` | Asks 30 questions: every layout once, with the rule code |
| `python invented_rules/run_eval.py --full` | Asks all 450 questions |
| `python invented_rules/run_eval.py --full --all-rules` | Asks the 450 questions with all three rules in each |
| `python invented_rules/run_eval.py --full --other-rules` | Asks about the other two rules for each layout, one per question (900 questions). Together with the first 450, they give the one-rule-at-a-time result |
| `python invented_rules/report.py` | Prints the metrics and updates `results/test1_one_rule/failures.csv` |
| `python invented_rules/report_all_rules.py` | Prints test 2's results and the one-rule-at-a-time results, and updates their lists of wrong answers in `results/test2_all_rules/` |
| `python skywater/rule2drc.py` | Test 3: shows an example question in both wordings. No API calls |
| `python skywater/rule2drc.py --trial` | Asks 10 of its questions |
| `python skywater/rule2drc.py --full` | Asks all 240. It stops by itself at a set cost |
| `python skywater/rule2drc.py --report` | Prints its results and updates `results/test3_skywater_rules/failures.csv` |
| `python skywater/sky130.py --report` | Prints test 4's results |
| `python core/export_layouts.py` | Saves the 30 layouts of tests 1 and 2 in `layouts.gds`, to open in KLayout |
| `python playground/check.py` | Checks your own layouts against your own rules, [explained below](#check-your-own-layouts). No API calls |

Every `--trial` and `--full` uses paid API calls. Answers that are already saved are not asked for again.

### Check your own layouts

`python playground/check.py` has KLayout check every layout in one file against every rule in another:

| File | What is in it |
| --- | --- |
| `playground/my_rules.drc` | The rules, one per line, as KLayout code |
| `playground/my_layouts.json` | The layouts, as named lists of `metal1` and `via1` boxes, `[x1, y1, x2, y2]` in nm |

Both come with a few examples. Change them, or give your own files: `python playground/check.py <rules.drc> <layouts.json>`. Example output:

```
PASS  good_wire
FAIL  thin_wire
      metal width: 99 nm at (0,0;99,1000)
```

These files are only for trying things out. The four tests don't use them.

### Use it from Claude Code

`core/server.py` is an MCP server, so Claude Code can run checks itself:

| Tool | What it does |
| --- | --- |
| `run_drc` | Runs a rule on any layout and returns pass or fail |
| `list_violations` | Shows what went wrong in that run, and where |

```
claude mcp add drc-eval -- <path to python> <full path to core/server.py>
```

Then ask: *"Use drc-eval to check the width rule on the metal1 box [0, 0, 99, 1000], then list the violations."* It fails, with 99 nm measured.

This is a separate developer tool. The LLM being tested can't use it.

## Credits

`skywater/rule2drc_sample.json` contains 50 rules and 120 layouts from [Rule2DRC](https://huggingface.co/datasets/jusjinuk/Rule2DRC) by jusjinuk, under the Apache License 2.0. The license is in `licenses/Rule2DRC-LICENSE.txt`. It covers that data, not the rest of this project.

Changes made to the data by `skywater/pick_rule2drc.py`:

- Only a part of the dataset is included.
- In the rule code, comments, `source` and `report` lines and unused helper functions were removed, and the output names were replaced with `NAME`.
- The layouts were converted from GDS files to coordinates in nm.
- Each rule got extra labels, such as its area, type, limit and easy or complex.
