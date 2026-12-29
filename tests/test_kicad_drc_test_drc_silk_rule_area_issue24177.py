"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_silk_rule_area_issue24177.cpp (1 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcsilkruleareaissue24177(unittest.TestCase):
    def test_RuleAreaDoesNotCauseSilkOrMaskViolationsIssue24177(self):
        self._run(['issue24177/silk_rule_area', 'issue24177/silk_rule_area.kicad_pcb'], ['DRCE_SILK_CLEARANCE', 'DRCE_SILK_EDGE_CLEARANCE', 'DRCE_SILK_MASK_CLEARANCE', 'DRCE_SOLDERMASK_BRIDGE'], {})

    def _run(self, boards, err, counts):
        for b in boards:
            with self.subTest(board=b):
                state = load_board(b)
                viols = run_drc_target(state, ['DRCE_SILK_CLEARANCE', 'DRCE_SILK_EDGE_CLEARANCE', 'DRCE_SILK_MASK_CLEARANCE', 'DRCE_SOLDERMASK_BRIDGE'])
                exp = counts.get(b) or counts.get(b.split('/')[-1])
                if exp is not None:
                    self.assertEqual(len(viols), int(exp),
                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))

if __name__ == '__main__':
    unittest.main()
