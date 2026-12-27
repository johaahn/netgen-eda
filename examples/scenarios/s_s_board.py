"""Scenario : S-shaped PCB 4L."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import make_state, clean, scenario
from pcbc import routing
from pcbc.board import connect_net


@routing
def s_s_board():
    st = make_state(40, 22, layers=4)
    st.set_outline([[2, 2], [38, 2], [38, 20], [2, 20], [2, 14], [28, 14], [28, 8], [2, 8]])
    fp = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
                                         {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
    st.place("R1", 6, 5, footprint=fp)
    st.place("R2", 34, 17, footprint=fp)
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)
    return st


def main():
    scenario("S-shaped PCB 4L", s_s_board)


if __name__ == "__main__":
    main()
