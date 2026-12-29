"""Checks the layouts in my_layouts.json against the rules in my_rules.drc.

KLayout runs the rules. This script only prints what it found.
Other files: python playground/check.py <rules.drc> <layouts.json>
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "core"))  # for the shared modules

import klayout.db as kdb

from checker import distance, find_marks, validate


def load_layouts(path):
    """Read {name: (metal1, via1)} from a JSON file."""
    layouts = {}
    for name, layout in json.loads(Path(path).read_text(encoding="utf-8")).items():
        unknown = set(layout) - {"metal1", "via1"}
        if unknown:
            raise ValueError(f"{name}: unknown layer {', '.join(sorted(unknown))}")
        metal1, via1 = layout.get("metal1", []), layout.get("via1", [])
        if not all(type(number) is int for box in [*metal1, *via1] for number in box):
            raise ValueError(f"{name}: coordinates must be whole nanometres")
        try:
            validate("width", metal1, via1)  # checks the boxes
        except ValueError as error:
            raise ValueError(f"{name}: {error}") from error
        layouts[name] = metal1, via1
    return layouts


def check_files(rules, layouts):
    """Return {layout name: [problem, ...]}. An empty list means it passes."""
    layouts = load_layouts(layouts)
    problems = {name: [] for name in layouts}
    for rule, columns in find_marks(list(layouts.values()), rules).items():
        for name, shapes in zip(layouts, columns):
            for shape in shapes:
                measured = f"{distance(shape)} nm " if isinstance(shape, kdb.EdgePair) else ""
                problems[name].append(f"{rule}: {measured}at {shape.bbox()}")
    return problems


def main():
    parser = argparse.ArgumentParser(description="Check layouts against rules with KLayout.")
    parser.add_argument("rules", nargs="?", default=HERE / "my_rules.drc")
    parser.add_argument("layouts", nargs="?", default=HERE / "my_layouts.json")
    args = parser.parse_args()
    try:
        results = check_files(args.rules, args.layouts)
    except (OSError, ValueError, RuntimeError) as error:
        sys.exit(f"Error: {error}")
    for name, problems in results.items():
        print(f"{'FAIL' if problems else 'PASS'}  {name}")
        for problem in problems:
            print(f"      {problem}")


if __name__ == "__main__":
    main()
