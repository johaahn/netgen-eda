"""Validation e2e des scénarios de routage — un fichier par scénario dans
scenarios/ (chacun runnable seul : PYTHONPATH=../.. python -m pcbc scenarios/s_maze.py).

Lancer depuis examples/ :  PYTHONPATH=.. python routing_scenarios_demo.py
Chaque scénario affiche OK/KO + DRC ; le script échoue si un scénario échoue.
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

SCENARIOS = [("lien direct", s_direct),
             ("net perpendiculaire entre", s_perpendicular),
             ("saut de couche 4L", s_layer_jump),
             ("labyrinthe", s_maze),
             ("croisement de nets", s_cross),
             ("rip-up puis re-route", s_ripup),
             ("pad isolé en keep-out (échec propre)", s_keepout_isolated),
             ("détour vs ligne droite", s_detour),
             ("PCB en S 4L", s_s_board)]


def main():
    for name, fn in SCENARIOS:
        scenario(name, fn)
    print("OK: tous les scénarios e2e passent")


if __name__ == "__main__":
    main()
