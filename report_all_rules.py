"""Compares the all-rules answers with KLayout, next to the one-rule answers.

python report_all_rules.py      also writes results/failures_all_rules.csv

Every layout was made to test one rule. The side-by-side table uses only the
answer about that rule, so both columns are scored the same way on the same
layouts. The numbers below the table use the answers about every rule.
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv

import report
from checker import OUTPUTS, check_all_rules
from explain import parse
from layouts import LAYOUTS
from run_eval import ALL_RULES_ANSWERS, load_answers

FAILURES = ALL_RULES_ANSWERS.with_name("failures_all_rules.csv")


def one_rule_answer(text, rule):
    """The part of an all-rules answer about one rule, in the shape of a one-rule answer."""
    try:
        answer = json.loads(text)
        return json.dumps({"explanation": answer["explanation"],
                           "claims": {"rule_type": rule, **answer["claims"][rule]},
                           "prediction": answer["predictions"][rule]})
    except (ValueError, KeyError, TypeError):
        return text  # unusable, and parse() rejects it too


def target_records(records):
    """Only the answer about the rule each layout was made for."""
    rules = {layout["id"]: layout["rule"] for layout in LAYOUTS}
    return [{**record, "answer": one_rule_answer(record["answer"], rules[record["layout"]])}
            for record in records]


def score_all(records):
    """Add KLayout's result and the LLM's for every rule. An unusable answer is None."""
    truths = dict(zip((layout["id"] for layout in LAYOUTS),
                      check_all_rules([(l["metal1"], l["via1"]) for l in LAYOUTS])))
    rows = []
    for record in records:
        truth = truths[record["layout"]]
        parsed = {rule: parse(one_rule_answer(record["answer"], rule)) for rule in OUTPUTS}
        usable = all(parsed.values())
        llm = {rule: parsed[rule]["prediction"] for rule in OUTPUTS} if usable else None
        wrong = [rule for rule in OUTPUTS
                 if not usable or llm[rule]["passes"] != truth[rule]["passes"]]
        rows.append({**record, "truth": truth, "llm": llm, "wrong": wrong})
    return rows


def all_metrics(rows):
    pairs = [(row["truth"][rule]["passes"], rule in row["wrong"])
             for row in rows for rule in OUTPUTS]
    result = {"All rules right": report.share(not row["wrong"] for row in rows),
              "Single rule verdicts": report.share(not wrong for _, wrong in pairs),
              "  wrong on passing rules": report.share(wrong for passes, wrong in pairs if passes),
              "  wrong on broken rules": report.share(wrong for passes, wrong in pairs if not passes)}
    for rule in OUTPUTS:
        result[f"  right about {rule}"] = report.share(rule not in row["wrong"] for row in rows)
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
    load_dotenv(Path(__file__).with_name(".env"))
    model = os.getenv("LLM_MODEL", "").strip()
    old = [record for record in load_answers() if record["model"] == model]
    new = [record for record in load_answers(all_rules=True) if record["model"] == model]
    if not new:
        raise SystemExit(f"No saved all-rules answers for LLM_MODEL={model or '(empty)'}")
    before = report.metrics(report.score(old)) if old else {}
    after = report.metrics(report.score(target_records(new)))
    print(f"{model}: {len(old)} one-rule answers, {len(new)} all-rules answers\n")
    print(f"{'The rule each layout tests':28}{'One rule asked':>20}{'All rules asked':>20}")
    for name, result in after.items():
        print(f"{name:28}{show(before.get(name, (0, 0))):>20}{show(result):>20}")
    rows = score_all(new)
    print("\nEvery rule, all-rules answers only")
    for name, result in all_metrics(rows).items():
        print(f"{name:28}{show(result):>20}")
    found = failures(rows)
    report.save_failures(found, FAILURES)
    print(f"\n{len(found)} answers with a wrong verdict, listed in {FAILURES}")


if __name__ == "__main__":
    main()
