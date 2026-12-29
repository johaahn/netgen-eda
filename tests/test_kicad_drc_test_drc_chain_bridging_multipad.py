"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_chain_bridging_multipad.cpp (4 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcchainbridgingmultipad(unittest.TestCase):
    def test_ThreePadTwoNetFootprintContributesMaxPairwiseSpan(self):
        self._run(['net_chains/chain_bridging_3pad_1net.kicad_pcb', 'net_chains/chain_bridging_3pad_2net.kicad_pcb', 'net_chains/chain_bridging_3pad_3net.kicad_pcb', 'net_chains/chain_bridging_4pad.kicad_pcb'], [], {})

    def test_ThreePadThreeNetFootprintContributesMaxPairwiseSpan(self):
        self._run(['net_chains/chain_bridging_3pad_1net.kicad_pcb', 'net_chains/chain_bridging_3pad_3net.kicad_pcb', 'net_chains/chain_bridging_4pad.kicad_pcb'], [], {})

    def test_FourPadFootprintContributesMaxPairwiseSpan(self):
        self._run(['net_chains/chain_bridging_3pad_1net.kicad_pcb', 'net_chains/chain_bridging_4pad.kicad_pcb'], [], {})

    def test_ThreePadSingleNetFootprintContributesZero(self):
        self._run(['net_chains/chain_bridging_3pad_1net.kicad_pcb'], [], {})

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
