#!/bin/bash
# Vérifie que le code KiCad vendor est intact (non modifié) — comparaison SHA256.
cd "$(dirname "$0")"
sha256sum -c SHA256SUMS.kicad --quiet && echo "INTACT: code KiCad non modifié" || { echo "MODIFIÉ: divergence vs SHA256SUMS.kicad"; exit 1; }
