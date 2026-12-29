"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/test_drc_schematic_parity_issue25687.cpp (4 cas).
Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.
"""
import unittest
from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP


class TestTestdrcschematicparityissue25687(unittest.TestCase):
    @unittest.skip('parité schéma (hors périmètre DRC pcbc)')
    def test_DRCSchematicParityFieldTextVarIssue25687(self):
        pass

    @unittest.skip('parité schéma (hors périmètre DRC pcbc)')
    def test_DRCSchematicParityValueTextVarIssue25687(self):
        pass

    @unittest.skip('parité schéma (hors périmètre DRC pcbc)')
    def test_DRCSchematicParityFieldMismatchIssue25687(self):
        pass

    @unittest.skip('parité schéma (hors périmètre DRC pcbc)')
    def test_DRCSchematicParityValueMismatchIssue25687(self):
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
