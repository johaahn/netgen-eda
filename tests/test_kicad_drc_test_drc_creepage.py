"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_creepage.cpp (21 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrccreepage(unittest.TestCase):
    def test_CreepageHVvsGND(self):
        self._run(['creepage/creepage', 'creepage/creepage_malformed_edge', 'creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageMalformedEdge(self):
        self._run(['creepage/creepage_malformed_edge', 'creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageIgnoresRuleAreas(self):
        self._run(['creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageRoutesAroundEllipticalSlot(self):
        self._run(['creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageAroundSlotIssue20480(self):
        self._run(['creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepagePerformanceIssue21482(self):
        self._run(['creepage_slots/creepage_slots', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageDualSlotsIssue23364(self):
        self._run(['creepage_slots/creepage_slots', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageNPTHSlotIssue23389(self):
        self._run(['issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepagePathStartPointIssue23576(self):
        self._run(['issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageRoundedRectSlotIssue23578(self):
        self._run(['issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageBezierSlotIssue23658(self):
        self._run(['issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageTwoNPTHSlotsIssue24523(self):
        self._run(['issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageRuleAreaConditionIssue24853(self):
        self._run(['issue24286/issue24286', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], ['DRCE_CREEPAGE'], {})

    def test_CreepageSlotCornerIssue24597(self):
        self._run(['issue24286/issue24286', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597'], ['DRCE_CREEPAGE'], {})

    def test_CreepageRotatedRectPadIssue24543(self):
        self._run(['issue24286/issue24286', 'issue24543/issue24543', 'issue24544/issue24544'], ['DRCE_CREEPAGE'], {})

    def test_CreepageRoundedSlotIssue24544(self):
        self._run(['issue24286/issue24286', 'issue24544/issue24544'], ['DRCE_CREEPAGE'], {})

    def test_CreepageNPTHBetweenPadsIssue24286(self):
        self._run(['issue24286/issue24286'], ['DRCE_CREEPAGE'], {})

    def test_CreepageCircleToHoleKeepsReachableTangent(self):
        self._run(['creepage/creepage'], [], {})

    def test_CreepageCircleInsideHoleKeepsRadialGap(self):
        self._run(['creepage/creepage'], [], {})

    def test_CreepageStadiumCapsBlockOuterSide(self):
        self._run(['creepage/creepage', 'creepage/creepage_malformed_edge', 'creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], [], {})

    def test_CreepageStadiumCapsArcOutward(self):
        self._run(['creepage/creepage', 'creepage/creepage_malformed_edge', 'creepage_slots/creepage_slots', 'issue20480/issue20480', 'issue21482/issue21482', 'issue23389/issue23389', 'issue23578/issue23578', 'issue23658/issue23658', 'issue24286/issue24286', 'issue24523/issue24523', 'issue24543/issue24543', 'issue24544/issue24544', 'issue24597/issue24597', 'issue24853/issue24853'], [], {})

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
