# Spécification — Génération de PCB (module `netgen_eda.board`)

Exigences fonctionnelles et de vérification pour la chaîne **schéma → placement →
routage → DRC → plans → export Gerber**, pilotable par un LLM orchestrateur.

## 1. Principes directeurs

╔══════════════════════════════════════════════════════════════╗
║  RÈGLE D'OR — LA GRILLE S'ALIGNE SUR LE PAS MIN DES PADS    ║
║                                                              ║
║  grid_routage = diviseur de la grille des pads               ║
║                 ET ≤ pitch_min(composants) / 2                 ║
║  pitch = distance centre-à-centre min entre pads d'une       ║
║  même empreinte.                                              ║
║                                                              ║
║  • rotations = multiples de 90° uniquement                   ║
║  • pads sur la grille : NO-GO si hors grille (DRC error)      ║
║  • composant au pas incompatible → REMPLACÉ, pads jamais     ║
║    modifiés (fixés par l'empreinte)                           ║
║  • on ne change JAMAIS la grille à la main                    ║
╚══════════════════════════════════════════════════════════════╝


- **Le LLM propose, la librairie dispose** : le LLM (via LangChain/MCP ou tout
  callable) renvoie des *patchs JSON* ; `BoardState` applique, journalise et
  vérifie. La source de vérité est le fichier JSON d'état + l'historique.
- **Déterminisme** : état identique → Gerber identique (golden tests).
- **RÈGLE D'OR — Grille = pas minimum des pads** : la grille de routage s'aligne sur
  le pitch minimum des composants (`grid_mm <= pitch_min/2`, diviseur commun des pas) ;
  rotations en multiples de 90° uniquement ; les pads doivent être sur la grille
  (check DRC `pad_grid_alignment` = ERREUR no-go, `board.grid_mm`, défaut 0,05 mm). Un composant au
  pas incompatible est remplacé par un boîtier compatible — on ne touche jamais
  aux pads (fixés par l'empreinte).
- **Largeur de piste = multiple ENTIER de la grille** (check DRC `trace_width_grid`) :
  2N+1 (impair, remplissage symétrique autour de la cellule d'avancement) ou 2N (pair,
  le routeur ne remplit le cuivre qu'à droite du point d'avancement, normale droite
  du segment — la cellule centrale sert de bord gauche).
- **Rejouabilité** : le JSON d'état est indépendant du script de schéma ; chaque
  étage reprend là où il s'est arrêté (pas de reprise à zéro).

## 2. État de carte (`BoardState`, JSON)

- Sections : `board` (taille, couches, classe IPC), `constraints` (composants
  figés, zones interdites), `rules`, `planes`, `placement`, `routing`, `drc`,
  `checkpoints`, `snapshots`, `history`.
- Routage par net : segments `{from, to, layer, width_mm}`, vias
  `{x, y, drill_mm, pad_mm}` ; unités mm, grille 0,1 mm, couches `top`/`bottom`.
- **Historique annulable** : chaque mutation journalisée avec son inverse →
  `undo()`, `revert_to(seq)`, `remove_segment(net, i)` / `remove_net(net)` pour
  refaire une piste autrement, `move`/`rotate` (ex. tourner un composant de 90°
  en cours de routage), `checkpoint(name)`/`restore(name)`.

## 3. Règles de conception (style KiCad/Allegro)

- Classe **IPC** globale (1/2/3) : clearance, largeur de piste, via (perçage/pad).
- **Net classes nommées** (`add_net_class`, `assign_net_class`) : surchargent
  clearance/largeur/via par net ; **règles custom** à patterns fnmatch
  (`add_custom_rule`, ex. `HV*`) ; **same-net spacing**.
- Toutes les règles sont journalisées (undoable) et appliquées par le DRC.

## 4. DRC déterministe (`run_drc`)

- Géométrie : contour de carte, non-recouvrement + clearance des composants
  (bounding box pivotée selon `rot`), zones interdites, largeur de piste,
  perçage/pad de via, clearance inter-nets (même couche) — le tout résolu par
  net via les net classes et règles custom.
- **Continuité** : union-find pads ↔ segments ↔ vias ↔ plans ; tout pad d'un
  net doit être dans la même composante (`net_connectivity`) ; net de la
  netlist sans cuivre ni plan → `net_routed` (`expected_nets`).
- **Plans** : `plane_outline`, `plane_overlap` (deux plans de nets différents
  sur la même couche ne doivent pas se chevaucher, clearance incluse).
- Dérogations explicites : `waive(rule, ref=, net=)`.

## 5. Plans (alimentations / masses)

- `add_plane(name, net, layer, region=None, clearance_mm=None)` ; région = rectangle
  ou carte entière. **Carte entière + `board.outline`** : le plan épouse le contour
  (polygone) — DRC `plane_outline`, rendu SVG et export Gerber (région G36 polygonale)
  suivent `plane_region_polygon()`. `auto_planes(state, schematic)` déduit les plans
  des rails déclarés par `set_power(voltage, plan=...)` dans le schéma.
- Un plan connecte les pads de son net (bonne couche, dans la région) et les
  vias s'y trouvant — aucun segment nécessaire pour un rail servi par plan.
- Le routeur traite le plan comme conducteur pour son net, obstacle pour les autres.
- **Partitions isolées** (ex. isolation USB par ADuM) : chaque partition a son
  plan propre ; le DRC interdit tout chevauchement entre plans de nets différents
  de part et d'autre de la barrière d'isolation.

## 6. Routage

- **Déterministe** : `astar_route` (A* sur grille 8 directions, vias avec
  coût, sans couper les coins, obstacles = boîtiers + keep-out + pistes et plans
  des autres nets) ; `connect_net(state, net)` relie tous les pads d'un net,
  chaque segment journalisé (undoable).
- **Grille alignée sur le pas minimum** (RÈGLE D'OR, §1) : la grille effective d'un
  net est plafonnée à `pitch_min(net)/2` (pitch des composants touchés par le net) ;
  la fenêtre de recherche A* est la bbox du net + marge (les obstacles hors fenêtre
  sont ignorés, la grille est allouée en un seul buffer plat pour toutes les couches).
- **Grille d'occupation plafonnée** : la grille de travail Rust d'`auto_place`/
  `prefill_grid` est plafonnée à `MAX_OCCUPANCY_CELLS` (64 M cellules) via
  `occupancy_grid_mm(board)` — même esprit que le routage, qui plafonne sa
  grille au pitch/2. `board.grid_mm` (DRC d'alignement des pads) n'est pas
  modifiée. Sans ce plafond, 100x55 mm à 0.001 mm = 5,5 G cellules x 4 o = 22 Go
  -> OOM. Côté Rust, `prefill_grid` refuse proprement au-delà de 256 M cellules.
- **Obstacles couche-propres** : un boîtier de composant ne bloque que sa propre
  couche (top/bottom) dans la grille A*, et un pad SMD ne bloque que sa couche ;
  seuls les pads PTH (`drill_mm`) bloquent toutes les couches (trou métallisé).
  Avant, les boîtiers bloquaient toutes les couches : un mur de boîtiers rendait
  toute route interne impossible. Les keep-out restent multi-couches.
- **Escape routing (fanout dogbone)** : étape dédiée `ng.escape_fanout()` à lancer
  **avant** `route_all()` — **bloquante** : `RuntimeError` si un pad fine-pitch
  n'obtient pas sa via d'escape (y compris si le cap 60 s coupe la passe avant).
  `route_all()` ne la relance PAS automatiquement.
  **Règle généralisée** : tout pad d'un composant fine-pitch (pitch <= seuil)
  reçoit une piste droite de fanout perpendiculaire à la rangée de pads, côté
  extérieur ; la via n'est posée que si elle tient au premier point libre
  (1-3 mm) — sinon la piste seule suffit (comme KiCad sur le SODIMM J15 :
  196 pistes directes, 0 via à moins de 0,6 mm des pads). `via_in_pad=True` (option
  utilisateur, défaut False) : pose en plus une via traversante au centre des
  pads **PTH** (`drill_mm`) — thermique/courant, comme KiCad sur les connecteurs
  traversants ; jamais sur les pads SMD. Pour chaque pad de composant fine-pitch (pitch <= 1,0 mm),
  une via est posée au point libre le plus proche hors des footprints, en
  direction radiale depuis le centre du composant, puis le pad est routé
  pad→via en direct sur sa couche. Si la route directe pad→pad échoue ensuite,
  `connect_net` tente un fanout automatique : courte piste depuis le pad dans la
  direction opposée au centre du composant, via placée dans l'interstice
  (distances 0,75–4 mm, 12 directions, couches médianes hors plans), puis route
  de la via vers la cible. Option `fanout=False` dans `route_all(...)` pour
  désactiver. Comme dans le projet KiCad amont (antmicro/jetson-nano-baseboard) :
  pas de via-in-pad sur les connecteurs SMD — fanout sur la couche externe puis
  vias traversantes entre les pads.
- **Plafond dur de 60 s sur chaque appel de routage** : `TIME_BUDGET_CAP_MS = 60_000`
  (`netgen_eda/board/router.py`) — tout `time_budget_ms` demandé est ramené sous ce
  plafond (`_cap_budget`), dans `astar_route`, `connect_net` et le payload Rust.
  La durée ne résout pas les problèmes de design : un net qui ne passe pas en 60 s
  est un problème de source (obstacles, ordre, escape), pas de budget.
- **Méthodologie de routage façon KiCad** (`route_all`) : ordre = priorités
  déclarées (`ng.priority`) → rails d'alim/masse → nets triés par **HPWL croissant**
  (nets courts d'abord) ; paires différentielles routées avant via
  `route_diff_pair` ; escape fanout par composant avant le batch
  (`ng.escape_fanout()`, bloquante) ; batch Rust ; retry individuel des nets en
  échec (budgets capés) ; rescue PathFinder capé. Jamais de routage manuel.
- **Waypoints (points de passage)** : `ng.waypoint(net, x, y, layer="top")` ajoute un
  point de passage x,y,couche au net ; `connect_net` chaîne alors
  pad -> waypoints -> pads (A* par leg). Utile pour caler un net sur le tracé du
  PCB exemple.
- **Budgets stricts de secours** : la boucle de retry et la passe PathFinder
  (`pathfinder_rescue`) ont des budgets capés — `max_attempts=4`,
  `time_budget_ms=250` par appel A*, `max_iter=4`, deadline globale
  `retry_max_total_ms=60 s` / `rescue_max_total_ms=60 s` dans `route_all(...)`.
  Les nets non sauvés au-delà des budgets sont **rapportés** dans
  `results["_failed_nets"]` (vérifiés par DRC, jamais marqués OK à l'aveugle) :
  pas de retentative infinie.
- **Pads traversants multi-couches (option)** : `route_all(...,
  pth_multilayer=True)` débloque les pads avec `drill_mm` (PTH) sur toutes les
  couches cuivre — le trou métallisé connecte toutes les couches. Par défaut
  `False` (comportement strict : un pad n'existe que sur sa couche).
- **LLM** : `BoardAgent` (LangChain optionnel via `default_llm`, tout callable
  accepté) boucle prompt → patch JSON → `apply_patch` → DRC par étage
  (`run_stage("placement"|"routing")`), checkpoint auto si DRC clean.

## 7. Rendu visuel et analyse d'image

- `render_svg(state, path)` : SVG stdlib (contour, keep-out, plans, composants,
  pistes par couche, vias).
- `BoardAgent.vision_check(image_path, question)` : envoie le rendu à un modèle
  vision pour contrôle croisé (SVG → PNG si besoin).

## 8. Export Gerber (`write_gerber`)

- RS-274X : `F.Cu.gbr`, `B.Cu.gbr`, `Edge.Cuts.gbr` (mm, format 4.6, apertures
  circulaires, contour fermé). Déterministe. `check=True` refuse l'export si
  le DRC a des violations.
- Validation : golden files + **re-parse indépendant des Gerber** (connectivité
  recalculée depuis le cuivre exporté) — voir `tests/test_e2e.py`.

## 9. Scénarios de test exigés

- **MCU + ADC + chaîne analogique** (`TestPlanesMCU`) : plans propres VDD
  (digital), VDDA (ADC et FEC), AGND ; connexions via plans sans pistes ;
  chevauchement de plans détecté ; le routeur évite les plans des autres nets.
- **Isolation USB (ADuM)** (`TestPlanesUSBIsolation`) : partitions primaire/secondaire
  avec plans GND/GND_ISO disjoints (barrière d'isolation) ; tout chevauchement
  de part et d'autre de la barrière est une violation.
- E2E (`tests/test_e2e.py`) : filtre RC de `examples/` → routage A* → DRC 0
  violation → Gerber → re-parse → continuité retrouvée dans le cuivre exporté.
- **Couverture e2e des exigences** (`tests/test_e2e.py`) — chaque scénario va
  jusqu'aux livrables re-parsés :
  - `TestEndToEnd` : filtre RC complet (routage → DRC → Gerber + drill.drl →
    re-parse Gerber, continuité relue depuis le cuivre) ;
  - `TestPlanesE2E` : scénarios §9 en e2e — plans MCU/VDD/VDDA/AGND (plans en
    régions G36 sur F.Cu/B.Cu, via PTH dans drill.drl, continuité SIG relue)
    et isolation USB (deux plans GND/GND_ISO disjoints tracés sur B.Cu) ;
  - `TestExoticE2E` : carte exotique §20 (contour polygone + arc, cutouts, NPTH,
    IPC-2581) du routage aux livrables vérifiés ;
  - `TestExampleScript` / `TestExoticE2E::test_exotic_board_script` : exemples
    exécutés en subprocess, livrables contrôlés ;
  - **Les exemples `examples/` ne sont PAS des tests** : aucun test de la suite
    n'exécute les exemples en subprocess (les gros exemples upstream — jetson,
    openesc, hackrf, usb_arm — routent des centaines de nets et coûtent des
    minutes chacun). Ils sont vérifiés à la main / en CI dédiée. Chaque exemple
    supporte deux placements via `LAYOUT=upstream|auto` (variable
    d'environnement) : `upstream` = positions/empreintes réelles du projet KiCad
    amont, `auto` = connecteurs en `preplace_edge` + `auto_place` (qui snappe
    sur la grille, respecte les NPTH et la marge de bord).
  - `TestFeaturesE2E` : options avancées §11/§19 en e2e — paire différentielle
    90 Ω (longueurs appairées, DRC clean, nets relus connectés dans le Gerber,
    vias PTH dans drill.drl), keep-out de routage + preplace verrouillé
    (routage autour, continuité relue), stackup 4L (plans L2/L3 en In*.Cu.gbr,
    via borgne L1→L2 + via through dans drill.drl) ;
  - `TestAutoPlace`, `TestNetlistObjects`, `TestTopLevelFusion`,
    `TestFootprintFromLibrary`, `TestKicadLibGet` : placement auto, objets
    netlist, fusion racine `ng.*`, librairies KiCad externes (§13, §15-§18).

## 10. Extensions prévues

Export ODB++/IPC-2581, push-and-shove complet, paires différentielles,
teardrops, zones avec thermal reliefs, échange Specctra DSN avec routeurs externes.

## 11. Options avancées

- **Length matching** : `add_length_group(name, nets, tolerance_mm)` ; DRC `length_match`
  (écart de longueur routée dans le groupe) ; `add_trombone(state, net, extra_mm)`
  allonge un net par zigzag (amplitude résolue numériquement, undoable).
- **Impédance contrôlée** : stackup dans `board.stackup` (er, h_mm, t_mm) ;
  `add_impedance_rule(name, z0_ohm, net_pattern, tolerance_pct)` ; DRC `impedance_mismatch`
  compare la largeur routée à `width_for_impedance(z0, h, er, t)` (microstrip Hammerstad,
  `microstrip_impedance` pour le sens inverse).
- **Preplacement manuel** : `preplace(ref, x, y, rot, layer, footprint)` (placé + verrouillé),
  `lock(ref)`/`unlock(ref)` ; `add_routing_keep_out(...)` = zone interdite au routage
  seulement (DRC `routing_keep_out`, le routeur la contourne).
- **Connecteur en bord de carte** : `preplace_edge(ref, t=0.5, cutout=None, offset_mm=0.0,
  rot=None, ...)` place le composant sur le contour à la fraction `t` du périmètre
  (normale sortante par défaut), verrouillé et marqué `on_edge` (exempté du DRC
  `board_outline`) — marche sur toute forme (rectangle, polygone, anneau) ;
  `cutout=i` cible une découpe interne, `offset_mm` décale selon la normale
  (négatif = vers l'intérieur, pour garder les pads dans la zone routable).
- **Règle `near`** : `add_near(ref_a, ref_b, max_mm)` (ou `p.near(a, b, max_mm=...)`) —
  le placeur auto attire fortement la paire (poids 0.5) et le DRC vérifie la
  distance centre à centre (violation `max_component_distance`, bloquante pour
  `route_all` via la passe DRC de placement). Cas d'usage : capa de découplage
  collée à sa LED / au pin d'alim de son IC.
- **Stats** : `check()` affiche une ligne `stats:` (densité footprint = surface
  empreintes / surface carte contour-aware, HPWL estimé, pistes/vias/nets routés,
  gap min composants) ; `stats()` retourne le dict.

## 12. Spécification du routage depuis le script de schéma (code minimal)

`netgen_eda.board.project(schematic, "board.json", width_mm=..., height_mm=...)` :
`BoardProject` adosse un `BoardState` au schéma courant (nets attendus = nets nommés
de la netlist, plans auto déduits des `set_power(plan=...)`). Délégation transparente
vers `BoardState` (`preplace`, `place`, `add_plane`, `add_net_class`, ...) + helpers
`route(net)`, `route_all()`, `check()`, `gerber(dir)`.

- **Priorité de routage** : `p.priority("CLK", "USB_DP", "USB_DM")` — les nets listés
  sont routés **en premier** par `route_all`, dans l'ordre déclaré (critiques d'abord),
  puis les rails d'alim, puis le reste. Stocké dans `rules.route_priority`.

Exemple complet : `examples/rc_filter_bnc_board.py` (schéma + carte + `route_all` +
`check` + `write_netlist` + `gerber`), testé en subprocess dans `tests/test_e2e.py`.

## 13. Placement automatique

- `auto_place(state, schematic, footprints={ref: {"w_mm","h_mm",...}}, grid_mm=0.5)`
  (aussi via `BoardProject.auto_place(...)`) : force-directed **déterministe** depuis la
  netlist (attraction vers les voisins de nets, répulsion anti-recouvrement, grille,
  passe de séparation finale). Les composants fixés (`preplace`) restent en place.
  Résultat journalisé via `place` (undoable). Retourne `{ref: (x, y, rot)}`.
- **RÈGLE D'OR (rappel, §1)** : les positions sont snappées sur la grille de placement
  (multiple de `board.grid_mm`) et les **rotations sont des multiples de 90° uniquement**
  → les pads restent alignés sur la grille commune de routage.
- **Rotation quelconque** (pas limitée aux pas de 90°) : la collision entre composants
  utilise les boîtes tournées (OBB, test SAT) et chaque composant non fixé optimise
  son angle par pas de 15° (2 passes d'affinage). `init_positions={ref: (x, y, rot)}`
  fixe une rotation de départ arbitraire. Le DRC (`component_clearance`) et `_bbox`
  sont cohérents : test SAT sur les OBB quand `rot % 90 != 0`.
- **Forme de carte complexe** : si `board.outline` est défini, les composants sont
  maintenus dans le contour (hors `cutouts`) — contrôle par AABB de la boîte tournée,
  repli par bissection vers un point valide — et la spirale d'initialisation part du
  **centroïde du polygone** (`polygon_centroid`, formule du shoelace), pas du centre de
  la boîte englobante.

## 14. Ordre du script + options par net

- **Ordre** : schéma -> `write_netlist` -> carte (`project(...)`) -> placement
  (`preplace` + `auto_place`) -> routage (`route_all`) -> `check()` -> `gerber()`.
- **Options par net en un appel** : `net_options(net, width_mm=..., clearance_mm=...,
  impedance=90, length_group="USB", tolerance_mm=0.5, plane="AGND", layer="bottom")`
  — dispatche vers largeur de piste, règle custom de clearance, règle d'impédance,
  groupe de length matching (créé si besoin) et plan cuivre. `class_rules` fusionne
  net class + options par net ; tout est journalisé (undoable).

## 15. Contexte courant (pas de variable)

Comme `new_schematic()`/`display()` pour le schéma, la carte a son **contexte courant** :
`brd.board("board.json", width_mm=..., height_mm=...)` crée/recharge la carte du schéma
courant (dernier créé ; on peut aussi passer le schematic en keyword via `project(sch, ...)`).
Ensuite, plus de variable : `brd.preplace(...)`, `brd.auto_place(...)`, `brd.route_all()`,
`brd.check()`, `brd.gerber(...)`, `brd.net_options(...)`... visent la carte courante
(délégation de `netgen_eda.board` vers `current_board()`).

## 16. Objets netlist au lieu de strings

Côté carte, on passe les **objets** du schéma : `brd.net_options(J1.signal, ...)` (PinRef),
`brd.net_options(gnd, ...)` (Net), `brd.preplace(J1, ...)` (Component), pads de footprint
avec `{"net": R1.pin1, ...}`. Les nets anonymes sont nommés d'après leur première broche
(ex. `J1.signal`). Le cœur accepte désormais `Net` comme valeur de connexion
(`C1.pin2 = gnd`). `expected_nets` est résolu à la demande depuis les objets.

## 17. Fusion au niveau racine

Plus besoin de `import netgen_eda.board as brd` : le DSL carte est exposé sur
`netgen_eda` lui-même, avec le même contexte courant que `display()`/`write_netlist()` :
`ng.board(...)`, `ng.preplace(...)`, `ng.auto_place(...)`, `ng.route_all()`,
`ng.check()`, `ng.gerber(...)`, `ng.net_options(...)` (délégation via `__getattr__`
vers `current_board()`).

## 18. Librairies KiCad externes

- Sources officielles : `github.com/KiCad/kicad-footprints` (dossiers `*.pretty`)
  et `github.com/KiCad/kicad-symbols` — à cloner en cache local
  (`git clone --depth 1 https://github.com/KiCad/kicad-footprints.git`).
- `netgen_eda.board.kicad_lib` : parseur s-expr + `load_kicad_mod(path)` ->
  footprint board `{w_mm,h_mm,pads[]}` (pads centrées, encombrement depuis le
  courtyard), `load_kicad_sym_pins(sym_path, name)` -> {numéro: nom de broche},
  `footprint_for_component(lib_dir, "R_0603_1608Metric", {"1": net, "2": net})`
  pour brancher les nets sur les pads via le numéro de broche.

### 18.1 Empreinte automatique depuis la librairie KiCad du composant

Plus besoin de passer `footprint=` au placement : si le composant a un attribut
`footprint` (ex. `"Resistor_SMD:R_0603_1608Metric"`), `preplace(J1, x=5, y=15, angle=75)`
charge l'empreinte depuis la librairie (`set_kicad_lib_root(...)` ou env
`KICAD_FOOTPRINTS_DIR`, racine d'un clone de `KiCad/kicad-footprints`) et mappe chaque
pad sur la broche d'IO de même numéro -> net résolu. `auto_place()` fait de même pour
tous les composants non fixés. `angle=` est un alias de `rot=`.

### 18.2 Composant créé depuis la librairie : `kcadlib`

`lib = kcadlib("kicad-symbols/Device.kicad_sym", footprints_root="kicad-footprints")` puis
`R1 = lib.get("Resistor", value="10k")` : crée le composant dans le schéma courant avec
ses broches (IO nom/numéro/type électrique depuis le symbole, `~` -> `pin<N>`), son
préfixe (propriété `Reference`) et sa `footprint` (propriété `Footprint`, ex.
`"Resistor_SMD:R_0603_1608Metric"`). Le placement (`preplace`/`auto_place`) charge alors
l'empreinte toute seule et mappe les pads sur les nets via les numéros de broche.

### 18.3 Exemple matrice LED avec kcadlib

`examples/stm32_led_matrix_board.py` : composants génériques via
`kcadlib("kicad-symbols/Device.kicad_sym", footprints_root="kicad-footprints")`
(clone partiel sparse suffisant, voir en-tête du fichier), fallback userlib sinon ;
puis schéma -> netlist -> `board()` -> `preplace`/`auto_place` -> plans + vias ->
`route` chaîne LED -> `route_all` -> `check` -> `gerber`.

## 19. Stratégies de plans (stackup) et types de via

- `ng.plane_strategy("2L"|"4L"|"6L"|"8L")` / `apply_plane_strategy(state, sch, stackup=...)` :
  **2L** = bottom GND pleine carte + régions d'alim en top (gap 1 mm) ;
  **4L** = L1/L4 signaux, L2 = plan GND, L3 = un plan par rail d'alim ;
  **6L** = L1/L3/L6 signaux, **L2 et L5 = plans GND pleine carte**, L4 = alim ;
  **8L** = L1/L3/L6/L8 signaux, **L2 et L7 = plans GND**, L4/L5 = rails d'alim
  répartis (stackup symétrique).
  Règle suivie : chaque couche de signal est adjacente à un plan de référence ;
  `signal_layers` dans `board` ; `layer_order` généralisé à N couches (L1..Ln).
  Les plans internes ne bloquent pas le routage. Export `.kicad_pcb`/Gerber
  multi-couches : L2..L(n-1) -> In1.Cu..In(n-2).Cu.
- Types de via : `{"x","y","drill_mm","pad_mm","type": "through"|"blind"|"buried"|"micro",
  "from_layer","to_layer"}` ; `via_span()`/`layer_order()` ; DRC `via_type` (microvia
  portée ≤ 1 couche, blind/buried non pleine carte).
- **Anti-pads** : DRC `plane_via_clearance` — un via d'un autre net traversant un plan
  doit laisser le clearance (via même net = connexion au plan, OK). Les vias des autres
  nets sont des obstacles circulaires pour le routeur (Python et Rust).
- Routeur A* accéléré en **Rust/pyo3** (`rust/`, `cargo build --release`, .so à côté),
  fallback Python automatique.

## 20. Contour exotique et trous non métallisés (NPTH)

- **Contour** : `ng.board("board.json", width_mm=..., height_mm=..., outline=[...])`
  ou `ng.set_outline([...])` — contour fermé (mm, couche Edge.Cuts) : liste de
  points `[x, y]` et/ou d'arcs
  `{"arc": {"to": [x, y], "center": [cx, cy], "clockwise": bool}}`.
  Sans `outline`, la carte reste le rectangle `width_mm x height_mm` ;
  `width_mm`/`height_mm` servent de boîte englobante (placement auto, plans
  pleine carte). `set_outline(None)` revient au rectangle.
  Journalé (undoable) comme toute mutation.
- **Découpes internes** : `ng.add_cutout([[x, y], ...])` / `ng.remove_cutout(i)` —
  polygone absolu tracé sur Edge.Cuts (encoche de connecteur...), non percé.
- **Trous non métallisés** (NPTH, mécaniques) :
  - `ng.add_npth(x, y, diameter_mm=3.2)` : trou rond ;
  - `ng.add_npth_slot(x, y, width_mm=3, length_mm=10, angle=90)` : trou oblong
    (`length_mm` = longueur totale, `angle` en degrés) ;
  - `ng.add_npth(x, y, shape={"type": "polygon", "points": [[...], ...]})` : forme
    quelconque (points relatifs à `x, y`) ;
  - `ng.remove_npth(index)` ; tout est journalisé (undoable).
- **DRC** : composants, pistes et plans doivent rester dans le contour, hors
  des découpes (`board_outline` / `plane_outline`) ; aucun pad, piste, via ou
  boîtier ne doit pénétrer un trou NPTH (`npth_clearance`) ni une découpe
  (`cutout_clearance`) à moins du clearance IPC.
- **Routeur** : NPTH et découpes sont des obstacles circulaires (toutes couches)
  pour le A*.
- **Export Gerber/Excellon** : `Edge.Cuts.gbr` trace le contour (arcs en
  `G02/G03` avec `I/J`), les découpes et les NPTH (flashs cercles, régions
  `G36` pour slots/polygones) ; **`drill.drl`** (Excellon métrique) : vias
  métallisés (`;TYPE=PLATED`) puis NPTH (`;TYPE=NON_PLATED`, slots en
  `G85 X.. Y.. I.. J..`).
- **Export IPC-2581** : `ng.ipc2581("board.xml")` / `write_ipc2581(state, path)` —
  XML déterministe : `<Profile>` (polygone outer + arcs + cutouts), couches cuivre
  (pads/pistes/vias), `<DrillTool>` métallisé/non et `<Hole>` (slots avec
  `slotLength`/`slotAngle`).
- **Rendu** : `render_svg` dessine le contour (arcs échantillonnés), les découpes
  et les trous NPTH.
- **E2E** : `tests/test_e2e.py::TestExoticE2E` — petit exemple de routage sur
  carte exotique -> DRC clean -> Gerber + drill + IPC-2581 re-parsés et vérifiés
  (contour, arc, découpe, flashes NPTH, outils PTH/NPTH, trous, continuité des
  nets relue depuis le cuivre) + exécution en subprocess de
  `examples/exotic_board.py`.

## 21. Footprints au niveau langage (`Footprint`)

- `fp = ng.footprint(w_mm, h_mm)` : builder chaînable (encombrement du boîtier) ;
  `fp.pad("1", net=R1.pin1, x=-2, y=0, size_mm=1.0)` (rond) ou
  `fp.pad("2", net=gnd, x=2, shape="rect", w_mm=1.6, h_mm=0.8)` (rectangulaire) ;
  `fp.to_dict()` produit la structure `footprint` standard.
- `preplace`/`place` acceptent directement l'objet `Footprint`
  (`footprint=fp`) comme un dict ; journalisé/undoable comme le reste.
- Pads rectangulaires : DRC les traite via leur cercle englobant, export Gerber
  en aperture `R` (flash), IPC-2581 en pad avec `w_mm`/`h_mm` implicites.
- E2E : `tests/test_e2e.py::TestFootprintDSLE2E` (footprints DSL -> routage ->
  DRC clean -> Gerber re-parsé : flashs ronds/rect + drill.drl).

## 22. Librairies utilisateur en Python, exportables KiCad (ouvrables dans KiCad 8)

- `lib = ng.lib("mylib")` ; `lib.add("Resistor0603", ref="R", value="Resistor",
  footprint="Resistor_SMD:R_0603_1608Metric", pins=[("1", "~", "passive"), ...])`
  ; `fp=ng.footprint(...)` (builder §21) pour embarquer l'empreinte ;
  `lib.save("mylib.kicad_sym", pretty_dir="mylib.pretty")`.
- Le `.kicad_sym` écrit est un **KiCad 8 complet** (version 20231120, generator,
  unité graphique `*_0_1` avec rectangle, propriétés Reference/Value/Footprint/
  Datasheet/Description, broches `pin <type> line (at …) (length …) (name …)
  (number …)`) : ouvrable dans KiCad ET relisable par `kcadlib(...).get(...)`
  (round-trip testé). Types électriques mappés (passive/input/output/power_in/
  no_connect…).
- Le `.kicad_mod` (version 20221018, `attr smd|through_hole`, pads circle/rect,
  `(drill …)` pour les pads THT, courtyard `fp_rect`) est lisible par KiCad et
  par `load_kicad_mod()`.
- `Footprint.pad(..., drill_mm=...)` : pad traversant ; les perçages THT des
  composants sont ajoutés aux outils `PLATED` de `drill.drl`.
- E2E : `tests/test_e2e.py::TestLibWriteE2E` (lib Python -> fichiers KiCad ->
  relecture -> placement/routage -> Gerber re-parsé).

### 22.1 Validation de compatibilité avec les outils KiCad existants

- `tests/test_kicad_compat.py` : valide les fichiers écrits par `ng.lib().save()`
  avec, au premier disponible : **kicad-library-tools** (officiel,
  gitlab.com/kicad/libraries/kicad-library-tools, chemin via `KICAD_LIBRARY_TOOLS`),
  **KiCadFiles** (`pip install kicadfiles`, `KicadSymbolLib.from_file(...)` +
  round-trip `save_to_file`), **kiutils** (`pip install kiutils`,
  `SymbolLib().from_file(...)`). Chaque backend est skippé proprement s'il
  n'est pas installé.
- `tests/validate_with_kicad.sh <lib.kicad_sym> [lib.pretty]` : validation par
  le vrai KiCad headless (`kicad-cli sym export svg` / `fp export svg`) quand
  kicad-cli est installé (CI), sinon sortie 0 avec avertissement.

## 23. Rapport piste par piste (`trace_report`)

- `ng.trace_report()` / `trace_report(state)` : liste d'un dict par segment routé,
  triée par net : `net`, `layer`, `from`, `to`, `width_mm`, `length_mm`,
  `clearance_min_mm` (distance min vers le cuivre d'un autre net sur la même
  couche, largeurs déduites ; `None` si aucun voisin étranger sur la couche).
- Usage : audit rapide d'une carte (longueurs, largeurs, marges) depuis le JSON
  d'état, sans re-parzer les Gerber.

## 24. Export .kicad_pcb + lancement GerbView

- **`ng.kicad_pcb("board.kicad_pcb")`** / `write_kicad_pcb(state, path)` : export
  KiCad 8 complet — `version/generator`, `layers`, table des `net`, `footprint`
  (pads circle/rect, THT avec drill, nets), `segment`, `via`, `zone` (plans,
  polygone), `gr_line`/`gr_arc`/`gr_poly`/`gr_circle` sur Edge.Cuts (contour avec
  arcs, cutouts, NPTH). La carte s'ouvre directement dans KiCad.
- **`ng.view("out/exotic")`** : lance `gerbview` sur le dossier de Gerber
  (F.Cu, In*.Cu, B.Cu, Edge.Cuts, drill.drl dans l'ordre) sans taper la commande ;
  `gerbview_command(dir)` renvoie l'argv (testable) ; sans gerbview installé,
  `view()` renvoie None (fallback: `render_svg`).
- **Validation exhaustive** : `tests/test_kicad_compat.py::TestKicadPcbCompat`
  round-trip du `.kicad_pcb` via **kiutils** (`Board().from_file`/`to_file`) et
  **KiCadFiles** (`KicadPcb.from_file`/`save_to_file`) ; `tests/validate_with_kicad.sh`
  accepte aussi un `.kicad_pcb` (`kicad-cli pcb export svg`).

## 25. Courant d'une piste (ampacité)

- `ng.net_options("VIN", current_a=3.0)` (ou `brd.net_options(..., current_a=...)`)
  : courant max du net en ampères, journalisé/undoable.
- DRC règle **`trace_ampacity`** : pour chaque segment d'un net avec `current_a`,
  la largeur routée doit être >= `width_for_current_amps(I)` (IPC-2221,
  I = k·ΔT^0.44·A^0.725, k=0.048 externe / 0.024 interne, ΔT=10 °C, cuivre 35 µm) ;
  les couches internes exigent une largeur supérieure.
- `ng.width_for_current_amps(i, delta_t_c=10, internal=False, t_mm=0.035)` :
  largeur minimale (mm) pour un courant donné.
- Tests : `TestTraceCurrent` (formule, DRC, undo, couche interne).

## 26. Attributs sur les objets (pas de strings côté carte)

- `net.current_a = 5.0` (objet `Net`) : courant max du net -> DRC `trace_ampacity`.
- `comp.max_current_a = 2.0` (objet `Component`) : somme des `current_a` des nets de
  ses broches -> DRC `component_current`.
- `brd.net_options(net_obj, current_a=...)` accepte l'objet (Net/PinRef) et pose
  aussi l'attribut sur l'objet.
- `BoardProject.check()`/`gerber()` synchronisent les attributs objets dans l'état
  (`_sync_object_attrs`) avant le DRC — aucun string nécessaire côté carte.
- Côté `BoardState` (JSON), les méthodes gardent les noms de nets (source de
  vérité sérialisable) ; la couche `BoardProject`/DSL résout les objets.
- Toutes les méthodes "règles" de `BoardProject` acceptent les objets Net/PinRef
  (résolution via `resolve_net`, les strings restent des patterns fnmatch) :
  `assign_net_class(net_obj, cls)`, `add_length_group(name, [net_obj, ...])`,
  `add_impedance_rule(name, z0, net_obj)`, `add_custom_rule(..., net_a=net_obj)`,
  `waive(rule, net=net_obj)`, `remove_net(pinref)`.
- E2E : `tests/test_e2e.py::TestObjectAttributesE2E`, `TestObjectResolutionE2E`.

## 27. Tension d'un net et isolation (DRC) + pression ambiante globale

- `net.voltage_v = 230.0` (objet `Net`) ou `ng.net_options(net, voltage_v=...)` :
  tension du net (V). Synchronisée dans l'état par `check()`/`gerber()` comme
  `current_a` (ou déduite des broches `POWER` déclarées via `set_power`).
- **Pression ambiante globale** : `ng.board(..., ambient_pressure_hpa=800)`
  (défaut 1013.25 = niveau de la mer) — stockée dans `board.ambient_pressure_hpa`.
- DRC règle **`voltage_clearance`** : entre deux pistes de nets différents sur la
  même couche, l'isolement requis = max(clearance habituel,
  `clearance_for_voltage(|Va - Vb|, p)`) — table IPC-2221 (niveau de la mer,
  conducteurs externes non revêtus) avec déclassement en altitude
  `(1013.25/p)^0.8` (Paschen approché) ; au-delà de 500 V : 2,5 mm/kV.
- `ng.clearance_for_voltage(v, pressure_hpa=1013.25)` : espacement mini (mm).
- Tests : `TestVoltageIsolation`, e2e `TestVoltageAttrE2E`.

## 28. Normes IPC complémentaires

- **IPC-9592 (haute tension)** : `clearance_for_voltage(v, p)` au-delà de 500 V =
  2,5 mm/kV × (1013,25/p)^1,0 (rigidité de l'air, exposant 1.0) ; en dessous, table
  IPC-2221 avec exposant 0,8. `creepage_for_voltage(v, pollution_degree, p)` :
  ligne de fuite = clearance niveau de la mer × facteur pollution (1: 1.0,
  2: 1.6, 3: 2.5 — IEC 60664/IPC-9592).
- **IPC-6012 (qualité perçage)** : DRC `annular_ring` (min 0,15/0,10/0,05 mm selon
  classe IPC 1/2/3) sur vias ET pads THT ; DRC `aspect_ratio` (épaisseur carte /
  perçage > 6/8/10 selon classe). Épaisseur : `board.thickness_mm` (défaut 1,6).
- **IPC-7351 (land patterns)** : `ng.land_pattern("0603"|"0805"|"SOIC-8"|"QFN-16_3x3", nets=[...])`
  -> `Footprint` ; les pads sont CALCULÉS depuis les cotes du boîtier par les
  filets toe/heel/side (`land_pattern_2pin(body_w, body_h, pitch)`,
  `land_pattern_ic(...)`), pas tabulés.
- Tests : `TestIPCStandards` (9592, 6012, 7351 + Gerber).

## 29. Conformité aux règles usuelles IPC de la carte générée (exigence)

> **Note légale** : les normes IPC sont des documents copyrightés (achetés, non
> reproduits ici — nos tables sont des *valeurs usuelles publiques approchées*).
> Dire « conforme » à une norme ne coûte aucun droit (contrairement à HDMI) ;
> en revanche il ne faut PAS utiliser le logo/la marque IPC ni revendiquer une
> *certification* IPC officielle. Formulation retenue partout : « conforme aux
> règles usuelles inspirées de l'IPC-xxxx » — `ipc_report()["compliant"]` signifie
> « 0 erreur selon NOTRE implémentation de ces règles », pas une certification IPC.

- **La carte générée doit être 100 % conforme** (selon notre implémentation des
  règles usuelles IPC) pour les règles implémentées :
  `ng.ipc_report()` / `ipc_compliance_report(state)` retourne
  `{compliant, rules_checked, violations_by_rule, n_errors, n_warnings}` ;
  `compliant=True` ssi aucune violation de severity `error`.
  `write_gerber(..., check=True)` refuse déjà l'export si le DRC a des erreurs.
- **Isolation périphérie vs intérieur** :
  - externe (L1/Ln, dans l'air) : `clearance_for_voltage(dV, p)` valeurs usuelles inspirées de l'IPC-2221 +
    déclassement altitude (1013,25/p)^0,8 ; >500 V : règle usuelle inspirée de l'IPC-9592, 2,5 mm/kV × (1013,25/p)^1,0 ;
  - interne (couches noyées dans le FR4) : `clearance_for_voltage(dV, internal=True)`
    valeurs usuelles inspirées de la table interne IPC-2221 (~2× plus faible), **pas de déclassement en altitude** ;
  - DRC `voltage_clearance` applique la bonne table selon la couche de la paire ;
  - entre couches différentes : DRC `dielectric_withstand` — prepreg `stackup.h_mm`
    ≥ |dV| / (rigidité FR4 20 kV/mm / marge 2).
- Règles couvertes (`IPC_RULES`) : contour, keep-out, clearance, same-net,
  voltage_clearance, dielectric_withstand, ampacité, courant composant, vias
  (drill/pad/type/annular ring/aspect ratio), plans, NPTH, cutouts, length
  matching, impédance, paires diff, routage/continuité.
- Tests : `TestIPCIsolationFull`, e2e `TestIPCComplianceE2E`.

## 30. Package fabrication EMS complet (`ng.fab(...)` / `fab_package`)

Dossier prêt à donner à un EMS (fabrication + assemblage + approvisionnement) :

- **Gerber toutes couches** : F.Cu/B.Cu/In*.Cu, Edge.Cuts, **F.Paste/B.Paste**
  (pads SMD uniquement, THT exclus), **F.Mask/B.Mask** (ouvertures pads+vias,
  pad+0,1 mm), **F.SilkS/B.SilkS** (courtyard des composants) ;
- **drill.drl** (Excellon : vias PTH + NPTH + perçages THT des pads) ;
- **pnp.csv** (pick-and-place : ref, value, footprint, x, y, rot, side, MPNs) ;
- **bom.csv** (depuis le schéma, `write_bom`) — approvisionnement ;
- **board.xml** (IPC-2581) + **board.kicad_pcb** (KiCad 8) + README.txt.
- `ng.fab("fab/")` sur le projet courant ; `fab_package(state, outdir, schematic)`.
- Tests : `TestFabPackage`.

## 31. Options de langage : masque, sérigraphie, pâte (mask / silk / paste)

Nouvelles options au niveau du langage, toutes annulables (undo) et vérifiées
en e2e jusqu'au package de fabrication :

- **Board** : `set_board(..., mask_swell_mm=0.1, paste_shrink_pct=0.0)` —
  gonflement du masque autour des ouvertures (swell) et rétrécissement de la
  pâte à braser (shrink, en % de la taille du pad).
- **Sérigraphie** : `ng.add_silk_text("REV A", x, y, size=1.5)`,
  `ng.add_silk_line(x0, y0, x1, y1)`, `ng.add_silk_rect(x0, y0, x1, y1)`
  (couche top par défaut) ; au niveau composant : `comp.silk_text = "R1 10k"`
  (synchronisé dans `board.silk` par le projet, posé au-dessus du composant).
- **Masque** : `pad(..., mask=False)` (pad exposé, ouverture +0,2 mm),
  `pad(..., mask_opening_mm=...)`, `ng.add_mask_opening(x0,y0,x1,y1)`
  (région sans masque), `ng.add_mask_keepout(x0,y0,x1,y1)` (région en
  polarité claire LPC : aucun masque).
- **Pâte** : `ng.add_paste_keepout(x0,y0,x1,y1)` (région sans pâte, LPC).
- **Gerber** : F.Mask = ouvertures pads (size + 2×swell, exposés +0,2 mm
  suppl.) + vias + régions `mask_opening` (régions G36) ; les `mask_keepout`
  sont en `%LPC*%`. F.Paste = pads SMD rétrécis de `paste_shrink_pct`, avec
  `paste_keepout` en LPC. F.SilkS = courtyards + entrées silk (texte = G04 +
  boîte englobante ; le texte exact est dans le SVG/JSON).
- **DRC** : nouvelle règle `silk_on_pad` (warning) — la sérigraphie ne doit
  pas recouvrir les pads (règles usuelles inspirées de l'IPC-7351).
- Tests : `TestMaskSilkPasteOptions` (unitaires), `TestMaskSilkE2E` (e2e :
  langage -> `ng.fab()` -> F.SilkS/F.Mask/bom.csv/pnp.csv vérifiés).

## 32. Logo SVG (style Inkscape) en sérigraphie (`ng.add_logo(...)`)

`ng.add_logo(source, x, y, width_mm=None, layer="top", rot=0.0)` — `source` =
chemin de fichier `.svg` **ou** texte XML. Retourne `(entry, warnings)`.

- **Sous-ensemble SVG supporté** : `path` (M/L/H/V/C/S/Q/T/A/Z, courbes aplaties),
  `rect`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, groupes avec
  `transform` (translate/scale/rotate/matrix/skew). Unités mm/cm/in/pt/px
  (défaut px 96 dpi), `viewBox` géré, axe Y inversé (board y-up).
- **Ignoré avec warning** : `<text>`, `<image>`, `<use>`, dégradés, filtres,
  masques, scripts. Jamais d'échec silencieux : tout élément non supporté
  apparaît dans `warnings`.
- `width_mm` : met le logo à l'échelle (largeur cible). Origine du placement =
  bas-gauche du viewBox. Annulable (undo) comme toute primitive silk.
- **Gerber** : chaque polygone du logo est une région remplie `G36/G37` sur
  F.SilkS/B.SilkS.
- **DRC** : la règle `silk_on_pad` s'applique aussi aux logos avec un test
  **polygone exact** vs rectangle du pad (pas seulement la boîte englobante).
- Tests : `TestSvgLogo` (parse, échelle, Gerber, undo, DRC précis),
  e2e `TestSvgLogoE2E` (langage -> `ng.fab()` -> F.SilkS en régions vérifié).
