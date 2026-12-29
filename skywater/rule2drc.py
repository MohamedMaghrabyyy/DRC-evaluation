"""The Rule2DRC test: 50 real SkyWater 130 rules on 120 small layouts.

python skywater/rule2drc.py             an example question and the size of the test, no API calls
python skywater/rule2drc.py --trial     10 paid calls, to see the real price
python skywater/rule2drc.py --full      all 240 calls: 120 layouts x 2 wordings (paid)
python skywater/rule2drc.py --report    compare the saved answers with KLayout

Every question has all 50 rules, as KLayout code (wording 1) or in the dataset's own
English (wording 2), and one layout. The rules and layouts are in rule2drc_sample.json,
chosen by pick_rule2drc.py. The rules' code is the source of truth: KLayout runs the
same lines that the LLM reads. Saved answers are not asked for again, and a run stops
by itself when all the saved answers together have cost MAX_COST.
"""
import argparse
import bisect
import csv
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from pathlib import Path

import klayout.db as kdb
import klayout.rdb as rdb
from dotenv import dotenv_values, load_dotenv

HERE = Path(__file__).parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "core"))  # for the shared modules

from checker import distance

SAMPLE = HERE / "rule2drc_sample.json"
ANSWERS = ROOT / "results" / "test3_skywater_rules" / "answers.jsonl"
FAILURES = ROOT / "results" / "test3_skywater_rules" / "failures.csv"
WORDINGS = {1: "code", 2: "English"}
GAP = 1_000_000  # nm between layouts in one KLayout run. The largest limit is 87,000
WORKERS = 5  # calls at the same time
MAX_COST = 1.30  # dollars
PRICE_IN, PRICE_OUT = 0.125, 0.50  # dollars per million tokens; input at the dearer cache-write price

QUESTION = """\
You are checking a chip layout against {count} design rules.

Rules:
{rules}

Layout (one line per layer: name, GDS layer/datatype, shapes in nm. A box is [x1, y1, x2, y2]; \
any other shape is a list of [x, y] corners). Layers that are not listed are empty:
{layout}

Explain each rule, then predict for each rule whether this layout passes it.
"""


@cache
def sample():
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


def rules():
    """{"R1": rule, ...}: the LLM sees these short names instead of the dataset's."""
    return {f"R{number}": rule for number, rule in enumerate(sample()["rules"], 1)}


@cache
def answer_format():
    def shape(**fields):
        return {"type": "object", "properties": fields, "required": list(fields),
                "additionalProperties": False}
    names = list(rules())
    answer = shape(
        explanation={"type": "string", "description": "What the rule requires, in one sentence."},
        rule_type={"type": "string", "enum": ["width", "spacing", "enclosure"]},
        limit_nm={"type": "integer", "description": "The rule's limit in nm."},
        exact_limit_passes={"type": "boolean",
                            "description": "Does a distance exactly equal to the limit pass?"},
        passes={"type": "boolean", "description": "Does this layout pass the rule?"},
        measured_nm={"type": ["integer", "null"],
                     "description": "The smallest distance that breaks the rule, rounded to a whole "
                                    "nm. Null if the layout passes, or if shapes overlap or stick "
                                    "out where the rule forbids it."})
    return {"type": "json_schema", "name": "drc_answer_rule2drc", "strict": True,
            "schema": {**shape(**{name: {"$ref": "#/$defs/answer"} for name in names}),
                       "$defs": {"answer": answer}}}


def code(name):
    return rules()[name]["code"].replace('"NAME"', f'"{name}"')


def rules_text(wording):
    if wording == 1:
        return "This is KLayout DRC code:\n\n" + "\n\n".join(f"# {name}\n{code(name)}" for name in rules())
    return "\n".join(
        f"{name}: {rule['words']} (Layers: "
        + ", ".join(f"{layer} = {number}" for number, layer in rule["layers"].items()) + ")"
        for name, rule in rules().items())


def layout_text(shapes):
    names = {number: name for rule in rules().values() for number, name in rule["layers"].items()}
    return "\n".join(f"{names.get(number, 'other')} ({number}): {found}"
                     for number, found in shapes.items())


def question(layout, wording):
    return QUESTION.format(count=len(rules()), rules=rules_text(wording),
                           layout=layout_text(layout["shapes"]))


def run_klayout(all_shapes):
    """KLayout's result for every rule on every layout: [{"R1": {...}, ...}, ...].

    The layouts go side by side in one drawing and all the rules in one script.
    """
    drawing = kdb.Layout()
    drawing.dbu = 0.001
    top, starts, x = drawing.create_cell("TOP"), [], 0
    for shapes in all_shapes:
        found = {number: [kdb.Polygon(kdb.Box(*shape)) if isinstance(shape[0], int)
                          else kdb.Polygon([kdb.Point(*corner) for corner in shape])
                          for shape in layer] for number, layer in shapes.items()}
        box = kdb.Box()
        for polygon in (polygon for layer in found.values() for polygon in layer):
            box += polygon.bbox()
        for number, layer in found.items():
            index = drawing.layer(*map(int, number.split("/")))
            for polygon in layer:
                top.shapes(index).insert(polygon.moved(x - box.left, -box.bottom))
        starts.append(x - GAP // 2)
        x += box.width() + GAP

    app = os.getenv("KLAYOUT_APP") or dotenv_values(ROOT / ".env")["KLAYOUT_APP"]
    # The rules are someone else's code, so it does not get to see any API key.
    clean = {name: value for name, value in os.environ.items()
             if not any(word in name.upper() for word in ("KEY", "TOKEN", "SECRET", "PASSWORD"))}
    report = rdb.ReportDatabase("")
    with tempfile.TemporaryDirectory() as folder:
        gds, script, output = (Path(folder, name) for name in ("in.gds", "rules.drc", "out.lyrdb"))
        drawing.write(str(gds))
        script.write_text("source($input)\nreport('Rule2DRC', $output)\n"
                          + "\n".join(code(name) for name in rules()), encoding="utf-8")
        done = subprocess.run([app, "-b", "-rd", f"input={gds}", "-rd", f"output={output}",
                               "-r", str(script)], env=clean, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=300)
        if done.returncode or not output.is_file():
            raise RuntimeError(f"the rules failed in KLayout: {done.stderr.strip()}")
        report.load(str(output))

    distances = [{name: [] for name in rules()} for _ in all_shapes]
    for category in report.each_category():
        for item in report.each_item_per_category(category.rdb_id()):
            for value in item.each_value():
                pair = value.is_edge_pair()
                shape = (value.edge_pair() if pair else value.polygon()).to_itype(drawing.dbu)
                column = bisect.bisect_right(starts, shape.bbox().center().x) - 1
                distances[column][category.name()].append(distance(shape) if pair else None)
    # A forbidden overlap is not a distance, so then there is nothing to measure.
    return [{name: {"passes": not found,
                    "measured_nm": min(found) if found and None not in found else None}
             for name, found in result.items()} for result in distances]


@cache
def truth():
    layouts = sample()["layouts"]
    return dict(zip((l["id"] for l in layouts), run_klayout([l["shapes"] for l in layouts])))


def load_answers():
    if not ANSWERS.exists():
        return []
    return [json.loads(line) for line in ANSWERS.read_text(encoding="utf-8").splitlines()]


def cost(records):
    return sum(r["input_tokens"] * PRICE_IN + r["output_tokens"] * PRICE_OUT for r in records) / 1e6


def plan(model):
    """Every question not asked yet, in a fixed random order, both wordings of a layout together."""
    done = {(r["model"], r["layout"], r["wording"]) for r in load_answers()}
    layouts = sorted(sample()["layouts"], key=lambda l: l["id"])
    random.Random(1).shuffle(layouts)
    return [{"model": model, "layout": layout["id"], "wording": wording}
            for layout in layouts for wording in WORDINGS
            if (model, layout["id"], wording) not in done]


def ask(client, call):
    """One separate conversation with no tools."""
    layout = next(l for l in sample()["layouts"] if l["id"] == call["layout"])
    response = client.responses.create(model=call["model"], input=question(layout, call["wording"]),
                                       text={"format": answer_format()})
    return {**call, "answer": response.output_text, "status": response.status,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens}


def run(client, calls):
    ANSWERS.parent.mkdir(exist_ok=True)
    lock, saved, errors, skipped = threading.Lock(), load_answers(), [], []
    before = len(saved)

    def work(call):
        with lock:
            stop = cost(saved) >= MAX_COST or (len(errors) >= 5 and len(saved) == before)
        if stop:
            skipped.append(call)
            return
        try:
            record = ask(client, call)
        except Exception as error:  # not an answer, so it is not saved or scored
            errors.append(error)
            print(f"{call['layout']} wording {call['wording']}: {type(error).__name__}")
            return
        with lock, ANSWERS.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            saved.append(record)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(work, calls))
    new = saved[before:]
    print(f"Saved {len(new)} answers, {len(errors)} failed, {len(skipped)} not asked. "
          f"This run cost ${cost(new):.3f}, all answers together ${cost(saved):.3f}.")
    return new


def parse(record):
    """The LLM's answer per rule, or None if it refused or was cut off."""
    try:
        answer = json.loads(record["answer"])
        return answer if set(answer) == set(rules()) else None
    except (ValueError, TypeError):
        return None


def score(records):
    """One row per answer and rule."""
    made_for = {l["id"]: l["rule"] for l in sample()["layouts"]}
    rows = []
    for record in records:
        answer = parse(record)
        for name, rule in rules().items():
            llm, klayout = answer and answer[name], truth()[record["layout"]][name]
            rows.append({
                "layout": record["layout"], "wording": record["wording"], "name": name, "rule": rule,
                "own": rule["id"] == made_for[record["layout"]], "klayout": klayout, "llm": llm,
                "facts_ok": bool(llm) and (llm["rule_type"], llm["limit_nm"], llm["exact_limit_passes"])
                == (rule["type"], rule["limit_nm"], True),
                "passes_ok": bool(llm) and llm["passes"] == klayout["passes"],
                "measured_ok": None if klayout["measured_nm"] is None else
                bool(llm) and llm["measured_nm"] is not None
                and abs(llm["measured_nm"] - klayout["measured_nm"]) <= 1})
    return rows


def share(values):
    values = list(values)
    return sum(values), len(values)


def metrics(rows):
    own = [row for row in rows if row["own"]]
    whole, words = {}, {}
    for row in rows:
        whole.setdefault((row["layout"], row["wording"]), []).append(row)
        words.setdefault(row["layout"], {}).setdefault(row["wording"], []).append(
            row["llm"] and row["llm"]["passes"])
    both = [w for w in words.values() if len(w) == len(WORDINGS)]
    result = {
        "Explanation accuracy (per rule)": share(r["facts_ok"] for r in rows),
        "  easy rules, explanation": share(r["facts_ok"] for r in rows if r["rule"]["easy"]),
        "  complex rules, explanation": share(r["facts_ok"] for r in rows if not r["rule"]["easy"]),
        "Prediction, the layout's own rule": share(r["passes_ok"] for r in own),
        "  layouts that pass it": share(r["passes_ok"] for r in own if r["klayout"]["passes"]),
        "  layouts that break it": share(r["passes_ok"] for r in own if not r["klayout"]["passes"]),
        "  easy rules": share(r["passes_ok"] for r in own if r["rule"]["easy"]),
        "  complex rules": share(r["passes_ok"] for r in own if not r["rule"]["easy"]),
    }
    for number, name in WORDINGS.items():
        result[f"  {name}"] = share(r["passes_ok"] for r in own if r["wording"] == number)
    result["All 50 rules right"] = share(all(r["passes_ok"] for r in g) for g in whole.values())
    for number, name in WORDINGS.items():
        result[f"  {name}, all 50 right"] = share(
            all(r["passes_ok"] for r in g) for (_, w), g in whole.items() if w == number)
    result |= {
        "Broken rules it found": share(r["passes_ok"] for r in rows if not r["klayout"]["passes"]),
        "Problems it made up": share(not r["passes_ok"] for r in rows if r["klayout"]["passes"]),
        "Measurement accuracy": share(r["measured_ok"] for r in rows if r["measured_ok"] is not None),
        "Robustness, own rule": share(
            a["passes_ok"] == b["passes_ok"] for a in own for b in own
            if a["layout"] == b["layout"] and (a["wording"], b["wording"]) == (1, 2)),
        "Robustness, all 50 rules": share(w[1] == w[2] and None not in w[1] for w in both)}
    return result


def save_failures(rows):
    """One line per wrong answer about a rule. Causes that are already filled in are kept."""
    columns = ["layout", "wording", "rule", "own_rule", "wrong", "klayout", "llm", "explanation",
               "cause", "evidence"]
    old = {}
    if FAILURES.exists():
        with FAILURES.open(encoding="utf-8-sig", newline="") as file:
            old = {(r["layout"], r["wording"], r["rule"]): r for r in csv.DictReader(file)}
    found = []
    for row in rows:
        wrong = [name for name in ("facts", "passes", "measured") if row[f"{name}_ok"] is False]
        if wrong:
            key = row["layout"], str(row["wording"]), row["rule"]["id"]
            before, llm = old.get(key, {}), row["llm"] or {}
            found.append(dict(zip(columns, (
                *key, row["own"], " ".join(wrong),
                f"passes={row['klayout']['passes']} measured={row['klayout']['measured_nm']}",
                f"passes={llm.get('passes')} measured={llm.get('measured_nm')} "
                f"limit={llm.get('limit_nm')}", llm.get("explanation", "unusable answer"),
                before.get("cause", ""), before.get("evidence", "")))))
    with FAILURES.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, columns)
        writer.writeheader()
        writer.writerows(found)
    return found


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group()
    for name in ("trial", "full", "report"):
        action.add_argument(f"--{name}", action="store_true")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    model = os.getenv("LLM_MODEL", "").strip()
    if args.report:
        records = [r for r in load_answers() if r["model"] == model]
        if not records:
            sys.exit("No saved answers yet")
        rows = score(records)
        print(f"{len(records)} answers from {model}, cost ${cost(records):.2f}\n")
        for name, (right, total) in metrics(rows).items():
            print(f"{name:36}{right / total:7.1%}  ({right} / {total})" if total else f"{name:36}    n/a")
        print(f"\n{len(save_failures(rows))} wrong answers about a rule, listed in {FAILURES}")
        return
    if not (args.trial or args.full):
        layout = sample()["layouts"][0]
        for wording in WORDINGS:
            print(f"===== Wording {wording} =====\n{question(layout, wording)}")
        print(f"{len(sample()['layouts']) * len(WORDINGS)} questions in the full test. No calls made.")
        return
    key = os.getenv("LLM_API_KEY", "").strip()
    if not model or not key:
        sys.exit("Fill in LLM_MODEL and LLM_API_KEY in .env")
    calls = plan(model)[:10 if args.trial else None]
    print(f"{len(calls)} calls to {model}")
    if calls:
        from openai import OpenAI
        run(OpenAI(api_key=key), calls)


if __name__ == "__main__":
    main()
