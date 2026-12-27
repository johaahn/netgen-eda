"""Scénario : rip-up puis re-route."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, clean, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_ripup():
    st = two_pads()
    assert connect_net(st, "SIG", grid_mm=0.5)
    st.data["routing"]["nets"]["SIG"] = {"segments": [], "vias": []}
    st.route_net("BLK", segments=[{"from": [20, 2], "to": [20, 18], "layer": "top", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)
    return st


def main():
    scenario("rip-up puis re-route", s_ripup)


if __name__ == "__main__":
    main()
