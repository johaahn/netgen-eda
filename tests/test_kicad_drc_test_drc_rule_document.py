"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_rule_document.cpp (30 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcruledocument(unittest.TestCase):
    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_UneditedRulesRoundTripVerbatim(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AddingARuleLeavesTheOthersUntouched(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AMergedRuleIsWrittenBackAsOneRule(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_MoveSwapsWithTheNeighbourOfTheSameConstraint(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_TextOnlyRuleListsUnderEachConstraintItSets(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ImportingFromABoardWithoutARulesFileChangesNothing(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ImportingFromABoardWithRulesReplacesThem(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_TypographicQuotesInAFileOnDiskStillParse(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ARangeWithOneEndIsNotGivenAnInventedBound(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ARangeWithBothEndsStillReachesItsPanel(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AnEditedTextRuleKeepsItsIndent(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AWidthOrGapMissingABoundIsKeptAsWritten(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ASplitRuleKeepsThePredicateItsPartsShare(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AConditionThePanelCannotWriteBackIsKeptAsWritten(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AViaTypeChosenForASplitRuleNarrowsOnlyTheViaPart(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_RenamingOneConstraintRenamesTheWholeRule(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_RulesAddedSeparatelyStayApartWhenTheyShareAName(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_TextRuleMovesAmongTheRulesOfThePageItIsShownOn(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ATextRuleIsListedOnceWhenTwoSectionsShareAConstraintCode(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_TextThatDoesNotParseIsKeptAsWritten(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_ConstraintCodeMustEndAtADelimiter(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_DuplicateFollowsItsOriginalAsAnIndependentRule(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_DuplicatingACopyCountsOnFromTheOriginalName(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_RuleNamesAreUniqueWithinAConstraint(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_SplitRuleIsListedOnceOnItsSiblingsPage(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_EveryBoardConstraintWithRulesResolvesToAPage(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_EveryBoardDefaultIsWrittenByOnePageOnly(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_EveryConstraintWithARulePageHasItsDefaultThere(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_EachDefaultTravelsWithItsImportGroup(self):
        pass

    @unittest.skip('parseur de document de règles KiCad (hors périmètre pcbc)')
    def test_AConditionedDefaultSitsWithTheConstraintItNarrows(self):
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
