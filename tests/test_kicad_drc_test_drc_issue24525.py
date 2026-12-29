"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_issue24525.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcissue24525(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCIssue24525_TableAndBarcodeOnEdgeCuts(self):
        """DRCE non couvert par le DRC pcbc: DRCE_TEXT_ON_EDGECUTS"""
        self._run(['issue24525/issue24525'], ['DRCE_TEXT_ON_EDGECUTS'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_TEXT_ON_EDGECUTS'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
