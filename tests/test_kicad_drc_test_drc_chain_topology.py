"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_chain_topology.cpp (5 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcchaintopology(unittest.TestCase):
    def test_TopologyTreeOnSimpleTrunk(self):
        self._run(['net_chains/chain_topology_cycle.kicad_pcb', 'net_chains/chain_topology_disconnected.kicad_pcb', 'net_chains/chain_topology_missing_terminal.kicad_pcb', 'net_chains/chain_topology_t_stub.kicad_pcb', 'net_chains/chain_topology_trunk.kicad_pcb'], [], {})

    def test_TopologyDetectsTStub(self):
        self._run(['net_chains/chain_topology_cycle.kicad_pcb', 'net_chains/chain_topology_disconnected.kicad_pcb', 'net_chains/chain_topology_missing_terminal.kicad_pcb', 'net_chains/chain_topology_t_stub.kicad_pcb'], [], {})

    def test_TopologyMissingTerminalPad(self):
        self._run(['net_chains/chain_topology_cycle.kicad_pcb', 'net_chains/chain_topology_disconnected.kicad_pcb', 'net_chains/chain_topology_missing_terminal.kicad_pcb'], [], {})

    def test_TopologyDisconnected(self):
        self._run(['net_chains/chain_topology_cycle.kicad_pcb', 'net_chains/chain_topology_disconnected.kicad_pcb'], [], {})

    def test_TopologyCycleDetected(self):
        self._run(['net_chains/chain_topology_cycle.kicad_pcb'], [], {})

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
