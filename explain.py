"""Checks the claims in the LLM's explanations by running rules.drc on small layouts."""
import json

from checker import check_many
from prompts import limit_nm

MAX_LIMIT = 10_000  # nm; a claimed limit above this is wrong without needing a check


def is_whole(n):
    return isinstance(n, (int, float)) and not isinstance(n, bool) and n == n // 1


def parse(text):
    """Read the LLM's answer. Returns None if it is unusable.

    Structured output guarantees the shape, except when the LLM refuses or is cut off.
    """
    try:
        answer = json.loads(text)
        claims, prediction = answer["claims"], answer["prediction"]
        measured = prediction["measured_nm"]
        ok = (isinstance(answer["explanation"], str)
              and isinstance(claims["rule_type"], str)
              and is_whole(claims["limit_nm"])
              and isinstance(claims["exact_limit_passes"], bool)
              and isinstance(prediction["passes"], bool)
              and (measured is None or (isinstance(measured, (int, float))
                                        and not isinstance(measured, bool))))
    except (ValueError, KeyError, TypeError, OverflowError):
        return None
    return answer if ok else None


def probe(rule, d):
    """Smallest layout whose width, gap or enclosure is exactly d nm."""
    if rule == "width":
        return rule, [[0, 0, d, 5000]], []
    if rule == "spacing":
        return rule, [[0, 0, 500, 5000], [500 + d, 0, 1000 + d, 5000]], []
    return rule, [[1000 - d, 1000 - d, 1100 + d, 1100 + d]], [[1000, 1000, 1100, 1100]]


def score_explanations(items):
    """Compare claims with what KLayout does. items is a list of (rule, claims).

    A claimed limit is right only if a layout at that value passes and one 1 nm
    smaller fails. All the probes go into one KLayout run.
    """
    def can_probe(n):
        return 1 < n <= MAX_LIMIT

    needed = {(rule, limit_nm(rule)) for rule, _ in items}
    for rule, claims in items:
        n = claims["limit_nm"]
        if can_probe(n):
            needed |= {(rule, int(n)), (rule, int(n) - 1)}
    needed = sorted(needed)
    results = check_many([probe(rule, d) for rule, d in needed])
    passes = {key: result["passes"] for key, result in zip(needed, results)}

    scores = []
    for rule, claims in items:
        n = claims["limit_nm"]
        scores.append({
            "rule_type": claims["rule_type"] == rule,
            "limit": can_probe(n) and passes[rule, int(n)] and not passes[rule, int(n) - 1],
            "exact_limit": claims["exact_limit_passes"] == passes[rule, limit_nm(rule)]})
    return scores
