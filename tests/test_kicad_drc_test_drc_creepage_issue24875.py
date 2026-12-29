"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_creepage_issue24875.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccreepageissue24875(unittest.TestCase):
    def test_CreepageOverlappingCapsIssue24875(self):
        self._run(['issue24875/issue24875', 'issue24875_capstraight/issue24875_capstraight', 'issue24875_fullround/issue24875_fullround'], [], {})

    def test_CreepageFullyRoundedCapIssue24875(self):
        self._run(['issue24875_capstraight/issue24875_capstraight', 'issue24875_fullround/issue24875_fullround'], [], {})

    def test_CreepageCapOverStraightIssue24875(self):
        self._run(['issue24875_capstraight/issue24875_capstraight'], [], {})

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
