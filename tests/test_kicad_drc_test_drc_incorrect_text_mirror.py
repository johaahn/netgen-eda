"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_incorrect_text_mirror.cpp (2 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcincorrecttextmirror(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCIncorrectTextMirror(self):
        """DRCE non couvert par le DRC pcbc: DRCE_MIRRORED_TEXT_ON_FRONT_LAYER, DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER"""
        self._run(['incorrect_text_mirroring_drc'], ['DRCE_MIRRORED_TEXT_ON_FRONT_LAYER', 'DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER'], {'incorrect_text_mirroring_drc': '8'})

    @unittest.expectedFailure
    def test_DRCIncorrectTextMirrorOnHiddenLayers(self):
        """DRCE non couvert par le DRC pcbc: DRCE_MIRRORED_TEXT_ON_FRONT_LAYER, DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER"""
        self._run(['incorrect_text_mirroring_drc'], ['DRCE_MIRRORED_TEXT_ON_FRONT_LAYER', 'DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_MIRRORED_TEXT_ON_FRONT_LAYER', 'DRCE_UNMIRRORED_TEXT_ON_BACK_LAYER'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
