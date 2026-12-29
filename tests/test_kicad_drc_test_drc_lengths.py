"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_lengths.cpp (3 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrclengths(unittest.TestCase):
    def test_DRCLengths(self):
        self._run(['issue22536', 'length_calculations', 'time_calculations', 'via_off_center', 'vme-wren'], ['DRCE_LENGTH_OUT_OF_RANGE'], {'length_calculations': '0', 'time_calculations': '0', 'issue22536': '0', 'via_off_center': '0'})

    def test_ViaElectricalSpan(self):
        self._run(['issue22536', 'vme-wren'], [], {})

    def test_FromToPathIgnoresConnectivityOrder(self):
        self._run(['vme-wren'], [], {})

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
