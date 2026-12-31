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

## Mise à jour (branche vibe/pns-bitexact-ring-1604bd)

Portés et vérifiés bit-exact (entiers nm) :
- `rhWalkBase` fidèle (hug thresholds 1.5/2x, sélection ST_DONE puis cursorDistMinimum, pas de snap au but)
- `cursorDistMinimum`/`clipAndCheckCollisions` avec `rescale` arrondi kimath (half-away-from-zero) et `Slice` inclusif
- `routeStep` complet (reduceTail, rhWalkOnly, handleSelfIntersections, handlePullback, optimizeTailHeadTransition, mergeHead) ; le driver lit `Trace()` comme `LINE_PLACER::Move`
- `collideSimple` : collision si dist < clearance + wH/2 + wI/2 - 1 (strict) ; HULL_ROUNDING_TOLERANCE_IU=5 uniquement pour SEGMENT_T (net -5)
- `are_neighbours` fidèle (x=-1 autorisé, pas de borne sur y)
- `Obstacle::Circle` (ancres pad r=500000 nm full-stack, comme l'oracle), `circleBreakouts`, `runSmartPads`/`smartPadsSingle`/`rectBreakouts` portés
- tailles de pad alignées sur `_pad_positions` + `build_oracle_payload` (sans `shape` -> carré max(w,h))
- `mergeStep` : collision testée sur le BYPASS seul (vendor), pas sur le chemin candidat

État tests (après fix seg_intersect_strict borné aux segments) : T01/T02/T03 bitexact OK ;
parité pns+kicad 8/8 ; **20/20 nets bit-exact en isolé** ; T04 ring : **10/20** bit-exact.
Restant en ring : LED5-8, 11, 14-15, GPIO1-3 — cause racine : divergence de la queue du
walkaround près du but (projection inLast / clip cursorDistMinimum) quand des segments
accumulés d'autres nets sont présents, ex. LED5 job B : notre ligne CCW finit en
(-0.5,55.5) vs vendor (-0.4,55). Piste : fidélité du walk vertex-graph autour du hull
octogonal de segment accumulé (dernier step avant le but).


## Mise à jour (session courante, branche vibe/pns-bitexact-ring-1604bd)

Portés et testés unitairement des DEUX côtés (oracle C++ `vendor/kicad-pns/build/pns_selftest` vs Rust `cargo test selftest_print`, comparés par `tests/compare_selftest.sh` — SELFTEST OK) :
- geom.rs (V2/Seg/LineChain, rescale arrondi, intersect_strict borné, obstacle_collide, **EuclideanNorm = llround(hypot) kimath**, path_length)
- hull.rs (SegmentHull/OctagonalHull), direction45.rs (BuildInitialTrace mitered45, construct_, Angle), mouse_trail_tracer.rs (GetPosture complet), utils.rs (LongestCoveringSegment), via.rs/hole.rs/sizes.rs
- walkaround.rs (LINE::Walkaround graphe de sommets + WALKAROUND::Route CW/CCW), topology.rs (AssembleCluster fidèle : clusterOrderKey/tie, items_collide, trackOnTrack, max 2048), node.rs (NearestObstacle par index + QueryColliding), line_placer.rs (routeStep/rhWalkBase/rhWalkOnly/cursorDistMinimum/clipAndCheckCollisions/splitHeadTail/mergeHead/reduceTail/handleSelfIntersections/handlePullback/optimizeTailHeadTransition/Start/Move/buildInitialLine avec mouse-trail)
- shove.rs : squelette fidèle shoveMainLoop/shoveIteration (ordre SOLID/VIA/SEGMENT, pile, reconstructHeads)
- processCluster : timeout wallclock 0 ms porté tel quel (shim inchangé, check_intact INTACT)

Tests : cargo pns:: 20/20 ; selftest oracle==rust ; bitexact T01-T03 OK, T04 ring 10/20 ; parité pns/kicad 8/8.

Bloqueur T04 restant : la trace oracle montre 2 « processCluster timeout » (shim m_PNSProcessClusterTimeout=0) — le walk vendor est tronqué après ~2 items/cluster, donc dépendant du wallclock ; notre port Rust (plus rapide) tronque ailleurs. Tant que le shim reste à 0, l'oracle n'est pas déterministe bit-exact sur les gros clusters.

Restant à porter (hors chemin actif walkaround) : shove complet (2682 ln, squelette seul), node Branch/Commit/joints/rtree, optimizer restant (fanoutCleanup, dragFixCorners, contraintes), topology restant, line arcs, diff_pair/meander/dragger (placers séparés, non utilisés par engine=pns).

## Mise à jour (bit-exact atteint, branche vibe/pns-bitexact-ring-1604bd)

Le shim a `m_PNSProcessClusterTimeout = 3600000` (jamais déclenché -> walk cluster
complet déterministe des deux côtés ; toutes les boucles restent bornées :
cluster ≤2048 items, walkaround iterLimit, shove ITER_LIMIT). Corrigé depuis :

- `seg_seg_intersect_exact` : segments dégénérés (point) ne « intersectent » plus tout
  (point_on_seg requis) — c'était la cause des clusters géants (87 vs 5 items).
- `obstacle_collide` seg-seg : vraie distance (intersection propre ou chevauchement
  colinéaire via seg_collinear/seg_contains, sinon min des 4 distances point-seg) —
  le raccourci « colinéaire = intersecte » donnait des faux positifs de collision.
- `Simplify2` stage 2 fidèle : fenêtre glissante `LineDistance(pts[n+1]) <= 1 ||
  Collinear(SEG(p0,pts[n+1]))` avec rescale/isqrt i128 (half-away-from-zero kimath).
- `AssembleCluster` : `exemptLink = overrideExemptPairs && Clearance(top,obs) <= 0`
  -> les liens même-net (murs __BOARD__) sont des FEUILLES qui ne propagent pas.
- collision check (optimizer + path_blocked) exclut les obstacles same-net
  (differentNetsOnly=true par défaut dans CheckColliding vendor).

État : **test_pns_bitexact 4/4** (T04 ring bit-exact), **STM32 ring+square 20/20 nets
bit-exact pns==kicad**, parité pns/kicad 8/8, selftest oracle==rust (SELFTEST OK),
cargo pns:: 23/23, DRC P0 15/15, P1 32/32, suite complète 563 tests sans régression
vs main (échecs T000/T165/T178/T196/T198/T438/T513 tous pré-existants sur main).

## Nouvelle analyse (2026-12-31) : équivalence fonction par fonction + types + selftests bilatéraux

### Méthode

Selftests unitaires **des deux côtés**, comparés ligne par ligne par
`tests/compare_selftest.sh` : oracle C++ `vendor/kicad-pns/oracle/pns_selftest.cpp`
(appelle directement les fonctions vendor) vs Rust `rust/src/pns/selftest.rs`
(`cargo test --release selftest_print -- --nocapture`). Chaque cas imprime une
ligne canonique `cle=valeur` ; `diff` sur les sorties triées = identité stricte
(entiers nm, epsilon 0). **88 lignes, SELFTEST OK** (40 avant, +48 nouveaux cas).

### Couverture selftest par fonction (nouveaux cas entre parenthèses)

- geom/kimath : `SEG::Intersect` (croisement, colinéaire, extrémité, parallèle,
  dégénéré, (5 cas segint_* + seg_intersect)), `SEG::NearestPoint` (seg_nearest),
  `SEG::SquaredDistance(SEG)` (seg_sqdist), (`SEG::SquaredDistance(VECTOR2I)`
  (segpt_sq_*)), `rescale<int64_t>` (rescale_a..e, half-away-from-zero),
  (`VECTOR2I::EuclideanNorm` RoundedHypot entier (euclid_*)),
  (`SHAPE_LINE_CHAIN::Find` seuil 0 et >0 (chain_find0..2), `Split`
  (chain_split), `Simplify2(true)` (chain_simp2), `PathLength` index -1 et
  Borné (chain_pathlen_*), `PointInside` (chain_inside/outside)),
  (`ITEM::Collide`/collideSimple seg-seg/rect/cercle avec largeurs
  (icol_seg_far/near, icol_rect, icol_circle))
- direction45 : `BuildInitialTrace` (d45_*), (`DIRECTION_45(VECTOR2I)` y
  inversé (d45c_*), `Angle` (d45ang_*), `IsObtuse` (d45obtuse), `IsDiagonal`
  (d45diag*))
- hulls : `SegmentHull` (seg_hull), `OctagonalHull` (oct_hull, (oct_hull_ch avec
  chamfer)), (`SegmentHullUsesNormalBranch` (hull_nb_*))
- walkaround : `LINE::Walkaround` CW/CCW (walk_cw/ccw, wa_da3/da5/da5b/da5c/
  da5d/gck1), `NODE::NearestObstacle` (nearest_dist), `TOPOLOGY::AssembleCluster`
  (cluster_n)
- line_placer : testé via le driver `route()` (bit-exact T01–T04) ; méthodes
  privées côté C++ (non appelables directement sans modifier le vendor)
- optimizer : `OPTIMIZER::Optimize` MERGE_OBTUSE (merge_obtuse), (MERGE_COLINEAR
  (merge_col), MERGE_SEGMENTS|MERGE_OBTUSE|MERGE_COLINEAR (merge_all)),
  (`COST_ESTIMATOR::CornerCost(SEG,SEG)` et `(SHAPE_LINE_CHAIN)` (ccost_*))
- shove : `SHOVE::ShoveObstacleLine` (shove_obs), primitives
  (`NearestPoint`/`Distance`/chain `NearestPoint`/`POINT_INSIDE_TRACKER`/
  `TestSegmentHit`/`CompareGeometry` (shv_*))
- node : `NODE::AssembleLine` (assemble_line), (`NODE::QueryColliding` avec
  clearance fixe 200000 (qcoll_n))
- utils : `LongestCoveringSegment` (longest)
- mouse_trail : `MOUSE_TRAIL_TRACER::GetPosture` (posture_*)

### Correction de traduction stricte trouvée par ces tests

- **`seg_intersect_strict` réécrit en traduction 1:1 de `SEG::intersects(aSeg,
  false, false, &pt)`** (seg.cpp:267) : le port précédent rejetait les cas
  colinéaire / extrémité / point dégénéré, que le vendor ACCEPTE (bornes [0,1]
  incluses, `checkCollinearOverlap` -> milieu du chevauchement, point dégénéré
  via `SEG::Contains` seuil au carré 3, point calculé avec `rescale` kimath).
  Corrigé : `check_collinear_overlap` + rejet bbox + Contains(3) + formule
  `aSeg.A + rescale(param1_num, dir2, det)`. Vérifié : 5 cas segint_* identiques
  oracle==rust ; aucun changement sur `test_pns_bitexact` 4/4 ni `cargo pns::`.
- `DIRECTION_45::Format()` : noms avec tirets ("north-east") — aligné côté Rust.

### Équivalence des fonctions C++ -> Rust (chemin actif, noms snake_case)

| Module vendor | Fonctions avec équivalent Rust (portées) |
|---|---|
| pns_utils.h | HullIntersection, LongestCoveringSegment, OctagonalHull, SegmentHull, SegmentHullUsesNormalBranch |
| pns_walkaround.h | WALKAROUND::Route/start/nearestObstacle (+ LINE::Walkaround) |
| pns_line.h | Walkaround, CPoint, CSegment, CLastPoint, SegmentCount, PointCount, Reverse, CompareGeometry, CountCorners, Clear |
| pns_line_placer.h | buildInitialLine, routeStep, rhWalkBase, rhWalkOnly, splitHeadTail, cursorDistMinimum, clipAndCheckCollisions, handleSelfIntersections, handlePullback, mergeHead, reduceTail, optimizeTailHeadTransition, Start/Move, AddStage/PopStage/StageCount, Trace |
| pns_optimizer.h | Optimize, mergeFull, mergeStep, mergeObtuse, mergeColinear, CornerCost, dragFixCorner(s), runSmartPads, smartPadsSingle, circleBreakouts, rectBreakouts, computeBreakouts, findPadOrVia, cacheAdd/ClearCache |
| pns_shove.h | Run, shoveMainLoop, shoveIteration, shoveLineToHullSet, shoveLineFromLoneVia, shoveObstacleLine, checkShoveDirection, onColliding{Solid,Via}, pushOrShoveVia, fixupViaCollisions, patchTadpoleVia, pushSpringback, reduceSpringback, rewindSpringbackTo, pushLineStack, popLineStack, unwindLineStack, reconstructHeads, assembleLine, runOptimizer |
| pns_node.h | Branch/Commit/KillChildren, linkJoint/unlinkJoint/touchJoint/findJoint/queryJoints, AssembleLine, findRedundantSegment, NearestObstacle, QueryColliding, ClearRanks, RemoveByMarker, GetUpdatedItems, add/remove/replace |
| pns_topology.h | AssembleCluster, ConnectedJoints, ConnectedItems, SimplifyLine, NearestUnconnectedItem |
| pns_mouse_trail_tracer.h | AddTrailPoint, GetPosture, FlipPosture, GetTrailLeadVector, SetTolerance, SetDefaultDirections, SetMouseDisabled, Clear |
| pns_helpers.h | PickSegment/SnapToNearestTrack : non porté (hors chemin batch) |

Restent non portés (hors chemin actif batch) : pns_diff_pair*, meander*,
draggers, pns_kicad_iface (remplacé par payload JSON), pns_router (remplacé par
`route_net_pns`), pns_logger.

### Équivalence des types (C++ vendor -> Rust)

| C++ | Rust | Notes |
|---|---|---|
| `VECTOR2I` (int, nm) | `V2 { x: i64, y: i64 }` | entiers nm partout |
| `ecoord` / `int64_t` intermédiaires | `i128` | cross/dot/squared en i128 |
| `SEG` (A, B, width) | `Seg { a, b, width }` | |
| `SHAPE_LINE_CHAIN` | `LineChain { pts: Vec<V2>, closed }` | Slice inclusif, Find/Split/PathLength traduits 1:1 |
| `BOX2I` / `SHAPE_RECT` | `Obstacle::Rect { c, hx, hy }` | centre + demi-tailles |
| `SHAPE_CIRCLE` | `Obstacle::Circle { c, r }` | |
| `SHAPE_SEGMENT` | `Obstacle::Seg(Seg)` | |
| `PNS_LAYER_RANGE` | `LayerRange { start, end }` (i32) | |
| `NET_HANDLE` | `NetHandle = u32` (0 = aucun) | |
| `PNS::ITEM::PnsKind` flags | `PnsKind` enum + `u32` kind | Solid=1, Line=2, Joint=4, Segment=8, Arc=16, Via=32, DiffPair=64, Hole=128 |
| `PNS::ITEM` / SEGMENT / VIA / SOLID / JOINT | `Item { kind, layers, net, seg, via_pos, via_diameter, ... }` | un struct + champs Option |
| `NODE` (arbre d'obstacles) | `Node { items, obstacles, pads, joints, children, ... }` | Branch/Commit simplifié |
| `LINE` | `Line { line: LineChain, width, via: Option<V2>, layer, net, ... }` | |
| `OBSTACLE` / `OPT_OBSTACLE` | `ObstacleHit { item_index, clearance, dist }` | usize::MAX = obstacle pur |
| `DIRECTION_45` / `Directions` | `Dir45` enum | `construct_` : y inversé comme le vendor |
| `DIRECTION_45::AngleType` | `AngleType` enum | flags C++ 0x01..0x20 ; comparé par nom dans les selftests |
| `KiROUND` / `rescale` / `EuclideanNorm` | `rescale`/`rescale128` (half-away-from-zero), `euclidean_norm` (RoundedHypot entier f+(n-f²>f)) | bit-exact vérifié (rescale_*, euclid_*) |
| `COLLISION_SEARCH_OPTIONS` | `CollisionSearchOptions { different_nets_only, kind_mask, layer, limit_count }` | m_layer=-1, kindMask=-1 par défaut |

État après cette passe : **selftest oracle==rust 88/88 (SELFTEST OK)**, cargo pns::
29/29, test_pns_bitexact 4/4, test_pns_parity 7/8 (T03 pré-existant sur main,
moteur A*, hors scope pns/kicad).
Profiling STM32 (P3) : ring pns 57.6 ms vs kicad 47.4 ms ; square pns 45.3 ms, 20/20
nets, 0 erreur clearance des deux côtés.
