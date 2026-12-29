# AGENTS.md — PCBC

Working rules for any schematic design with this library (spec: `SPECIFICATION.md`).


╔══════════════════════════════════════════════════════════════╗
║  NEVER TOUCH THE VENDORED KICAD CODE                        ║
║                                                              ║
║  vendor/kicad-pns/ (router/, include/, src/, qa/) is a     ║
║  BIT-EXACT VENDOR COPY of KiCad's PNS — DO NOT MODIFY       ║
║  ANY FILE IN IT. Integrity: SHA256SUMS.kicad +             ║
║  check_intact.sh (run it after any change).                  ║
- `vendor/kicad-pns/check_upstream.py` vérifie la dérive vs upstream KiCad :
  1 appel API sur le SHA de `master` ; comparaison blob-à-blob seulement si le
  commit a changé (référence : `vendor/kicad-pns/UPSTREAM_COMMIT.txt`).
║                                                              ║
║  All adaptation lives OUTSIDE the vendor tree:              ║
║  - shim/   : headers replacing wxWidgets/board deps         ║
║  - oracle/ : driver + stubs (ROUTER, logger...)             ║
║  The Rust port (rust/src/pns.rs) must be a STRICT same       ║
║  implementation (integer nm, i64, bit-exact vs the oracle,    ║
║  epsilon 0 — R17), never a re-interpretation.               ║
╚══════════════════════════════════════════════════════════════╝


╔══════════════════════════════════════════════════════════════╗
║  GOLDEN RULE — THE GRID ALIGNS WITH THE MIN PAD PITCH        ║
║                                                              ║
║  routing_grid = divisor of the pad grid                      ║
║                AND ≤ pitch_min(components) / 2               ║
║  pitch = min center-to-center distance between pads of a     ║
║  same footprint.                                             ║
║                                                              ║
║  • rotations = multiples of 90°, ou degré quelconque         ║
║    (composant tourné : pads hors grille, atteint by moignon)  ║
║  • pads on the grid: NO-GO if off grid (DRC error)           ║
║  • component with incompatible pitch → REPLACED, pads never  ║
║    modified (fixed by the footprint)                         ║
║  • NEVER change the grid by hand                             ║
╚══════════════════════════════════════════════════════════════╝

## 0. GOLDEN RULE — Grid = min component pitch

> **The routing grid aligns with the minimum pad pitch of the board's
> components: `grid_mm <= pitch_min / 2` (ideally a common divisor of all
> pitches). Rotations are multiples of 90° by default, so pads land
> exactly on the grid (checked by the DRC rule `pad_grid_alignment`).
> **Degree rotations (ex. 45°) are supported**: the component's pads are
> then voluntarily off-grid — `pad_grid_alignment`/`pad_size_grid` skip them,
> `place()` keeps their offsets as-is, and the router reaches them with an
> exact stub (pad center -> nearest grid cell).
>
> **BIG FORMULA: `grid = GCD(pad_pitches, clearance_mm, trace_width_mm)`**
> Common divisor of all. The grid must make **clearance and trace width
> integer numbers of pixels**, otherwise the pad halo is rounded and the geometric DRC
> exacte (pad↔trace) trouve of near-miss < clearance. On not divise by 2 that IF
> NECESSARY (it remains a multiple). Ex. usb_arm : GCD(0.1524, 0.254) = 0.0254 mm
> (clearance = 6 px, trace = 10 px). Cap : if the grid COMPUTED exceeds
> ~64 M of cellules, on the double (multiple).**
>
> Consequence : a component whose the not not is not a multiple of the grid common
> is **replaced by a package at not compatible** (on not reduced never pads :
> they are fixed by the footprint). Not never router to a grille more fine that
> necessary : the window A* is allocated to this grille for all the layers.

## 1. Analyse of a component (mandatory before of the utiliser)

1. **Each pin doit to be analyzed** : lister all the IO, their type, and their
   connection planned in the schematic. **No pin not doit stay no connected**,
   except if it is is explicit (IO declared `NC` in the class of component, or option of
   circuit documented — ex. pad exposed soldered at GND, pin "no connect" of fabricant).
2. **Read the datasheet** of component (references fabricants `mpns`) : check
   the power supply (voltage min/max, rails multiples), the niveaux logiques, the
   capacitors recommended, the resistances of terminaison/pull-up/pull-down
   obligatoires (ex. 5,1 kΩ Rd on CC of a USB-C sink).
3. **Consulter the circuit of the board of evaluation** (eval board) of fabricant for
   validate the schematic of application (decoupling, ESD, filtering).
4. **Proposer the datasheet** retenue (fabricant + reference exacte) in the class of
   component (field `mpns`, several references possibles).
5. **If the component a of options of circuit** (package, pad exposed, config by
   straps, variantes of voltage...), **demander to the user** before of figer the choice.

## 2. Recommendations of good sens electronic

- **Power supply** : each rail declared by `set_power(voltage, plan=..., current_limit=...)` ;
  check the bilan of consommation (`display_power()`) against the limits ; a 0 Ω mounted
  is a fil for the DRC, a 0 Ω no mounted (`mounted=False`) is ignored of DRC.
- **Voltages admissibles** : `vrating` of capacitors > voltage max of net (DRC).

### 2.1 Decoupling of pins of power supply (rules imperative)

1. **All pin of power supply (`POWER`) receives its capacitor of decoupling dedicated**,
   typiquement **100 nF ceramic X5R/X7R**, placed at more near of the pin, between the pin
   and the GND — a capa **by pin of alim**, not a seule for the component.
2. **Bulk by rail** : 4,7–10 µF by rail of power supply, close of point of injection.
3. **Pins of output of regulator interne** (ex. `V3V3OUT` of FT232) : the capacitor
   required by the datasheet is **mandatory** (ex. 100 nF on 3V3OUT) same if the pin
   not alimente nothing of other.
4. **Marge of voltage** : `vrating` of capacitor ≥ 1,5–2× the voltage nominale of rail
   (the DRC check this point, §9 of the spec).
5. The capacitors of decoupling are added by the function of class
   `decoupling_alimentation(instance)` of each component — not not the forget to the hand.
6. Not never unknot a pin of alim « parce that she is close of a other » : each
   pin POWER a its capa.
- **ESD** : TVS at more near of connector on all row allant towards the external
  (USB D+/D-, UART, etc.).
- **Niveaux logiques** : check VOH/VIH between stages (ex. 3,3 V towards input 5 V
  HUB75 no garanti → translateur of level 74AHCT).
- **Signaux externes** : resistance serial on the outputs towards connector if need.
- **Ground** : ground plane unique, return of ground court for the signaux rapides.
- **Connectors** : blindage/ground connected at GND ; pull-down CC for USB-C sink.
- **BOM** : renseigner `mpns` (1..n references fabricants checked in stock at
  Farnell/Mouser/Octopart/FindChIP) ; marquer `mounted=False` components no populated.
- **Netlist** : generate in KiCad legacy (`kicad`) or S-expression (`sexpr`, `.kicad_net`) ;
  run the DRC before export (conflits of outputs, voltages, plans, overcurrent,
  pins no connected = error except `NC` explicit).

## 3. Organisation of deposit

- `SPECIFICATION.md` : spec vivante (model, DRC, formats, examples).
- `RFC_LANGUAGE.md` : **RFC-0001 of langage Python of design of boards** —
  document of reference to give to all user of the library (humain or
  agent IA) : layers schematic/board, objects vs chains, placement, routing, DRC,
  masque/silkscreen/logo, exports and livraison EMS, example complet, checklist.
- `examples/userlib/` : Libraries user (components + mapping), never
  in the library delivered.
- `examples/*.py` : scripts of design, style DSL light (`R1.pin1 = C1.pin2`,
  `set_power`, `new_schematic` implicite).

## 4. RULE of work of session (to suivre systematically)

Before ALL evolution/feature of code, suivre imperatively :

1. **Present the plan of abord** (quoi, API proposed, files touched, tests planned) and
   **wait the validation of the user** before of write of code ;
2. **Specification of abord** : put to day `SPECIFICATION_BOARD.md` (or `SPECIFICATION.md`)
   in the same livraison that the code, **and** `RFC_LANGUAGE.md` (RFC-0001) as soon as that a
   API of langage change (nouvelle function, option, behavior) ;
3b. **Jamais de binaires/objets/résultats recompilables dans git** : pas de
   `build/`, `*.o`, `*.a`, `*.so`, `.err`, dumps, logs de run, sorties de tests
   recompilables — uniquement via `.gitignore` (ex. `vendor/kicad-pns/.gitignore`).
   Un push avec un fichier > 100 Mo est rejeté par le pre-receive hook GitHub ;
3. **Tests unitaires + e2e maintenus** : each feature a of tests unitaires and, when
   it is is a scenario required, a e2e until at livrables re-parsed (`tests/test_e2e.py`) ;
   **Procédure de test numéroté** (pour ne plus se perdre dans les tests) :
   `python3 tests/run_numbered.py [cible]` numérote chaque test **T001, T002, …**
   (ordre alphabétique stable de l'id unittest) et affiche **à l'exécution** une ligne
   par test : `T007  OK  tests.test_board.TestX.test_y  (0.03s)` — toujours citer le numéro
   T### quand on parle d'un test (rapports, discussions, exigences R#) ;
4. **Cadrage legal** : for the normes (IPC…), formuler « conforme at rules usuelles
   inspired of the IPC-xxxx » — never of logo/marque nor of certification claimed,
   never of reproduction verbatim of tables copyrighted ;
5. Livraison by branch `vibe/<slug>-<suffix>` + PR draft, merge after validation ;
6. **Debug : not NEVER relancer N times the same routing with of filters different**
   (grep/tail in pipe). A seule execution -> output written in a FILE
   (ex. `/tmp/dbg_run.txt`), then on parse/filter this file to intent
   (jq/python on the JSON of violations). Objective : DRC = 0 in output of routing.
7. **No commande executed not exceeds 60 s, never** : nor `sleep` of wait, nor run
   of routing no bounded. All call of routing is capped to 60 s (`TIME_BUDGET_CAP_MS`,
   `pcbc/board/router.py`) — the duration not solves not the problems of design ;
   if a call bute on the 60 s, on investigue the SOURCE (obstacle, ordre of
   routing, escape manquant), not the budget. The runs longs vont in back-plan
   with output towards a file, and on not done that of lectures instantaneous then.

## 5. Stratégie de routage apprise des cartes de référence (objectif : S3 à 100 %) — voir R11/R12/R13 dans docs/REQUIREMENTS.md

S1 (référence routée à la main) et S2 (placement référence + routage auto)
existent pour extraire la stratégie humaine ; à la fin seule S3 compte
(placement + routage 100 % auto, sans référence). Règles extraites,
génériques (aucun nom de carte/net/composant) :

1. **Discipline de couches** : signaux uniquement sur les couches externes,
   couches internes réservées aux plans ; changement de couche par un via
   au croisement.
2. **Diagonales 45°** : couloir diagonal entre rangées de pads ~p·√2/2, plus
   large que le couloir droit.
3. **Couloir = p − pad_travers − 2·clearance − w** : si ≤ 0, AUCUNE piste
   droite ne tient entre les pads → **via d'échappement obligatoire par pad
   fine-pitch, posé AVANT le batch** (passe d'escape fanout, via_in_pad pour
   les PTH). La largeur de piste n'est PAS le levier quand la clearance domine.
4. **Ordre** : escape fanout d'abord, puis nets fine-pitch (priorité), rails,
   puis nets restants par HPWL croissant ; routage avec passage sur plans
   autorisé si blocage (pénalité dans l'A*), plans remplis à la fin (antipads
   auto), raccordement par vias de stitching si un plan est isolé.
5. **C'est la stratégie, pas l'algorithme** : l'humain route à la main
   SANS rip-up/reroute — il atteint 100 % par la discipline (règles 1-4),
   pas par des passes de rip-up. Ne pas ajouter de rip-up/reroute au routeur :
   si un net bloque, c'est l'ordre/la stratégie qui est wrong, pas le budget.
6. **Nets non routables** : une broche non connectée est rattachée à la
   constante `NC` (obligation du langage, aucun pin oublié) ; les nets
   monopad et le net `NC` ne comptent PAS dans les nets à router.
7. **A* sans erreur DRC** : le blocage des obstacles est élargi d'une
   demi-diagonale de cellule (marge de rastérisation) pour qu'aucun segment
   tracé par l'A* ne puisse violer la clearance, quelle que soit la diagonale.
7. **Champ de pads dense = vias d'échappement OBLIGATOIRES et COMPLETS** :
   quand un net est bloqué par un champ de pads (couloir < clearance), la
   solution n'est pas plus de budget A* mais un via d'échappement sur CHAQUE
   pad fine-pitch voisin (y compris ceux d'autres nets), posé AVANT le batch.
   Un escape fanout partiel laisse les couloirs fermés : le rendre bloquant,
   pas best-effort.
8. **Exercice différentiel S1** (`examples/s1_reroute_one.py`) : rip chaque
   net du routage de référence et re-route-le avec l'A* dans le contexte S1 ;
   tout échec = bug routeur (le chemin est prouvé). Bugs trouvés/corrigés :
   double comptage de la clearance sur les vias, double comptage de own_w
   dans les couloirs de segments, arrondi ceil des rayons de couloir.
   Score : 160 -> 246/315. Repli sur grille 0,05 si échec à 0,1.
9. **Mesure** : DRC = 0 erreur en sortie de routage.
