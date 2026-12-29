"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_creepage_issue25458.cpp (2 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccreepageissue25458(unittest.TestCase):
    def test_CreepageNetBBoxWorkIssue25458(self):
        self._run(['issue25458/issue25458', 'issue25458_garland/issue25458_garland'], [], {})

    def test_CreepageNetClassPairsIssue25458(self):
        self._run(['issue25458_garland/issue25458_garland'], [], {})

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
