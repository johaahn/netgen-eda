"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_isolated_copper_no_net.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcisolatedcoppernonet(unittest.TestCase):
    @unittest.expectedFailure
    def test_IsolatedCopperIgnoresZonesWithoutNet(self):
        """DRCE non couvert par le DRC pcbc: DRCE_ISOLATED_COPPER"""
        self._run(['soldermask_track_to_pad'], ['DRCE_ISOLATED_COPPER'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_ISOLATED_COPPER'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
