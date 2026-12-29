"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_backdrill_postmachining.cpp (16 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcbackdrillpostmachining(unittest.TestCase):
    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaBackdrillLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaBottomBackdrillLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaPostMachiningLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PadBackdrillLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaEffectiveShapeOnBackdrilledLayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ZoneConnectivityWithBackdrill(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_DRCTrackOnPostMachinedLayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_DRCTrackOnBackdrilledLayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_DRCTrackOnUnaffectedLayerNoDRC(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_DRCTrackOnBackdrilledPadLayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PadPostMachiningLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PadBackPostMachiningLayerDetection(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaBothBackdrillAndPostMachining(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_CountersinkAngleDecidegrees(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_PadEffectiveShapeOnBackdrilledInnerLayer(self):
        pass

    @unittest.skip('cas programmatique KiCad à porter dans pcbc')
    def test_ViaHoleShapeUsesNetclassDrill(self):
        pass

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
