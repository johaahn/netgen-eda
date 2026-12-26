#!/bin/sh
# Valide une librairie écrite par netgen-eda avec le vrai KiCad (headless).
# Usage : ./tests/validate_with_kicad.sh <lib.kicad_sym> [lib.pretty]
# Nécessite kicad-cli (KiCad 7+). Sans kicad-cli, le script sort en 0 avec un
# avertissement (les tests Python de compatibilité sont dans
# tests/test_kicad_compat.py).
set -u
SYM="${1:?usage: $0 <lib.kicad_sym> [lib.pretty]}"
PRETTY="${2:-}"
OUT=$(mktemp -d)

if ! command -v kicad-cli >/dev/null 2>&1; then
    echo "kicad-cli introuvable : validation KiCad ignorée (voir tests/test_kicad_compat.py)"
    exit 0
fi

case "$SYM" in
  *.kicad_pcb)
    kicad-cli pcb export svg --output "$OUT/pcb" "$SYM" || exit 1
    echo "PCB exporté en SVG: $(ls "$OUT/pcb" | wc -l) fichier(s)"
    ;;
  *)
    kicad-cli sym export svg --output "$OUT/sym" "$SYM" || exit 1
    echo "symboles exportés en SVG: $(ls "$OUT/sym" | wc -l) fichier(s)"
    if [ -n "$PRETTY" ] && [ -d "$PRETTY" ]; then
        kicad-cli fp export svg --output "$OUT/fp" "$PRETTY" || exit 1
        echo "empreintes exportées en SVG: $(ls "$OUT/fp" | wc -l) fichier(s)"
    fi
    ;;
esac
rm -rf "$OUT"
echo "OK: le fichier est lisible par KiCad"
