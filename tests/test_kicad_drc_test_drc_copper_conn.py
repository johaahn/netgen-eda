"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_copper_conn.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccopperconn(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCCopperConn(self):
        """DRCE non couvert par le DRC pcbc: DRCE_CONNECTION_WIDTH"""
        self._run(['connection_width_rules', 'issue12831', 'issue14130', 'issue9870'], ['DRCE_CONNECTION_WIDTH'], {'issue9870': '12', 'connection_width_rules': '3', 'issue12831': '0', 'issue14130': '0'})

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
