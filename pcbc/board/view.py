"""Lancement of GerbView (KiCad) on a folder of Gerber — without taper the commande.

    ng.view("out/exotic")            # ouvre gerbview with F.Cu, B.Cu, In*.Cu, Edge.Cuts, drill.drl
    cmd = gerbview_command("out/exotic")   # argv ready (testable without run)

Without gerbview installed, `view()` renvoie None and a message (fallback: render_svg).
"""

import glob
import os
import shutil
import subprocess

def gerber_files(outdir):
    """Files Gerber/Excellon of folder, in the ordre of affichage advised :
    F.Cu, In1.Cu..InN.Cu (ordre numérique), B.Cu, Edge.Cuts, drill.drl."""
    files = []
    p = os.path.join(outdir, "F.Cu.gbr")
    if os.path.exists(p):
        files.append(p)
    files.extend(sorted(glob.glob(os.path.join(outdir, "In*.Cu.gbr")),
                        key=lambda s: int("".join(c for c in os.path.basename(s) if c.isdigit()) or 0)))
    for name in ("B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"):
        p = os.path.join(outdir, name)
        if os.path.exists(p):
            files.append(p)
    return files


def gerbview_command(outdir="."):
    """Commande gerbview (argv) for visualiser the folder of Gerber."""
    files = gerber_files(outdir)
    if not files:
        raise FileNotFoundError(f"no file Gerber in {outdir!r} (export of abord with gerber(...))")
    return ["gerbview"] + files


def view(outdir=".", wait=False):
    """Ouvre GerbView on the folder of Gerber. Returns the commande launched,
    or None if gerbview not is not installed (message in this case)."""
    cmd = gerbview_command(outdir)
    exe = shutil.which("gerbview") or shutil.which("kicad-gerbview")
    if exe is None:
        return None
    cmd[0] = exe
    if wait:
        subprocess.run(cmd, check=True)
    else:
        subprocess.Popen(cmd)
    return cmd
