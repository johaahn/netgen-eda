# Specification — Generation of PCB (module `pcbc.board`)

Requirements fonctionnelles and of check for the Chain **schematic → placement →
routing → DRC → plans → export Gerber**, pilotable by a LLM orchestrateur.

## 1. Principes directeurs

╔══════════════════════════════════════════════════════════════╗
║  GOLDEN RULE — THE GRID ALIGNS ON THE NOT MIN OF PADS    ║
║                                                              ║
║  grid_routage = divisor of the grid of pads               ║
║                 AND ≤ pitch_min(components) / 2                 ║
║  pitch = distance center-to-center min between pads of a       ║
║  same footprint.                                              ║
║                                                              ║
║  • rotations = multiples of 90°, ou degré quelconque     ║
║  • pads on the grid : NO-GO if off grid (DRC error)      ║
║  • component at not incompatible → REPLACED, pads never     ║
║    modified (fixed by the footprint)                           ║
║  • on not change NEVER the grid to the hand                    ║
╚══════════════════════════════════════════════════════════════╝


- **The LLM propose, the library dispose** : the LLM (via LangChain/MCP or all
  callable) renvoie of *patchs JSON* ; `BoardState` applies, journalise and
  checks. The source of truth is the file JSON of state + the historique.
- **Determinism** : state identique → Gerber identique (golden tests).
- **GOLDEN RULE — Grille = not minimum of pads** : the grid of routing aligns on
  the pitch minimum components (`grid_mm <= pitch_min/2`, divisor common of not) ;
  rotations in multiples of 90° by default ; rotations en degrés
  supportées (pads hors grille volontaires, stub exact du routeur)
  (check DRC `pad_grid_alignment` = ERROR no-go, `board.grid_mm`, default 0,05 mm). A component at
  not incompatible is replaced by a package compatible — on not touche never
  at pads (fixed by the footprint).
- **Replayability** : the JSON of state is independent of script of schematic ; each
  stage reprend there where he is stopped (not of reprise to zero).

## 2. State of board (`BoardState`, JSON)

- Sections : `board` (size, layers, class IPC), `constraints` (components
  frozen, zones interdites), `rules`, `planes`, `placement`, `routing`, `drc`,
  `checkpoints`, `snapshots`, `history`.
- Routing by net : segments `{from, to, layer, width_mm}`, vias
  `{x, y, drill_mm, pad_mm}` ; units mm, grille 0,1 mm, layers `top`/`bottom`.
- **Historique annulable** : each mutation logged with its inverse →
  `undo()`, `revert_to(seq)`, `remove_segment(net, i)` / `remove_net(net)` for
  refaire a trace autrement, `move`/`rotate` (ex. rotate a component of 90°
  during routing), `checkpoint(name)`/`restore(name)`.

## 3. Rules of design (style KiCad/Allegro) — API 100 % objets

- Class **IPC** globale (1/2/3) : clearance, width of trace, via (drill/pad).
- **Objets règles** : `sch.group()` (NetGroup), `sch.net_class()` (NetClass),
  `sch.diff_pair(p, m)` (DiffPair) — membres par **objets Net**, consignes
  posées directement dessus (`g.width_mm = 0.5`, `g.clearance_mm = 0.3`,
  `g.length_tolerance_mm = 0.5`, `usb.impedance = 90.0`) ; consignes par net :
  `vcc.width_mm = 0.5`, `vcc.route_options(...)`, `sig.waive(Rule.CLEARANCE)`,
  `hv.clearance_to(gnd, 3.0)`. **Aucun string** accepté comme cible d'option
  (`TypeError`) ; seul lookup string autorisé : `sch.find("STAGE1/VIN")`.
- **Précédence** `class_rules` : board/IPC < classe < groupe/paire < net.
- **Feuilles hiérarchiques** `with sch.sheet("STAGE1"):` : noms de nets dérivés
  en slashes (`STAGE1/RC/N1`) pour netlist/debug/Gerber uniquement.
- **Marqueurs multi-fichiers** : chaque fichier du design (composants
  hiérarchiques compris) déclare `@design/@placement/@routing` ; le runner
  exécute tous les marqueurs stage par stage, racine d'abord.
- Placement par objets : `R1.place(x, y)`, `C1.place(R1.x + 2, R1.y)`,
  `C1.near(R1, max_mm=2.0)`, `U1.fix()` (coordonnées absolues, `.x`/`.y`).
- All rules are logged (undoable) and applied by the DRC.

## 4. DRC Deterministic (`run_drc`)

- Geometry : outline of board, no-overlap + clearance components
  (bounding box pivoted according to `rot`), zones interdites, width of trace,
  drill/pad of via, clearance inter-nets (same layer) — the all solved by
  net via the net classes and rules custom.
- **Continuity** : union-find pads ↔ segments ↔ vias ↔ plans ; all pad of a
  net doit to be in the same composante (`net_connectivity`) ; net of the
  netlist without copper nor plan → `net_routed` (`expected_nets`).
- **Plans** : `plane_outline`, `plane_overlap` (deux plans of nets different
  on the same layer not doivent not itself chevaucher, clearance incluse).
- Waivers explicites : `waive(rule, ref=, net=)`.

## 5. Plans (powers / masses)

- `add_plane(name, net, layer, region=None, clearance_mm=None)` ; region = rectangle
  or board whole. **Board whole + `board.outline`** : the plan follows the outline
  (polygon) — DRC `plane_outline`, rendu SVG and export Gerber (region G36 polygonale)
  suivent `plane_region_polygon()`. `auto_planes(state, schematic)` inferred the plans
  of rails declared by `set_power(voltage, plan=...)` in the schematic.
- A plan connecte pads of its net (good layer, in the region) and the
  vias y trouvant — no segment necessary for a rail servi by plan.
- The router traite the plan like conducteur for its net, obstacle for the others.
- **Partitions isolated** (ex. isolation USB by ADuM) : each partition a its
  plan propre ; the DRC interdit all overlap between plans of nets different
  of part and of other of the barrier of isolation.

## 6. Routing

- **Deterministic** : `astar_route` (A* on grille 8 directions, vias with
  cost, without couper the corners, obstacles = packages + keep-out + traces and plans
  of others nets) ; `connect_net(state, net)` connects all pads of a net,
  each segment logged (undoable).
- **Grille aligned on the not minimum** (GOLDEN RULE, §1) : the grid effective of a
  net is capped to `pitch_min(net)/2` (pitch components touched by the net) ;
  the window of search A* is the bbox of net + marge (the obstacles out window
  are ignored, the grid is allocated in a seul buffer plat for all the layers).
- **Grille of occupation capped** : the grid of work Rust d'`auto_place`/
  `prefill_grid` is capped to `MAX_OCCUPANCY_CELLS` (64 M cellules) via
  `occupancy_grid_mm(board)` — same esprit that routing, which plafonne its
  grille at pitch/2. `board.grid_mm` (DRC of alignment of pads) not is not
  modified. Without this cap, 100x55 mm to 0.001 mm = 5,5 G cellules x 4 o = 22 Go
  -> OOM. Side Rust, `prefill_grid` refuse proprement at-beyond of 256 M cellules.
- **Obstacles layer-propres** : a package of component not bloque that its propre
  layer (top/bottom) in the grid A*, and a pad SMD not bloque that its layer ;
  seuls pads PTH (`drill_mm`) bloquent all the layers (hole metallized).
  Before, the packages bloquaient all the layers : a mur of packages rendait
  all route interne impossible. The keep-out remain multi-layers.
- **Escape routing (fanout dogbone)** : stage dedicated `ng.escape_fanout()` to run
  **before** `route_all()` — **bloquante** : `RuntimeError` if a pad fine-pitch
  not obtient not its via of escape (y compris if the cap 60 s coupe the passe before).
  `route_all()` not the relance NOT automatically.
  **RULE generalized** : all pad of a component fine-pitch (pitch <= threshold)
  receives a trace droite of fanout perpendiculaire to the row of pads, Side
  external ; the via not is placed that if she tient at premier point libre
  (1-3 mm) — otherwise the trace seule suffit (like KiCad on the SODIMM J15 :
  196 traces directes, 0 via to less of 0,6 mm of pads). `via_in_pad=True` (option
  user, default False) : pose in more a via traversante at the center of
  pads **PTH** (`drill_mm`) — thermique/current, like KiCad on the connectors
  traversants ; never on pads SMD. For each pad of component fine-pitch (pitch <= 1,0 mm),
  a via is placed at point libre the more close out of footprints, in
  direction radiale from the center of component, then the pad is routed
  pad→via in direct on its layer. If the route directe pad→pad fails then,
  `connect_net` tente a fanout automatique : courte trace from the pad in the
  direction opposite at the center of component, via placed in the interstice
  (distances 0,75–4 mm, 12 directions, layers median out plans), then route
  of the via towards the cible. Option `fanout=False` in `route_all(...)` for
  deactivate. Like in the project KiCad amont (antmicro/jetson-nano-baseboard) :
  not of via-in-pad on the connectors SMD — fanout on the layer externe then
  vias traversantes between pads.
- **Cap dur of 60 s on each call of routing** : `TIME_BUDGET_CAP_MS = 60_000`
  (`pcbc/board/router.py`) — all `time_budget_ms` requested is brought back under this
  cap (`_cap_budget`), in `astar_route`, `connect_net` and the payload Rust.
  The duration not solves not the problems of design : a net which not passe not in 60 s
  is a problem of source (obstacles, ordre, escape), not of budget.
- **Methodology of routing way KiCad** (`route_all`) : ordre = prioritys
  declared (`ng.priority`) → rails of alim/ground → nets SORTED by **HPWL croissant**
  (nets courts of abord) ; differential pairs routed before via
  `route_diff_pair` ; escape fanout by component before the batch
  (`ng.escape_fanout()`, bloquante) ; batch Rust ; retry individuel nets in
  FAILURE (budgets capped) ; rescue PathFinder capped. Never of routing manuel.
- **Waypoints (points of passage)** : `ng.waypoint(net, x, y, layer="top")` ajoute a
  point of passage x,y,layer at net ; `connect_net` Chain then
  pad -> waypoints -> pads (A* by leg). Utile for caler a net on the drawn of
  PCB example.
- **Budgets stricts of secours** : the boucle of retry and the passe PathFinder
  (`pathfinder_rescue`) have of budgets capped — `max_attempts=4`,
  `time_budget_ms=250` by call A*, `max_iter=4`, deadline globale
  `retry_max_total_ms=60 s` / `rescue_max_total_ms=60 s` in `route_all(...)`.
  Nets no saved at-beyond of budgets are **reported** in
  `results["_failed_nets"]` (checked by DRC, never marked OK to the aveugle) :
  not of retentative infinie.
- **Pads traversants multi-layers (option)** : `route_all(...,
  pth_multilayer=True)` unblocks pads with `drill_mm` (PTH) on all the
  layers copper — the hole metallized connecte all the layers. By default
  `False` (behavior strict : a pad not existe that on its layer).
- **LLM** : `BoardAgent` (LangChain optionnel via `default_llm`, all callable
  accepted) boucle prompt → patch JSON → `apply_patch` → DRC by stage
  (`run_stage("placement"|"routing")`), checkpoint auto if DRC clean.

## 7. Rendu visuel and analyse of image

- `render_svg(state, path)` : SVG stdlib (outline, keep-out, plans, components,
  traces by layer, vias).
- `BoardAgent.vision_check(image_path, question)` : envoie the rendu to a model
  vision for check crossed (SVG → PNG if need).

## 8. Export Gerber (`write_gerber`)

- RS-274X : `F.Cu.gbr`, `B.Cu.gbr`, `Edge.Cuts.gbr` (mm, format 4.6, apertures
  circulaires, outline closed). Deterministic. `check=True` refuse the export if
  the DRC a of violations.
- Validation : golden files + **re-parse independent of Gerber** (connectivity
  recomputed from the copper exported) — see `tests/test_e2e.py`.

## 9. Scenarios of test required

- **MCU + ADC + Chain analogique** (`TestPlanesMCU`) : plans propres VDD
  (digital), VDDA (ADC and FEC), AGND ; connections via plans without traces ;
  overlap of plans detected ; the router avoids the plans of others nets.
- **Isolation USB (ADuM)** (`TestPlanesUSBIsolation`) : partitions primaire/secondaire
  with plans GND/GND_ISO disjoints (barrier of isolation) ; all overlap
  of part and of other of the barrier is a violation.
- E2E (`tests/test_e2e.py`) : filter RC of `examples/` → routing A* → DRC 0
  violation → Gerber → re-parse → continuity found in the copper exported.
- **Couverture e2e of requirements** (`tests/test_e2e.py`) — each scenario va
  until at livrables re-parsed :
  - `TestEndToEnd` : filter RC complet (routing → DRC → Gerber + drill.drl →
    re-parse Gerber, continuity relue from the copper) ;
  - `TestPlanesE2E` : scenarios §9 in e2e — plans MCU/VDD/VDDA/AGND (plans in
    regions G36 on F.Cu/B.Cu, via PTH in drill.drl, continuity SIG relue)
    and isolation USB (deux plans GND/GND_ISO disjoints drawn on B.Cu) ;
  - `TestExoticE2E` : board exotique §20 (outline polygon + arc, cutouts, NPTH,
    IPC-2581) routing at livrables checked ;
  - `TestExampleScript` / `TestExoticE2E::test_exotic_board_script` : examples
    executed in subprocess, livrables checked ;
  - **The examples `examples/` not are NOT of tests** : no test of the suite
    not runs the examples in subprocess (the gros examples upstream — jetson,
    openesc, hackrf, usb_arm — routent of centaines of nets and cost of
    minutes each). They are checked to the hand / in IC dedicated. Each example
    supporte deux placements via `LAYOUT=upstream|auto` (variable
    of environment) : `upstream` = positions/footprints real of project KiCad
    amont, `auto` = connectors in `preplace_edge` + `auto_place` (which snappe
    on the grid, respecte the NPTH and the marge of edge).
  - `TestFeaturesE2E` : options advanced §11/§19 in e2e — pair differential
    90 Ω (lengths paired, DRC clean, nets relus connected in the Gerber,
    vias PTH in drill.drl), keep-out of routing + preplace locked
    (routing around, continuity relue), stackup 4L (plans L2/L3 in In*.Cu.gbr,
    via borgne L1→L2 + via through in drill.drl) ;
  - `TestAutoPlace`, `TestNetlistObjects`, `TestTopLevelFusion`,
    `TestFootprintFromLibrary`, `TestKicadLibGet` : placement auto, objects
    netlist, merge root `ng.*`, librarys KiCad externes (§13, §15-§18).

## 10. Extensions planned

Export ODB++/IPC-2581, push-and-shove complet, differential pairs,
teardrops, zones with thermal reliefs, exchange Specctra DSN with routeurs externes.

## 11. Options advanced

- **Length matching** : `add_length_group(name, nets, tolerance_mm)` ; DRC `length_match`
  (gap of length routed in the group) ; `add_trombone(state, net, extra_mm)`
  allonge a net by zigzag (amplitude solved numerically, undoable).
- **Impedance checked** : stackup in `board.stackup` (er, h_mm, t_mm) ;
  `add_impedance_rule(name, z0_ohm, net_pattern, tolerance_pct)` ; DRC `impedance_mismatch`
  compare the width routed to `width_for_impedance(z0, h, er, t)` (microstrip Hammerstad,
  `microstrip_impedance` for the sens inverse).
- **Preplacement manuel** : `preplace(ref, x, y, rot, layer, footprint)` (placed + locked),
  `lock(ref)`/`unlock(ref)` ; `add_routing_keep_out(...)` = zone interdite at routing
  seulement (DRC `routing_keep_out`, the router the contourne).
- **Connector in edge of board** : `preplace_edge(ref, t=0.5, cutout=None, offset_mm=0.0,
  rot=None, ...)` place the component on the outline to the fraction `t` of perimeter
  (normale sortante by default), locked and marked `on_edge` (exempted of DRC
  `board_outline`) — marche on all shape (rectangle, polygon, anneau) ;
  `cutout=i` cible a internal cutout, `offset_mm` shifts according to the normale
  (negative = towards the internal, for keep pads in the zone routable).
- **RULE `near`** : `add_near(ref_a, ref_b, max_mm)` (or `p.near(a, b, max_mm=...)`) —
  the placeur auto attire fortement the pair (poids 0.5) and the DRC checks the
  distance center to center (violation `max_component_distance`, bloquante for
  `route_all` via the passe DRC of placement). Use case(s) : capa of decoupling
  stuck to its LED / at pin of alim of its IC.
- **Stats** : `check()` prints a row `stats:` (density footprint = area
  footprints / area board outline-aware, HPWL estimated, traces/vias/nets routed,
  gap min components) ; `stats()` returns the dict.

## 12. Specification routing from the script of schematic (code minimal)

`pcbc.board.project(schematic, "board.json", width_mm=..., height_mm=...)` :
`BoardProject` adosse a `BoardState` at schematic current (nets attendus = nets named
of the netlist, plans auto inferred of `set_power(plan=...)`). Delegation transparente
towards `BoardState` (`preplace`, `place`, `add_plane`, `add_net_class`, ...) + helpers
`route(net)`, `route_all()`, `check()`, `gerber(dir)`.

- **Priority of routing** : `p.priority("CLK", "USB_DP", "USB_DM")` — nets listed
  are routed **in premier** by `route_all`, in the ordre declared (critiques of abord),
  then the rails of alim, then the remains. Stored in `rules.route_priority`.

Example complet : `examples/rc_filter_bnc_board.py` (schematic + board + `route_all` +
`check` + `write_netlist` + `gerber`), tested in subprocess in `tests/test_e2e.py`.

## 13. Placement automatique

- `auto_place(state, schematic, footprints={ref: {"w_mm","h_mm",...}}, grid_mm=0.5)`
  (also via `BoardProject.auto_place(...)`) : strength-directed **Deterministic** from the
  netlist (attraction towards the voisins of nets, repulsion anti-overlap, grille,
  passe of split finale). Components fixed (`preplace`) remain in place.
  Result logged via `place` (undoable). Returns `{ref: (x, y, rot)}`.
- **GOLDEN RULE (rappel, §1)** : the positions are snapped on the grid of placement
  (multiple of `board.grid_mm`) and the **rotations are of multiples of 90° only**
  → pads remain aligned on the grid common of routing.
- **Rotation quelconque** (not limited at not of 90°) : the collision between components
  utilise the boxes turns (OBB, test SAT) and each component no fixed optimise
  its angle by not of 15° (2 passes of affinage). `init_positions={ref: (x, y, rot)}`
  fixe a rotation of start arbitraire. The DRC (`component_clearance`) and `_bbox`
  are consistent : test SAT on the OBB when `rot % 90 != 0`.
- **Shape of board complexe** : if `board.outline` is defined, components are
  maintenus in the outline (out `cutouts`) — check by AABB of the box turn,
  repli by bissection towards a point valide — and the spirale of initialisation part of
  **centroid of polygon** (`polygon_centroid`, formule of shoelace), not of center of
  the box englobante.

## 14. Ordre of script + options by net

- **Ordre** : schematic -> `write_netlist` -> board (`project(...)`) -> placement
  (`preplace` + `auto_place`) -> routing (`route_all`) -> `check()` -> `gerber()`.
- **Consignes par objets** (plus de strings) : `vcc.width_mm = 0.5`,
  `vcc.route_options(width_mm=..., clearance_mm=..., current_a=..., voltage_v=...)`,
  `g = sch.group(); g.add(n1, n2); g.width_mm=...; g.length_tolerance_mm=0.5`,
  `usb = sch.diff_pair(dp, dm); usb.impedance=90`, `sig.route()`, `sig.waive(Rule.CLEARANCE)`.
  `class_rules` fusionne board < classe < groupe/paire < net ; tout est loggé (undoable).
  Lookup hiérarchique seul string autorisé : `sch.find("STAGE1/VIN")` -> objet Net.

## 15. Contexte current (not of variable)

Like `new_schematic()`/`display()` for the schematic, the board a its **contexte current** :
`brd.board("board.json", width_mm=..., height_mm=...)` Creates/recharge the board of schematic
current (dernier created ; on peut also happen the schematic in keyword via `project(sch, ...)`).
Then, more of variable : `brd.preplace(...)`, `brd.auto_place(...)`, `brd.route_all()`,
`brd.check()`, `brd.gerber(...)`, `brd.net_options(...)`... visent the board courante
(Delegation of `pcbc.board` towards `current_board()`).

## 16. Objects netlist at place of strings (API 100 % objets)

Side board, on passe **uniquement des objets** : `vcc.width_mm = 0.5` (Net),
`brd.net_options(J1.signal, ...)` (PinRef), `brd.preplace(J1, ...)` (Component),
`R1.place(x, y)` / `C1.near(R1, ...)` / `U1.fix()`, pads of footprint with
`{"net": R1.pin1, ...}`. Passer un string comme cible d'option lève `TypeError`.
Seul point d'entrée string : le lookup hiérarchique `sch.find("STAGE1/VIN")`
(retourne l'objet Net/NetGroup/Component ; les noms en slashes servent au
debug, à la netlist et au Gerber). Nets anonymes are named of after their first
pin (ex. `J1.signal`). `expected_nets` is solved to the request from the objects.

## 17. Merge at the level of root

More need of `import pcbc.board as brd` : the DSL board is exposed on
`pcbc` lui-same, with the same contexte current that `display()`/`write_netlist()` :
`ng.board(...)`, `ng.preplace(...)`, `ng.auto_place(...)`, `ng.route_all()`,
`ng.check()`, `ng.gerber(...)`, `ng.net_options(...)` (Delegation via `__getattr__`
towards `current_board()`).

## 18. Librarys KiCad externes

- Sources officielles : `github.com/KiCad/kicad-footprints` (folders `*.pretty`)
  and `github.com/KiCad/kicad-symbols` — to cloner in cache local
  (`git clone --depth 1 https://github.com/KiCad/kicad-footprints.git`).
- `pcbc.board.kicad_lib` : parseur s-expr + `load_kicad_mod(path)` ->
  footprint board `{w_mm,h_mm,pads[]}` (pads centered, encombrement from the
  courtyard), `load_kicad_sym_pins(sym_path, name)` -> {number: nom of pin},
  `footprint_for_component(lib_dir, "R_0603_1608Metric", {"1": net, "2": net})`
  for brancher nets on pads via the number of pin.

### 18.1 Footprint automatique from the library KiCad of component

More need of happen `footprint=` at placement : if the component a a attribute
`footprint` (ex. `"Resistor_SMD:R_0603_1608Metric"`), `preplace(J1, x=5, y=15, angle=75)`
charge the footprint from the library (`set_kicad_lib_root(...)` or env
`KICAD_FOOTPRINTS_DIR`, root of a clone of `KiCad/kicad-footprints`) and mappe each
pad on the pin of IO of same number -> net solved. `auto_place()` done of same for
all components no fixed. `angle=` is a alias of `rot=`.

### 18.2 Component created from the library : `kcadlib`

`lib = kcadlib("kicad-symbols/Device.kicad_sym", footprints_root="kicad-footprints")` then
`R1 = lib.get("Resistor", value="10k")` : Creates the component in the schematic current with
its pins (IO nom/number/type electrical from the symbole, `~` -> `pin<N>`), its
prefix (property `Reference`) and its `footprint` (property `Footprint`, ex.
`"Resistor_SMD:R_0603_1608Metric"`). Placement (`preplace`/`auto_place`) charge then
the footprint all seule and mappe pads on nets via the numbers of pin.

### 18.3 Example matrice LED with kcadlib

`examples/stm32_led_matrix_board.py` : components generic via
`kcadlib("kicad-symbols/Device.kicad_sym", footprints_root="kicad-footprints")`
(clone partiel sparse suffisant, see header of file), fallback userlib otherwise ;
then schematic -> netlist -> `board()` -> `preplace`/`auto_place` -> plans + vias ->
`route` Chain LED -> `route_all` -> `check` -> `gerber`.

## 19. Strategys of plans (stackup) and types of via

- `ng.plane_strategy("2L"|"4L"|"6L"|"8L")` / `apply_plane_strategy(state, sch, stackup=...)` :
  **2L** = bottom GND pleine board + regions of alim in top (gap 1 mm) ;
  **4L** = L1/L4 signaux, L2 = plan GND, L3 = a plan by rail of alim ;
  **6L** = L1/L3/L6 signaux, **L2 and L5 = plans GND pleine board**, L4 = alim ;
  **8L** = L1/L3/L6/L8 signaux, **L2 and L7 = plans GND**, L4/L5 = rails of alim
  distributed (stackup symmetric).
  RULE suivie : each layer of signal is adjacente to a plan of reference ;
  `signal_layers` in `board` ; `layer_order` generalized to N layers (L1..Ln).
  The plans internes not bloquent not routing. Export `.kicad_pcb`/Gerber
  multi-layers : L2..L(n-1) -> In1.Cu..In(n-2).Cu.
- Types of via : `{"x","y","drill_mm","pad_mm","type": "through"|"blind"|"buried"|"micro",
  "from_layer","to_layer"}` ; `via_span()`/`layer_order()` ; DRC `via_type` (microvia
  range ≤ 1 layer, blind/buried no pleine board).
- **Anti-pads** : DRC `plane_via_clearance` — a via of a other net crossing a plan
  doit laisser the clearance (via same net = connection at plan, OK). The vias of others
  nets are of obstacles circulaires for the router (Python and Rust).
- Router A* accelerated in **Rust/pyo3** (`rust/`, `cargo build --release`, .so to Side),
  fallback Python automatique.

## 20. Outline exotique and holes no metallized (NPTH)

- **Outline** : `ng.board("board.json", width_mm=..., height_mm=..., outline=[...])`
  or `ng.set_outline([...])` — outline closed (mm, layer Edge.Cuts) : list of
  points `[x, y]` and/or of arcs
  `{"arc": {"to": [x, y], "center": [cx, cy], "clockwise": bool}}`.
  Without `outline`, the board remains the rectangle `width_mm x height_mm` ;
  `width_mm`/`height_mm` servent of box englobante (placement auto, plans
  pleine board). `set_outline(None)` revient at rectangle.
  Logged (undoable) like all mutation.
- **Cutouts internes** : `ng.add_cutout([[x, y], ...])` / `ng.remove_cutout(i)` —
  polygon absolu drawn on Edge.Cuts (encoche of connector...), no drilled.
- **Holes no metallized** (NPTH, mechanical) :
  - `ng.add_npth(x, y, diameter_mm=3.2)` : hole rond ;
  - `ng.add_npth_slot(x, y, width_mm=3, length_mm=10, angle=90)` : hole oblong
    (`length_mm` = length totale, `angle` in degrees) ;
  - `ng.add_npth(x, y, shape={"type": "polygon", "points": [[...], ...]})` : shape
    quelconque (points relatifs to `x, y`) ;
  - `ng.remove_npth(index)` ; all is logged (undoable).
- **DRC** : components, traces and plans doivent stay in the outline, out
  of Cutouts (`board_outline` / `plane_outline`) ; no pad, trace, via or
  package not doit penetrate a hole NPTH (`npth_clearance`) nor a Cutout
  (`cutout_clearance`) to less of clearance IPC.
- **Router** : NPTH and Cutouts are of obstacles circulaires (all layers)
  for the A*.
- **Export Gerber/Excellon** : `Edge.Cuts.gbr` trace the outline (arcs in
  `G02/G03` with `I/J`), the Cutouts and the NPTH (flashs circles, regions
  `G36` for slots/polygons) ; **`drill.drl`** (Excellon metric) : vias
  metallized (`;TYPE=PLATED`) then NPTH (`;TYPE=NON_PLATED`, slots in
  `G85 X.. Y.. I.. J..`).
- **Export IPC-2581** : `ng.ipc2581("board.xml")` / `write_ipc2581(state, path)` —
  XML Deterministic : `<Profile>` (polygon outer + arcs + cutouts), layers copper
  (pads/traces/vias), `<DrillTool>` metallized/no and `<Hole>` (slots with
  `slotLength`/`slotAngle`).
- **Rendu** : `render_svg` dessine the outline (arcs sampled), the Cutouts
  and the holes NPTH.
- **E2E** : `tests/test_e2e.py::TestExoticE2E` — petit example of routing on
  board exotique -> DRC clean -> Gerber + drill + IPC-2581 re-parsed and checked
  (outline, arc, Cutout, flashes NPTH, outils PTH/NPTH, holes, continuity of
  nets relue from the copper) + execution in subprocess of
  `examples/exotic_board.py`.

## 21. Footprints at the level of langage (`Footprint`)

- `fp = ng.footprint(w_mm, h_mm)` : builder chainable (encombrement of package) ;
  `fp.pad("1", net=R1.pin1, x=-2, y=0, size_mm=1.0)` (rond) or
  `fp.pad("2", net=gnd, x=2, shape="rect", w_mm=1.6, h_mm=0.8)` (rectangulaire) ;
  `fp.to_dict()` product the structure `footprint` standard.
- `preplace`/`place` acceptent directement the object `Footprint`
  (`footprint=fp`) like a dict ; logged/undoable like the remains.
- Pads rectangulaires : DRC the traite via their circle englobant, export Gerber
  in aperture `R` (flash), IPC-2581 in pad with `w_mm`/`h_mm` implicites.
- E2E : `tests/test_e2e.py::TestFootprintDSLE2E` (footprints DSL -> routing ->
  DRC clean -> Gerber re-parsed : flashs ronds/rect + drill.drl).

## 22. Librarys user in Python, exportables KiCad (ouvrables in KiCad 8)

- `lib = ng.lib("mylib")` ; `lib.add("Resistor0603", ref="R", value="Resistor",
  footprint="Resistor_SMD:R_0603_1608Metric", pins=[("1", "~", "passive"), ...])`
  ; `fp=ng.footprint(...)` (builder §21) for embarquer the footprint ;
  `lib.save("mylib.kicad_sym", pretty_dir="mylib.pretty")`.
- The `.kicad_sym` Written is a **KiCad 8 complet** (version 20231120, generator,
  unit graphique `*_0_1` with rectangle, propertys Reference/Value/Footprint/
  Datasheet/Description, pins `pin <type> line (at …) (length …) (name …)
  (number …)`) : ouvrable in KiCad AND relisable by `kcadlib(...).get(...)`
  (round-trip tested). Types electrical mapped (passive/input/output/power_in/
  no_connect…).
- The `.kicad_mod` (version 20221018, `attr smd|through_hole`, pads circle/rect,
  `(drill …)` for pads THT, courtyard `fp_rect`) is lisible by KiCad and
  by `load_kicad_mod()`.
- `Footprint.pad(..., drill_mm=...)` : pad crossing ; the drills THT of
  components are added at outils `PLATED` of `drill.drl`.
- E2E : `tests/test_e2e.py::TestLibWriteE2E` (lib Python -> files KiCad ->
  relecture -> placement/routing -> Gerber re-parsed).

### 22.1 Validation of compatibility with the outils KiCad existants

- `tests/test_kicad_compat.py` : valide the files written by `ng.lib().save()`
  with, at premier disponible : **kicad-library-tools** (officiel,
  gitlab.com/kicad/libraries/kicad-library-tools, path via `KICAD_LIBRARY_TOOLS`),
  **KiCadFiles** (`pip install kicadfiles`, `KicadSymbolLib.from_file(...)` +
  round-trip `save_to_file`), **kiutils** (`pip install kiutils`,
  `SymbolLib().from_file(...)`). Each backend is skipped proprement he
  not is not installed.
- `tests/validate_with_kicad.sh <lib.kicad_sym> [lib.pretty]` : validation by
  the true KiCad headless (`kicad-cli sym export svg` / `fp export svg`) when
  kicad-cli is installed (IC), otherwise output 0 with warning.

## 23. Report trace by trace (`trace_report`)

- `ng.trace_report()` / `trace_report(state)` : list of a dict by segment routed,
  sorted by net : `net`, `layer`, `from`, `to`, `width_mm`, `length_mm`,
  `clearance_min_mm` (distance min towards the copper of a other net on the same
  layer, widths inferred ; `None` if no voisin foreign on the layer).
- Usage : audit fast of a board (lengths, widths, marges) from the JSON
  of state, without re-parzer the Gerber.

## 24. Export .kicad_pcb + lancement GerbView

- **`ng.kicad_pcb("board.kicad_pcb")`** / `write_kicad_pcb(state, path)` : export
  KiCad 8 complet — `version/generator`, `layers`, table of `net`, `footprint`
  (pads circle/rect, THT with drill, nets), `segment`, `via`, `zone` (plans,
  polygon), `gr_line`/`gr_arc`/`gr_poly`/`gr_circle` on Edge.Cuts (outline with
  arcs, cutouts, NPTH). The board ouvre directement in KiCad.
- **`ng.view("out/exotic")`** : lance `gerbview` on the folder of Gerber
  (F.Cu, In*.Cu, B.Cu, Edge.Cuts, drill.drl in the ordre) without taper the commande ;
  `gerbview_command(dir)` renvoie the argv (testable) ; without gerbview installed,
  `view()` renvoie None (fallback: `render_svg`).
- **Validation exhaustive** : `tests/test_kicad_compat.py::TestKicadPcbCompat`
  round-trip of `.kicad_pcb` via **kiutils** (`Board().from_file`/`to_file`) and
  **KiCadFiles** (`KicadPcb.from_file`/`save_to_file`) ; `tests/validate_with_kicad.sh`
  accepte also a `.kicad_pcb` (`kicad-cli PCB export svg`).

## 25. Current of a trace (ampacity)

- `ng.net_options("VIN", current_a=3.0)` (or `brd.net_options(..., current_a=...)`)
  : max current of net in amperes, logged/undoable.
- DRC RULE **`trace_ampacity`** : for each segment of a net with `current_a`,
  the width routed doit to be >= `width_for_current_amps(I)` (IPC-2221,
  I = k·ΔT^0.44·A^0.725, k=0.048 externe / 0.024 interne, ΔT=10 °C, copper 35 µm) ;
  the layers internes exigent a width upper.
- `ng.width_for_current_amps(i, delta_t_c=10, internal=False, t_mm=0.035)` :
  width minimale (mm) for a current given.
- Tests : `TestTraceCurrent` (formule, DRC, undo, layer interne).

## 26. Attributes on the objects (not of strings Side board)

- `net.current_a = 5.0` (object `Net`) : max current of net -> DRC `trace_ampacity`.
- `comp.max_current_a = 2.0` (object `Component`) : somme of `current_a` nets of
  its pins -> DRC `component_current`.
- `brd.net_options(net_obj, current_a=...)` accepte the object (Net/PinRef) and pose
  also the attribute on the object.
- `BoardProject.check()`/`gerber()` synchronisent the attributes objects in the state
  (`_sync_object_attrs`) before the DRC — no string necessary Side board.
- Side `BoardState` (JSON), the methods gardent the noms of nets (source of
  truth serializable) ; the layer `BoardProject`/DSL solves the objects.
- All the methods "rules" of `BoardProject` acceptent the objects Net/PinRef
  (resolution via `resolve_net`, the strings remain of patterns fnmatch) :
  `assign_net_class(net_obj, cls)`, `add_length_group(name, [net_obj, ...])`,
  `add_impedance_rule(name, z0, net_obj)`, `add_custom_rule(..., net_a=net_obj)`,
  `waive(rule, net=net_obj)`, `remove_net(pinref)`.
- E2E : `tests/test_e2e.py::TestObjectAttributesE2E`, `TestObjectResolutionE2E`.

## 27. Voltage of a net and isolation (DRC) + pression ambiante globale

- `net.voltage_v = 230.0` (object `Net`) or `ng.net_options(net, voltage_v=...)` :
  voltage of net (V). Synchronized in the state by `check()`/`gerber()` like
  `current_a` (or inferred of pins `POWER` declared via `set_power`).
- **Pression ambiante globale** : `ng.board(..., ambient_pressure_hpa=800)`
  (default 1013.25 = level of the mer) — stored in `board.ambient_pressure_hpa`.
- DRC RULE **`voltage_clearance`** : between deux traces of nets different on the
  same layer, the isolement required = max(clearance habituel,
  `clearance_for_voltage(|Va - Vb|, p)`) — table IPC-2221 (level of the mer,
  conducteurs externes no coated) with downgrade in altitude
  `(1013.25/p)^0.8` (Paschen approached) ; at-beyond of 500 V : 2,5 mm/kV.
- `ng.clearance_for_voltage(v, pressure_hpa=1013.25)` : espacement mini (mm).
- Tests : `TestVoltageIsolation`, e2e `TestVoltageAttrE2E`.

## 28. Normes IPC complementary

- **IPC-9592 (haute voltage)** : `clearance_for_voltage(v, p)` at-beyond of 500 V =
  2,5 mm/kV × (1013,25/p)^1,0 (stiffness of the air, exposant 1.0) ; in dessous, table
  IPC-2221 with exposant 0,8. `creepage_for_voltage(v, pollution_degree, p)` :
  row of fuite = clearance level of the mer × facteur pollution (1: 1.0,
  2: 1.6, 3: 2.5 — IEC 60664/IPC-9592).
- **IPC-6012 (quality drill)** : DRC `annular_ring` (min 0,15/0,10/0,05 mm according to
  class IPC 1/2/3) on vias AND pads THT ; DRC `aspect_ratio` (thickness board /
  drill > 6/8/10 according to class). Thickness : `board.thickness_mm` (default 1,6).
- **IPC-7351 (land patterns)** : `ng.land_pattern("0603"|"0805"|"SOIC-8"|"QFN-16_3x3", nets=[...])`
  -> `Footprint` ; pads are COMPUTED from the cotes of package by the
  filets toe/heel/side (`land_pattern_2pin(body_w, body_h, pitch)`,
  `land_pattern_ic(...)`), not tabulated.
- Tests : `TestIPCStandards` (9592, 6012, 7351 + Gerber).

## 29. Compliance at rules usuelles IPC of the board generated (requirement)

> **Note legal** : the normes IPC are of documents copyrighted (purchased, no
> reproduits here — nos tables are of *values usuelles publiques approached*).
> Say « conforme » to a norme not costs no droit (contrairement to HDMI) ;
> in revanche he not faut NOT utiliser the logo/the marque IPC nor revendiquer a
> *certification* IPC officielle. Formulation retenue partout : « conforme at
> rules usuelles inspired of the IPC-xxxx » — `ipc_report()["compliant"]` signifie
> « 0 error according to OUR implementation of these rules », not a certification IPC.

- **The board generated doit to be 100 % conforme** (according to our implementation of
  rules usuelles IPC) for rules implemented :
  `ng.ipc_report()` / `ipc_compliance_report(state)` returns
  `{compliant, rules_checked, violations_by_rule, n_errors, n_warnings}` ;
  `compliant=True` ssi no violation of severity `error`.
  `write_gerber(..., check=True)` refuse already the export if the DRC a errors.
- **Isolation periphery vs internal** :
  - externe (L1/Ln, in the air) : `clearance_for_voltage(dV, p)` values usuelles inspired of the IPC-2221 +
    downgrade altitude (1013,25/p)^0,8 ; >500 V : RULE usuelle inspired of the IPC-9592, 2,5 mm/kV × (1013,25/p)^1,0 ;
  - interne (layers embedded in the FR4) : `clearance_for_voltage(dV, internal=True)`
    values usuelles inspired of the table interne IPC-2221 (~2× more faible), **not of downgrade in altitude** ;
  - DRC `voltage_clearance` applies the good table according to the layer of the pair ;
  - between layers different : DRC `dielectric_withstand` — prepreg `stackup.h_mm`
    ≥ |dV| / (stiffness FR4 20 kV/mm / marge 2).
- Rules couvertes (`IPC_RULES`) : outline, keep-out, clearance, same-net,
  voltage_clearance, dielectric_withstand, ampacity, current component, vias
  (drill/pad/type/annular ring/aspect ratio), plans, NPTH, cutouts, length
  matching, impedance, pairs diff, routing/continuity.
- Tests : `TestIPCIsolationFull`, e2e `TestIPCComplianceE2E`.

## 30. Package fabrication EMS complet (`ng.fab(...)` / `fab_package`)

Folder ready to give to a EMS (fabrication + assemblage + approvisionnement) :

- **Gerber all layers** : F.Cu/B.Cu/In*.Cu, Edge.Cuts, **F.Paste/B.Paste**
  (pads SMD only, THT exclus), **F.Mask/B.Mask** (ouvertures pads+vias,
  pad+0,1 mm), **F.SilkS/B.SilkS** (courtyard components) ;
- **drill.drl** (Excellon : vias PTH + NPTH + drills THT of pads) ;
- **pnp.csv** (pick-and-place : ref, value, footprint, x, y, rot, side, MPNs) ;
- **bom.csv** (from the schematic, `write_bom`) — approvisionnement ;
- **board.xml** (IPC-2581) + **board.kicad_pcb** (KiCad 8) + README.txt.
- `ng.fab("fab/")` on the project current ; `fab_package(state, outdir, schematic)`.
- Tests : `TestFabPackage`.

## 31. Options of langage : masque, silkscreen, paste (mask / silk / paste)

Nouvelles options at the level of of langage, all annulables (undo) and checked
in e2e until at package of fabrication :

- **Board** : `set_board(..., mask_swell_mm=0.1, paste_shrink_pct=0.0)` —
  gonflement of masque around of ouvertures (swell) and narrowing of the
  paste to braser (shrink, in % of the size of pad).
- **Silkscreen** : `ng.add_silk_text("REV A", x, y, size=1.5)`,
  `ng.add_silk_line(x0, y0, x1, y1)`, `ng.add_silk_rect(x0, y0, x1, y1)`
  (layer top by default) ; at the level of component : `comp.silk_text = "R1 10k"`
  (synchronized in `board.silk` by the project, placed above of component).
- **Masque** : `pad(..., mask=False)` (pad exposed, ouverture +0,2 mm),
  `pad(..., mask_opening_mm=...)`, `ng.add_mask_opening(x0,y0,x1,y1)`
  (region without masque), `ng.add_mask_keepout(x0,y0,x1,y1)` (region in
  polarity claire LPC : no masque).
- **Paste** : `ng.add_paste_keepout(x0,y0,x1,y1)` (region without paste, LPC).
- **Gerber** : F.Mask = ouvertures pads (size + 2×swell, exposed +0,2 mm
  suppl.) + vias + regions `mask_opening` (regions G36) ; the `mask_keepout`
  are in `%LPC*%`. F.Paste = pads SMD narrowed of `paste_shrink_pct`, with
  `paste_keepout` in LPC. F.SilkS = courtyards + inputs silk (text = G04 +
  box englobante ; the text exact is in the SVG/JSON).
- **DRC** : nouvelle RULE `silk_on_pad` (warning) — the silkscreen not doit
  not recouvrir pads (rules usuelles inspired of the IPC-7351).
- Tests : `TestMaskSilkPasteOptions` (unitaires), `TestMaskSilkE2E` (e2e :
  langage -> `ng.fab()` -> F.SilkS/F.Mask/bom.csv/pnp.csv checked).

## 32. Logo SVG (style Inkscape) in silkscreen (`ng.add_logo(...)`)

`ng.add_logo(source, x, y, width_mm=None, layer="top", rot=0.0)` — `source` =
path of file `.svg` **or** text XML. Returns `(entry, warnings)`.

- **Under-set SVG supported** : `path` (M/L/H/V/C/S/Q/T/A/Z, courbes aplaties),
  `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, groups with
  `transform` (translate/scale/rotate/matrix/skew). Units mm/cm/in/pt/px
  (default px 96 dpi), `viewBox` handled, axe Y inverted (board y-up).
- **Ignored with warning** : `<text>`, `<image>`, `<use>`, Degraded, filters,
  masques, scripts. Never of FAILURE silencieux : all element no supported
  appears in `warnings`.
- `width_mm` : met the logo to the scale (width cible). Origin placement =
  bas-gauche of viewBox. Annulable (undo) like all primitive silk.
- **Gerber** : each polygon of logo is a region remplie `G36/G37` on
  F.SilkS/B.SilkS.
- **DRC** : the rule `silk_on_pad` applies also at logos with a test
  **polygon exact** vs rectangle of pad (not seulement the box englobante).
- Tests : `TestSvgLogo` (parse, scale, Gerber, undo, DRC precise),
  e2e `TestSvgLogoE2E` (langage -> `ng.fab()` -> F.SilkS in regions checked).
