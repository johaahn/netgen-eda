"""Test rapide des scénarios Jetson Nano baseboard (examples/jetson_scenarios.py),
même méthodologie que hackrf_scenarios.py :
- le design Python couvre bien le netlist complet (122 nets) ;
- le scénario 1 (placement exact du .kicad_pcb amont -> DRC pcbc du placement)
  est à ZÉRO erreur (garde-fou avant les scénarios de routage PCBC).

Les scénarios 2 (routage PCBC + placement amont) et 3 (placement+routage PCBC)
routent ~122 nets sur une carte dense 8 couches : ils restent des exemples
lancés à la main (cf. SPECIFICATION_BOARD.md : les gros exemples ne tournent
pas dans la suite).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "examples"))


class TestJetsonScenarios(unittest.TestCase):
    def test_design_covers_full_netlist(self):
        import jetson_scenarios as js
        mod = js.build_design()
        self.assertEqual(len(mod.sch.nets), 122)
        self.assertGreaterEqual(len(mod.sch.components), 30)

    def test_scenario_upstream_drc_zero_placement_errors(self):
        import jetson_scenarios as js
        r = js.scenario_upstream_drc()
        self.assertEqual(r["nets"], 122)
        self.assertEqual(r["placement_errors"], 0,
                         [e.message for e in r["errors_detail"]])


if __name__ == "__main__":
    unittest.main()
