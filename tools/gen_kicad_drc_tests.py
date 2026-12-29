#!/usr/bin/env python3
"""Génère tests/test_kicad_drc_*.py à partir des cas DRC KiCad.

Source : $KICAD_SRC/qa/tests/pcbnew/drc/*.cpp (défaut /tmp/kicad).
Un fichier de test plat par .cpp KiCad, un test par BOOST_*_TEST_CASE :
- cas LoadBoard : board réel (fetch à la demande) -> load_kicad_pcb -> run_drc
  (API unique R14) -> filtrage sévérité -> assertion du compte attendu.
- cas programmatiques / internes : conservés en expectedFailure/skip avec la
  raison, pour que la suite pcbc couvre les 396 cas un jour.

Régénérer : python3 tools/gen_kicad_drc_tests.py
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from tests._kicad_drc import drce_types

KICAD_SRC = os.environ.get("KICAD_SRC", "/tmp/kicad")
SRC = os.path.join(KICAD_SRC, "qa", "tests", "pcbnew", "drc")
OUT = os.path.join(ROOT, "tests")

INTERNAL_FILES = {
    "test_drc_rule_editor.cpp": "éditeur GUI de règles KiCad (hors périmètre pcbc)",
    "test_drc_rule_document.cpp": "parseur de document de règles KiCad (hors périmètre pcbc)",
    "test_drc_prepared_candidates.cpp": "internes du moteur DRC KiCad (candidats préparés)",
    "test_drc_error_limit.cpp": "internes du moteur DRC KiCad (limite d'erreurs)",
    "test_drc_schematic_parity_issue25687.cpp": "parité schéma (hors périmètre DRC pcbc)",
    "test_drc_unconnected_save.cpp": "sauvegarde DRC KiCad (hors périmètre pcbc)",
    "test_drc_unconnected_items_exclusion_loss.cpp": "exclusions DRC KiCad (hors périmètre pcbc)",
}

CASE_RE = re.compile(r'BOOST_[A-Z_]*TEST_CASE\(\s*([A-Za-z0-9_]+)')



def split_cases(text):
    cases = []
    for m in CASE_RE.finditer(text):
        i = text.find('{', m.end())
        depth, j = 1, i
        while j < len(text) and depth:
            if text[j] == '{':
                depth += 1
            elif text[j] == '}':
                depth -= 1
            j += 1
        cases.append((m.group(1), text[i:j]))
    return cases


def classify(cpp, body):
    boards = set()
    for m in re.finditer(r'LoadBoard\(\s*m_settingsManager\s*,\s*"([^"]+)"', body):
        boards.add(m.group(1))
    for m in re.finditer(r'RequireBoardFromPcbnewQAData\(\s*"([^"]+\.kicad_pcb)"', body):
        boards.add(m.group(1)[:-len(".kicad_pcb")])
    for m in re.finditer(r'\{\s*"([A-Za-z0-9_.-]+)"\s*,\s*(\d+)\s*\}', body):
        boards.add(m.group(1))
    for m in re.finditer(r'"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"', body):
        boards.add(m.group(1))
    if "LoadBoard" not in body and "RequireBoardFromPcbnewQAData" not in body and not boards:
        return None
    return sorted(boards)


def gen_file(path):
    cpp = os.path.basename(path)
    base = cpp[:-4]
    text = open(path, encoding="utf-8", errors="replace").read()
    cases = split_cases(text)
    lines = [
        '"""Tests DRC portés de KiCad: qa/tests/pcbnew/drc/%s (%d cas).' % (cpp, len(cases)),
        'Généré par tools/gen_kicad_drc_tests.py — ne pas éditer à la main.',
        '"""',
        "import unittest",
        "from tests._kicad_drc import load_board, run_drc_target, drce_types, DRCE_MAP",
        "",
        "",
        "class Test%s(unittest.TestCase):" % re.sub(r'[^A-Za-z0-9]', '', base).capitalize(),
    ]
    n_real = 0
    for name, body in cases:
        if cpp in INTERNAL_FILES:
            lines.append("    @unittest.skip(%r)" % INTERNAL_FILES[cpp])
            lines.append("    def test_%s(self):" % name)
            lines.append("        pass")
            lines.append("")
            continue
        boards = classify(cpp, body)
        err = sorted(set(re.findall(r'(DRCE_[A-Z_0-9]+)\s*\]\s*=\s*SEVERITY::RPT_SEVERITY_ERROR', body)))
        counts = dict(re.findall(r'\{\s*"([A-Za-z0-9_.-]+)"\s*,\s*(\d+)\s*\}', body))
        if boards is None:
            reason = "cas programmatique KiCad à porter dans pcbc"
            lines.append("    @unittest.skip(%r)" % reason)
            lines.append("    def test_%s(self):" % name)
            lines.append("        pass")
            lines.append("")
            continue
        if err and not drce_types(err):
            reason = "DRCE non couvert par le DRC pcbc: %s" % ", ".join(err)
            lines.append("    @unittest.expectedFailure")
            lines.append("    def test_%s(self):" % name)
            lines.append('        """%s"""' % reason.replace('"', "'"))
            lines.append("        self._run(%r, %r, %r)" % (boards, err, counts))
            lines.append("")
            continue
        n_real += 1
        lines.append("    def test_%s(self):" % name)
        lines.append("        self._run(%r, %r, %r)" % (boards, err, counts))
        lines.append("")
    lines.append("    def _run(self, boards, err, counts):")
    lines.append("        for b in boards:")
    lines.append("            with self.subTest(board=b):")
    lines.append("                state = load_board(b)")
    lines.append("                viols = run_drc_target(state, err)")
    lines.append("                exp = counts.get(b) or counts.get(b.split('/')[-1])")
    lines.append("                if exp is not None:")
    lines.append("                    self.assertEqual(len(viols), int(exp),")
    lines.append("                                     '%s: %d violations cible, attendu %s' % (b, len(viols), exp))")
    lines.append("")
    lines.append("if __name__ == '__main__':")
    lines.append("    unittest.main()")
    out = os.path.join(OUT, "test_kicad_drc_%s.py" % base)
    open(out, "w").write("\n".join(lines) + "\n")
    return len(cases), n_real


def main():
    total = real = 0
    files = sorted(glob.glob(os.path.join(SRC, "test_*.cpp")))
    for path in files:
        n, r = gen_file(path)
        total += n
        real += r
    print("%d fichiers générés, %d cas dont %d e2e LoadBoard" % (len(files), total, real))


if __name__ == "__main__":
    sys.exit(main())
