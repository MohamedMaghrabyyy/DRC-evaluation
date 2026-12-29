import json

import pytest

import check


def test_example_files():
    problems = check.check_files(check.HERE / "my_rules.drc", check.HERE / "my_layouts.json")
    assert problems == {
        "good_wire": [],
        "at_the_limit": [],
        "thin_wire": ["metal width: 99 nm at (0,0;99,1000)"],
        "close_wires": ["metal spacing: 90 nm at (200,0;290,1000)"],
        "good_via": [],
        "via_near_edge": ["metal around via: 20 nm at (0,65;20,235)"],
        "stray_via": ["via outside metal: at (500,100;600,200)"],
    }


@pytest.mark.parametrize("layout, message", [
    pytest.param({"metal2": [[0, 0, 200, 200]]}, "unknown layer metal2", id="unknown-layer"),
    pytest.param({"metal1": [[0, 0, 99.5, 200]]}, "whole nanometres", id="not-whole"),
    pytest.param({"metal1": [[200, 0, 0, 200]]}, "x1 < x2", id="reversed-box"),
])
def test_bad_layouts_are_rejected(tmp_path, layout, message):
    path = tmp_path / "layouts.json"
    path.write_text(json.dumps({"mine": layout}), encoding="utf-8")
    with pytest.raises(ValueError, match=f"mine: .*{message}"):
        check.load_layouts(path)
