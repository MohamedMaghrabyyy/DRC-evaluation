import pytest

import checker
from checker import check, check_many

BOX = [[0, 0, 200, 200]]
VIA = [[100, 100, 200, 200]]

# A few small layouts solved by hand, to show that rules.drc and the checker are right.
KNOWN = [
    # name, rule, metal1, via1, passes, measured_nm
    ("width-exact-limit", "width", [[0, 0, 100, 1000]], [], True, None),
    ("width-1nm-below", "width", [[0, 0, 99, 1000]], [], False, 99),
    ("width-touching-boxes-merge", "width", [[0, 0, 60, 1000], [60, 0, 120, 1000]], [], True, None),
    ("width-l-shape-thin-arm", "width", [[0, 0, 200, 1000], [200, 0, 1000, 80]], [], False, 80),
    ("spacing-exact-limit", "spacing", [[0, 0, 200, 1000], [300, 0, 500, 1000]], [], True, None),
    ("spacing-1nm-below", "spacing", [[0, 0, 200, 1000], [299, 0, 499, 1000]], [], False, 99),
    ("spacing-diagonal", "spacing", [[0, 0, 200, 200], [260, 260, 460, 460]], [], False, 85),
    # 67 across and 74 up is 99.8: too close, but rounds to 100.
    ("spacing-diagonal-just-below", "spacing", [[0, 0, 200, 200], [267, 274, 467, 474]], [], False, 100),
    ("spacing-notch", "spacing", [[0, 0, 500, 100], [0, 0, 200, 500], [280, 0, 500, 500]], [], False, 80),
    ("enclosure-exact-limit", "enclosure", [[50, 50, 250, 250]], VIA, True, None),
    ("enclosure-1nm-below", "enclosure", [[51, 50, 250, 250]], VIA, False, 49),
    ("enclosure-via-partly-outside", "enclosure", [[150, 0, 400, 400]], VIA, False, None),
    ("enclosure-via-fully-outside", "enclosure", [[0, 0, 300, 300]], [[1000, 1000, 1100, 1100]], False, None),
]


@pytest.fixture(scope="module")
def results():
    """One KLayout run for all the known layouts."""
    answers = check_many([(rule, metal1, via1) for _, rule, metal1, via1, _, _ in KNOWN])
    return {case[0]: answer for case, answer in zip(KNOWN, answers)}


@pytest.mark.parametrize("name, passes, measured_nm",
                         [pytest.param(c[0], c[4], c[5], id=c[0]) for c in KNOWN])
def test_known_layout(results, name, passes, measured_nm):
    assert results[name]["passes"] == passes
    assert results[name]["measured_nm"] == measured_nm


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
