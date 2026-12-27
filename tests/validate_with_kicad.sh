#!/bin/sh
# Valide a library écrite by pcbc with the true KiCad (headless).
# Usage : ./tests/validate_with_kicad.sh <lib.kicad_sym> [lib.pretty]
# Nécessite kicad-cli (KiCad 7+). Without kicad-cli, the script sort in 0 with a
# warning (the tests Python of compatibility sont in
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
    kicad-cli PCB export svg --output "$OUT/PCB" "$SYM" || exit 1
    echo "PCB exported in SVG: $(ls "$OUT/PCB" | wc -l) file(s)"
    ;;
  *)
    kicad-cli sym export svg --output "$OUT/sym" "$SYM" || exit 1
    echo "symboles exportés in SVG: $(ls "$OUT/sym" | wc -l) file(s)"
    if [ -n "$PRETTY" ] && [ -d "$PRETTY" ]; then
        kicad-cli fp export svg --output "$OUT/fp" "$PRETTY" || exit 1
        echo "footprints exportées in SVG: $(ls "$OUT/fp" | wc -l) file(s)"
    fi
    ;;
esac
rm -rf "$OUT"
echo "OK: the file is lisible by KiCad"
