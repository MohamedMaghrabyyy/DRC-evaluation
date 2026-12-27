"""Tests the prompts and the saving of answers with a fake LLM. No API calls."""
import json
from types import SimpleNamespace

import jsonschema
import pytest

import prompts
import run_eval
from explain import parse
from layouts import LAYOUTS


class FakeClient:
    def __init__(self, fail_on=()):
        self.seen, self.fail_on = [], fail_on
        self.responses = self

    def create(self, **request):
        self.seen.append(request)
        if len(self.seen) in self.fail_on:
            raise ConnectionError
        return SimpleNamespace(output_text="{}", status="completed",
                               usage=SimpleNamespace(input_tokens=1, output_tokens=1))


@pytest.fixture(autouse=True)
def answers_file(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "ANSWERS", tmp_path / "results" / "answers.jsonl")


@pytest.mark.parametrize("rule, limit", [("width", 100), ("spacing", 100), ("enclosure", 50)])
def test_limits_and_code_come_from_rules_drc(rule, limit, tmp_path, monkeypatch):
    assert prompts.limit_nm(rule) == limit
    changed = tmp_path / "rules.drc"
    text = prompts.RULES.read_text(encoding="utf-8")
    changed.write_text(text.replace("0.1.um", "0.3.um").replace("0.05.um", "0.3.um"), encoding="utf-8")
    monkeypatch.setattr(prompts, "RULES", changed)
    assert "0.3.um" in prompts.wording(rule, 1)
    assert "300 nm" in prompts.wording(rule, 2)
    assert "300 nm" in prompts.wording(rule, 3)


def test_code_wording_shows_only_that_rule():
    assert prompts.rule_code("width").splitlines() == [
        "metal1 = input(1, 0)", 'metal1.width(0.1.um).output("M1.W.1")']
    assert prompts.rule_code("enclosure").count(".output(") == 2


def test_prompt_never_shows_the_layout_id():
    for layout in LAYOUTS:
        for number in prompts.WORDINGS:
            assert layout["id"] not in prompts.question(layout, number)


def test_full_plan_is_450_separate_calls():
    calls = run_eval.plan("some-model", prompts.WORDINGS, run_eval.RUNS)
    assert len({run_eval.key(c) for c in calls}) == len(calls) == 450


def test_saved_answers_are_not_asked_again_and_failures_are():
    client = FakeClient(fail_on=(7,))
    assert run_eval.run(client, run_eval.plan("some-model", (1,), 1)) == (29, 1)
    for request in client.seen:
        assert set(request) == {"model", "input", "text"}  # no tools
        assert request["text"] == {"format": prompts.ANSWER_FORMAT}
    assert len(run_eval.plan("some-model", (1,), 1)) == 1
    assert len(run_eval.plan("other-model", (1,), 1)) == 30


@pytest.mark.parametrize("prediction", [{"passes": True, "measured_nm": None},
                                        {"passes": False, "measured_nm": 99}])
def test_answer_format_matches_what_explain_reads(prediction):
    answer = {"explanation": "Metal1 must be at least 100 nm wide.",
              "claims": {"rule_type": "width", "limit_nm": 100, "exact_limit_passes": True},
              "prediction": prediction}
    jsonschema.validate(answer, prompts.ANSWER_FORMAT["schema"])
    assert parse(json.dumps(answer)) == answer


def test_answer_format_rejects_a_missing_field():
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate({"explanation": "x"}, prompts.ANSWER_FORMAT["schema"])


def test_english_wordings_give_no_extra_hints():
    for rule in prompts.CHECKS:
        for number in (2, 3):
            text = prompts.wording(rule, number).lower()
            assert not any(hint in text for hint in ("touch", "overlap", "merge", "diagonal", "one shape"))
