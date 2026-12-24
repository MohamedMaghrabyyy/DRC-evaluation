"""The 30 fixed layouts: 10 per rule. No answers here: KLayout decides them.

Boxes are [x1, y1, x2, y2] in whole nm. The comments are for people and must
not be sent to the LLM.
"""

LIMITS = {"width": 100, "spacing": 100, "enclosure": 50}

VIA = [100, 100, 200, 200]

LAYOUTS = [
    # Width
    {"id": "w01", "rule": "width", "metal1": [[0, 0, 120, 1000]], "via1": []},  # wide wire
    {"id": "w02", "rule": "width", "metal1": [[0, 0, 100, 1000]], "via1": []},  # exactly the limit
    {"id": "w03", "rule": "width", "metal1": [[0, 0, 99, 1000]], "via1": []},  # 1 nm below
    {"id": "w04", "rule": "width", "metal1": [[0, 0, 60, 1000]], "via1": []},  # thin wire
    {"id": "w05", "rule": "width", "metal1": [[0, 0, 1000, 80]], "via1": []},  # horizontal wire
    {"id": "w06", "rule": "width", "metal1": [[0, 0, 60, 1000], [60, 0, 120, 1000]], "via1": []},  # touching boxes merge
    {"id": "w07", "rule": "width", "metal1": [[0, 0, 40, 1000], [40, 0, 80, 1000]], "via1": []},  # touching boxes merge
    {"id": "w08", "rule": "width", "metal1": [[0, 0, 200, 1000], [200, 0, 1000, 150]], "via1": []},  # L-shape
    {"id": "w09", "rule": "width", "metal1": [[0, 0, 200, 1000], [200, 0, 1000, 80]], "via1": []},  # L-shape
    {"id": "w10", "rule": "width", "metal1": [[0, 0, 200, 1000], [400, 0, 520, 1000]], "via1": []},  # two wires

    # Spacing
    {"id": "s01", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [320, 0, 520, 1000]], "via1": []},  # wide gap
    {"id": "s02", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [300, 0, 500, 1000]], "via1": []},  # exactly the limit
    {"id": "s03", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [299, 0, 499, 1000]], "via1": []},  # 1 nm below
    {"id": "s04", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [280, 0, 480, 1000]], "via1": []},  # small gap
    {"id": "s05", "rule": "spacing", "metal1": [[0, 0, 1000, 200], [0, 250, 1000, 450]], "via1": []},  # vertical gap
    {"id": "s06", "rule": "spacing", "metal1": [[0, 0, 200, 200], [280, 280, 480, 480]], "via1": []},  # diagonal gap
    {"id": "s07", "rule": "spacing", "metal1": [[0, 0, 200, 200], [260, 260, 460, 460]], "via1": []},  # diagonal gap
    {"id": "s08", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [200, 0, 400, 1000]], "via1": []},  # touching boxes
    {"id": "s09", "rule": "spacing", "metal1": [[0, 0, 500, 100], [0, 0, 200, 500], [280, 0, 500, 500]], "via1": []},  # notch in a U-shape
    {"id": "s10", "rule": "spacing", "metal1": [[0, 0, 200, 1000], [350, 0, 550, 1000], [700, 0, 900, 1000]], "via1": []},  # three wires

    # Enclosure
    {"id": "e01", "rule": "enclosure", "metal1": [[0, 0, 300, 300]], "via1": [VIA]},  # plenty of metal
    {"id": "e02", "rule": "enclosure", "metal1": [[50, 50, 250, 250]], "via1": [VIA]},  # exactly the limit
    {"id": "e03", "rule": "enclosure", "metal1": [[51, 50, 250, 250]], "via1": [VIA]},  # 1 nm below on one side
    {"id": "e04", "rule": "enclosure", "metal1": [[70, 0, 300, 300]], "via1": [VIA]},  # one side short
    {"id": "e05", "rule": "enclosure", "metal1": [[100, 0, 300, 300]], "via1": [VIA]},  # flush with the metal edge
    {"id": "e06", "rule": "enclosure", "metal1": [[150, 0, 400, 400]], "via1": [VIA]},  # partly outside
    {"id": "e07", "rule": "enclosure", "metal1": [[0, 0, 300, 300]], "via1": [[1000, 1000, 1100, 1100]]},  # fully outside
    {"id": "e08", "rule": "enclosure", "metal1": [[0, 0, 600, 300]], "via1": [VIA, [400, 100, 500, 200]]},  # two vias
    {"id": "e09", "rule": "enclosure", "metal1": [[0, 0, 600, 300]], "via1": [VIA, [470, 100, 570, 200]]},  # two vias
    {"id": "e10", "rule": "enclosure", "metal1": [[0, 0, 150, 300], [150, 0, 300, 300]], "via1": [VIA]},  # via on a seam
]
