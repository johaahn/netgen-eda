"""Test real-world : charger un .kicad_pcb complexe produit par KiCad
(OrangeCrab r0.2.1, KiCad 5.1, 163 modules / 7280 segments / 441 vias /
40 zones / contour à 4 arcs) et le ré-enregistrer avec pcbc sans perdre
d'aucune information : le contenu rechargé doit être identique.

La source est au format KiCad 5.1 (tstamp) et pcbc écrit du KiCad 8 (uuid) :
on compare le CONTENU (nets, pads, segments, vias, plans, contour), pas les octets.
"""

import os
import subprocess
import tempfile
import unittest

from pcbc.board import load_kicad_pcb, write_kicad_pcb

ORANGECRAB_URL = ("https://api.github.com/repos/orangecrab-FPGA/orangecrab-hardware"
                  "/contents/hardware/orangecrab_r0.2.1/OrangeCrab.kicad_pcb?ref=c511d569")


def _find_orangecrab():
    for cand in (os.environ.get("ORANGECRAB_PCB"),
                 "/tmp/OrangeCrab.kicad_pcb",
                 os.path.join(os.path.dirname(__file__), "..", "examples", "OrangeCrab.kicad_pcb")):
        if cand and os.path.isfile(cand):
            return cand
    # sinon on tente de le télécharger via gh (disponible dans ce workspace)
    dst = "/tmp/OrangeCrab.kicad_pcb"
    try:
        with open(dst, "wb") as f:
            subprocess.run(["gh", "api", ORANGECRAB_URL,
                            "-H", "Accept: application/vnd.github.raw"],
                           stdout=f, check=True, timeout=120)
        return dst
    except Exception:
        return None


def _norm_outline(board):
    """Outline normalisé : coordonnées arrondies (nm), points doublons
    consecutifs (dont point de fermeture == premier) retirés."""
    out = []
    for item in board.get("outline") or []:
        if isinstance(item, dict):
            a = item["arc"]
            n = ("arc", tuple(round(float(v), 6) for v in a["to"]),
                 tuple(round(float(v), 6) for v in a["center"]), bool(a["clockwise"]))
        else:
            n = tuple(round(float(v), 6) for v in item)
        if not out or out[-1] != n:
            out.append(n)
    if len(out) > 1 and out[0] == out[-1]:
        out.pop()
    return tuple(out)


def _snapshot(s):
    d = s.data
    nets = {}
    for name, e in d["routing"]["nets"].items():
        segs = tuple(sorted(
            (tuple(round(float(v), 6) for v in g["from"]),
             tuple(round(float(v), 6) for v in g["to"]),
             g.get("layer"), round(float(g.get("width_mm", 0)), 6))
            for g in e.get("segments", [])))
        vias = tuple(sorted(
            (round(float(v["x"]), 6), round(float(v["y"]), 6),
             round(float(v.get("pad_mm", 0)), 6), round(float(v.get("drill_mm", 0)), 6),
             v.get("type", ""))
            for v in e.get("vias", [])))
        nets[name] = (segs, vias)
    fps = {}
    for ref, e in d["placement"].items():
        pads = tuple(sorted(
            (str(p.get("number")), round(float(p["x"]), 6), round(float(p["y"]), 6),
             p.get("net"), p.get("shape"),
             round(float(p.get("size_mm", p.get("w_mm", 0))), 6),
             round(float(p.get("h_mm", p.get("size_mm", 0))), 6),
             round(float(p.get("drill_mm", 0)), 6),
             round(float(p.get("drill_h_mm", 0)), 6))
            for p in (e.get("footprint") or {}).get("pads", [])))
        fps[ref] = (round(float(e["x"]), 6), round(float(e["y"]), 6),
                    round(float(e.get("rot", 0)) % 360, 6), pads)
    planes = {}
    for p, pl in d.get("planes", {}).items():
        if pl.get("polygon"):
            geom = ("poly", tuple(sorted((round(float(x), 6), round(float(y), 6))
                                         for x, y in pl["polygon"])))
        else:
            r = pl["region"]
            geom = ("rect", round(float(r["x0"]), 6), round(float(r["y0"]), 6),
                    round(float(r["x1"]), 6), round(float(r["y1"]), 6))
        planes[p] = (pl["net"], pl["layer"], geom)
    return {
        "size": (round(float(d["board"]["width_mm"]), 6),
                 round(float(d["board"]["height_mm"]), 6), d["board"]["layers"]),
        "outline": _norm_outline(d["board"]),
        "fps": fps,
        "nets": nets,
        "planes": planes,
        "npth": sorted((round(float(h["x"]), 6), round(float(h["y"]), 6),
                        round(float((h.get("shape") or {}).get("diameter_mm", 0)), 6))
                       for h in d["board"].get("npth", [])),
        "cutouts": sorted(tuple(tuple(round(float(v), 6) for v in p) for p in c)
                          for c in d["board"].get("cutouts", [])),
    }


class TestOrangeCrabRealWorld(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = _find_orangecrab()
        if cls.src is None:
            raise unittest.SkipTest("OrangeCrab.kicad_pcb introuvable "
                                    "(ni ORANGECRAB_PCB, ni /tmp, ni gh api)")
        cls.state = load_kicad_pcb(cls.src)

    def test_source_est_complexe(self):
        """Sanity : le fichier source est bien le gros design attendu."""
        s = self.state
        n_seg = sum(len(e.get("segments", [])) for e in s.data["routing"]["nets"].values())
        n_via = sum(len(e.get("vias", [])) for e in s.data["routing"]["nets"].values())
        self.assertGreaterEqual(len(s.data["placement"]), 150)   # 163 modules
        self.assertGreaterEqual(n_seg, 7000)                     # 7280 segments
        self.assertGreaterEqual(n_via, 400)                     # 441 vias
        self.assertGreaterEqual(len(s.data["routing"]["nets"]), 120)
        self.assertGreaterEqual(len(s.data.get("planes", {})), 10)
        self.assertEqual(s.data["board"]["layers"], 6)
        arcs = [i for i in s.data["board"].get("outline", []) if isinstance(i, dict)]
        self.assertEqual(len(arcs), 4)  # contour à coins arrondis

    def test_aller_retour_sans_perte(self):
        """load -> write_kicad_pcb -> reload : contenu identique, rien de perdu."""
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "OrangeCrab_out.kicad_pcb")
            write_kicad_pcb(self.state, out)
            self.assertGreater(os.path.getsize(out), 500_000)
            s2 = load_kicad_pcb(out)
        a, b = _snapshot(self.state), _snapshot(s2)
        self.assertEqual(a["size"], b["size"])
        self.assertEqual(a["outline"], b["outline"])
        self.assertEqual(a["npth"], b["npth"])
        self.assertEqual(a["cutouts"], b["cutouts"])
        self.assertEqual(a["planes"], b["planes"])
        self.assertEqual(a["nets"], b["nets"])
        self.assertEqual(a["fps"], b["fps"])


if __name__ == "__main__":
    unittest.main()
