"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_component_classes.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccomponentclasses(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCComponentClasses(self):
        """DRCE non couvert par le DRC pcbc: DRCE_ASSERTION_FAILURE"""
        self._run(['component_classes_drc'], ['DRCE_ASSERTION_FAILURE'], {'component_classes_drc': '2'})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_ASSERTION_FAILURE'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
