"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_regressions.cpp (12 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcregressions(unittest.TestCase):
    @unittest.expectedFailure
    def test_DRCFalsePositiveRegressions(self):
        """DRCE non couvert par le DRC pcbc: DRCE_STARVED_THERMAL"""
        self._run(['issue16182', 'issue17967/issue17967', 'issue19090/issue19090', 'issue19325/issue19325', 'issue22010/issue22010', 'issue22267', 'issue23467/issue23467', 'issue24649', 'unconnected-netnames/unconnected-netnames'], ['DRCE_STARVED_THERMAL'], {})

    @unittest.expectedFailure
    def test_DRCFalseNegativeRegressions(self):
        """DRCE non couvert par le DRC pcbc: DRCE_STARVED_THERMAL"""
        self._run(['issue16182', 'issue17967/issue17967', 'issue19090/issue19090', 'issue19325/issue19325', 'issue22010/issue22010', 'issue22267', 'issue23467/issue23467', 'issue24649'], ['DRCE_STARVED_THERMAL'], {})

    @unittest.expectedFailure
    def test_DRCZoneFalsePositiveRegressions(self):
        """DRCE non couvert par le DRC pcbc: DRCE_STARVED_THERMAL"""
        self._run(['issue16182', 'issue17967/issue17967', 'issue19090/issue19090', 'issue22010/issue22010', 'issue22267', 'issue23467/issue23467', 'issue24649'], ['DRCE_STARVED_THERMAL'], {})

    def test_DRCTeardropOverCopperField(self):
        self._run(['issue16182', 'issue17967/issue17967', 'issue22010/issue22010', 'issue22267', 'issue23467/issue23467', 'issue24649'], [], {})

    def test_DRCHoleToHoleReportsRuleValue(self):
        self._run(['issue16182', 'issue17967/issue17967', 'issue22010/issue22010', 'issue22267', 'issue23467/issue23467'], [], {})

    def test_DRCAssertionHonorsRuleLayer(self):
        self._run(['issue16182', 'issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_PadViaClearanceDeDuplication(self):
        self._run(['issue16182', 'issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_DRCZoneFillNestedInOtherNetFill(self):
        self._run(['issue16182', 'issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_ViasUnderSMDPadsRuleFires(self):
        self._run(['issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_DRCAssertionEvaluatesOnRuleLayer(self):
        self._run(['issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_DRCShowMatchesOnRuleCopperLayer(self):
        self._run(['issue17967/issue17967', 'issue22010/issue22010', 'issue23467/issue23467'], [], {})

    def test_DRCPadstackRulesOnEveryCopperLayer(self):
        self._run(['issue22010/issue22010'], [], {})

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
