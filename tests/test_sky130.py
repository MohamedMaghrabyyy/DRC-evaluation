"""Tests the SkyWater test on small layouts. No API calls. Needs sky130A_mr.drc."""
import json

import klayout.db as kdb
import pytest

import sky130

pytestmark = pytest.mark.skipif(not sky130.RULES.exists(), reason="sky130A_mr.drc not downloaded")

M1, VIA = (68, 20), (68, 44)


def layout(metal1, via1=()):
    shapes = {M1: [kdb.Polygon(kdb.Box(*box)) for box in metal1]}
    if via1:
        shapes[VIA] = [kdb.Polygon(kdb.Box(*box)) for box in via1]
    return shapes


CASES = {  # name: (layout, metal1 and via checks that must be broken)
    "width-at-limit": (layout([[0, 0, 140, 2000]]), set()),
    "width-below": (layout([[0, 0, 139, 2000]]), {"m1.1"}),
    "space-at-limit": (layout([[0, 0, 300, 2000], [440, 0, 740, 2000]]), set()),
    "space-below": (layout([[0, 0, 300, 2000], [439, 0, 739, 2000]]), {"m1.2"}),
    "area-below": (layout([[0, 0, 200, 414]]), {"m1.6"}),
    "enclosure-below": (layout([[946, 700, 1450, 1450]], [[1000, 1000, 1150, 1150]]), {"via.4a"}),
    "several": (layout([[0, 0, 135, 900], [270, 0, 900, 900]], [[320, 300, 470, 450]]),
                {"m1.1", "m1.2", "via.4a"}),
}
NAMES = {"m1.1", "m1.2", "m1.6", "via.2", "via.4a", "via.4a_a", "via.5a"}


@pytest.fixture(scope="module")
def klayout():
    return sky130.run_klayout([case[0] for case in CASES.values()])


def test_every_check_runs_and_is_in_the_code(klayout):
    assert len(klayout[0]) == 261
    assert all(f'"{name}"' in sky130.code() for name in klayout[0])


def test_known_layouts(klayout):
    found = {name: set(broken) & NAMES for name, broken in zip(CASES, klayout[1])}
    assert found == {name: expected for name, (_, expected) in CASES.items()}


def test_layout_text_shows_boxes_and_corners():
    corner = kdb.Polygon([kdb.Point(0, 0), kdb.Point(0, 9), kdb.Point(9, 0)])
    text = sky130.layout_text({M1: [kdb.Polygon(kdb.Box(0, 0, 5, 7)), corner]})
    assert text == "m1 (68/20): [[0, 0, 5, 7], [[0, 0], [0, 9], [9, 0]]]"


def test_metrics():
    def said(name, *checks):
        return {"layout": name, "answer": json.dumps({"explanation": "", "broken_checks": checks})}

    results = {"a": [], "b": ["m1.1", "m1.2"], "c": ["m5.x"], "d": []}
    records = [said("a"), said("b", "m1.1", "made.up"), said("c"), {"layout": "d", "answer": ""}]
    every = sky130.metrics(records, results)
    assert every["Exactly right"] == (1, 4)
    assert every["Broken checks found"] == (1, 3)
    assert every["Reported checks that are real"] == (1, 2)
    assert every["Failing layouts noticed"] == (1, 2)
    assert every["Unusable answers"] == (1, 4)
    assert sky130.metrics(records, results, sky130.FLOATING)["Exactly right"] == (2, 4)


def test_explanation_metrics():
    record = {"layout": "a", "answer": json.dumps({
        "explanation": "m1.1: A box is 135 nm wide, below 0.14 \u00b5m. m1.2: Boxes are 0.1 \u00b5m "
                       "apart, below 0.15 \u00b5m. licon.1: 1,530 nm long, not 170 nm. "
                       "li.1: 0.13 \u00b5m wide, below 0.17 \u00b5m. li.5: Bare at x=630\u2013800 nm. m1.6: Its area is 0.0189 \u00b5m\u00b2.",
        "broken_checks": ["m1.1", "m1.2", "licon.1", "li.1", "li.5", "m1.6"]})}
    assert sky130.quoted(record) == {"m1.1": [135, 140], "m1.2": [100, 150],
                                     "licon.1": [1530, 170], "li.1": [130, 170]}
    distances = {"a": {"m1.1": 135, "m1.2": 90, "licon.1": 1530}}
    assert sky130.explanation_metrics([record], distances) == {
        "Explanation accuracy": (3, 4), "Measurement accuracy": (2, 3),
        "Distances for unbroken checks": (1, 4)}


def test_marked_lengths(klayout):
    marks = []
    sky130.run_klayout([CASES["width-below"][0], CASES["space-below"][0]], marks=marks)
    lengths = {(number, check): sky130.mark_length(shape) for number, check, shape in marks
               if check in ("m1.1", "m1.2")}
    assert lengths == {(0, "m1.1"): 139, (1, "m1.2"): 139}


def test_sample_has_every_failing_layout_and_as_many_passing_ones():
    results = sky130.truth()["layouts"]
    sample = sky130.sample_layouts()
    assert len(sample) == len(set(sample)) == 162
    assert {name for name in sample if results[name]} == {name for name in results if results[name]}


@pytest.mark.parametrize("version", ["code30", "easy30"])
def test_cut_code_gives_the_same_results_as_the_whole_file(version, tmp_path):
    checks = sky130.shown_checks(version)
    assert len(checks) == 30
    rules = tmp_path / "cut.drc"
    rules.write_text(sky130.cut_code(checks), encoding="utf-8")
    files, names = sky130.layout_files(), sky130.sample_layouts()
    texts, broken = sky130.run_klayout([sky130.read_layout(files[n]) for n in names], rules)
    assert set(texts) == checks
    whole = sky130.truth()["layouts"]
    assert broken == [sorted(set(whole[n]) & checks) for n in names]
