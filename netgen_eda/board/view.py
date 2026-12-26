"""Lancement de GerbView (KiCad) sur un dossier de Gerber — sans taper la commande.

    ng.view("out/exotic")            # ouvre gerbview avec F.Cu, B.Cu, In*.Cu, Edge.Cuts, drill.drl
    cmd = gerbview_command("out/exotic")   # argv prêt (testable sans lancer)

Sans gerbview installé, `view()` renvoie None et un message (fallback: render_svg).
"""

import glob
import os
import shutil
import subprocess

_GERBER_ORDER = ["F.Cu.gbr", "B.Cu.gbr", "Edge.Cuts.gbr", "drill.drl"]


def gerber_files(outdir):
    """Fichiers Gerber/Excellon du dossier, dans l'ordre d'affichage conseillé."""
    files = []
    for name in _GERBER_ORDER:
        p = os.path.join(outdir, name)
        if os.path.exists(p):
            files.append(p)
    for p in sorted(glob.glob(os.path.join(outdir, "In*.Cu.gbr"))):
        files.insert(1, p) if len(files) > 1 else files.append(p)
    return files


def gerbview_command(outdir="."):
    """Commande gerbview (argv) pour visualiser le dossier de Gerber."""
    files = gerber_files(outdir)
    if not files:
        raise FileNotFoundError(f"aucun fichier Gerber dans {outdir!r} (exporter d'abord avec gerber(...))")
    return ["gerbview"] + files


def view(outdir=".", wait=False):
    """Ouvre GerbView sur le dossier de Gerber. Retourne la commande lancée,
    ou None si gerbview n'est pas installé (message dans ce cas)."""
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
