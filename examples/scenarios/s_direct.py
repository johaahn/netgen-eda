"""Scénario : lien direct.  PYTHONPATH=../.. python -m pcbc s_direct.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from common import two_pads, clean, scenario
from pcbc import routing
from netgen_eda.board import connect_net


@routing
def s_direct():
    st = two_pads()
    assert connect_net(st, "SIG", grid_mm=0.5)
    clean(st)
    return st


def main():
    scenario("lien direct", s_direct)


if __name__ == "__main__":
    main()
