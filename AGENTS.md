# AGENTS.md — PCBC

Working rules for any schematic design with this library (spec: `SPECIFICATION.md`).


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
3. **Tests unitaires + e2e maintenus** : each feature a of tests unitaires and, when
   it is is a scenario required, a e2e until at livrables re-parsed (`tests/test_e2e.py`) ;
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

## 5. Stratégie de routage apprise des cartes de référence (objectif : S3 à 100 %)

S1 (référence routée à la main) et S2 (placement référence + routage auto)
existent pour extraire la stratégie humaine ; à la fin seule S3 compte
(placement + routage 100 % auto, sans référence). Règles extraites,
génériques (aucun nom de carte/net/composant) :

1. **Discipline de couches** : signaux uniquement sur les couches externes,
   couches internes réservées aux plans ; les nets changent de couche par un
   via au point de croisement, pas en zigzag.
2. **Diagonales 45°** : sur un champ de pads, le couloir diagonal entre rangées
   de pads est plus large (~p·√2/2) que le couloir droit — un routeur qui ne
   fait que de l'orthogonal bloque là où l'humain passe en diagonale.
3. **Couloir = p − pad_travers − 2·clearance − w** : si ≤ 0 à toute largeur
   utile, AUCUNE piste droite ne tient entre les pads → via d'échappement
   obligatoire par pad fine-pitch. La largeur de piste n'est PAS le levier
   quand la clearance domine.
4. **Ordre** : nets fine-pitch d'abord (carte encore ouverte), rails
   d'alimentation ensuite, puis nets restants par HPWL croissant.
5. **Stratégie globale, pas gloutonne** : un A* séquentiel qui route chaque
   net contre les halos des précédents sature sur une carte dense 2 couches
   signaux (« no path » alors qu'une solution globale existe). La référence
   route à 100 % avec des passes de rip-up/reroute / congestion négociée
   (PathFinder) — l'automate doit faire de même, pas augmenter le budget par net.
6. **Mesure** : DRC = 0 erreur en sortie de routage ; sinon investiguer la
   source (obstacle, ordre, escape manquant), pas le budget.
