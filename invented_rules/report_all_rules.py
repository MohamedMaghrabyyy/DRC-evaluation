"""Compares the all-rules answers with KLayout, next to the one-rule answers.

python invented_rules/report_all_rules.py      also writes the wrong answers to
results/test2_all_rules/

The first table uses only the rule each layout was made for. The second uses
every rule on every layout: all three in one question, or one question per rule
with the three answers put together afterwards.
"""
import json
import os
import sys
from functools import cache
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))  # for the shared modules

import report
from checker import OUTPUTS, check_all_rules
from explain import parse
from layouts import LAYOUTS
from prompts import WORDINGS
from run_eval import ALL_RULES_ANSWERS, load_answers

FAILURES = ALL_RULES_ANSWERS.with_name("failures.csv")
SEPARATE_FAILURES = ALL_RULES_ANSWERS.with_name("failures_one_at_a_time.csv")


def one_rule_answer(text, rule):
    """The part of an all-rules answer about one rule, in the shape of a one-rule answer."""
    try:
        answer = json.loads(text)
        return json.dumps({"explanation": answer["explanation"],
                           "claims": {**answer["claims"][rule], "rule_type": rule},
                           "prediction": answer["predictions"][rule]})
    except (ValueError, KeyError, TypeError):
        return text  # unusable, and parse() rejects it too


def target_records(records):
    """Only the answer about the rule each layout was made for."""
    rules = {layout["id"]: layout["rule"] for layout in LAYOUTS}
    return [{**record, "answer": one_rule_answer(record["answer"], rules[record["layout"]])}
            for record in records]


def put_together(own, other):
    """Join the three one-rule answers with the same layout, wording and run into one
    all-rules answer. Sets that are not complete yet are left out."""
    rules = {layout["id"]: layout["rule"] for layout in LAYOUTS}
    groups = {}
    for record in [*own, *other]:
        rule = record.get("rule") or rules[record["layout"]]
        groups.setdefault(tuple(record[name] for name in report.KEY), {})[rule] = record["answer"]
    joined = []
    for names, answers in groups.items():
        if set(answers) != set(OUTPUTS):
            continue
        parsed = {rule: parse(answers[rule]) for rule in OUTPUTS}
        text = json.dumps({
            "explanation": " | ".join(f"{rule}: {parsed[rule]['explanation']}" for rule in OUTPUTS),
            "claims": {rule: parsed[rule]["claims"] for rule in OUTPUTS},
            "predictions": {rule: parsed[rule]["prediction"] for rule in OUTPUTS},
        }) if all(parsed.values()) else "unusable answer"
        joined.append({**dict(zip(report.KEY, names)), "answer": text})
    return joined


@cache
def klayout_results():
    """KLayout's result for every rule on every layout."""
    return dict(zip((layout["id"] for layout in LAYOUTS),
                    check_all_rules([(l["metal1"], l["via1"]) for l in LAYOUTS])))


def score_all(records):
    """Add KLayout's result and the LLM's for every rule. An unusable answer is None."""
    rows = []
    for record in records:
        truth = klayout_results()[record["layout"]]
        parsed = {rule: parse(one_rule_answer(record["answer"], rule)) for rule in OUTPUTS}
        usable = all(parsed.values())
        llm = {rule: parsed[rule]["prediction"] for rule in OUTPUTS} if usable else None
        wrong = [rule for rule in OUTPUTS
                 if not usable or llm[rule]["passes"] != truth[rule]["passes"]]
        verdict = tuple(llm[rule]["passes"] for rule in OUTPUTS) if usable else None
        rows.append({**record, "truth": truth, "llm": llm, "wrong": wrong, "verdict": verdict})
    return rows


def all_metrics(rows):
    pairs = [(row["truth"][rule]["passes"], rule in row["wrong"])
             for row in rows for rule in OUTPUTS]
    result = {"All rules right": report.share(not row["wrong"] for row in rows)}
    for wording in WORDINGS:
        result[f"  with wording {wording}"] = report.share(
            not row["wrong"] for row in rows if row["wording"] == wording)
    result |= {"Single rule verdicts": report.share(not wrong for _, wrong in pairs),
               "  wrong on passing rules": report.share(wrong for passes, wrong in pairs if passes),
               "  wrong on broken rules": report.share(wrong for passes, wrong in pairs if not passes)}
    for rule in OUTPUTS:
        result[f"  right about {rule}"] = report.share(rule not in row["wrong"] for row in rows)
    groups = report.repeated(rows)  # a verdict here is the answers for all the rules together
    result["Consistency"], result["Robustness"] = (report.consistency(groups),
                                                   report.robustness(groups))
    return result


def describe(results):
    broken = [f"{rule} ({result['measured_nm']})" for rule, result in results.items()
              if not result["passes"]]
    return "breaks " + ", ".join(broken) if broken else "passes all"


def failures(rows):
    found = [{**{name: str(row[name]) for name in report.KEY}, "wrong": " ".join(row["wrong"]),
              "klayout": describe(row["truth"]),
              "llm": describe(row["llm"]) if row["llm"] else "unusable answer",
              "explanation": json.loads(row["answer"])["explanation"] if row["llm"] else row["answer"],
              "cause": "", "evidence": ""} for row in rows if row["wrong"]]
    return sorted(found, key=lambda f: [f[name] for name in report.KEY])


def show(result):
    right, total = result
    return f"{right / total:.1%} ({right:g}/{total})" if total else "n/a"


def main():
    load_dotenv(ROOT / ".env")
    model = os.getenv("LLM_MODEL", "").strip()
    old, new, other = ([record for record in load_answers(test) if record["model"] == model]
                       for test in ("one", "all", "other"))
    if not new:
        raise SystemExit(f"No saved all-rules answers for LLM_MODEL={model or '(empty)'}")
    before = report.metrics(report.score(old)) if old else {}
    after = report.metrics(report.score(target_records(new)))
    print(f"{model}: {len(old)} one-rule answers, {len(new)} all-rules answers\n")
    print(f"{'The rule each layout tests':28}{'One rule asked':>20}{'All rules asked':>20}")
    for name, result in after.items():
        print(f"{name:28}{show(before.get(name, (0, 0))):>20}{show(result):>20}")
    separate, together = score_all(put_together(old, other)), score_all(new)
    apart = all_metrics(separate)
    print(f"\n{'Every rule on every layout':28}{'One at a time':>20}{'All in one':>20}")
    for name, result in all_metrics(together).items():
        print(f"{name:28}{show(apart[name]):>20}{show(result):>20}")
    for rows, path in ((separate, SEPARATE_FAILURES), (together, FAILURES)):
        if rows:
            found = failures(rows)
            report.save_failures(found, path)
            print(f"\n{len(found)} of {len(rows)} with a wrong verdict, listed in {path}")


if __name__ == "__main__":
    main()
