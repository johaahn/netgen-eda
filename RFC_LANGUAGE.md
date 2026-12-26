# RFC-0001 — Langage Python de conception de cartes PCB (NetGen-EDA)

- **Statut** : expérimental, versionné avec la librairie (`netgen_eda`).
- **Objectif** : définir le langage déclaratif Python permettant de décrire un
  schéma, de placer et router une carte, de vérifier (DRC/IPC) et de livrer
  (Gerber, IPC-2581, package EMS) — utilisable aussi bien par un
  humain que par un agent IA. Document de référence à donner à tout utilisateur
  de la librairie.
- **Hors périmètre** : routage manuel dans un GUI, simulation SPICE.

## 1. Principes généraux

1. **Unités** : millimètres (`mm`), ampères (`A`), volts (`V`), ohms. Axe Y vers
   le haut, origine en bas à gauche de la carte.
2. **Objets, pas de chaînes** côté carte : on manipule des objets `Net`,
   `Component`, `PinRef` ; la carte résout les noms (`resolve_net`, `resolve_ref`).
   Les attributs DRC se posent sur les objets : `net.current_a = 2.0`,
   `net.voltage_v = 12.0`, `comp.max_current_a = 1.0`, `comp.silk_text = "R1 10k"`.
3. **Deux couches** : un **schéma** (`Schematic`) puis un **board**
   (`BoardProject`). Toute action est **undoable** (historique JSON).
4. **Vérifier avant de livrer** : `check()` (DRC) puis exports. Les erreurs DRC
   bloquent l'export Gerber.

## 2. Couche schéma

```python
from netgen_eda import new_schematic
from userlib.parts import Resistor0603_10k   # bibliothèque utilisateur

sch = new_schematic("demo")
R1 = Resistor0603_10k(value="10k")        # composant = classe avec IO typées
sig = sch.net("SIG")                        # objets Net
vcc = sch.net("VCC")
R1.pin1 = sig                               # connexion pin = net (ou pin d'un autre comp)
R1.pin2 = vcc
```

- Composants déclarés par classe (IO, `mpns`, `vrating`, `decoupling_alimentation`).
- Alimentation : `set_power(voltage, plan=..., current_limit=...)` ; bilan via
  `display_power()` / `power_analysis()`.
- `mounted=False` = composant non peuplé (ignoré du DRC, présent dans la BOM).
- Netlists : `netlist("kicad" | "sexpr")`, `write_netlist(path, format)`,
  `bom()` / `write_bom(path)`.

## 3. Couche board : contour, stackup, placement

```python
from netgen_eda.board.project import BoardProject

p = BoardProject(sch, width_mm=80, height_mm=60, layers=4,
                 mask_swell_mm=0.1, paste_shrink_pct=0.0,
                 ambient_pressure_hpa=1013.25)
```

- **Contour exotique** : polygone + arcs (voir `SPECIFICATION_BOARD.md` §5) ;
  **trous non métallisés** (NPTH, ronds ouquelconques) et **cutouts**.
- **Stackups** : 2L/4L/6L/8L (`stackup=`), plans de masse/signal
  (`add_plane`, `plane_strategy("4L")`), suggestion de couches
  (`suggest_layers()`).
- **Placement** : `place(ref, x, y, rot=)`, `preplace`, `preplace_edge(t=0.5)`,
  `fix_component`, `auto_place()` (rotation arbitraire OBB/SAT, contour-aware).
- **Règles de placement `near`** : `p.near(ref_a, ref_b, max_mm=8.0)` — le placeur
  auto attire fortement la paire (poids 0.5) et le DRC vérifie la distance
  (violation `max_component_distance`) ; typiquement pour coller une capa de
  découplage à sa LED / au pin d'alim de son IC.
- **Empreintes au niveau langage** :

```python
from netgen_eda.board import footprint
fp = (footprint(4, 2)
      .pad("1", net="SIG", x=-2, size_mm=1.0)
      .pad("2", net="GND", x=2, size_mm=1.0, mask=False))  # pad exposé
p.place("R1", 10, 10, footprint=fp)
```

- **Bibliothèques KiCad-8 writables** : `ng.lib()` exporte empreintes/symboles
  en `.kicad_mod` / `.kicad_sym` ouvrables dans KiCad (§22).

## 4. Routage et règles électriques

```python
p.route("SIG")                 # ou route_all(), route_diff_pair(...)
p.diff_pair("USB", usb_p, usb_m, gap_mm=0.15, width_mm=0.2)
p.net_options("VCC", current_a=3.0, voltage_v=12.0)   # ou attributs sur l'objet net
p.add_length_group("BUS", [n1, n2, n3], tolerance_mm=0.5)
p.add_impedance_rule("USB", z0_ohm=90, net_pattern="USB*")
p.add_custom_rule("HV", "clearance", 3.0, net_a="HV", net_b="GND")
p.waive("clearance", net="SIG")                    # waiver documenté
```

- `net.current_a` / `net.voltage_v` sur l'objet Net → DRC ampacité, isolation
  (clearance dépendant de la tension, interne vs externe, tenue diélectrique
  entre couches, pression ambiante globale `ambient_pressure_hpa`).

## 5. Masque, sérigraphie, pâte, logo

```python
p.add_silk_text("REV A", 2, 2, size=1.5)   # + add_silk_line / add_silk_rect
R1.silk_text = "R1 10k"                       # sérigraphie composant (sync auto)
p.add_mask_opening(30, 15, 35, 19)          # région sans masque
p.add_mask_keepout(20, 15, 25, 19)           # keep-out masque (LPC)
p.add_paste_keepout(15, 5, 20, 8)            # région sans pâte
p.add_logo("logo.svg", 40, 30, width_mm=20) # logo SVG (sous-ensemble Inkscape)
```

- `pad(..., mask=False)` = pad exposé (ouverture +0,2 mm) ;
  `mask_opening_mm=` sur un pad.
- DRC : `silk_on_pad` (warning, test polygone exact pour les logos).

## 6. Vérification

```python
violations = p.check()          # DRC complet, stocké
p.drc_report(); p.errors()     # erreurs bloquantes
p.ipc_report()                 # conformité règles usuelles inspirées IPC
p.trace_report()               # audit piste par piste
```

Formulation légale : « conforme aux règles usuelles inspirées de l'IPC-xxxx » —
jamais de revendication de certification IPC.

## 7. Export et livraison

```python
p.gerber("gerber/")            # RS-274X toutes couches (Cu, Mask, Paste, Silk, Edge, Drill)
p.ipc2581("board.xml")        # IPC-2581
p.fab("fab/")                  # package EMS complet : Gerbers + drill.drl + pnp.csv
                               # + bom.csv + board.xml + board.kicad_pcb + README.txt
```

## 8. Exemple complet minimal

```python
from netgen_eda import new_schematic
from netgen_eda.board.project import BoardProject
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

## 9. Checklist de conformité d'un script utilisateur

1. Toutes les broches connectées (ou `NC` explicite) ; `mpns` renseignés.
2. Alim déclarée (`set_power`), découplage par pin POWER, `vrating` > tension.
3. Attributs DRC sur les objets (`current_a`, `voltage_v`...), pas de chaînes.
4. `check()` sans erreur avant tout export.
5. Livraison via `fab()` (package EMS complet) ou exports ciblés.

Voir `SPECIFICATION_BOARD.md` pour le détail par feature (§1–§32) et
`examples/` pour des scripts complets.
