"""Tests the all-rules questions and their scoring. No API calls."""
import json
from types import SimpleNamespace

import jsonschema
import pytest

import prompts
import report
import report_all_rules
import run_eval
from checker import OUTPUTS, check_all_rules
from layouts import LAYOUTS

LIMITS = {"width": 100, "spacing": 100, "enclosure": 50}


def answer(**broken):
    """An answer that says only the given rules are broken, with their distances."""
    return json.dumps({
        "explanation": "x",
        "claims": {rule: {"limit_nm": n, "exact_limit_passes": True} for rule, n in LIMITS.items()},
        "predictions": {rule: {"passes": rule not in broken, "measured_nm": broken.get(rule)}
                        for rule in LIMITS}})


def record(layout, run, text):
    return {"model": "m", "layout": layout, "wording": 1, "run": run, "answer": text}


# w01 passes everything. w03 breaks only width, with 99 nm.
RECORDS = [record("w01", 1, answer()), record("w01", 2, answer(spacing=0)),
           record("w03", 1, answer(width=99)), record("w03", 2, answer()),
           record("w03", 3, "I can't help")]


@pytest.fixture(scope="module")
def rows():
    return report_all_rules.score_all(RECORDS)


def test_klayout_checks_one_layout_against_every_rule():
    metal1 = [[0, 0, 80, 1000], [130, 0, 330, 1000]]  # 80 nm wire, 50 nm gap
    both, no_vias = check_all_rules([(metal1, [[150, 100, 250, 200]]), ([[0, 0, 200, 200]], [])])
    assert {rule: (r["passes"], r["measured_nm"]) for rule, r in both.items()} == {
        "width": (False, 80), "spacing": (False, 50), "enclosure": (False, 20)}
    assert all(result["passes"] for result in no_vias.values())


def test_every_wording_has_every_rule_and_no_layout_id():
    code = prompts.all_rules_wording(1).splitlines()[1:]
    assert code == [line for line in prompts.RULES.read_text(encoding="utf-8").splitlines()
                    if "= input(" in line or ".output(" in line]
    for number in (2, 3):
        for rule in OUTPUTS:
            assert prompts.wording(rule, number) in prompts.all_rules_wording(number)
    for layout in LAYOUTS:
        for number in prompts.WORDINGS:
            assert layout["id"] not in prompts.all_rules_question(layout, number)


def test_answer_format():
    jsonschema.validate(json.loads(answer(width=99)), prompts.ALL_RULES_FORMAT["schema"])
    missing = json.loads(answer())
    del missing["predictions"]["spacing"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(missing, prompts.ALL_RULES_FORMAT["schema"])


def test_answers_go_in_their_own_file(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "ANSWERS", tmp_path / "one.jsonl")
    monkeypatch.setattr(run_eval, "ALL_RULES_ANSWERS", tmp_path / "all.jsonl")
    seen = []

    def create(**request):
        seen.append(request)
        return SimpleNamespace(output_text="{}", status="completed",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    assert len(run_eval.plan("m", prompts.WORDINGS, run_eval.RUNS, test="all")) == 450
    run_eval.run(client, run_eval.plan("m", (1,), 1, test="all"), test="all")
    assert not run_eval.ANSWERS.exists()
    assert len(run_eval.load_answers(test="all")) == 30
    assert run_eval.plan("m", (1,), 1, test="all") == []
    assert all(set(r) == {"model", "input", "text"} for r in seen)  # no tools
    assert all(r["text"] == {"format": prompts.ALL_RULES_FORMAT} for r in seen)


def test_metrics_for_every_rule(rows):
    assert [row["wrong"] for row in rows] == [
        [], ["spacing"], [], ["width"], ["width", "spacing", "enclosure"]]
    result = report_all_rules.all_metrics(rows)
    assert result["All rules right"] == (2, 5)
    assert result["Single rule verdicts"] == (10, 15)
    assert result["  wrong on passing rules"] == (3, 12)
    assert result["  wrong on broken rules"] == (2, 3)


def test_consistency_and_robustness_compare_all_the_rules_together():
    def ask(layout, wording, *answers):
        return [{**record(layout, run, text), "wording": wording}
                for run, text in enumerate(answers, 1)]

    rows = report_all_rules.score_all([
        *ask("w01", 1, answer(), answer(), answer(spacing=0)),   # 2 of 3 runs agree
        *ask("w01", 2, answer()), *ask("w01", 3, answer()),      # same usual answer: robust
        *ask("w03", 1, answer(width=99)), *ask("w03", 2, answer(width=99)),
        *ask("w03", 3, answer(width=99, spacing=0))])            # spacing changes: not robust
    result = report_all_rules.all_metrics(rows)
    assert result["Consistency"] == (pytest.approx(2 / 3 + 5), 6)
    assert result["Robustness"] == (1, 2)


def test_comparison_uses_only_the_rule_the_layout_tests():
    result = report.metrics(report.score(report_all_rules.target_records(RECORDS)))
    assert result["Prediction accuracy"] == (3, 5)  # the false spacing alarm on w01 is ignored
    assert result["Measurement accuracy"] == (1, 3)


def test_failures(rows):
    assert [(f["layout"], f["run"], f["klayout"], f["llm"])
            for f in report_all_rules.failures(rows)] == [
        ("w01", "2", "passes all", "breaks spacing (0)"),
        ("w03", "2", "breaks width (99)", "passes all"),
        ("w03", "3", "breaks width (99)", "unusable answer")]


def test_other_rules_plan_is_the_900_missing_questions(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "OTHER_RULES_ANSWERS", tmp_path / "other.jsonl")
    calls = run_eval.plan("m", prompts.WORDINGS, run_eval.RUNS, "other")
    assert len({run_eval.key(c) for c in calls}) == len(calls) == 900
    layouts = {layout["id"]: layout for layout in LAYOUTS}
    for call in calls:
        layout = layouts[call["layout"]]
        assert call["rule"] != layout["rule"]
        assert call["prompt"] == prompts.question({**layout, "rule": call["rule"]}, call["wording"])
    run_eval.OTHER_RULES_ANSWERS.write_text(json.dumps(calls[0]) + "\n", encoding="utf-8")
    assert len(run_eval.plan("m", prompts.WORDINGS, run_eval.RUNS, "other")) == 899


def test_separate_answers_are_put_together():
    def one(rule, passes, measured=None):
        return json.dumps({"explanation": "x",
                           "claims": {"rule_type": rule, "limit_nm": 100, "exact_limit_passes": True},
                           "prediction": {"passes": passes, "measured_nm": measured}})

    own = [record("w03", 1, one("width", False, 99)), record("w03", 2, one("width", False, 99)),
           record("w01", 1, one("width", True))]
    other = [{**record("w03", 1, one("spacing", True)), "rule": "spacing"},
             {**record("w03", 1, one("enclosure", True)), "rule": "enclosure"},
             {**record("w03", 2, one("spacing", False, 0)), "rule": "spacing"},
             {**record("w03", 2, "I can't help"), "rule": "enclosure"},
             {**record("w01", 1, one("spacing", False, 0)), "rule": "spacing"},
             {**record("w01", 1, one("enclosure", True)), "rule": "enclosure"},
             {**record("w04", 1, one("spacing", True)), "rule": "spacing"}]  # not complete
    rows = report_all_rules.score_all(report_all_rules.put_together(own, other))
    assert [(row["layout"], row["run"], row["wrong"]) for row in rows] == [
        ("w03", 1, []), ("w03", 2, ["width", "spacing", "enclosure"]), ("w01", 1, ["spacing"])]
