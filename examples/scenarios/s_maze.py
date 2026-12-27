"""Scénario : labyrinthe."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, clean, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_maze():
    st = two_pads(60, 30)
    segs = []
    for x in (15, 30, 45):
        for (y0, y1) in ((0, 14), (16, 30)):
            segs.append({"from": [x, y0], "to": [x, y1], "layer": "top", "width_mm": 0.2})
    st.route_net("BLK", segments=segs)
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)
    return st


def main():
    scenario("labyrinthe", s_maze)


if __name__ == "__main__":
    main()
