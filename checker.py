"""Runs one design rule on one layout with KLayout. This is the source of truth."""
import math

import klayout.db as kdb


def region(boxes):
    """Turn [x1, y1, x2, y2] boxes into a KLayout region."""
    r = kdb.Region()
    for b in boxes:
        r.insert(kdb.Box(*b))
    return r


def distance(pair):
    """Distance in whole nm between the two edges KLayout marked.

    KLayout's own pair.distance() gives 0 when two corners are only just too
    close, because the marked edges shrink to single points.
    """
    a, b = pair.first.bbox(), pair.second.bbox()
    dx = max(a.left - b.right, b.left - a.right, 0)
    dy = max(a.bottom - b.top, b.bottom - a.top, 0)
    return round(math.hypot(dx, dy))


def check(rule, limit, metal1, via1=()):
    """All numbers in nm. Returns verdict, measured value and violations."""
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive whole number of nm")
    if not metal1:
        raise ValueError("layout has no metal1 shapes")
    for x1, y1, x2, y2 in [*metal1, *via1]:
        if x1 >= x2 or y1 >= y2:
            raise ValueError("each box needs x1 < x2 and y1 < y2")
    m = region(metal1)
    outside = 0
    if rule == "width":
        pairs = m.width_check(limit)
    elif rule == "spacing":
        pairs = m.space_check(limit)
    elif rule == "enclosure":
        if not via1:
            raise ValueError("enclosure needs via1 shapes")
        v = region(via1)
        pairs = v.enclosed_check(m, limit)
        outside = v.not_inside(m).count()  # enclosed_check misses these
    else:
        raise ValueError(f"unknown rule: {rule}")
    found = [{"measured_nm": distance(p), "where": str(p.bbox())}
             for p in pairs.each()]
    return {"passes": not found and outside == 0,
            "measured_nm": min((f["measured_nm"] for f in found), default=None),
            "vias_outside_metal": outside, "violations": found}
