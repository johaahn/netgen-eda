"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_net_chain_tuning_profiles.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcnetchaintuningprofiles(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCNetChainTuningProfiles(self):
        """DRCE non couvert par le DRC pcbc: DRCE_NET_CHAIN_TUNING_PROFILES"""
        self._run(['drc_net_chain_tuning_profiles/test_drc_net_chain_tuning_profiles'], ['DRCE_NET_CHAIN_TUNING_PROFILES'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_NET_CHAIN_TUNING_PROFILES'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
