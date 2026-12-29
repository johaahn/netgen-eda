# vendor/kicad-pns — Oracle PNS de KiCad (GPL v3, voir LICENSE.GPLv3)

Code importé tel quel du mirror `github.com/KiCad/kicad-source-mirror` (branche master).
Sert UNIQUEMENT d'oracle de test pour vérifier que le port Rust (`rust/src/pns.rs`)
produit la même chose (bit-exact en coordonnées entières nm). Aucune dépendance
runtime de pcbc vers ce code.

## Contenu
- `router/` : sources PNS de KiCad (`pns_*.cpp/h` — node, line, segment, via, arc,
  joint, shove, olver, optimizer, diff_pair, item, itemset, link_holder, sizes…).
- `include/`, `src/` : kimath (géométrie/vector2d en entiers nm `VECTOR2I`) + deps.
- `shim/` : en-têtes minimaux remplaçant wxWidgets/board KiCad pour compiler le
  cœur solveur autonome (l'oracle ne touche pas au modèle board).
- `qa/tests/test_pns_*.cpp` : **53 tests unitaires PNS de KiCad** (Boost.Test) :
  - `test_pns_basics.cpp` (45 cas : shove, trous, vias, drag, free-pad, règles DRC…)
  - `test_pns_diff_pair_tuning_width.cpp` (2), `test_pns_rule_sizes.cpp` (3),
    `test_pns_tuning_path_through_pad.cpp` (1), `test_pns_via_layer_span.cpp` (2)
- `qa/data/pns_regressions/` : 16 scénarios de régression avec boards `.kicad_pcb`
  et **logs attendus** (sortie golden du PNS KiCad) — base du diff bit-exact.

## Intégrité du code KiCad
`SHA256SUMS.kicad` = empreintes des 940 fichiers vendor (router/, include/, src/).
`./check_intact.sh` vérifie qu'aucun n'a été modifié — toute adaptation doit vivre
dans `shim/` (headers) ou `oracle/` (driver/stubs), jamais dans le code KiCad.

## Build de l'oracle

`oracle/` : CLI C++ lisant un JSON {board, obstacles, nets} → exécute le PNS KiCad
(cœur solveur + driver reproduisant `PNS_ROUTER::Route`) → sort les segments/vias
en JSON. Comparé au port Rust par `tests/test_pns_parity.py` (T###).
