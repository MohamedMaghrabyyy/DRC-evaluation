"""The SkyWater 130 test: every check in sky130A_mr.drc on every layout in skywater/layouts/.

python skywater/sky130.py               sizes and an example question, no API calls
python skywater/sky130.py --pilot       10 paid calls per version
python skywater/sky130.py --sample      every failing layout and as many passing ones (paid)
python skywater/sky130.py --full        every layout once per version (paid)
python skywater/sky130.py --report      compare the saved answers for the sample with KLayout

Add --version to use only one version: code, text, code30 or easy30. The last two
show only 30 of the checks, cut out of the rule file: code30 has the checks that
some layout breaks, and easy30 has simple metal and via checks.

Each question shows the whole rule file, as code or as the text that comes with
every check, and one layout. The LLM lists the checks that the layout breaks.
Saved answers are not asked for again. sky130A_mr.drc is the source of truth.
"""
import argparse
import bisect
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import cache
from pathlib import Path

import klayout.db as kdb
import klayout.rdb as rdb
from dotenv import load_dotenv

HERE = Path(__file__).parent
RESULTS = HERE.parent / "results" / "test4_chip_parts"
RULES = HERE / "sky130A_mr.drc"
LAYOUTS = HERE / "layouts"
TRUTH = RESULTS / "klayout.json"
ANSWERS = RESULTS / "answers.jsonl"
DISTANCES = RESULTS / "distances.json"
OPTIONS = ("feol", "beol", "offgrid", "seal", "floating_met")  # all on, so every check runs
FLOATING = {"m1.x", "m2.x", "m3.x", "m4.x", "m5.x"}  # single cells are not connected to anything
VERSIONS = ("code", "text")  # code30 and easy30 are only asked for with --version
NEVER_BROKEN = {"poly.1a", "licon.17"}  # no layout breaks them, but the LLM often said so
EASY_CHECKS = frozenset((
    "m1.1", "m2.1", "m3.1", "m4.1", "m5.1",  # metal width
    "m1.2", "m2.2", "m3.2", "m4.2", "m5.2",  # metal spacing
    "m1.6", "m2.6", "m3.6", "m4.4a", "m5.4",  # metal area
    "ct.1_a", "via.1a_a", "via2.1a_a", "via3.1_a", "via4.1_a",  # via width
    "ct.2", "via.2", "via2.2", "via3.2", "via4.2",  # via spacing
    "791_m1.4", "via.4a", "via2.4", "via3.4", "via4.4"))  # metal around a via
GAP = 30_000  # nm between layouts in one KLayout run
WORKERS = 15  # calls at the same time

ANSWER_FORMAT = {
    "type": "json_schema", "name": "drc_answer_sky130", "strict": True,
    "schema": {
        "type": "object", "additionalProperties": False, "required": ["explanation", "broken_checks"],
        "properties": {
            "explanation": {"type": "string",
                            "description": "Why each broken check is broken, in one sentence each."},
            "broken_checks": {"type": "array", "items": {"type": "string"},
                              "description": "The exact name of every check this layout breaks. "
                                             "Empty if it breaks none."}}}}

QUESTION = """\
You are checking a chip layout against a set of design rules.

Rules:
{rules}

Layout (one line per layer: name, GDS layer/datatype, shapes in nm. A box is [x1, y1, x2, y2]; \
any other shape is a list of [x, y] corners):
{layout}

List every check that this layout breaks.
"""


@cache
def code():
    """The rule file without comment lines and blank lines."""
    return "\n".join(line for line in RULES.read_text(encoding="utf-8").splitlines()
                     if line.strip() and not line.strip().startswith("#"))


@cache
def layers():
    """{(layer, datatype): name} for every layer the rule file reads."""
    named = dict(re.findall(r'^(\w+) = "(\d+/\d+)"', code(), re.M))
    found = {}
    for name, a, b, variable in re.findall(
            r"^(\w+) = (?:polygons|input)\((?:(\d+), (\d+)|(\w+))\)", code(), re.M):
        pair = (int(a), int(b)) if a else tuple(map(int, named[variable].split("/")))
        found.setdefault(pair, name)
    return found


def statements(lines):
    """Split Ruby lines into statements. A statement can go on over several lines."""
    found = []
    for line in lines:
        text = "\n".join(found[-1]) if found else ""
        bare = re.sub(r'"[^"]*"', '""', text)
        goes_on = found and (line.strip().startswith(".") or bare.rstrip().endswith(("=", "+", ","))
                             or any(bare.count(a) > bare.count(b) for a, b in ("()", "[]")))
        if goes_on:
            found[-1].append(line)
        else:
            found.append([line])
    return ["\n".join(statement) for statement in found]


def cut_code(checks):
    """The original lines of the rule file that these checks need, and nothing else.

    tests/test_sky130.py has KLayout confirm that they give the same results as the whole file.
    """
    lines = code().splitlines()
    first = next(i for i, line in enumerate(lines) if re.match(r"\w+_wildcard = ", line))
    items = statements(lines[first:])
    needed, keep = set(), set()
    for i in reversed(range(len(items))):
        item = items[i]
        output = re.search(r'\.output\(\s*"([^"]+)"', item)
        assigned = re.match(r"\s*(\w+) =(?!=)", item)
        if (output and output[1] in checks) or (assigned and assigned[1] in needed):
            keep.add(i)
            needed |= set(re.findall(r"[A-Za-z_]\w*", re.sub(r'"[^"]*"', "", item)))
    start = next(i for i, item in enumerate(items) if item.startswith("class "))
    end = next(i for i, item in enumerate(items) if i > start and item == "end")
    if "with_holes" in needed:
        keep |= set(range(start, end + 1))
    blocks = []  # an if, its else and its end stay when something inside them does
    for i, item in enumerate(items):
        if start <= i <= end:
            continue
        word = item.split()[0]
        if word == "if":
            blocks.append([i])
        elif word == "else":
            blocks[-1].append(i)
        elif word == "end":
            block = [*blocks.pop(), i]
            if any(block[0] < k < i for k in keep):
                keep |= set(block)
    return "\n".join(lines[:first] + [items[i] for i in sorted(keep)])


@cache
def thirty_checks():
    """Every check that some layout breaks, without floating metal, and NEVER_BROKEN."""
    broken = {check for checks in truth()["layouts"].values() for check in checks}
    return frozenset((broken - FLOATING) | NEVER_BROKEN)


def shown_checks(version):
    """The checks a version shows, for the versions with only 30."""
    return {"code30": thirty_checks, "easy30": lambda: EASY_CHECKS}[version]()


def layout_files():
    return {f"{path.parent.name}/{path.stem}": path for path in sorted(LAYOUTS.glob("*/*.gds"))}


def read_layout(path):
    """{layer: merged polygons in nm}, without the cell structure."""
    drawing = kdb.Layout()
    drawing.read(str(path))
    top = max(drawing.top_cells(), key=lambda cell: cell.bbox().area())
    shapes = {}
    for pair in layers():
        index = drawing.find_layer(*pair)
        if index is None:
            continue
        region = kdb.Region(top.begin_shapes_rec(index)).merged()
        region = region.transformed(kdb.ICplxTrans(drawing.dbu / 0.001))
        if not region.is_empty():
            shapes[pair] = [polygon.resolved_holes() for polygon in region.each()]
    return shapes


def layout_text(shapes):
    def show(polygon):
        box = polygon.bbox()
        return ([box.left, box.bottom, box.right, box.top] if polygon.is_box()
                else [[p.x, p.y] for p in polygon.each_point_hull()])
    return "\n".join(f"{layers()[pair]} ({pair[0]}/{pair[1]}): {[show(p) for p in polygons]}"
                     for pair, polygons in shapes.items())


def run_klayout(all_shapes, rules=None, marks=None):
    """Run every check on the layouts, side by side in one drawing.

    Returns the text of each check and, per layout, the names of its broken checks.
    A list given as marks also gets (layout number, check, marked shape in um) for every violation.
    """
    drawing = kdb.Layout()
    drawing.dbu = 0.001
    grid = drawing.create_cell("GRID")
    starts, cells, x = [], {}, 0
    for number, shapes in enumerate(all_shapes):
        cell = drawing.create_cell(f"LAYOUT{number}")
        for pair, polygons in shapes.items():
            for polygon in polygons:
                cell.shapes(drawing.layer(*pair)).insert(polygon)
        box = cell.bbox()
        grid.insert(kdb.CellInstArray(cell.cell_index(), kdb.Trans(x - box.left, -box.bottom)))
        starts.append(x - GAP // 2)
        cells[cell.name] = number
        x += box.width() + GAP
    load_dotenv(HERE.parent / ".env")
    with tempfile.TemporaryDirectory() as folder:
        gds, results = Path(folder, "layouts.gds"), Path(folder, "report.lyrdb")
        drawing.write(str(gds))
        command = [os.environ["KLAYOUT_APP"], "-b", "-rd", f"input={gds}", "-rd", f"report={results}"]
        for option in OPTIONS:
            command += ["-rd", f"{option}=true"]
        done = subprocess.run([*command, "-r", str(rules or RULES)], stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=600)
        if done.returncode or not results.is_file():
            raise RuntimeError(f"{RULES.name} failed in KLayout: {done.stderr.strip()}")
        report = rdb.ReportDatabase("")
        report.load(str(results))
    texts, broken = {}, [set() for _ in all_shapes]
    for check in report.each_category():
        texts[check.name()] = check.description
        for item in report.each_item_per_category(check.rdb_id()):
            cell = report.cell_by_id(item.cell_id()).name()
            if cell in cells:
                broken[cells[cell]].add(check.name())
            for value in item.each_value():
                shape = (value.edge_pair() if value.is_edge_pair() else
                         value.edge() if value.is_edge() else value.polygon())
                if cell in cells:
                    number = cells[cell]
                else:  # marked in the whole drawing: find it by position
                    left = shape.bbox().center().x * 1000
                    number = bisect.bisect_right(starts, left) - 1
                    broken[number].add(check.name())
                if marks is not None:
                    marks.append((number, check.name(), shape))
    return texts, [sorted(names) for names in broken]


def truth():
    """KLayout's result for every layout, saved because it takes minutes."""
    if not TRUTH.exists():
        files = layout_files()
        shapes = [read_layout(path) for path in files.values()]
        parts = [range(k, len(shapes), 3) for k in range(3)]
        with ThreadPoolExecutor(3) as pool:
            done = list(pool.map(lambda part: run_klayout([shapes[i] for i in part]), parts))
        broken = {i: names for part, (_, result) in zip(parts, done) for i, names in zip(part, result)}
        TRUTH.write_text(json.dumps({"checks": done[0][0], "layouts": {
            name: broken[i] for i, name in enumerate(files)}}, indent=1, ensure_ascii=False),
            encoding="utf-8")
    return json.loads(TRUTH.read_text(encoding="utf-8"))


def code_text(lines):
    return (f"This is KLayout DRC code, run with {', '.join(OPTIONS)} set to true. "
            "The name of a check is the first argument of its output():\n" + lines)


def rules_text(version):
    if version != "text":
        return code_text(code() if version == "code" else cut_code(shown_checks(version)))
    return "One check per line, as name | rule:\n" + "\n".join(
        f"{name} | {' '.join(text.split())}" for name, text in truth()["checks"].items())


def question(name, version):
    return QUESTION.format(rules=rules_text(version),
                           layout=layout_text(read_layout(layout_files()[name])))


def load_answers():
    if not ANSWERS.exists():
        return []
    return [json.loads(line) for line in ANSWERS.read_text(encoding="utf-8").splitlines()]


def pilot_layouts():
    """The largest layout, test_violators, and a spread of failing and passing ones."""
    files, results = layout_files(), truth()["layouts"]
    largest = max(files, key=lambda name: len(layout_text(read_layout(files[name]))))
    failing = [n for n in files if set(results[n]) - FLOATING and "violators" not in n and n != largest]
    passing = [n for n in files if not results[n] and n != largest]
    return [largest, *(n for n in files if "violators" in n), *failing[::len(failing) // 4][:4],
            *passing[::len(passing) // 4][:4]]


def sample_layouts():
    """Every failing layout, and the same number of passing ones spread evenly over the list."""
    results = truth()["layouts"]
    failing = [name for name in results if results[name]]
    passing = [name for name in results if not results[name]]
    return failing + [passing[i * len(passing) // len(failing)] for i in range(len(failing))]


def ask(client, model, name, version, build):
    from openai import BadRequestError
    record = {"model": model, "layout": name, "version": version}
    try:
        response = client.responses.create(model=model, input=build(name, version),
                                           text={"format": ANSWER_FORMAT})
    except BadRequestError as error:
        if error.code != "context_length_exceeded":
            raise
        return {**record, "answer": "", "status": "too_big", "input_tokens": 0, "output_tokens": 0}
    return {**record, "answer": response.output_text, "status": response.status,
            "input_tokens": response.usage.input_tokens,
            "output_tokens": response.usage.output_tokens}


def run(client, model, names, versions, build=question):
    """build(name, version) makes the question."""
    done = {(r["model"], r["layout"], r["version"]) for r in load_answers()}
    calls = [(name, version) for version in versions for name in names
             if (model, name, version) not in done]
    truth(), code(), layers()
    print(f"{len(calls)} calls to {model}", flush=True)
    saved = failed = tokens_in = tokens_out = 0
    with ANSWERS.open("a", encoding="utf-8") as file, ThreadPoolExecutor(WORKERS) as pool:
        jobs = {pool.submit(ask, client, model, *call, build): call for call in calls}
        for job in as_completed(jobs):
            try:
                record = job.result()
            except Exception as error:  # not an answer, so it is not saved or scored
                failed += 1
                print(*jobs[job], type(error).__name__, getattr(error, "code", ""), flush=True)
                if failed >= 10 and failed > saved:
                    pool.shutdown(cancel_futures=True)
                    sys.exit("Too many calls failed.")
                continue
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
            file.flush()
            saved += 1
            tokens_in += record["input_tokens"]
            tokens_out += record["output_tokens"]
    print(f"Saved {saved}, {failed} failed. Tokens: {tokens_in} in, {tokens_out} out.")


def claimed(record):
    """The set of checks the LLM listed, or None if the answer is unusable."""
    try:
        names = json.loads(record["answer"])["broken_checks"]
        return set(names) if all(isinstance(name, str) for name in names) else None
    except (ValueError, KeyError, TypeError):
        return None


def metrics(records, results, ignore=frozenset()):
    """results is {layout: broken checks}. ignore leaves some checks out."""
    rows = [(set(results[r["layout"]]) - ignore, claimed(r)) for r in records]
    pairs = [(real, said - ignore if said is not None else None) for real, said in rows]
    hit = sum(len(real & said) for real, said in pairs if said is not None)
    real_total = sum(len(real) for real, _ in pairs)
    said_total = sum(len(said) for _, said in pairs if said is not None)
    clean = [said for real, said in pairs if not real]
    faulty = [(real, said) for real, said in pairs if real]
    return {"Exactly right": (sum(real == said for real, said in pairs), len(pairs)),
            "  passing layouts": (sum(said == set() for said in clean), len(clean)),
            "  failing layouts": (sum(real == said for real, said in faulty), len(faulty)),
            "Always saying 'passes'": (len(clean), len(pairs)),
            "Failing layouts noticed": (sum(bool(said) for _, said in faulty), len(faulty)),
            "Broken checks found": (hit, real_total),
            "Reported checks that are real": (hit, said_total),
            "Unusable answers": (sum(said is None for _, said in pairs), len(pairs))}


@cache
def limits():
    """{check: limit in nm} for every check whose limit is a length, from KLayout's check texts."""
    found = {name: re.search(r": *([\d.]+)um$", text.strip())
             for name, text in truth()["checks"].items()}
    return {name: round(float(match[1]) * 1000) for name, match in found.items() if match}


def quoted(record):
    """{check: lengths in nm} from the sentences of the explanation that name a reported check."""
    found = {}
    said = (claimed(record) or set()) & set(limits())
    text = json.loads(record["answer"])["explanation"] if said else ""
    # Positions such as "x=630-800 nm" are not distances.
    text = re.sub(r"\b[xy]=\d[\d.\u2013-]* ?(?:nm|[\u00b5\u03bcu]m)\b", "", text)
    for sentence in re.split(r"(?<=[.;])\s+|\n", text):
        names = [name for name in said
                 if re.search(rf"(?<![\w.]){re.escape(name)}(?![\w])", sentence)]
        lengths = [round(float(number.replace(",", "")) * (1 if unit == "nm" else 1000))
                   for number, unit in re.findall(
                       r"(\d[\d,]*(?:\.\d+)?)[ -]?(nm|[\u00b5\u03bcu]m)(?![\w\u00b2])", sentence)]
        if len(names) == 1 and lengths:
            found.setdefault(names[0], []).extend(lengths)
    return found


def worst(check, lengths):
    """The length that breaks a check most: the largest for a maximum or exact length."""
    is_maximum = "max" in truth()["checks"][check]
    return max(lengths) if is_maximum else min(lengths)


def mark_length(shape):
    """Length in nm of what KLayout marked: a gap between two edges, or one edge."""
    if isinstance(shape, kdb.DEdge):
        return round(shape.length() * 1000)
    a, b = shape.first.bbox(), shape.second.bbox()
    return round(1000 * math.hypot(max(a.left - b.right, b.left - a.right, 0),
                                   max(a.bottom - b.top, b.bottom - a.top, 0)))


def klayout_distances(names):
    """{layout: {broken check: its worst distance in nm}}, saved because KLayout is slow."""
    if not DISTANCES.exists():
        files, marks, lengths = layout_files(), [], {name: {} for name in names}
        run_klayout([read_layout(files[name]) for name in names], marks=marks)
        for number, check, shape in marks:
            if check in limits() and isinstance(shape, (kdb.DEdge, kdb.DEdgePair)):
                lengths[names[number]].setdefault(check, []).append(mark_length(shape))
        DISTANCES.write_text(json.dumps(
            {name: {check: worst(check, found) for check, found in sorted(checks.items())}
             for name, checks in lengths.items()}, indent=1), encoding="utf-8")
    return json.loads(DISTANCES.read_text(encoding="utf-8"))


def explanation_metrics(records, distances):
    """Score the limits and distances that the explanations quote. The LLM wasn't asked for them."""
    limit_ok, distance_ok, false_alarms = [], [], 0
    for record in records:
        for check, lengths in quoted(record).items():
            limit = limits()[check]
            limit_ok.append(limit in lengths)
            measured = [length for length in lengths if length != limit]
            real = distances.get(record["layout"], {}).get(check)
            if measured and real is None:
                false_alarms += 1
            elif measured:
                distance_ok.append(abs(worst(check, measured) - real) <= 1)
    return {"Explanation accuracy": (sum(limit_ok), len(limit_ok)),
            "Measurement accuracy": (sum(distance_ok), len(distance_ok)),
            "Distances for unbroken checks": (false_alarms, false_alarms + len(distance_ok))}


def report(model):
    results = truth()["layouts"]
    sample = set(sample_layouts())
    records = [r for r in load_answers() if r["model"] == model and r["layout"] in sample]
    columns = [[r for r in records if r["version"] == version] for version in VERSIONS]
    for title, ignore in (("All 261 checks", frozenset()),
                          ("Without the 5 floating metal checks", FLOATING)):
        tables = [metrics(column, results, ignore) for column in columns]
        print(f"\n{title:36}" + "".join(f"{version:>20}" for version in VERSIONS))
        for name in tables[0]:
            print(f"{name:36}" + "".join(
                f"{f'{a / b:.1%} ({a}/{b})' if b else 'n/a':>20}" for a, b in (t[name] for t in tables)))


    for few in ("code30", "easy30"):
        others = set(truth()["checks"]) - shown_checks(few)
        tables = [metrics([r for r in records if r["version"] == version], results, others)
                  for version in ("code", few)]
        print(f"\n{f'Only the {few} checks are scored':36}{'261 shown':>20}{'30 shown':>20}")
        for name in tables[0]:
            print(f"{name:36}" + "".join(f"{f'{a / b:.1%} ({a}/{b})' if b else 'n/a':>20}"
                                         for a, b in (t[name] for t in tables)))

    code_records = [r for r in records if r["version"] == "code"]
    failing = [name for name in results if set(results[name]) & set(limits())]
    print("\nNumbers quoted in the explanations (261 shown)")
    for name, (a, b) in explanation_metrics(code_records, klayout_distances(failing)).items():
        print(f"{name:36}{f'{a / b:.1%} ({a}/{b})' if b else 'n/a':>20}")


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    for name in ("pilot", "sample", "full", "report"):
        mode.add_argument(f"--{name}", action="store_true")
    parser.add_argument("--version", choices=(*VERSIONS, "code30", "easy30"))
    args = parser.parse_args()
    load_dotenv(HERE.parent / ".env")
    model = os.getenv("LLM_MODEL", "").strip()
    if args.report:
        return report(model)
    files = layout_files()
    if not (args.pilot or args.sample or args.full):
        example = "sky130_fd_sc_hd/sky130_fd_sc_hd__tapvgnd_1"
        print(question(example, "text"))
        print(f"{len(files)} layouts, {len(truth()['checks'])} checks. No calls made.")
        return None
    from openai import OpenAI
    client = OpenAI(api_key=os.environ["LLM_API_KEY"], max_retries=8, timeout=1200)
    names = (pilot_layouts() if args.pilot else sample_layouts() if args.sample else list(files))
    return run(client, model, names, [args.version] if args.version else VERSIONS)


if __name__ == "__main__":
    main()
