import pytest

from checker import check
from layouts import LIMITS

BOX = [[0, 0, 200, 200]]
VIA = [[100, 100, 200, 200]]

# A few small layouts solved by hand, to show the checker uses KLayout correctly.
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


@pytest.mark.parametrize("rule, metal1, via1, passes, measured_nm",
                         [pytest.param(*case[1:], id=case[0]) for case in KNOWN])
def test_known_layout(rule, metal1, via1, passes, measured_nm):
    result = check(rule, LIMITS[rule], metal1, via1)
    assert result["passes"] == passes
    assert result["measured_nm"] == measured_nm


@pytest.mark.parametrize("args, message", [
    pytest.param(("width", 0, BOX), "limit must be", id="limit-zero"),
    pytest.param(("width", -5, BOX), "limit must be", id="limit-negative"),
    pytest.param(("width", 1.5, BOX), "limit must be", id="limit-fraction"),
    pytest.param(("colour", 100, BOX), "unknown rule", id="unknown-rule"),
    pytest.param(("width", 100, []), "no metal1", id="no-metal"),
    pytest.param(("width", 100, [[200, 0, 0, 200]]), "x1 < x2", id="reversed-box"),
    pytest.param(("enclosure", 50, BOX), "needs via1", id="enclosure-without-vias"),
])
def test_invalid_input_is_rejected(args, message):
    with pytest.raises(ValueError, match=message):
        check(*args)
