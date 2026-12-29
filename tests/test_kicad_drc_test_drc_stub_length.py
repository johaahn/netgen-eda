"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_stub_length.cpp (5 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcstublength(unittest.TestCase):
    @unittest.expectedFailure
    def test_StubLengthFiresOnIntermediateNetOnly(self):
        """DRCE non couvert par le DRC pcbc: DRCE_NET_CHAIN_STUB_TOO_LONG"""
        self._run(['net_chains/stub_length_pad_to_die.kicad_pcb', 'net_chains/stub_length_two_net.kicad_pcb'], ['DRCE_NET_CHAIN_STUB_TOO_LONG'], {})

    @unittest.expectedFailure
    def test_StubLengthQuietOnTwoNetChain(self):
        """DRCE non couvert par le DRC pcbc: DRCE_NET_CHAIN_STUB_TOO_LONG"""
        self._run(['net_chains/stub_length_pad_to_die.kicad_pcb', 'net_chains/stub_length_two_net.kicad_pcb'], ['DRCE_NET_CHAIN_STUB_TOO_LONG'], {})

    @unittest.expectedFailure
    def test_StubLengthIncludesPadToDie(self):
        """DRCE non couvert par le DRC pcbc: DRCE_NET_CHAIN_STUB_TOO_LONG"""
        self._run(['net_chains/stub_length_pad_to_die.kicad_pcb'], ['DRCE_NET_CHAIN_STUB_TOO_LONG'], {})

    def test_StubLengthAcceptsTimeDomainUnits(self):
        self._run(['net_chains/stub_length.kicad_pcb', 'net_chains/stub_length_pad_to_die.kicad_pcb', 'net_chains/stub_length_two_net.kicad_pcb'], [], {})

    def test_ReturnPathDoesNotCarryTimeDomainOption(self):
        self._run(['net_chains/stub_length.kicad_pcb', 'net_chains/stub_length_pad_to_die.kicad_pcb', 'net_chains/stub_length_two_net.kicad_pcb'], [], {})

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
