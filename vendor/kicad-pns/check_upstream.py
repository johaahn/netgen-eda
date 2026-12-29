#!/usr/bin/env python3
"""Vérifie que le cœur PNS vendoré n'a pas dérivé du upstream KiCad.

Stratégie en deux niveaux (évite le rate limit de l'API GitHub) :
1. un seul appel API lit le SHA du commit master upstream ; s'il est identique
   à UPSTREAM_COMMIT.txt, aucun drift possible -> exit 0 sans rien télécharger ;
2. sinon, comparaison blob-à-blob (git hash-object local vs arbre upstream,
   arbres mis en cache dans /tmp/kicad_upstream_trees.json).

Usage : python3 vendor/kicad-pns/check_upstream.py [--force-trees]
Codes : 0 = à jour, 1 = drift (nouveau commit KiCad à re-vendorer), 2 = erreur API.
Après re-vendoring : mettre à jour UPSTREAM_COMMIT.txt.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "KiCad/kicad-source-mirror"
CACHE = "/tmp/kicad_upstream_trees.json"

# prefixe vendor -> prefixe upstream dans le dépôt KiCad
PREFIX_MAP = {
    "include/": "include/",
    "router/": "pcbnew/router/",
    "src/": "libs/kimath/src/",
}
UPSTREAM_DIRS = sorted(set(PREFIX_MAP.values()))


def upstream_sha_map(refresh=False):
    if not refresh and os.path.exists(CACHE):
        return json.load(open(CACHE))
    trees = {}
    for d in UPSTREAM_DIRS:
        r = subprocess.run(
            ["gh", "api", f"repos/{REPO}/git/trees/master:{d}?recursive=1",
             "--jq", '.tree[] | select(.type=="blob") | [.path, .sha] | @tsv'],
            capture_output=True, text=True)
        if r.returncode != 0:
            print("ERREUR upstream %s: %s" % (d, r.stderr.strip()[:200]), file=sys.stderr)
            sys.exit(2)
        m = {}
        for line in r.stdout.splitlines():
            p, sha = line.split("\t")
            m[p] = sha
        trees[d] = m
    json.dump(trees, open(CACHE, "w"))
    return trees


def current_master_sha():
    r = subprocess.run(["gh", "api", f"repos/{REPO}/commits/master", "--jq", ".sha"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("ERREUR API (commit master): %s" % r.stderr.strip()[:200], file=sys.stderr)
        sys.exit(2)
    return r.stdout.strip()


def main():
    force = "--force-trees" in sys.argv
    ref = open(os.path.join(HERE, "UPSTREAM_COMMIT.txt")).read().strip()
    cur = current_master_sha()
    print(f"commit upstream master: {cur}")
    print(f"commit de référence (UPSTREAM_COMMIT.txt): {ref}")
    if cur == ref and not force:
        print("COMMIT INCHANGÉ -> aucun drift possible, cœur PNS vendor à jour.")
        return 0
    print("COMMIT CHANGÉ (ou --force-trees) -> comparaison blob-à-blob...")
    files = [l.split()[1] for l in open(os.path.join(HERE, "SHA256SUMS.kicad")) if l.strip()]
    trees = upstream_sha_map(force)
    drift, missing, ok = [], [], 0
    for f in files:
        up = None
        for vp, up_base in PREFIX_MAP.items():
            if f.startswith(vp):
                up = up_base + f[len(vp):]
                break
        if up is None:
            missing.append(f + " (pas de mapping)")
            continue
        found = None
        for d, m in trees.items():
            if up.startswith(d) and up[len(d):] in m:
                found = m[up[len(d):]]
                break
        local = subprocess.run(["git", "hash-object", os.path.join(HERE, f)],
                               capture_output=True, text=True).stdout.strip()
        if found is None:
            missing.append(up)
        elif found != local:
            drift.append((f, up))
        else:
            ok += 1
    print(f"{ok}/{len(files)} fichiers identiques à upstream master")
    if drift:
        print(f"DRIFT ({len(drift)}) — nouvelle version KiCad détectée, à re-vendorer :")
        for f, up in drift[:50]:
            print(f"  {f}  ->  {up}")
        if len(drift) > 50:
            print(f"  ... et {len(drift) - 50} autres")
    if missing:
        print(f"FICHIERS ABSENTS DU UPSTREAM ({len(missing)}) :")
        for m in missing[:20]:
            print("  " + m)
    if not drift and not missing:
        print("AUCUN DRIFT : le cœur PNS vendor est à jour de KiCad master")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
