"""Validation e2e of scenarios of routing — a file by scenario in
scenarios/ (each runnable seul : PYTHONPATH=../.. python -m pcbc scenarios/s_maze.py).

Run from examples/ :  PYTHONPATH=.. python routing_scenarios_demo.py
Each scenario prints OK/KO + DRC ; the script fails if a scenario fails.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from scenarios.common import scenario
from scenarios.s_direct import s_direct
from scenarios.s_perpendicular import s_perpendicular
from scenarios.s_layer_jump import s_layer_jump
from scenarios.s_maze import s_maze
from scenarios.s_cross import s_cross
from scenarios.s_ripup import s_ripup
from scenarios.s_keepout_isolated import s_keepout_isolated
from scenarios.s_detour import s_detour
from scenarios.s_s_board import s_s_board

SCENARIOS = [("direct link", s_direct),
             ("net perpendiculaire between", s_perpendicular),
             ("layer jump 4L", s_layer_jump),
             ("maze", s_maze),
             ("crossing of nets", s_cross),
             ("rip-up then re-route", s_ripup),
             ("pad isolated in keep-out (FAILURE propre)", s_keepout_isolated),
             ("detour vs straight line", s_detour),
             ("S-shaped PCB 4L", s_s_board)]


def main():
    for name, fn in SCENARIOS:
        scenario(name, fn)
    print("OK: all e2e scenarios pass")


if __name__ == "__main__":
    main()
