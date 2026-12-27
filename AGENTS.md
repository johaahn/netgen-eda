# AGENTS.md — PCBC

Rules of work for all design of schematic with this library (spec : `SPECIFICATION.md`).


╔══════════════════════════════════════════════════════════════╗
║  GOLDEN RULE — THE GRID S'ALIGNE ON THE NOT MIN OF PADS    ║
║                                                              ║
║  grid_routage = diviseur of the grid of pads               ║
║                 AND ≤ pitch_min(components) / 2                 ║
║  pitch = distance center-to-center min between pads d'a       ║
║  same footprint.                                              ║
║                                                              ║
║  • rotations = multiples of 90° uniquement                   ║
║  • pads on the grid : NO-GO if hors grille (DRC error)      ║
║  • component au not incompatible → REPLACED, pads never     ║
║    modified (fixed by the footprint)                           ║
║  • on not change NEVER the grid to the main                    ║
╚══════════════════════════════════════════════════════════════╝

## 0. GOLDEN RULE — Grille = not minimum components

> **The grid of routing s'aligne on the not (pitch) minimum of pads components
> of the board : `grid_mm <= pitch_min / 2` (idéalement a diviseur commun of all the
> not). The rotations sont of multiples of 90° uniquement, so pads tombent
> exactement on the grid (checked by the check DRC `pad_grid_alignment`).
>
> **FORMULE IN GROS : `grid = PGCD(pitches_pads, clearance_mm, trace_width_mm)`**
> Diviseur commun of all. The grid doit rendre **clearance and width of trace
> integers in pixels**, otherwise the halo of pads is arrondi and the DRC geometric
> exacte (pad↔trace) trouve of near-miss < clearance. On not divise by 2 that IF
> NECESSARY (it remains a multiple). Ex. usb_arm : PGCD(0.1524, 0.254) = 0.0254 mm
> (clearance = 6 px, trace = 10 px). Cap : if the grid COMPUTED exceeds
> ~64 M of cellules, on the double (multiple).**
>
> Consequence : a component whose the not n'is not a multiple of the grid commune
> is **replaced by a package au not compatible** (on not réduit never pads :
> ils sont fixed by the footprint). Not never router to a grille more fine that
> necessary : the window A* is allocated to this grille for all the layers.

## 1. Analyse d'a component (mandatory before of l'utiliser)

1. **Each pin doit to be analyzed** : lister all the IO, leur type, and leur
   connection prévue in the schematic. **No pin not doit rester no connected**,
   except if c'is explicit (IO declared `NC` in the classe of component, or option of
   circuit documented — ex. pad exposed soldered au GND, pin "no connect" of fabricant).
2. **Lire the datasheet** of component (references fabricants `mpns`) : check
   l'power supply (voltage min/max, rails multiples), the niveaux logiques, the
   capacitors recommandés, the resistances of terminaison/pull-up/pull-down
   obligatoires (ex. 5,1 kΩ Rd on CC d'a USB-C sink).
3. **Consulter the circuit of the board d'évaluation** (eval board) of fabricant for
   validate the schematic d'application (decoupling, ESD, filtering).
4. **Proposer the datasheet** retenue (fabricant + reference exacte) in the classe of
   component (field `mpns`, several references possibles).
5. **If the component a of options of circuit** (package, pad exposed, config by
   straps, variantes of voltage...), **demander to l'user** before of figer the choice.

## 2. Préconisations of good sens electronic

- **Power supply** : each rail declared by `set_power(voltage, plan=..., current_limit=...)` ;
  check the bilan of consommation (`display_power()`) against the limits ; a 0 Ω mounted
  is a fil for the DRC, a 0 Ω no mounted (`mounted=False`) is ignored of DRC.
- **Voltages admissibles** : `vrating` of capacitors > voltage max of net (DRC).

### 2.1 Decoupling of pins d'power supply (rules impératives)

1. **All pin d'power supply (`POWER`) receives its capacitor of decoupling dedicated**,
   typiquement **100 nF ceramic X5R/X7R**, placed au more near of the pin, between the pin
   and the GND — a capa **by pin d'alim**, not a seule for the component.
2. **Bulk by rail** : 4,7–10 µF by rail d'power supply, close of point d'injection.
3. **Pins of output of regulator interne** (ex. `V3V3OUT` of FT232) : the capacitor
   required by the datasheet is **mandatory** (ex. 100 nF on 3V3OUT) same if the pin
   n'alimente nothing d'other.
4. **Marge of voltage** : `vrating` of capacitor ≥ 1,5–2× the voltage nominale of rail
   (the DRC check this point, §9 of the spec).
5. The capacitors of decoupling sont added by the function of classe
   `decoupling_alimentation(instance)` of each component — not not the oublier to the main.
6. Not never unknot a pin d'alim « parce qu'elle is close d'a other » : each
   pin POWER a its capa.
- **ESD** : TVS au more near of connector on all row allant towards l'external
  (USB D+/D-, UART, etc.).
- **Niveaux logiques** : check VOH/VIH between stages (ex. 3,3 V towards input 5 V
  HUB75 no garanti → translateur of level 74AHCT).
- **Signaux externes** : resistance serial on the outputs towards connector if need.
- **Ground** : ground plane unique, return of ground court for the signaux rapides.
- **Connectors** : blindage/ground connected au GND ; pull-down CC for USB-C sink.
- **BOM** : renseigner `mpns` (1..n references fabricants checked in stock at
  Farnell/Mouser/Octopart/FindChIP) ; marquer `mounted=False` components no peuplés.
- **Netlist** : generate in KiCad legacy (`kicad`) or S-expression (`sexpr`, `.kicad_net`) ;
  run the DRC before export (conflits of outputs, voltages, plans, overcurrent,
  pins no connected = error except `NC` explicit).

## 3. Organisation of deposit

- `SPECIFICATION.md` : spec vivante (model, DRC, formats, exemples).
- `RFC_LANGUAGE.md` : **RFC-0001 of langage Python of design of boards** —
  document of reference to donner to all user of the library (humain ou
  agent IA) : layers schematic/board, objects vs chains, placement, routing, DRC,
  masque/silkscreen/logo, exports and livraison EMS, example complet, checklist.
- `examples/userlib/` : Libraries user (components + mapping), never
  in the library delivered.
- `examples/*.py` : scripts of design, style DSL light (`R1.pin1 = C1.pin2`,
  `set_power`, `new_schematic` implicite).

## 4. RULE of work of session (to suivre systematically)

Before ALL évolution/feature of code, suivre impérativement :

1. **Présenter the plan d'abord** (quoi, API proposée, files touched, tests prévus) and
   **wait the validation of l'user** before d'write of code ;
2. **Specification d'abord** : mettre to jour `SPECIFICATION_BOARD.md` (ou `SPECIFICATION.md`)
   in the same livraison that the code, **and** `RFC_LANGUAGE.md` (RFC-0001) as soon as qu'a
   API of langage change (nouvelle function, option, behavior) ;
3. **Tests unitaires + e2e maintenus** : each feature a of tests unitaires and, when
   c'is a scenario required, a e2e jusqu'aux livrables re-parsed (`tests/test_e2e.py`) ;
4. **Cadrage légal** : for the normes (IPC…), formuler « conforme aux rules usuelles
   inspired of l'IPC-xxxx » — never of logo/marque ni of certification claimed,
   never of reproduction verbatim of tables copyrightées ;
5. Livraison by branch `vibe/<slug>-<suffix>` + PR draft, merge after validation ;
6. **Debug : not NEVER relancer N times the same routing with of filters different**
   (grep/tail in pipe). A seule execution -> output écrite in a FILE
   (ex. `/tmp/dbg_run.txt`), then on parse/filter this file to intent
   (jq/python on the JSON of violations). Objective : DRC = 0 in output of routing.
7. **No commande exécutée not exceeds 60 s, never** : ni `sleep` d'wait, ni run
   of routing no borné. All call of routing is capped to 60 s (`TIME_BUDGET_CAP_MS`,
   `pcbc/board/router.py`) — the duration not solves not the problems of design ;
   if a call bute on the 60 s, on investigue the SOURCE (obstacle, ordre of
   routing, escape manquant), not the budget. The runs longs vont in back-plan
   with output towards a file, and on not fait that of lectures instantanées then.
