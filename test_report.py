"""Tests the metrics on made-up answers with known scores."""
import csv
import json

import pytest

import report


def record(layout, wording, run, passes, measured=None, rule="width", limit=100):
    answer = {"explanation": "x", "claims": {"rule_type": rule, "limit_nm": limit,
                                             "exact_limit_passes": True},
              "prediction": {"passes": passes, "measured_nm": measured}}
    return {"model": "m", "layout": layout, "wording": wording, "run": run,
            "answer": json.dumps(answer)}


# w01 passes in KLayout. w03 fails with 99 nm.
RECORDS = [
    record("w01", 1, 1, True), record("w01", 1, 2, True),
    record("w01", 2, 1, True), record("w01", 2, 2, True),
    record("w01", 3, 1, True), record("w01", 3, 2, True, limit=90),   # wrong claim
    record("w03", 1, 1, False, 99), record("w03", 1, 2, False, 98),   # within 1 nm
    record("w03", 2, 1, True), record("w03", 2, 2, True),             # wrong verdict
    record("w03", 3, 1, False, 99),
    {**record("w03", 3, 2, False, 99), "answer": "I can't help"},     # unusable
]


@pytest.fixture(scope="module")
def rows():
    return report.score(RECORDS)


def test_metrics(rows):
    result = report.metrics(rows)
    assert result["Prediction accuracy"] == (9, 12)
    assert result["  on passing layouts"] == (6, 6)
    assert result["  on failing layouts"] == (3, 6)
    assert result["  with wording 2"] == (2, 4)
    assert sum(row["claims_ok"] for row in rows) == 10
    assert result["Measurement accuracy"] == (3, 6)
    assert result["Consistency"] == (5.5, 6)  # one of the six pairs is split
    assert result["Robustness"] == (1, 2)     # w03 changes with the wording


def test_failures_keep_the_causes_a_person_filled_in(rows, tmp_path, monkeypatch):
    monkeypatch.setattr(report, "FAILURES", tmp_path / "failures.csv")
    found = report.failures(rows)
    assert [(f["layout"], f["wording"], f["run"], f["wrong"]) for f in found] == [
        ("w01", "3", "2", "claims"),
        ("w03", "2", "1", "verdict measurement"), ("w03", "2", "2", "verdict measurement"),
        ("w03", "3", "2", "verdict claims measurement")]
    found[0]["cause"] = "Misread the rule"
    with report.FAILURES.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, report.COLUMNS)
        writer.writeheader()
        writer.writerows(found)
    report.save_failures(report.failures(rows))
    with report.FAILURES.open(encoding="utf-8-sig", newline="") as file:
        assert [row["cause"] for row in csv.DictReader(file)] == ["Misread the rule", "", "", ""]
