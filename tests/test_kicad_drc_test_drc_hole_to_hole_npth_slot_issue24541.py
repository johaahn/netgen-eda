"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_hole_to_hole_npth_slot_issue24541.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcholetoholenpthslotissue24541(unittest.TestCase):
    def test_HoleToHoleNpthSlotIssue24541(self):
        self._run(['issue24541/issue24541'], ['DRCE_DRILLED_HOLES_COLOCATED', 'DRCE_DRILLED_HOLES_TOO_CLOSE'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_DRILLED_HOLES_COLOCATED', 'DRCE_DRILLED_HOLES_TOO_CLOSE'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
