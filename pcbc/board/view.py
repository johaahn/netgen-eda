"""Lancement of GerbView (KiCad) on a folder of Gerber — without taper the commande.

    ng.view("out/exotic")            # ouvre gerbview with F.Cu, B.Cu, In*.Cu, Edge.Cuts, drill.drl
    cmd = gerbview_command("out/exotic")   # argv ready (testable without run)

Without gerbview installed, `view()` renvoie None and a message (fallback: render_svg).
"""

import glob
import os
import shutil
import subprocess

_GERBER_ORDER = ["F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"]


def gerber_files(outdir):
    """Files Gerber/Excellon of folder, in the ordre of affichage advised."""
    files = []
    for name in _GERBER_ORDER:
        p = os.path.join(outdir, name)
        if os.path.exists(p):
            files.append(p)
    for p in sorted(glob.glob(os.path.join(outdir, "In*.Cu.gbr"))):
        files.insert(1, p) if len(files) > 1 else files.append(p)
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
