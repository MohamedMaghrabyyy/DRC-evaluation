"""Compares the saved answers with KLayout and prints the metrics.

python invented_rules/report.py      also writes results/test1_one_rule/failures.csv, one row per wrong answer

The cause and evidence columns are filled in by a person. Rows that already have
them are kept when the report is run again.
"""
import csv
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "core"))  # for the shared modules

from checker import check_many
from explain import parse, score_explanations
from layouts import LAYOUTS
from prompts import WORDINGS
from run_eval import ANSWERS, load_answers

FAILURES = ANSWERS.with_name("failures.csv")
COLUMNS = ["model", "layout", "wording", "run", "wrong", "klayout", "llm", "explanation",
           "cause", "evidence"]
KEY = COLUMNS[:4]


def score(records):
    """Add KLayout's result and what the LLM got right to every saved answer."""
    layouts = {layout["id"]: layout for layout in LAYOUTS}
    truths = dict(zip(layouts, check_many([(l["rule"], l["metal1"], l["via1"])
                                           for l in LAYOUTS])))
    rows = [{**record, "rule": layouts[record["layout"]]["rule"],
             "truth": truths[record["layout"]], "parsed": parse(record["answer"])}
            for record in records]
    usable = [row for row in rows if row["parsed"]]
    claims = score_explanations([(row["rule"], row["parsed"]["claims"]) for row in usable])
    for row, checks in zip(usable, claims):
        row["claims"] = checks
    for row in rows:
        truth, parsed = row["truth"], row["parsed"]
        prediction = parsed["prediction"] if parsed else {}
        row["verdict"] = prediction.get("passes")  # None if the answer is unusable
        row["verdict_ok"] = row["verdict"] == truth["passes"]
        row["claims_ok"] = bool(parsed) and all(row["claims"].values())
        measured = prediction.get("measured_nm")
        if truth["measured_nm"] is None:
            row["measured_ok"] = None  # nothing to measure
        else:
            row["measured_ok"] = measured is not None and abs(measured - truth["measured_nm"]) <= 1
    return rows


def share(values):
    values = list(values)
    return sum(values), len(values)


def most_common(verdicts):
    """The most common verdict, or None if two are equally common."""
    ranked = Counter(verdicts).most_common()
    tie = len(ranked) > 1 and ranked[0][1] == ranked[1][1]
    return None if tie else ranked[0][0]


def repeated(rows):
    """The verdicts of the repeated runs: {(layout, wording): [one verdict per run]}."""
    groups = defaultdict(list)
    for row in rows:
        groups[row["layout"], row["wording"]].append(row["verdict"])
    return groups


def consistency(groups):
    """The share of runs that gave the most common verdict, added up over all the groups."""
    return (sum(Counter(v).most_common(1)[0][1] / len(v) for v in groups.values()), len(groups))


def robustness(groups):
    """Layouts whose most common verdict is the same in every wording."""
    same = []
    for layout in {layout for layout, _ in groups}:
        verdicts = [most_common(groups[layout, w]) for w in WORDINGS if (layout, w) in groups]
        if len(verdicts) == len(WORDINGS):  # needs all the wordings
            same.append(verdicts[0] is not None and len(set(verdicts)) == 1)
    return share(same)


def metrics(rows):
    result = {
        "Explanation accuracy": share(r["claims_ok"] for r in rows),
        "Prediction accuracy": share(r["verdict_ok"] for r in rows),
        "  on passing layouts": share(r["verdict_ok"] for r in rows if r["truth"]["passes"]),
        "  on failing layouts": share(r["verdict_ok"] for r in rows if not r["truth"]["passes"]),
    }
    for wording in WORDINGS:
        result[f"  with wording {wording}"] = share(
            r["verdict_ok"] for r in rows if r["wording"] == wording)
    result["Measurement accuracy"] = share(
        r["measured_ok"] for r in rows if r["measured_ok"] is not None)
    groups = repeated(rows)
    result["Consistency"], result["Robustness"] = consistency(groups), robustness(groups)
    return result


def failures(rows):
    found = []
    for row in rows:
        wrong = [name for name, ok in (("verdict", row["verdict_ok"]),
                                       ("claims", row["claims_ok"]),
                                       ("measurement", row["measured_ok"])) if ok is False]
        if wrong:
            truth, parsed = row["truth"], row["parsed"]
            found.append({
                **{name: str(row[name]) for name in KEY}, "wrong": " ".join(wrong),
                "klayout": f"passes={truth['passes']} measured={truth['measured_nm']}",
                "llm": (f"passes={row['verdict']} measured={parsed['prediction']['measured_nm']}"
                        if parsed else "unusable answer"),
                "explanation": parsed["explanation"] if parsed else row["answer"],
                "cause": "", "evidence": ""})
    return sorted(found, key=lambda f: [f[name] for name in KEY])


def save_failures(found, path=None):
    path = path or FAILURES
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as file:
            old = {tuple(row[name] for name in KEY): row for row in csv.DictReader(file)}
        for row in found:
            before = old.get(tuple(row[name] for name in KEY), {})
            row["cause"], row["evidence"] = before.get("cause", ""), before.get("evidence", "")
    with path.open("w", encoding="utf-8-sig", newline="") as file:  # -sig is for Excel
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(found)


def main():
    load_dotenv(ROOT / ".env")
    model = os.getenv("LLM_MODEL", "").strip()
    records = [record for record in load_answers() if record["model"] == model]
    if not records:
        raise SystemExit(f"No saved answers for LLM_MODEL={model or '(empty)'}")
    rows = score(records)
    print(f"{len(rows)} answers from {model}\n")
    for name, (right, total) in metrics(rows).items():
        print(f"{name:24}{right / total:7.1%}  ({right:g} / {total})" if total
              else f"{name:24}    n/a")
    found = failures(rows)
    save_failures(found)
    print(f"\n{len(found)} answers with a mistake, listed in {FAILURES}")


if __name__ == "__main__":
    main()
