"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_solder_mask_bridging.cpp (6 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestsoldermaskbridging(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCSolderMaskBridgingTest(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['issue24951/issue24951', 'npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    @unittest.expectedFailure
    def test_DRCSolderMaskBridgeDeterminismTest(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['issue24951/issue24951', 'npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    @unittest.expectedFailure
    def test_DRCSolderMaskBridgeAllTracksTest(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    @unittest.expectedFailure
    def test_DRCSolderMaskBridgeSingleErrorTest(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    @unittest.expectedFailure
    def test_DRCTrackToPadBridgeTest(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    @unittest.expectedFailure
    def test_DRCSolderMaskNPTHBridge(self):
        """DRCE non couvert par le DRC pcbc: DRCE_SOLDERMASK_BRIDGE"""
        self._run(['npth_mask_bridge_test'], ['DRCE_SOLDERMASK_BRIDGE'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_SOLDERMASK_BRIDGE'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
