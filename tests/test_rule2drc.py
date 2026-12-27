"""Tests the Rule2DRC test. No API calls."""
import json
from collections import Counter
from types import SimpleNamespace

import jsonschema
import pytest

import rule2drc


def right_answer(layout, **changes):
    """An answer that agrees with KLayout, except for the given rules."""
    answer = {name: {"explanation": "x", "rule_type": rule["type"], "limit_nm": rule["limit_nm"],
                     "exact_limit_passes": True, **rule2drc.truth()[layout][name]}
              for name, rule in rule2drc.rules().items()}
    for name, change in changes.items():
        answer[name] = {**answer[name], **change}
    return answer


def record(layout, wording, answer):
    return {"model": "m", "layout": layout, "wording": wording, "answer": json.dumps(answer),
            "input_tokens": 0, "output_tokens": 0}


def test_sample_is_balanced():
    rules, layouts = rule2drc.sample()["rules"], rule2drc.sample()["layouts"]
    assert (len(rules), len(layouts)) == (50, 120)
    assert set(Counter(rule["area"] for rule in rules).values()) == {10}
    assert Counter(rule["easy"] for rule in rules) == {True: 25, False: 25}
    assert Counter(layout["label"] for layout in layouts) == {0: 60, 1: 60}
    assert {(l["rule"], l["label"]) for l in layouts} == {(r["id"], n) for r in rules for n in (0, 1)}


def test_no_layer_has_two_names():
    pairs = {pair for rule in rule2drc.sample()["rules"] for pair in rule["layers"].items()}
    numbers, names = zip(*pairs)
    assert len(set(numbers)) == len(set(names)) == len(pairs)


def test_klayout_agrees_with_the_dataset():
    names = {rule["id"]: name for name, rule in rule2drc.rules().items()}
    wrong = [layout["id"] for layout in rule2drc.sample()["layouts"]
             if rule2drc.truth()[layout["id"]][names[layout["rule"]]]["passes"] == bool(layout["label"])]
    assert wrong == []


def test_layouts_side_by_side_do_not_affect_each_other():
    layouts = rule2drc.sample()["layouts"][::12]
    together = [rule2drc.truth()[layout["id"]] for layout in layouts]
    assert rule2drc.run_klayout([layout["shapes"] for layout in reversed(layouts)])[::-1] == together


SIZE = 100_000  # nm, larger than every limit
ALL = [-SIZE, -SIZE, 4 * SIZE, 4 * SIZE]


def width(layer, **others):
    """A box that is d nm wide. others are layers that the rule needs to be present."""
    return lambda d: {layer: [0, 0, d, SIZE], **others}


def spacing(left, right=None, **others):
    """Two boxes d nm apart, on one layer or on two. "a+b" draws the same box on both layers."""
    def build(d):
        a, b = [0, 0, SIZE, SIZE], [SIZE + d, 0, 2 * SIZE + d, SIZE]
        if right is None:
            return {left: [a, b], **others}
        return {**dict.fromkeys(left.split("+"), a), **dict.fromkeys(right.split("+"), b), **others}
    return build


def enclosure(outer, inner, size=SIZE, **others):
    """A box with d nm of the outer layer on every side."""
    return lambda d: {outer: [-d, -d, size + d, size + d],
                      **dict.fromkeys(inner.split("+"), [0, 0, size, size]), **others}


# Drawn by hand from each rule's meaning. A rule with several checks gets several layouts.
LIMIT_LAYOUTS = {
    "0027": [spacing("ncm")],
    "0028": [spacing(a, b) for a in ("diff", "poly", "li", "m1") for b in ("dt", "ft")],
    "0048": [enclosure("pim", "fuse")],
    "0050": [width("pad_open", pim=ALL)],
    "0051": [enclosure("pim", "laser_tgt")],
    "0055": [spacing("pmm", "rdl")],
    "0058": [spacing("cap", other) for other in ("li", "m1", "m2")],
    "0060": [spacing("cap")],
    "0065": [width("dnw")],
    "0066": [spacing("dnw")],
    "0070": [enclosure("nwell", "dnw")],
    "0071": [spacing("nwell")],
    "0072": [spacing("nwell", "dnw")],
    "0079": [enclosure("hvtp", "pfet")],
    "0080": [width("hvtp")],
    "0082": [spacing("pfet", "hvtp")],
    "0093": [spacing("lvtn", "nwell", ce=ALL)],
    "0095": [spacing("lvtn")],
    "0104": [spacing("diff"), spacing("tap"), spacing("diff", "tap")],
    "0109": [width("diff"), width("tap")],
    "0110": [enclosure("tunm", "poly+diff")],
    "0114": [spacing("tunm", "poly+diff")],
    "0122": [width("rpm")],
    "0124": [spacing("rpm", "poly")],
    "0125": [spacing("rpm")],
    "0156": [enclosure("diff", "licon")],
    "0159": [spacing("licon+poly", "psdm")],
    "0161": [spacing("licon")],
    "0182": [spacing("m1")],
    "0192": [enclosure("m2", "via")],
    "0196": [spacing("m2")],
    "0198": [enclosure("m2", "via2")],
    "0199": [enclosure("m2", "via2", size=1500, mt=ALL)],
    "0200": [spacing("via2", m2=ALL)],
    "0208": [width("indm")],
    "0216": [enclosure("m4", "via3")],
    "0217": [spacing("m4")],
    "0220": [width("m5")],
    "0221": [spacing("m5")],
    "0226": [spacing("pad_dg")],
    "0239": [spacing("hvnwell", "nwell")],
    "0259": [spacing("hvntm")],
    "0261": [width("poly", diff=ALL, hvi=ALL)],
    "0265": [spacing("shv_nw", "nwell")],
    "0266": [spacing("hv_sd", "diff")],
    "0267": [spacing("hv_dev+hv_sd", "diff")],
    "0270": [spacing("hv_ndev+hv_sd", "nwell")],
    "0271": [spacing("hvp", "diff")],
    "0272": [spacing("hvp", "nwell")],
    "0273": [enclosure("nwell", "hvp")],
}


def test_klayout_proves_the_facts_of_every_rule():
    """Exactly at the limit passes. 1 nm less fails, and KLayout measures that distance."""
    cases = []
    for name, rule in rule2drc.rules().items():
        numbers = {layer: number for number, layer in rule["layers"].items()}
        for build in LIMIT_LAYOUTS[rule["id"][:4]]:
            assert build.__qualname__.split(".")[0] == rule["type"]
            for less in (0, 1):
                shapes = {numbers[layer]: found if isinstance(found[0], list) else [found]
                          for layer, found in build(rule["limit_nm"] - less).items()}
                right = {"passes": not less, "measured_nm": rule["limit_nm"] - 1 if less else None}
                cases.append((name, rule["id"], less, shapes, right))
    results = rule2drc.run_klayout([shapes for *_, shapes, _ in cases])
    wrong = [(id, less, result[name]) for (name, id, less, _, right), result in zip(cases, results)
             if result[name] != right]
    assert wrong == []
    assert len({name for name, *_ in cases}) == 50


def test_question_has_every_rule_and_no_hint():
    for layout in rule2drc.sample()["layouts"]:
        for wording in rule2drc.WORDINGS:
            text = rule2drc.question(layout, wording)
            assert not any(hint in text for hint in (layout["id"], layout["rule"], "NAME",
                                                     "_pass_", "_fail_"))
    for name, rule in rule2drc.rules().items():
        assert rule2drc.code(name) in rule2drc.rules_text(1)
        assert f"{name}: {rule['words']}" in rule2drc.rules_text(2)


def test_answer_format():
    layout = rule2drc.sample()["layouts"][0]["id"]
    schema = rule2drc.answer_format()["schema"]
    jsonschema.validate(right_answer(layout), schema)
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({k: v for k, v in right_answer(layout).items() if k != "R7"}, schema)


def test_run_saves_answers_and_stops_at_the_cost_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(rule2drc, "ANSWERS", tmp_path / "answers.jsonl")
    monkeypatch.setattr(rule2drc, "WORKERS", 1)
    monkeypatch.setattr(rule2drc, "MAX_COST", 0.10)
    seen = []

    def create(**request):
        seen.append(request)
        return SimpleNamespace(output_text="{}", status="completed",  # 0.05 dollars each
                               usage=SimpleNamespace(input_tokens=0, output_tokens=100_000))

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    calls = rule2drc.plan("m")
    assert len(calls) == 240
    assert [c["wording"] for c in calls[:2]] == [1, 2] and calls[0]["layout"] == calls[1]["layout"]
    rule2drc.run(client, calls)
    assert len(seen) == 2
    assert set(seen[0]) == {"model", "input", "text"}  # no tools
    assert rule2drc.plan("m") == calls[2:]


def test_metrics_and_failures(tmp_path, monkeypatch):
    names = {rule["id"]: name for name, rule in rule2drc.rules().items()}
    layout = next(l for l in rule2drc.sample()["layouts"] if l["rule"] == "0220_m5_dotdash" and l["label"])
    own, id = names["0220_m5_dotdash"], layout["id"]
    truth = rule2drc.truth()[id]
    broken = sum(not r["passes"] for r in truth.values())
    other = next(name for name, r in truth.items() if r["passes"])
    rows = rule2drc.score([
        record(id, 1, right_answer(id)),
        record(id, 2, right_answer(id, **{own: {"passes": True, "measured_nm": None, "limit_nm": 1},
                                          other: {"passes": False, "measured_nm": 0}}))])
    result = rule2drc.metrics(rows)
    assert result["Explanation accuracy (per rule)"] == (99, 100)
    assert result["  easy rules, explanation"] == (49, 50)
    assert result["  complex rules, explanation"] == (50, 50)
    assert result["  easy rules"] == (1, 2)
    assert result["Prediction, the layout's own rule"] == (1, 2)
    assert result["All 50 rules right"] == (1, 2)
    assert result["Broken rules it found"] == (2 * broken - 1, 2 * broken)
    assert result["Problems it made up"] == (1, 2 * (50 - broken))
    assert result["Robustness, own rule"] == result["Robustness, all 50 rules"] == (0, 1)
    monkeypatch.setattr(rule2drc, "FAILURES", tmp_path / "failures.csv")
    assert {f["wrong"] for f in rule2drc.save_failures(rows)} == {"facts passes measured", "passes"}


def test_unusable_answer_counts_as_wrong():
    id = rule2drc.sample()["layouts"][0]["id"]
    rows = rule2drc.score([{**record(id, 1, {}), "answer": "I can't help"}])
    assert not any(row["passes_ok"] or row["facts_ok"] for row in rows)
