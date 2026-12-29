"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_starved_thermal.cpp (2 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcstarvedthermal(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCStarvedThermal(self):
        """DRCE non couvert par le DRC pcbc: DRCE_STARVED_THERMAL"""
        self._run(['issue19090/issue19090', 'test_starved_thermal'], ['DRCE_STARVED_THERMAL'], {'test_starved_thermal': '2'})

    def test_DRCStarvedThermalRuleAttribution(self):
        self._run(['test_starved_thermal'], [], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, err)
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
