"""Test rapide des scénarios HackRF complets (examples/hackrf_scenarios.py) :
- le design amont extrait (hackrf_upstream_full.json) couvre bien TOUS les
  composants et nets du hackrf-one.kicad_pcb amont ;
- le scénario 1 (placement + routage KiCad amont -> DRC pcbc seule) est à
  ZÉRO erreur DRC (garde-fou avant les scénarios de routage PCBC).

Les scénarios 2 (routage PCBC + placement KiCad) et 3 (routage+placement PCBC)
routent ~315 nets : ils restent des exemples lancés à la main (cf.
SPECIFICATION_BOARD.md : les gros exemples ne tournent pas dans la suite).
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))

DATA_PATH = os.path.join(os.path.dirname(__file__), "..", "examples",
                         "hackrf_upstream_full.json")


class TestHackrfUpstreamData(unittest.TestCase):
    def test_all_nets_and_components_present(self):
        with open(DATA_PATH, encoding="utf-8") as f:
            d = json.load(f)
        # hackrf-one.kicad_pcb amont : 421 refs uniques, 379 nets nommés,
        # 3817 segments, 498 vias
        self.assertEqual(len(d["components"]), 421)
        self.assertEqual(len(d["nets"]), 379)
        n_seg = sum(len(r["segments"]) for r in d["routes"].values())
        n_via = sum(len(r["vias"]) for r in d["routes"].values())
        self.assertEqual(n_seg, 3817)
        self.assertEqual(n_via, 498)
        # rotations en degrés conservées (composants tournés, pads hors grille)
        rots = {c["at"][2] for c in d["components"].values()}
        self.assertTrue(any(r % 90 != 0 for r in rots))
        self.assertIn(45.0, rots)   # ex. X2 à 45°
        self.assertIn(225.0, rots)  # ex. U23 à -135° -> 225°

    def test_scenario_kicad_drc_zero_errors(self):
        import hackrf_scenarios as hs
        r = hs.scenario_kicad_drc()
        self.assertEqual(r["components"], 421)
        self.assertEqual(r["nets"], 379)
        self.assertEqual(r["drc_errors"], 0,
                         [e.message for e in r["errors_detail"]])


if __name__ == "__main__":
    unittest.main()
