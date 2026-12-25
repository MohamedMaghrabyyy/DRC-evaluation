import pytest

import checker
from checker import check, check_many
from layouts import LAYOUTS

BOX = [[0, 0, 200, 200]]
OUTSIDE = "a via is not fully covered by metal"

# Every layout solved by hand, to show that rules.drc and the checker are right.
# None means it passes. A number is the smallest distance that breaks the rule, in nm.
SOLVED_BY_HAND = {
    "w01": None, "w02": None, "w03": 99, "w04": 60, "w05": 80,
    "w06": None, "w07": 80, "w08": None, "w09": 80, "w10": None,
    "s01": None, "s02": None, "s03": 99, "s04": 80, "s05": 50,
    "s06": None, "s07": 85, "s08": None, "s09": 80, "s10": None,
    "e01": None, "e02": None, "e03": 49, "e04": 30, "e05": 0,
    "e06": OUTSIDE, "e07": OUTSIDE, "e08": None, "e09": 30, "e10": None,
    # Not one of the 30: 67 across and 74 up is 99.8, too close but rounds to 100.
    "diagonal-just-below": 100,
}
EXTRA = {"id": "diagonal-just-below", "rule": "spacing",
         "metal1": [[0, 0, 200, 200], [267, 274, 467, 474]], "via1": []}


@pytest.fixture(scope="module")
def results():
    """One KLayout run for all the solved layouts."""
    layouts = [*LAYOUTS, EXTRA]
    answers = check_many([(l["rule"], l["metal1"], l["via1"]) for l in layouts])
    return {layout["id"]: answer for layout, answer in zip(layouts, answers)}


def test_every_layout_is_solved_by_hand(results):
    assert set(results) == set(SOLVED_BY_HAND)


@pytest.mark.parametrize("name", SOLVED_BY_HAND)
def test_klayout_agrees_with_the_hand_worked_result(results, name):
    expected, result = SOLVED_BY_HAND[name], results[name]
    assert result["passes"] == (expected is None)
    assert result["measured_nm"] == (None if expected is OUTSIDE else expected)
    assert (result["vias_outside_metal"] > 0) == (expected is OUTSIDE)


def test_answers_come_from_rules_drc(tmp_path, monkeypatch):
    """Change the width limit in a copy of rules.drc: the answer must change with it."""
    text = checker.RULES.read_text(encoding="utf-8")
    assert "metal1.width(0.1.um)" in text
    changed = tmp_path / "rules.drc"
    changed.write_text(text.replace("metal1.width(0.1.um)", "metal1.width(0.3.um)"), encoding="utf-8")
    monkeypatch.setattr(checker, "RULES", changed)
    result = check("width", BOX)  # 200 nm wide: passes at 100, fails at 300
    assert (result["passes"], result["measured_nm"]) == (False, 200)


def test_broken_rules_are_an_error_not_a_pass(tmp_path, monkeypatch):
    broken = tmp_path / "rules.drc"
    broken.write_text('raise "broken"', encoding="utf-8")
    monkeypatch.setattr(checker, "RULES", broken)
    with pytest.raises(RuntimeError, match="rules.drc failed"):
        check("width", BOX)


def test_missing_klayout_app_is_an_error(monkeypatch):
    monkeypatch.setenv("KLAYOUT_APP", "no-such-app.exe")
    with pytest.raises(RuntimeError, match="KLayout app not found"):
        check("width", BOX)


@pytest.mark.parametrize("args, message", [
    pytest.param(("colour", BOX), "unknown rule", id="unknown-rule"),
    pytest.param(("width", []), "no metal1", id="no-metal"),
    pytest.param(("width", [[200, 0, 0, 200]]), "x1 < x2", id="reversed-box"),
    pytest.param(("width", [[0, 0, 99]]), "4 numbers", id="short-box"),
    pytest.param(("enclosure", BOX), "needs via1", id="enclosure-without-vias"),
])
def test_invalid_input_is_rejected(args, message):
    with pytest.raises(ValueError, match=message):
        check(*args)
