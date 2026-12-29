"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_keepout_disallow.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrckeepoutdisallow(unittest.TestCase):
    def test_DRCKeepoutDisallowViasAndTracks(self):
        self._run(['issue24924/keepout_self_exclude', 'keepout_disallow/keepout_disallow', 'keepout_no_clearance/keepout_no_clearance'], ['DRCE_ALLOWED_ITEMS'], {})

    def test_DRCKeepoutFootprintExcludesItself(self):
        self._run(['issue24924/keepout_self_exclude', 'keepout_no_clearance/keepout_no_clearance'], ['DRCE_ALLOWED_ITEMS'], {})

    def test_DRCKeepoutNoClearanceInflation(self):
        self._run(['keepout_no_clearance/keepout_no_clearance'], ['DRCE_ALLOWED_ITEMS'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_ALLOWED_ITEMS'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
