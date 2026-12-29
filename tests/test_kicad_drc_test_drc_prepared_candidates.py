"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_prepared_candidates.cpp (7 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcpreparedcandidates(unittest.TestCase):
    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCPreparedCopperQueryMatchesLegacy(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCPreparedCopperFilterInvocationParity(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCPreparedCopperCreditUsesMinimumPadding(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCCreditCallSitesSatisfyContainment(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCGraphicBoundsDoNotContainTheirEffectiveShape(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCZoneIndexMatchesOrderedLinearScan(self):
        pass

    @unittest.skip('internes du moteur DRC KiCad (candidats préparés)')
    def test_DRCZonePairEnumerationMatchesNestedLoop(self):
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
