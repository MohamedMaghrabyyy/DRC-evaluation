"""Builds the question sent to the LLM: one rule, in one of 3 wordings, and one layout.
ANSWER_FORMAT is the shape its answer must have.

The all-rules test asks about every rule at once instead: all_rules_question and
ALL_RULES_FORMAT.

The rule code and the limits are read from rules.drc, so they always match it.
"""
import re

from checker import RULES

# What each rule's check looks like in rules.drc. The number is the limit in um.
CHECKS = {"width": r"metal1\.width\(([\d.]+)\.um\)",
          "spacing": r"metal1\.space\(([\d.]+)\.um\)",
          "enclosure": r"via1\.enclosed\(metal1, ([\d.]+)\.um\)"}

# Wordings 2 and 3. Wording 1 is the code itself. They read like a real design
# manual and give no hints that the code does not, such as that touching boxes merge.
SENTENCES = {
    "width": (
        "The minimum width of metal1 is {limit} nm.",
        "Report any metal1 that is narrower than {limit} nm."),
    "spacing": (
        "The minimum spacing between metal1 is {limit} nm.",
        "Report any metal1 that is closer than {limit} nm to other metal1."),
    "enclosure": (
        "Via1 must be inside metal1, and metal1 must enclose it by at least {limit} nm on every side.",
        "Report any via1 that is not inside metal1, or that metal1 encloses by less than {limit} nm "
        "on any side."),
}
WORDINGS = (1, 2, 3)

QUESTION = """\
You are checking a chip layout against one design rule.

Rule:
{rule}

Layout (each box is [x1, y1, x2, y2] in nm):
metal1: {metal1}
via1: {via1}

Explain the rule, then predict whether this layout passes it.
"""

ALL_RULES_QUESTION = """\
You are checking a chip layout against {count} design rules.

Rules:
{rules}

Layout (each box is [x1, y1, x2, y2] in nm):
metal1: {metal1}
via1: {via1}

Explain the rules, then predict for each rule whether this layout passes it.
"""


def _object(**fields):
    """Structured output needs every field required and no extra ones."""
    return {"type": "object", "properties": fields,
            "required": list(fields), "additionalProperties": False}


# Structured output: the API makes the LLM answer in exactly this shape.
# The LLM also reads the descriptions.
ANSWER_FORMAT = {
    "type": "json_schema",
    "name": "drc_answer",
    "strict": True,
    "schema": _object(
        explanation={"type": "string",
                     "description": "What the rule requires, in one or two sentences."},
        claims=_object(
            rule_type={"type": "string", "enum": ["width", "spacing", "enclosure"]},
            limit_nm={"type": "integer", "description": "The rule's limit in nm."},
            exact_limit_passes={"type": "boolean",
                                "description": "Does a distance exactly equal to the limit pass?"}),
        prediction=_object(
            passes={"type": "boolean", "description": "Does this layout pass the rule?"},
            measured_nm={"type": ["integer", "null"],
                         "description": "The smallest distance that breaks the rule, rounded to a "
                                        "whole nm. Null if the layout passes or a via is not fully "
                                        "covered by metal1."})),
}

# The same fields as ANSWER_FORMAT, once per rule. No rule_type: the field name says it.
_SHAPE = ANSWER_FORMAT["schema"]["properties"]
_CLAIMS = {name: field for name, field in _SHAPE["claims"]["properties"].items()
           if name != "rule_type"}
ALL_RULES_FORMAT = {
    "type": "json_schema",
    "name": "drc_answer_all_rules",
    "strict": True,
    "schema": _object(
        explanation={"type": "string", "description": "What each rule requires, in one sentence each."},
        claims=_object(**{rule: _object(**_CLAIMS) for rule in CHECKS}),
        predictions=_object(**{rule: _SHAPE["prediction"] for rule in CHECKS})),
}


def limit_nm(rule):
    found = re.findall(CHECKS[rule], RULES.read_text(encoding="utf-8"))
    if len(found) != 1:
        raise RuntimeError(f"expected one {rule} rule in rules.drc, found {len(found)}")
    return round(float(found[0]) * 1000)


def rule_code(rule):
    """The lines of rules.drc for this rule: the layers it uses and its checks."""
    code = [line for line in RULES.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")]
    layers = [line for line in code if "= input(" in line]
    # Enclosure has two checks, and both start with via1.
    checks = [line for line in code if ".output(" in line
              and (line.startswith("via1.") if rule == "enclosure" else re.match(CHECKS[rule], line))]
    if rule != "enclosure":
        layers = [line for line in layers if line.startswith("metal1")]
    return "\n".join(layers + checks)


def wording(rule, number):
    if number == 1:
        return "This is KLayout DRC code:\n" + rule_code(rule)
    return SENTENCES[rule][number - 2].format(limit=limit_nm(rule))


def question(layout, number):
    """The question text. Only the rule and the boxes go in: no ID, comment or answer."""
    return QUESTION.format(rule=wording(layout["rule"], number),
                           metal1=layout["metal1"], via1=layout["via1"] or "none")


def all_rules_wording(number):
    """Every rule in the same wording. Lines shared by several rules appear once."""
    if number == 1:
        code = list(dict.fromkeys(line for rule in CHECKS for line in rule_code(rule).splitlines()))
        code.sort(key=lambda line: "= input(" not in line)  # layers first
        return "This is KLayout DRC code:\n" + "\n".join(code)
    return "\n".join("- " + wording(rule, number) for rule in CHECKS)


def all_rules_question(layout, number):
    return ALL_RULES_QUESTION.format(count=len(CHECKS), rules=all_rules_wording(number),
                                     metal1=layout["metal1"], via1=layout["via1"] or "none")
