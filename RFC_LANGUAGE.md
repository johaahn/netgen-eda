# RFC-0001 — Langage Python of design of boards PCB (PCBC)

- **Status** : experimental, versioned with the library (`pcbc`).
- **Objective** : define the langage declarative Python permettant of Describe a
  schematic, of place and router a board, of check (DRC/IPC) and of livrer
  (Gerber, IPC-2581, package EMS) — utilisable also well by a
  humain that by a agent IA. Document of reference to give to all user
  of the library.
- **Out perimeter** : routing manuel in a GUI, simulation SPICE.

## 1. Principes general

1. **Units** : millimeters (`mm`), amperes (`A`), volts (`V`), ohms. Axe Y towards
   the haut, origin in bas to gauche of the board.
2. **Objects, not of chains** Side board : on manipule of objects `Net`,
   `Component`, `PinRef` ; the board solves the noms (`resolve_net`, `resolve_ref`).
   The attributes DRC itself posent on the objects : `net.current_a = 2.0`,
   `net.voltage_v = 12.0`, `comp.max_current_a = 1.0`, `comp.silk_text = "R1 10k"`.
3. **Deux layers** : a **schematic** (`Schematic`) then a **board**
   (`BoardProject`). All action is **undoable** (historique JSON).
4. **Check before of livrer** : `check()` (DRC) then exports. The errors DRC
   bloquent the export Gerber.

## 2. Layer schematic

```python
from pcbc import new_schematic
from userlib.parts import Resistor0603_10k   # Library user

sch = new_schematic("demo")
R1 = Resistor0603_10k(value="10k")        # component = class with IO typed
sig = sch.net("SIG")                        # objects Net
vcc = sch.net("VCC")
R1.pin1 = sig                               # connection pin = net (or pin of a other comp)
R1.pin2 = vcc
```

- Components declared by class (IO, `mpns`, `vrating`, `decoupling_alimentation`).
- Power supply : `set_power(voltage, plan=..., current_limit=...)` ; bilan via
  `display_power()` / `power_analysis()`.
- `mounted=False` = component no populated (ignored of DRC, present in the BOM).
- Netlists : `netlist("kicad" | "sexpr")`, `write_netlist(path, format)`,
  `bom()` / `write_bom(path)`.

## 3. Layer board : outline, stackup, placement

```python
from pcbc.board.project import BoardProject

p = BoardProject(sch, width_mm=80, height_mm=60, layers=4,
                 mask_swell_mm=0.1, paste_shrink_pct=0.0,
                 ambient_pressure_hpa=1013.25)
```

- **Outline exotique** : polygon + arcs (see `SPECIFICATION_BOARD.md` §5) ;
  **holes no metallized** (NPTH, ronds ouquelconques) and **cutouts**.
- **Stackups** : 2L/4L/6L/8L (`stackup=`), plans of ground/signal
  (`add_plane`, `plane_strategy("4L")`), suggestion of layers
  (`suggest_layers()`).
- **Placement** : `place(ref, x, y, rot=)`, `preplace`, `preplace_edge(t=0.5)`,
  `fix_component`, `auto_place()` (rotation arbitraire OBB/SAT, outline-aware).
- **Rules of placement `near`** : `p.near(ref_a, ref_b, max_mm=8.0)` — the placeur
  auto attire fortement the pair (poids 0.5) and the DRC checks the distance
  (violation `max_component_distance`) ; typiquement for paste a capa of
  decoupling to its LED / at pin of alim of its IC.
- **Footprints at the level of langage** :

```python
from pcbc.board import footprint
fp = (footprint(4, 2)
      .pad("1", net="SIG", x=-2, size_mm=1.0)
      .pad("2", net="GND", x=2, size_mm=1.0, mask=False))  # pad exposed
p.place("R1", 10, 10, footprint=fp)
```

- **Libraries KiCad-8 writables** : `ng.lib()` exporte footprints/symboles
  in `.kicad_mod` / `.kicad_sym` ouvrables in KiCad (§22).

## 4. Routing and rules electrical — 100 % objets (aucun nom en string)

Toutes les consignes se posent **sur les objets** (`Net`, `NetGroup`,
`DiffPair`, `NetClass`, `Component`) ; un string passé à l'API lève
`TypeError`. Le seul point d'entrée string est le lookup hiérarchique
`sch.find("STAGE1/VIN")`, qui retourne l'objet (pour surcharger une consigne
depuis le parent). Les noms en slashes ne sont dérivés que pour la netlist,
le debug et le Gerber.

```python
# consignes direct on the fil (objet Net)
vcc.width_mm = 0.5; vcc.clearance_mm = 0.3
vcc.current_a = 3.0; vcc.voltage_v = 12.0
sig.route_options(width_mm=0.25)     # idem, en une appel
sig.route()                          # route ce net (board courante)
sig.waive(Rule.CLEARANCE)             # waiver documenté (enum Rule)
hv.clearance_to(gnd, min_mm=3.0)    # règle custom entre deux objets

# groupe de nets = objet : membres par objets, consignes posées dessus
power = sch.group()                  # NetGroup (label optionnel, lookup/debug)
power.add(vbus, v3v3, gnd)            # objets Net
power.width_mm = 0.5; power.clearance_mm = 0.3
power.length_tolerance_mm = 0.5       # active le length-matching du groupe
power.route()                        # route tous les nets du groupe

# paire différentielle = objet
usb = sch.diff_pair(dp, dm)          # DiffPair
usb.impedance = 90.0; usb.gap_mm = 0.15; usb.tolerance_mm = 0.25
usb.route()                          # DP + DM + trombone

# classe de nets = objet
pwr = sch.net_class("PWR"); pwr.add(vbus); pwr.clearance_mm = 0.5
p.assign_net_class(vbus, pwr)       # ou pwr.add(vbus)

p.priority(clk, usb)                 # objets Net / DiffPair, routes d'abord
p.route_all()                        # découvre groupes/paires via sch (objets)
```

- **Précédence** (board/IPC < classe de nets < groupe/paire < consigne du net)
  applied by `class_rules` ; le routeur et le DRC lisent les mêmes règles.
- `net.current_a` / `net.voltage_v` on the object Net → DRC ampacity, isolation
  (clearance dependent of the voltage, interne vs externe, tenue dielectric
  between layers, pression ambiante globale `ambient_pressure_hpa`).

### 4.1 Feuilles hiérarchiques et marqueurs multi-fichiers

```python
with sch.sheet("STAGE1"):            # les nets créés dedans -> "STAGE1/..."
    vin = sch.net("VIN")
    stage = PowerStage(vin, ...)      # power_stage.py déclare SES consignes
```

Chaque fichier du design (racine + composants hiérarchiques) utilise les
mêmes marqueurs `@design` / `@placement` / `@routing` ; le runner les exécute
stage par stage, racine d'abord. Placement sur les objets Component :
`R1.place(10, 10)`, `C1.place(R1.x + 2, R1.y)`, `C1.near(R1, max_mm=2.0)`,
`U1.fix()` — coordonnées absolues, composables via `.x`/`.y`.

## 5. Masque, silkscreen, paste, logo

```python
p.add_silk_text("REV A", 2, 2, size=1.5)   # + add_silk_line / add_silk_rect
R1.silk_text = "R1 10k"                       # silkscreen component (sync auto)
p.add_mask_opening(30, 15, 35, 19)          # region without masque
p.add_mask_keepout(20, 15, 25, 19)           # keep-out masque (LPC)
p.add_paste_keepout(15, 5, 20, 8)            # region without paste
p.add_logo("logo.svg", 40, 30, width_mm=20) # logo SVG (under-set Inkscape)
```

- `pad(..., mask=False)` = pad exposed (ouverture +0,2 mm) ;
  `mask_opening_mm=` on a pad.
- DRC : `silk_on_pad` (warning, test polygon exact for the logos).

## 6. Check

```python
violations = p.check()          # DRC complet, Stored
p.drc_report(); p.errors()     # errors bloquantes
p.ipc_report()                 # Compliance rules usuelles inspired IPC
p.trace_report()               # audit trace by trace
```

Formulation legal : « conforme at rules usuelles inspired of the IPC-xxxx » —
never of revendication of certification IPC.

## 7. Export and livraison

```python
p.gerber("gerber/")            # RS-274X all layers (Cu, Mask, Paste, Silk, Edge, Drill)
p.ipc2581("board.xml")        # IPC-2581
p.fab("fab/")                  # package EMS complet : Gerbers + drill.drl + pnp.csv
                               # + bom.csv + board.xml + board.kicad_pcb + README.txt
```

## 8. Example complet minimal

```python
from pcbc import new_schematic
from pcbc.board.project import BoardProject
from userlib.parts import Resistor0603_10k

sch = new_schematic("demo")
R1 = Resistor0603_10k(value="10k")
sig, gnd = sch.net("SIG"), sch.net("GND")
R1.pin1, R1.pin2 = sig, gnd

p = BoardProject(sch, width_mm=40, height_mm=20)
p.place("R1", 10, 10, footprint={"w_mm": 4, "h_mm": 2, "pads": [
    {"net": "SIG", "x": -2, "y": 0, "size_mm": 1.0},
    {"net": "GND", "x": 2, "y": 0, "size_mm": 1.0}]})
p.route_all()
p.check()
p.fab("fab/")
```

## 9. Checklist of Compliance of a script user

1. All the pins connected (or `NC` explicit) ; `mpns` filled in.
2. Alim declared (`set_power`), decoupling by pin POWER, `vrating` > voltage.
3. Attributes DRC on the objects (`current_a`, `voltage_v`...), not of chains.
4. `check()` without error before all export.
5. Livraison via `fab()` (package EMS complet) or exports targeted.

See `SPECIFICATION_BOARD.md` for the detail by feature (§1–§32) and
`examples/` for of scripts complets.
