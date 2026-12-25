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


def test_exact_limit_passes_and_1nm_less_fails():
    """KLayout proves the limits for rules on drawn layers, one of every type."""
    names = {rule["id"][:4]: name for name, rule in rule2drc.rules().items()}
    def probe(short, build):
        rule = rule2drc.rules()[names[short]]
        layers = list(rule["layers"])
        return [(names[short], build(layers, rule["limit_nm"] - less)) for less in (0, 1)]
    cases = [
        *probe("0220", lambda l, d: {l[0]: [[0, 0, d, 9000]]}),
        *probe("0221", lambda l, d: {l[0]: [[0, 0, 5000, 5000], [5000 + d, 0, 10000 + d, 5000]]}),
        *probe("0266", lambda l, d: {l[0]: [[0, 0, 5000, 5000]], l[1]: [[5000 + d, 0, 9000 + d, 5000]]}),
        *probe("0216", lambda l, d: {l[0]: [[-d, -d, 500 + d, 500 + d]], l[1]: [[0, 0, 500, 500]]})]
    results = rule2drc.run_klayout([shapes for _, shapes in cases])
    assert [result[name]["passes"] for (name, _), result in zip(cases, results)] == [True, False] * 4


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
