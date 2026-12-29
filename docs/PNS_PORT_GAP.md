# Analyse d'écart : port PNS Rust vs code KiCad vendored (R17)

Source KiCad : `vendor/kicad-pns/router/` (40 305 ln C++). Port Rust :
`rust/src/pns.rs` + `rust/src/pns/` (1 518 ln). Date : 2026-12-29.

## Bilan chiffré

| Module KiCad | ln C++ | Port Rust | État |
|---|---|---|---|
| pns_utils (hulls SegmentHull/OctagonalHull) | 717 | `pns/hull.rs` 169 | **partiel** (2 hulls portés, pas tout shapely) |
| pns_walkaround + LINE::Walkaround | 506 + part of line | `pns/walkaround.rs` 272 | **porté** |
| pns_line (LINE complet) | 1706 | `pns/line.rs` 34 | **partiel** (squelette) |
| pns_optimizer | 1752 | `pns/optimizer.rs` 228 | **partiel** (merge_full/merge_step/CornerCost seulement) |
| kimath géométrie (VECTOR2I, SHAPE_LINE_CHAIN…) | — | `pns/geom.rs` 441 | **porté** (cœur nm i64) |
| direction45 BuildInitialTrace | — | `pns/direction45.rs` 74 | **porté** |
| item/itemset | — | `pns/item.rs` 37 | **partiel** |
| **pns_line_placer** | **2367** | rien (chaîne simplifiée dans `pns.rs`) | **MANQUANT — cœur** |
| **pns_shove** | **2682** | rien | **MANQUANT — cœur** |
| **pns_node** (arbre d'obstacles, joints) | **1885** | `pns/node.rs` 4 (stub) | **MANQUANT — cœur** |
| pns_router (ROUTER Start/Move/SwitchLayer) | 1214 | remplacé par `route_net_pns` (driver batch) | **remplacé** |
| pns_diff_pair + diff_pair_placer | 2932 | rien | **MANQUANT** |
| pns_topology (clusters, ratnest) | 1373 | rien | **MANQUANT** |
| pns_meander + meander_placer + dp_meander | 2208 | rien | **MANQUANT** (tuning longueur) |
| pns_kicad_iface (pont board) | 3581 | remplacé par payload JSON + oracle/shim | **remplacé** (test-only) |
| draggers (block/multi/dragger) | ~2600 | rien | hors scope batch (interactif) |
| pns_logger / algo_base | — | non porté | infra |

## Conséquence mesurable

`tests/test_pns_bitexact.py` : bit-exact (epsilon 0, nm entiers) sur
**direct / wall / crossing** (3/4 OK). Le scénario **ring STM32 (T04, 20 nets)
échoue : 20/20 nets divergent** — pns saute de couche là où KiCad reste sur la
couche et fait un walkaround propre. Cause : pas de LINE_PLACER/SHOVE/NODE.

## Ordre de portage proposé (même structure que KiCad, module par module)

1. `pns/node.rs` ← pns_node.cpp : arbre spatial d'obstacles, QueryColliding,
   joints, Add/Remove. (1885 ln)
2. `pns/item.rs` complet ← item/itemset/link_holder : SEGMENT/VIA/ARC/SOLID/
   JOINT, PNS::ITEM. (base de tout)
3. `pns/line.rs` complet ← pns_line.cpp : LINE, Walkaround driver, Clip*, Drag*.
   (1706 ln)
4. `pns/shove.rs` ← pns_shove.cpp : SHOVE, onColliding*, springback. (2682 ln)
5. `pns/line_placer.rs` ← pns_line_placer.cpp : LINE_PLACER Start/routeHead/
   Commit, stages, handleSelfIntersections, removeLoops. (2367 ln)
6. `pns/optimizer.rs` complet ← pns_optimizer.cpp. (1752 ln)
7. `pns/topology.rs` ← pns_topology.cpp. (1373 ln)
8. `pns/diff_pair*.rs`, meanders si besoin tuning.

Vérification à chaque étape : `tests/test_pns_bitexact.py` (T01–T04) +
`tests/test_pns_parity.py` (8 tests × 3 engines) + `cargo test pns::`.

## Analyse fonction par fonction (2026-12-29, mise à jour)

Méthodes C++ par fichier vs port Rust (les noms Rust sont en snake_case, le
matching est fait en casse-insensitive ; « manquantes » = pas de fonction Rust
de nom équivalent) :

- pns_line.cpp (38) : Walkaround porté ; restent les Drag*/Clip*/Link* (drag interactif, hors scope batch)
- pns_walkaround.cpp (9) : start/singleStep/Route portés (noms snake_case) ; setters restants triviaux
- pns_line_placer.cpp (48) : buildInitialLine/rhWalkBase/rhWalkOnly/routeStep/splitHeadTail/handleSelfIntersections/handlePullback/cursorDistMinimum/clipAndCheckCollisions portés ; restent CommitPlacement/Start/Move (cycle de vie interactif)
- pns_optimizer.cpp (32) : mergeFull/mergeStep/mergeObtuse/mergeColinear/CornerCost portés ; restent fanoutCleanup/smartPads/breakouts (mode shove/fanout)
- pns_shove.cpp (57) : squelette Run porté ; le cœur (onColliding*, pushLineStack, springback) reste — 2682 ln
- pns_node.cpp (56) : query_colliding/nearest_obstacle/assemble_cluster portés (simplifiés) ; Branch/Commit/rtree exacts restent
- pns_topology.cpp (19) : AssembleCluster + clusterOrderKey portés ; le reste (ratnest, tuning) hors scope bit-exact T04
- pns_item.cpp (8) : modèle porté ; Collide/Format triviaux
