#!/bin/sh
# Télécharge à la demande les boards de test DRC KiCad référencés par
# tests/kicad_drc/ (voir tests/data/kicad-drc.manifest).
# Les fichiers landing dans tests/data/kicad-drc/ qui est gitignoré.
# Usage : tests/fetch_kicad_drc_data.sh [--force]
set -eu
cd "$(dirname "$0")"
MANIFEST="data/kicad-drc.manifest"
DEST="data/kicad-drc"
BASE_RAW="https://raw.githubusercontent.com/KiCad/kicad-source-mirror/master/qa/data/pcbnew"
FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1
[ -f "$MANIFEST" ] || { echo "manifeste introuvable: $MANIFEST" >&2; exit 1; }
mkdir -p "$DEST"
n_ok=0; n_dl=0; n_fail=0
while read -r path size; do
    case "$path" in \#*|"") continue;; esac
    f="$DEST/$path"
    if [ "$FORCE" = "0" ] && [ -f "$f" ] && [ "$(wc -c < "$f")" = "$size" ]; then
        n_ok=$((n_ok+1)); continue
    fi
    mkdir -p "$(dirname "$f")"
    if curl -fsSL --retry 2 -o "$f" "$BASE_RAW/$path" 2>/dev/null \
       || gh api "repos/KiCad/kicad-source-mirror/contents/qa/data/pcbnew/$path" \
              -H "Accept: application/vnd.github.raw" > "$f" 2>/dev/null; then
        if [ "$(wc -c < "$f")" = "$size" ]; then
            n_dl=$((n_dl+1))
        else
            rm -f "$f"; n_fail=$((n_fail+1)); echo "TAILLE KO: $path" >&2
        fi
    else
        rm -f "$f"; n_fail=$((n_fail+1)); echo "ECHEC: $path" >&2
    fi
done < "$MANIFEST"
echo "présents: $n_ok, téléchargés: $n_dl, échecs: $n_fail"
[ "$n_fail" = "0" ]
