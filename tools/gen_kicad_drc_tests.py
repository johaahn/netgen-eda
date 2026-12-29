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

# Fichiers KiCad hors périmètre pcbc : non générés du tout.
# pcbc n'a ni GUI (éditeur de règles), ni parseur de document de règles,
# ni les internes du moteur DRC KiCad, ni la parité schéma, ni la
# persistance des exclusions DRC.
OUT_OF_SCOPE_FILES = {
    "test_drc_rule_editor.cpp",
    "test_drc_rule_document.cpp",
    "test_drc_prepared_candidates.cpp",
    "test_drc_error_limit.cpp",
    "test_drc_schematic_parity_issue25687.cpp",
    "test_drc_unconnected_save.cpp",
    "test_drc_unconnected_items_exclusion_loss.cpp",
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


def file_boards(filetext):
    """Boards référencés n'importe où dans le fichier (helpers compris)."""
    boards = set()
    for m in re.finditer(r'LoadBoard\(\s*\w+\s*,\s*([A-Za-z0-9_.]+|"[^"]+")', filetext):
        b = m.group(1).strip('"')
        if re.match(r'^[A-Za-z0-9_.-]+$', b):
            boards.add(b)
    for m in re.finditer(r'RequireBoardFromPcbnewQAData\(\s*"([^"]+\.kicad_pcb)"', filetext):
        boards.add(m.group(1)[:-len(".kicad_pcb")])
    for m in re.finditer(r'"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"', filetext):
        boards.add(m.group(1))
    return boards


def classify(cpp, body, filetext):
    boards = set()
    for m in re.finditer(r'"([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)"', body):
        boards.add(m.group(1))
    for m in re.finditer(r'\{\s*"([A-Za-z0-9_.-]+)"\s*,\s*\d+\s*\}', body):
        boards.add(m.group(1))
    if not boards and ("LoadBoard" in filetext or "RequireBoardFromPcbnewQAData" in filetext):
        # le cas passe par un helper du fichier : boards du fichier mentionnés
        # dans le cas, sinon tous les boards du fichier
        fb = file_boards(filetext)
        inbody = {b for b in fb if b in body or b.split("/")[-1] in body}
        boards = inbody or fb
        if boards:
            return sorted(boards)
    if not boards:
        return None
    return sorted(boards)


def gen_file(path):
    cpp = os.path.basename(path)
    base = cpp[:-4]
    text = open(path, encoding="utf-8", errors="replace").read()
    cases = split_cases(text)
    fboards = file_boards(text)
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
        boards = classify(cpp, body, text)
        err = sorted(set(re.findall(r'(DRCE_[A-Z_0-9]+)\s*\]\s*=\s*SEVERITY::RPT_SEVERITY_ERROR', body)))
        counts = dict(re.findall(r'\{\s*"([A-Za-z0-9_.-]+)"\s*,\s*(\d+)\s*\}', body))
        for m in re.finditer(r'"([A-Za-z0-9_./-]+)"\s*,\s*(\d+)\s*\)', body):
            counts.setdefault(m.group(1).split("/")[-1], m.group(2))
            counts.setdefault(m.group(1), m.group(2))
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
    files = [p for p in files if os.path.basename(p) not in OUT_OF_SCOPE_FILES]
    for path in files:
        n, r = gen_file(path)
        total += n
        real += r
    print("%d fichiers générés, %d cas dont %d e2e LoadBoard" % (len(files), total, real))


if __name__ == "__main__":
    sys.exit(main())
