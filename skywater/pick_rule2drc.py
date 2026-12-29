"""Picks the rules and layouts of the Rule2DRC test and saves them in rule2drc_sample.json.

Run once, before the LLM was asked anything. It is kept to show how the sample was
chosen. To run it again: pip install pyarrow, then put the dataset's tasks.parquet
and testcases.parquet in skywater/dataset/.

50 SkyWater rules: 10 from each area of the chip, 25 easy and 25 complex. The script
tries many random picks and keeps the one whose rules apply to the most layouts.
120 layouts: every rule gets one that passes it and one that breaks it, and 2 rules
per area get one more of each.
"""
import collections
import json
import random
import re
import tempfile
from pathlib import Path

import klayout.db as kdb

HERE = Path(__file__).parent
DATA = HERE / "dataset"
SAMPLE = HERE / "rule2drc_sample.json"
SEED = 1
TRIES = 20_000
SKYWATER = 310  # the first 310 rules of the dataset come from SkyWater 130

# Left out after reading them: the English and the code don't say the same thing.
UNCLEAR = {
    "0054_polyimide": "the code skips pads in inductor capture pads, the English doesn't say so",
    "0250_hvdifftap_dotdash": "the English says high-voltage diffusion, the code checks all of it",
}
AREAS = {
    "metals and vias": "m1 m2 m3 m4 m5 via via2 via3 via4 ct",
    "wells": "dnwell nwell hvtp hvtr lvtn ncm",
    "transistors and contacts": "difftap tunm poly rpm varac n_psd npc licon",
    "high voltage": "hvi hvnwell hvdifftap hvntm hvpoly hv_dotdash vhvi pwres",
    "pads and special parts": "physical laser_fuse other hv polyimide vpp_capacitor photo vpp "
                              "indm nsm pad rdl",
}
CHECKS = {"width": "width", "space": "spacing", "separation": "spacing", "sep": "spacing",
          "isolated": "spacing", "notch": "spacing", "enclosing": "enclosure", "enclosed": "enclosure"}
CHECK = r"\.(%s)\(([^()]*)\)" % "|".join(CHECKS)
INPUT = r"^(\w+)\s*=\s*input\(\s*(\d+)\s*,\s*(\d+)\s*\)$"
NUMBER = r"^(\w+)\s*=\s*([\d.]+)\.um$"
# The dataset has several names for the same layer.
SAME = {"nw": "nwell", "li1": "li", "met2": "m2", "poly1": "poly", "hv_nw": "hvnwell",
        "hvnw": "hvnwell", "v1": "via", "v2": "via2", "v3": "via3", "v4": "via4",
        "dnw_c": "dnw", "lic_sl": "licon"}


def clean(code):
    """The rule's own lines, without comments, descriptions and helpers it never calls."""
    lines = [re.sub(r"(^|\s+)#.*$", "", line).rstrip() for line in code.splitlines()]
    code = "\n".join(line for line in lines if line and not line.startswith(("source", "report")))
    code = re.sub(r'\s*\.output\(\s*"[^"]*"\s*(,\s*"[^"]*"\s*)?\)', '.output("NAME")', code)
    for helper in re.findall(r"^def (\w+).*?^\s*end$", code, re.S | re.M):
        if len(re.findall(rf"\b{helper}\b", code)) == 1:
            code = re.sub(rf"^def {helper}\b.*?^\s*end\n?", "", code, flags=re.S | re.M)
    return code


def read_rule(task):
    code = clean(task["gold_drc"])
    lines = code.splitlines()
    numbers = {m[1]: float(m[2]) for m in (re.match(NUMBER, line) for line in lines) if m}
    kinds, limits = set(), set()
    for name, arguments in re.findall(CHECK, code):
        kinds.add(CHECKS[name])
        for word in (word.strip() for word in arguments.split(",")):
            if m := re.match(r"^([\d.]+)\.um$", word):
                limits.add(float(m[1]))
            elif word in numbers:
                limits.add(numbers[word])
    # Easy: every check measures drawn layers directly, without making new shapes first.
    rest = [line for line in lines if not re.match(INPUT, line) and not re.match(NUMBER, line)]
    one = r"\w+\.\w+\(\s*[\w., ]*\)"
    easy = all(re.match(rf"^({one}|\({one} \+ {one}\)|\(\w+ [-&] \w+\))\.output\(", line)
               for line in rest)
    section = re.sub(r"^\d+_", "", task["problem_id"])
    name = section.replace("_dotdash", "", 1).removesuffix("_AL")
    area = [area for area, names in AREAS.items() if name in names.split()]
    layers = {f"{m[2]}/{m[3]}": SAME.get(m[1].lower(), m[1].lower())
              for m in (re.match(INPUT, line) for line in lines) if m}
    usable = (len(kinds) == len(limits) == 1 and "sized(-" not in code and area
              and "exactly" not in task["nl_description"]
              and task["problem_id"] not in UNCLEAR)
    return usable and {"id": task["problem_id"], "area": area[0], "easy": easy,
                       "type": kinds.pop(), "limit_nm": round(limits.pop() * 1000),
                       "words": " ".join(task["nl_description"].split()),
                       "layers": layers, "code": code}


def read_shapes(gds):
    """{layer: shapes in nm}, as drawn: touching shapes are not merged."""
    drawing = kdb.Layout()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "layout.gds")
        path.write_bytes(gds)
        drawing.read(str(path))
    assert drawing.dbu == 0.001
    shapes = {}
    for index in drawing.layer_indexes():
        layer, found = drawing.get_info(index), []
        region = kdb.Region(drawing.top_cell().begin_shapes_rec(index))
        region.merged_semantics = False
        for polygon in region.each():
            assert polygon.holes() == 0
            box = polygon.bbox()
            found.append([box.left, box.bottom, box.right, box.top] if polygon.is_box()
                         else [[p.x, p.y] for p in polygon.each_point_hull()])
        if found:
            shapes[f"{layer.layer}/{layer.datatype}"] = found
    return shapes


def clash(a, b):
    """Do two sets of layers give one number two names, or one name two numbers?"""
    return any(number in b and b[number] != name or
               any(name == other and number != n for n, other in b.items())
               for number, name in a.items())


def pick_rules(rules, layouts, rnd):
    # A rule applies to a layout with all the layers of one of its own failing layouts.
    failing = {id: {frozenset(l["shapes"]) for l in found if l["label"]}
               for id, found in layouts.items()}

    def score(ids):
        found = [set(l["shapes"]) for id in ids for l in layouts[id]]
        return sum(any(f <= layers for f in failing[id]) for id in ids for layers in found) / len(found)

    best, pool = (0, []), list(rules)
    for _ in range(TRIES):
        rnd.shuffle(pool)
        picked, used, left = [], {}, {**dict.fromkeys(AREAS, 10), True: 25, False: 25}
        for id in pool:
            rule = rules[id]
            if left[rule["area"]] and left[rule["easy"]] and not clash(rule["layers"], used):
                picked.append(id)
                used |= rule["layers"]
                left[rule["area"]] -= 1
                left[rule["easy"]] -= 1
        types = collections.Counter(rules[id]["type"] for id in picked)
        if len(picked) == 50 and min(types.values()) >= 8:
            best = max(best, (score(picked), sorted(picked)))
    return best


def main():
    import pyarrow.parquet as pq
    tasks = pq.read_table(DATA / "tasks.parquet").to_pylist()[:SKYWATER]
    rules = {rule["id"]: rule for rule in map(read_rule, tasks) if rule}
    layouts = collections.defaultdict(list)
    for case in pq.read_table(DATA / "testcases.parquet").to_pylist():
        if case["problem_id"] in rules:
            layouts[case["problem_id"]].append({
                "id": f"{case['problem_id'][:4]}/{case['testcase_id']}", "rule": case["problem_id"],
                "label": case["label"], "shapes": read_shapes(case["gds"])})
    rules = {id: rule for id, rule in rules.items()
             if min(sum(l["label"] == label for l in layouts[id]) for label in (0, 1)) >= 2}
    rnd = random.Random(SEED)
    score, picked = pick_rules(rules, layouts, rnd)
    more = {id for area in AREAS
            for id in rnd.sample([id for id in picked if rules[id]["area"] == area], 2)}
    chosen = [layout for id in picked for label in (0, 1)
              for layout in rnd.sample([l for l in layouts[id] if l["label"] == label],
                                       2 if id in more else 1)]
    SAMPLE.write_text(json.dumps({"rules": [rules[id] for id in picked], "layouts": chosen},
                                 indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rules)} usable rules. Picked {len(picked)} rules and {len(chosen)} layouts. "
          f"{score:.1f} rules apply to each layout.")


if __name__ == "__main__":
    main()
