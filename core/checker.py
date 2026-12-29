"""Runs rules.drc on layouts with the KLayout app and reads back the violations.

There are no rules or limits in this file. They are all in rules.drc.
"""
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import klayout.db as kdb
import klayout.rdb as rdb
from dotenv import load_dotenv

HERE = Path(__file__).parent
RULES = HERE / "rules.drc"
DBU = 0.001  # 1 database unit = 1 nm
GAP = 10_000  # nm between layouts in one run, so they cannot affect each other

# The names rules.drc gives its results: too-small distances, then stray vias.
OUTPUTS = {"width": ("M1.W.1", None),
           "spacing": ("M1.S.1", None),
           "enclosure": ("V1.EN.1", "V1.EN.1.outside")}

load_dotenv(HERE.parent / ".env")


def validate(rule, metal1, via1):
    if rule not in OUTPUTS:
        raise ValueError(f"unknown rule: {rule}")
    if not metal1:
        raise ValueError("layout has no metal1 shapes")
    if rule == "enclosure" and not via1:
        raise ValueError("enclosure needs via1 shapes")
    for box in [*metal1, *via1]:
        if len(box) != 4 or box[0] >= box[2] or box[1] >= box[3]:
            raise ValueError("each box needs 4 numbers with x1 < x2 and y1 < y2")


def run_rules(gds, report, rules=None):
    """Run a rule file (rules.drc by default) in the KLayout app. The pip package cannot run .drc files."""
    rules = Path(rules or RULES)
    app = os.getenv("KLAYOUT_APP") or shutil.which("klayout_app") or shutil.which("klayout")
    if not app or not Path(app).is_file():
        raise RuntimeError("KLayout app not found: set KLAYOUT_APP in .env")
    done = subprocess.run([app, "-b", "-rd", f"input={gds}", "-rd", f"output={report}",
                           "-r", str(rules)],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
    if done.returncode != 0 or not Path(report).is_file():
        raise RuntimeError(f"{rules.name} failed in KLayout: {done.stderr.strip()}")


def distance(pair):
    """Distance in whole nm between the two edges KLayout marked.

    KLayout's own pair.distance() gives 0 when two corners are only just too
    close, because the marked edges shrink to single points.
    """
    a, b = pair.first.bbox(), pair.second.bbox()
    dx = max(a.left - b.right, b.left - a.right, 0)
    dy = max(a.bottom - b.top, b.bottom - a.top, 0)
    return round(math.hypot(dx, dy))


def check_many(layouts):
    """Check (rule, metal1, via1) layouts in one KLayout run, which takes seconds to start.

    All numbers in nm. Returns one result per layout.
    """
    for layout in layouts:
        validate(*layout)
    return run_many(layouts)


def check_all_rules(layouts):
    """Check (metal1, via1) layouts against every rule in one KLayout run.

    Returns one {rule: result} per layout. Vias are optional: KLayout finds no
    enclosure problem in a layout without any.
    """
    for metal1, via1 in layouts:
        validate("width", metal1, via1)  # checks the boxes
    results = iter(run_many([(rule, metal1, via1) for metal1, via1 in layouts for rule in OUTPUTS]))
    return [{rule: next(results) for rule in OUTPUTS} for _ in layouts]


def run_many(layouts):
    """The KLayout run behind check_many and check_all_rules."""
    if not layouts:
        return []
    marks = find_marks([(metal1, via1) for _, metal1, via1 in layouts])

    answers = []
    for column, (rule, _, _) in enumerate(layouts):
        for name in OUTPUTS[rule]:
            if name and name not in marks:
                raise RuntimeError(f"rules.drc has no output called {name}")
        too_small, stray = OUTPUTS[rule]
        found = [{"measured_nm": distance(p), "where": str(p.bbox())}
                 for p in marks[too_small][column]]
        outside = len(marks[stray][column]) if stray else 0
        answers.append({"passes": not found and outside == 0,
                        "measured_nm": min((f["measured_nm"] for f in found), default=None),
                        "vias_outside_metal": outside, "violations": found})
    return answers


def find_marks(layouts, rules=None):
    """Run a rule file (rules.drc by default) on (metal1, via1) layouts, in one KLayout run.

    Returns {output name: [the shapes KLayout marked in each layout]}.
    """
    if not layouts:
        return {}

    # Put the layouts side by side in one drawing, each in its own column.
    left = [min(b[0] for b in [*metal1, *via1]) for metal1, via1 in layouts]
    right = [max(b[2] for b in [*metal1, *via1]) for metal1, via1 in layouts]
    pitch = max(r - l for l, r in zip(left, right)) + GAP
    drawing = kdb.Layout()
    drawing.dbu = DBU
    top = drawing.create_cell("TOP")
    layers = drawing.layer(1, 0), drawing.layer(2, 0)
    for column, (metal1, via1) in enumerate(layouts):
        for layer, boxes in zip(layers, (metal1, via1)):
            for box in boxes:
                top.shapes(layer).insert(kdb.Box(*box).moved(column * pitch - left[column], 0))

    report = rdb.ReportDatabase("")
    with tempfile.TemporaryDirectory() as folder:
        gds, results = Path(folder, "layouts.gds"), Path(folder, "report.lyrdb")
        drawing.write(str(gds))
        run_rules(gds, results, rules)
        report.load(str(results))

    # Sort what KLayout reported by output name and column.
    marks = {category.name(): [[] for _ in layouts] for category in report.each_category()}
    for category in report.each_category():
        for item in report.each_item_per_category(category.rdb_id()):
            for value in item.each_value():
                shape = value.edge_pair() if value.is_edge_pair() else value.polygon()
                shape = shape.to_itype(DBU)
                column = shape.bbox().left // pitch
                back = kdb.Trans(left[column] - column * pitch, 0)
                marks[category.name()][column].append(shape.transformed(back))

    return marks


def check(rule, metal1, via1=()):
    """Check one layout. Returns verdict, measured value and violations."""
    return check_many([(rule, metal1, via1)])[0]
