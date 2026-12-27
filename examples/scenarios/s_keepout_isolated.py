"""Scenario : pad isolated in keep-out (FAILURE of routing propre, attendu)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, scenario
from pcbc import routing
from pcbc.board import connect_net


@routing
def s_keepout_isolated():
    from pcbc.board.router import ROUTE_STATS
    st = two_pads()
    st.data["constraints"]["keep_out"].append({"x0": 33, "y0": 8, "x1": 37, "y1": 12})
    ROUTE_STATS["failed_nets"] = []
    assert not connect_net(st, "SIG", grid_mm=0.5, max_attempts=3)
    assert any(n == "SIG" for n, _ in ROUTE_STATS["failed_nets"])
    # FAILURE attendu : not of DRC of routing to check on this scenario
    return st, []


def main():
    scenario("pad isolated in keep-out (FAILURE propre)", s_keepout_isolated)


if __name__ == "__main__":
    main()
