"""Saves all 30 layouts in one file, layouts.gds, for the KLayout desktop app.

Each layout is a cell named after its ID. They sit in a grid, one row per rule,
far enough apart that they cannot affect each other.
"""
from pathlib import Path

import klayout.db as kdb

from layouts import LAYOUTS

PITCH = 5000  # nm between neighbouring layouts; the largest reaches 1100
OUTPUT = Path(__file__).parent.parent / "layouts.gds"


def build():
    ly = kdb.Layout()
    ly.dbu = 0.001  # 1 database unit = 1 nm
    metal1, via1, label = ly.layer(1, 0), ly.layer(2, 0), ly.layer(10, 0)
    top = ly.create_cell("ALL_LAYOUTS")
    for row, rule in enumerate(("width", "spacing", "enclosure")):
        for column, layout in enumerate(l for l in LAYOUTS if l["rule"] == rule):
            cell = ly.create_cell(layout["id"])
            for box in layout["metal1"]:
                cell.shapes(metal1).insert(kdb.Box(*box))
            for box in layout["via1"]:
                cell.shapes(via1).insert(kdb.Box(*box))
            cell.shapes(label).insert(kdb.Text(layout["id"], 0, -300))
            place = kdb.Trans(column * PITCH, -row * PITCH)
            top.insert(kdb.CellInstArray(cell.cell_index(), place))
    return ly


if __name__ == "__main__":
    build().write(str(OUTPUT))
    print(f"Saved {len(LAYOUTS)} layouts to {OUTPUT}")
