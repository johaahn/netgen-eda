"""Scénario : pad isolé en keep-out (échec de routage propre, attendu)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_keepout_isolated():
    from netgen_eda.board.router import ROUTE_STATS
    st = two_pads()
    st.data["constraints"]["keep_out"].append({"x0": 33, "y0": 8, "x1": 37, "y1": 12})
    ROUTE_STATS["failed_nets"] = []
    assert not connect_net(st, "SIG", grid_mm=0.5, max_attempts=3)
    assert any(n == "SIG" for n, _ in ROUTE_STATS["failed_nets"])
    # échec attendu : pas de DRC de routage à vérifier sur ce scénario
    return st, []


def main():
    scenario("pad isolé en keep-out (échec propre)", s_keepout_isolated)


if __name__ == "__main__":
    main()
