"""Scénario : croisement de nets."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import make_state, clean, scenario
from pcbc import routing
from netgen_eda.board import run_drc, connect_net


@routing
def s_cross():
    st = make_state(40, 20)
    fp1 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "A", "x": -1, "y": 0, "size_mm": 1.0},
                                          {"number": "2", "net": "A", "x": 1, "y": 0, "size_mm": 1.0}]}
    fp2 = {"w_mm": 2, "h_mm": 1, "pads": [{"number": "1", "net": "B", "x": 0, "y": -1, "size_mm": 1.0},
                                          {"number": "2", "net": "B", "x": 0, "y": 1, "size_mm": 1.0}]}
    st.place("R1", 5, 10, footprint=fp1)
    st.place("R2", 35, 10, footprint=fp1)
    st.place("R3", 20, 4, footprint=fp2)
    st.place("R4", 20, 16, footprint=fp2)
    assert connect_net(st, "A", grid_mm=0.5)
    assert connect_net(st, "B", grid_mm=0.5)
    errs = [v for v in run_drc(st) if v.severity == "error"]
    assert not errs, [str(v) for v in errs]
    return st


def main():
    scenario("croisement de nets", s_cross)


if __name__ == "__main__":
    main()
