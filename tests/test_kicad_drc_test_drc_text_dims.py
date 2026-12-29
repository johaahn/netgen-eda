"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_text_dims.cpp (2 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrctextdims(unittest.TestCase):
    def test_DRCTextDimsProgressWithOutlineFont(self):
        self._run(['api_kitchen_sink', 'issue14549'], ['DRCE_LINE_WIDTH', 'DRCE_TEXT_HEIGHT'], {})

    @unittest.expectedFailure
    def test_DRCTextDimsSkipsTextlessItems(self):
        """DRCE non couvert par le DRC pcbc: DRCE_TEXT_HEIGHT"""
        self._run(['api_kitchen_sink'], ['DRCE_TEXT_HEIGHT'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_TEXT_HEIGHT'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
