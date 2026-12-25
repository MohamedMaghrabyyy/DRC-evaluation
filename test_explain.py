import json

import pytest

from explain import parse, score_explanations

GOOD = {"explanation": "Metal1 must be at least 100 nm wide.",
        "claims": {"rule_type": "width", "limit_nm": 100, "exact_limit_passes": True},
        "prediction": {"passes": False, "measured_nm": 99}}


def claims(rule_type, limit, exact=True):
    return {"rule_type": rule_type, "limit_nm": limit, "exact_limit_passes": exact}


CASES = {
    # name: (rule, claims, expected rule_type, limit, exact_limit)
    "width-correct": ("width", claims("width", 100), True, True, True),
    "spacing-correct": ("spacing", claims("spacing", 100), True, True, True),
    "enclosure-correct": ("enclosure", claims("enclosure", 50), True, True, True),
    "wrong-type": ("width", claims("spacing", 100), False, True, True),
    "limit-1nm-too-low": ("width", claims("width", 99), True, False, True),
    "limit-1nm-too-high": ("spacing", claims("spacing", 101), True, False, True),
    "limit-of-another-rule": ("enclosure", claims("enclosure", 100), True, False, True),
    "limit-zero": ("width", claims("width", 0), True, False, True),
    "limit-negative": ("width", claims("width", -100), True, False, True),
    "limit-huge": ("width", claims("width", 10**12), True, False, True),
    "wrong-exact-limit": ("enclosure", claims("enclosure", 50, False), True, True, False),
}


@pytest.fixture(scope="module")
def scores():
    """One KLayout run for all the cases."""
    return dict(zip(CASES, score_explanations([case[:2] for case in CASES.values()])))


@pytest.mark.parametrize("name", CASES)
def test_claims(scores, name):
    _, _, rule_type, limit, exact_limit = CASES[name]
    assert scores[name] == {"rule_type": rule_type, "limit": limit, "exact_limit": exact_limit}


def test_valid_answer_is_read():
    assert parse(json.dumps(GOOD)) == GOOD


@pytest.mark.parametrize("text", [
    pytest.param("", id="empty"),
    pytest.param("The layout fails.", id="not-json"),
    pytest.param("[]", id="not-an-object"),
    pytest.param(json.dumps({**GOOD, "claims": None}), id="no-claims"),
    pytest.param(json.dumps({**GOOD, "claims": claims("width", "100")}), id="limit-as-text"),
    pytest.param(json.dumps({**GOOD, "prediction": {"passes": "no", "measured_nm": 99}}), id="passes-as-text"),
    pytest.param(json.dumps({**GOOD, "prediction": {"passes": False}}), id="measured-missing"),
    pytest.param('{"explanation": "", "claims": {"rule_type": "width", "limit_nm": Infinity, '
                 '"exact_limit_passes": true}, "prediction": {"passes": true, "measured_nm": null}}',
                 id="infinite-limit"),
])
def test_bad_answer_is_rejected(text):
    assert parse(text) is None
