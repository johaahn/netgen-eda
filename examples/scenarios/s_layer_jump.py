"""Scénario : saut de couche 4L (via)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, clean, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_layer_jump():
    st = two_pads(layers=4)
    st.route_net("BLK", segments=[{"from": [20, 0], "to": [20, 20], "layer": "L1", "width_mm": 0.2},
                                   {"from": [20, 0], "to": [20, 20], "layer": "L4", "width_mm": 0.2}])
    assert connect_net(st, "SIG", grid_mm=0.5)
    vias = st.data["routing"]["nets"]["SIG"].get("vias", [])
    assert vias, "aucun via posé"
    clean(st)
    return st


def main():
    scenario("saut de couche 4L", s_layer_jump)


if __name__ == "__main__":
    main()
