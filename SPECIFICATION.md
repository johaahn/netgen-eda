# PCBC — Architecture specification

Programmatic generation of electronic schematics and netlists in Python.

## 1. Objectives

- Describe each component as a **Python object** organized in **inheritance chains**.
- Each component has a **list of IOs** (name + type: `passive`, `input`, `output`, more `power supply`/`ground`).
- **Class methods** (e.g. `decouplage_alimentation(**power_nets)`) automatically add
  associated components (decoupling capacitors, etc.) connected to the nets passed as keywords.
- **Wires are `Net` objects** able to connect several components (2..n pins).
- When the script runs, a **netlist** is generated, printable to the screen or writable to a file.
- **Strict separation** into three layers: core, component library, mapping + user script.

## 2. Component inheritance chain

Example for a resistor:

```
Component                          (class abstraite of base)
└── PassiveComponent               (component passif to 2 pins)
    └── Resistor                   (resistance generic, value in attribute)
        └── Resistor0603           (mapping footprint : footprint 0603)
            └── Resistor0603_1k_1p  (reference fabricant : MPN, value 1 kΩ, 1 %)
```

Rules :

- Each level not ajoute that this which the characterizes (value by default, footprint, MPN...).
- The reference fabricant (dernier level) is instanciable ; the niveaux intermediate peuvent
  stay abstraits.
- The **designator** (R1, C12...) not is not in the Chain : he is attributed to the instanciation
  by the `Schematic` (compteur by prefix of class).

## 3. Model of data (core)

### 3.1 `IOType` (enumeration)

| Value      | Role                                             |
|-------------|--------------------------------------------------|
| `PASSIVE`   | Pin passive (R, C, L...)                     |
| `INPUT`     | Input                                           |
| `OUTPUT`    | Output                                           |
| `POWER`     | Input of power supply                            |
| `GROUND`    | Ground                                            |
| `NC`        | No connected                                    |

### 3.2 `IO`

- `name: str` — nom of the pin (ex. `pin1`, `signal`, `VCC`, `GPIO1`).
- `type: IOType`
- `number: str | None` — number of pad physique (optionnel, informed by the mapping).
- `set_power(voltage, plan="hand", current_limit=None)` — declares the pin like **source
  of power supply** : type `POWER`, `voltage` in volts (ex. `5.0`, `0.0` for ground),
  `plan` = nom of plan of power supply (see DRC §9), `current_limit` = max current of the
  source in my (ex. 500 for USB 2.0, 3000 for USB-C PD). Example :
  `J3.pin1.set_power(5.0, plan="usb", current_limit=3000)`, `J3.pin2.set_power(0.0)`.
  The voltage of net connected is inferred of these pins.

### 3.3 `Net`

A fil = a object `Net` named, connecting several pins.

- `name: str` (ex. `VDD_3V3`, `SPI1_MOSI`)
- `pins: list[tuple[Component, IO]]`
- `connect(component, io)` — ajoute a pin at net (raises an error if the type of IO
  is incompatible, ex. deux `OUTPUT` on the same net).
- A `Net` peut to be **global** (shared between several leafs) or local at `Schematic`.

### 3.4 `Component`

- `ios: list[IO]` — declared at the level of of the class, exposed like **attributes of pins**
  (ex. `R1.pin1`, `U1.VDD`) : the pin itself manipule directement, without happen by its nom in Chain.
- `value: str | None`, `tol: str | None` (tolerance, ex. `"1%"`, `"10%"`),
  `vrating: str | None` (voltage admissible, ex. `"50V"`, typiquement for the capacitors),
  `footprint: str | None`
- `mpns: list[str]` — **references fabricants** (a or several, ex.
  `["ERA3AHD103V", "RC0603FR-0710KL"]`) ; used by the BOM (§3.6.2).
- `mounted: bool = True` — `mounted=False` declares a component **no mounted (NC / DNP)** :
  he remains in the netlist (marked `NC`) goal is **exclu of all the checks DRC** (§9).
- `current_ma: float | None` — consommation **typique** (my) drawn on its alim `VCC`.
- `current_ma_max: float | None` — consommation **pire case** (my), used by the DRC (§9)
  and the analyse of puissance (§3.6).
- `designator: str` — attributed by the `Schematic` (ex. `R1`).

### 3.4.1 Connection by assignation of pin (syntaxe light)

```python
R1.pin1 = C1.pin2        # the deux pins rejoignent the same Net (created or merged auto)
C1.pin2 = "GND"          # pin connected at net named "GND" (created if absent)
```

- Assigner a **pin** to a other pin : the deux are placed on the same `Net` ;
  if the a of deux was already on a net, the deux nets are **merged** (union transitive).
- Assigner a **Chain** : the pin rejoins the net portant this nom ; deux pins assigned
  to the same Chain partagent the same net.
- The check of types applies to the merge : merge deux nets contenant each a
  pin `OUTPUT` is an error.

### 3.5 Functions of class of ajout of components

Example : `decoupling_alimentation` declared on the classes of circuits integrated
(ex. `MCU`, `Regulator`) :

```python
MCU.decoupling_alimentation(u1)
# Creates C1, C2... and done :  C1.pin1 = u1.VCC ; C1.pin2 = u1.VSS
```

Principe : the function of class instancie components of decoupling and the connecte
**between the pins of power supply of the instance** (`VCC`/`VSS`) by assignation of pins.
THE power supply she-same arrive by a pin `set_power(...)` (ex. `u1.VCC = J3.pin1`
with `J3.pin1.set_power(3.3)`).

### 3.6 `Schematic` — contexte current

The schematic not is **not a object that the on passe partout** : he remains in the **contexte current**.

- `new_schematic(name)` — Creates a schematic and the active like contexte current
  (a schematic anonyme by default existe as soon as the import). The voltages of power supply not itself
  declare not here goal on the pins via `IO.set_power(...)` (§3.2).
- All component instantiated saves **automatically** in the schematic current to its
  creation (`Component.__init__` calls `current_schematic().add(self)`) and receives its
  designator (compteur by prefix of class : `R1`, `C1`, `J1`...).
- `current_schematic()` — access at schematic actif (utile for several schematics :
  `new_schematic("carte2")` bascule the contexte ; a `with Schematic("...") as sch:`
  permet also a contexte nested).
- `display(format=None)` — prints the netlist of schematic current on stdout.
- `write_netlist(path, format=None)` — Written the netlist of schematic current in a file.
- `netlist(format=None) -> str` — generates the netlist of schematic current (see §5).
- `power_analysis() -> dict` — bilan of consommation by plan of power supply :
  for each plan, somme of `current_ma` / `current_ma_max` components powered,
  compared at `current_limit` of the source `set_power` (see §3.6.1).
- `display_power()` — prints this bilan on stdout.
- `bom() -> list[dict]` — **nomenclature (BOM)** : regroupe components mounted by
  (class, value, tol, vrating, footprint, mpns) with quantity and designators.
- `display_bom()` — prints the BOM on stdout (format CSV) :
  `qty;designators;value;tol;vrating;footprint;mpns`.
- `write_bom(path)` — Written the BOM in a file : **`.csv`** (CSV semicolon) or
  **`.xlsx`** (Excel, writer XLSX interne without dependency externe), according to the extension.
- `format` : `"kicad"` (legacy `$PACKAGES/$NETS`, KiCad ≤ 5) or `"sexpr"` (S-expression
  `(export ...)`, KiCad ≥ 6). If `None`, the format is inferred of the extension :
  `.kicad_net` → `"sexpr"`, otherwise `"kicad"`.

## 4. Architecture : library core + Libraries user

The library delivered not contient **that the core and components generic**.
The mapping (footprints, references fabricant, connectors specific) is a
**Library of the user**, externe to the library. Several Libraries
user peuvent coexister and to be loaded in the same schematic.

```
pcbc/                     # LIBRARY DELIVERED (installable)
├── core/
│   ├── io.py                   #   IOType, IO
│   ├── net.py                  #   Net
│   ├── component.py            #   Component (base, IOS, connect, net_of)
│   ├── schematic.py            #   Schematic (add, net, netlist, display, write_netlist)
│   └── library.py              #   register_library(path) : charge a Library user
└── components/                 #   components generic delivered (inherits of core)
    ├── passives.py             #   PassiveComponent, Resistor, Capacitor, Inductor...
    └── ics.py                  #   MCU, Regulator... + functions of class (decoupling_alimentation)

Signatures of classes of base passives (the keywords `tol` and `footprint` are accepted
by all the classes, surchargeables to the instanciation or fixed in the under-class) :

```python
class Resistor(PassiveComponent):
    def __init__(self, value=None, tol="5%", footprint=None, mounted=True, **kw): ...

class Capacitor(PassiveComponent):
    def __init__(self, value=None, tol="10%", vrating=None, footprint=None, mounted=True, **kw): ...

# Side Library user : footprint fixed in the under-class, tol/vrating surchargeables
Resistor0603(value="10k", tol="1%")                       # footprint inherited of Resistor0603
Capacitor0603(value="100n", vrating="50V", tol="10%")     # idem
Resistor(value="10k", tol="1%", footprint="R_0805_2012Metric")  # footprint ponctuel, other package
```

Libraries user (ex. in examples/, on PYTHONPATH or recorded) :
userlib/
├── connectors.py               #   BNC, Jack, bornier... (defined by the user)
└── parts.py                    #   Resistor0603_10k, Capacitor0603_100n... (mapping footprint + MPN)

examples/
└── rc_filter_bnc.py            #   SCRIPT USER : filter RC to 2 BNC (see §8)
```

### 4.1 Chargement of several Libraries user

```python
from pcbc.core.library import register_library

register_library("userlib")            # Library by default of the user
register_library("userlib_haute_tension")  # a second Library ; in case of conflit
                                          # of nom of class, the last saved prime
```

Dependencies unidirectionnelles : `components` → `core` ; the Libraries user
→ `pcbc`. The script user imports the core and saves its Libraries,
he not modifie never the code delivered.

## 5. Formats of netlist (KiCad, legacy + S-expression)

Deux formats are supported, chosen via `format=` or the extension of file
(`.kicad_net` → `"sexpr"`, otherwise `"kicad"`).

### 5.1 `"kicad"` — format legacy (KiCad ≤ 5, `.net`)

```
$PACKAGES
'<lib>:<component>' ! '<footprint or MPN>' ; <designator>
...

$NETS
'/<nom of net>' ; <designator>.<number of pin>  <designator>.<number of pin> ...
...
$END
```

### 5.2 `"sexpr"` — S-expression (KiCad ≥ 6, `.kicad_net`)

```
(export (version "D")
  (components
    (comp (ref J1)
      (value "BNC input")
      (footprint "userlib:BNC_Amphenol_031-0107")
      (libsource (lib "userlib") (part "BNC"))
    )
    ...
  )
  (nets
    (net (code "1") (name "/IN")
      (node (ref "J1") (pin "1"))
      (node (ref "R1") (pin "1"))
    )
    ...
  )
)
```

### 5.3 Rules communes of mapping

- component → `(comp (ref ...))` / row `$PACKAGES` : class in `lib:part` / `libsource`,
  footprint (or MPN) in `footprint` / between `!` ; `value`, `tol`, `vrating` in attributes.
  A component no mounted (`mounted=False`) is marked `# NC` (legacy) or
  `(property "DNP" "yes")` (sexpr).
- net → `(net (code ...) (name "/NOM"))` / `'​/NOM'` ; pins in `<designator>.<number>`
  (`(node (ref ...) (pin ...))`), number of pad of the IO, otherwise nom of the pin.
- nets anonymes (pin-to-pin without nom) : `/N$1`, `/N$2`... in the deux formats.
- nets orphelins (a seule pin) : listed normalement.

Example legacy (filter RC, §7) :

```
$PACKAGES
'userlib:BNC' ! 'BNC_Amphenol_031-0107' ; J1
'userlib:BNC' ! 'BNC_Amphenol_031-0107' ; J2
'userlib:Resistor0603_10k' ! 'R_0603_1608Metric' ; R1
'userlib:Capacitor0603_100n' ! 'C_0603_1608Metric' ; C1

$NETS
'/IN' ; J1.1  R1.1
'/OUT' ; J2.1  R1.2  C1.1
'/GND' ; J1.2  J2.2  C1.2
$END
```

Example sexpr equivalent (extrait) :

```
(export (version "D")
  (components
    (comp (ref "J1") (value "BNC input") (footprint "userlib:BNC_Amphenol_031-0107"))
    (comp (ref "R1") (value "10k") (footprint "userlib:R_0603_1608Metric"))
  )
  (nets
    (net (code "1") (name "/IN") (node (ref "J1") (pin "1")) (node (ref "R1") (pin "1")))
    (net (code "2") (name "/OUT") (node (ref "J2") (pin "1")) (node (ref "R1") (pin "2")) (node (ref "C1") (pin "1")))
    (net (code "3") (name "/GND") (node (ref "J1") (pin "2")) (node (ref "J2") (pin "2")) (node (ref "C1") (pin "2")))
  )
)
```

## 6. Example of script user

```python
from pcbc import display, new_schematic, write_netlist
from pcbc.components.ics import MCU_STM32F103
from userlib.connectors import Alim2P
from userlib.parts import Resistor0603_1k

new_schematic("alim_3v3")

J3 = Alim2P()
J3.pin1.set_power(3.3)
J3.pin2.set_power(0.0)

u1 = MCU_STM32F103()
MCU_STM32F103.decoupling_alimentation(u1)
u1.VCC = J3.pin1
u1.VSS = J3.pin2

r1 = Resistor0603_1k()
r1.pin1 = "SW"
r1.pin2 = "LED"

display()                       # prints the netlist of schematic current
write_netlist("alim_3v3.net")  # Written the netlist in a file
```

## 7. Example : filter RC to 2 connectors BNC

Schematic : `BNC input (J1) → R1 → node OUT → C1 → GND`, `BNC output (J2)` on the node OUT,
the blindages of deux BNC on GND.

Library user (`examples/userlib/`) :

- `connectors.py` : class `BNC(Component)` with the IO `signal` and `shield`.
  The type of `signal` depends of Role : `OUTPUT` for a input, `INPUT` for a output.
- `parts.py` : `Resistor0603_10k` and `Capacitor0603_100n`, inheriting respectivement of
  `Resistor0603` / `Capacitor0603` (footprint 0603) with MPN fabricant.

Script (`examples/rc_filter_bnc.py`) :

```python
from pcbc import display, new_schematic, write_netlist
from userlib.connectors import BNC
from userlib.parts import Resistor0603_10k, Capacitor0603_100n

new_schematic("rc_filter_bnc")

J1 = BNC(role="input")
J2 = BNC(role="output")
R1 = Resistor0603_10k(value="10k")
C1 = Capacitor0603_100n(value="100n")

J1.signal = R1.pin1
R1.pin2 = J2.signal
C1.pin1 = R1.pin2
C1.pin2 = "GND"
J1.shield = "GND"
J2.shield = "GND"

display()
write_netlist("rc_filter_bnc.net")
```

`C1.pin1 = R1.pin2` rejoins automatically the net already trained by `R1.pin2 = J2.signal`
(merge transitive nets). Netlist generated : format KiCad, see §5.

Netlist generated :

```
$PACKAGES
'userlib:BNC' ! 'BNC_Amphenol_031-0107' ; J1
'userlib:BNC' ! 'BNC_Amphenol_031-0107' ; J2
'userlib:Resistor0603_10k' ! 'R_0603_1608Metric' ; R1
'userlib:Capacitor0603_100n' ! 'C_0603_1608Metric' ; C1

$NETS
'/IN' ; J1.1  R1.1
'/OUT' ; J2.1  R1.2  C1.1
'/GND' ; J1.2  J2.2  C1.2
$END
```

## 8. Example : filter actif passe-bande to ADA4004-2

Deux stages successifs on the double AOP ADA4004-2 (SOIC-8) : **passe-haut** (U1A in suiveur :
C1 serial, R1 towards GND) then **passe-bas** (U1B in suiveur : R2 serial, C2 towards GND).
Bandes : fc haut ≈ 1/(2π·R1·C1) = 159 Hz, fc bas ≈ 1/(2π·R2·C2) = 10,6 kHz.

- `userlib/ics.py` : `ADA4004_2(Component)` with the pins `IN1P/IN1M/OUT1`, `IN2P/IN2M/OUT2`,
  `VCC`, `VSS`, and the function of class `decoupling_alimentation(u1)` which pose a
  100 nF/50 V (0603, ±10 %) and a 10 µF/25 V (0805, ±20 %) between `u1.VCC` and `u1.VSS`.
- `userlib/connectors.py` : `Alim2P`, connector of alim 2 pins (`pin1`, `pin2`).
- Power supply declared on the connector : `J3.pin1.set_power(5.0, plan="hand")`,
  `J3.pin2.set_power(0.0)` (GND), then `U1.VCC = J3.pin1`, `U1.VSS = J3.pin2`.
- Tolerances and voltages admissibles passed to the instanciation :
  `Resistor0603(value="10k", tol="1%")`, `Capacitor0603(value="100n", tol="10%", vrating="50V")`.

Script (`examples/filtre_actif_ada4004.py`) :

```python
from pcbc import display, new_schematic, write_netlist
from userlib.connectors import Alim2P, BNC
from userlib.ics import ADA4004_2
from userlib.parts import Capacitor0603, Resistor0603

new_schematic("filtre_actif_ada4004")

J1 = BNC(role="input")
J2 = BNC(role="output")
J3 = Alim2P()
J3.pin1.set_power(5.0, plan="hand")
J3.pin2.set_power(0.0)

U1 = ADA4004_2()
ADA4004_2.decoupling_alimentation(U1)
U1.VCC = J3.pin1
U1.VSS = J3.pin2

R1 = Resistor0603(value="10k", tol="1%")
C1 = Capacitor0603(value="100n", tol="10%", vrating="50V")
R2 = Resistor0603(value="15k", tol="1%")
C2 = Capacitor0603(value="1n", tol="5%", vrating="50V")

J1.signal = C1.pin1
C1.pin2 = U1.IN1P
R1.pin1 = U1.IN1P
R1.pin2 = J3.pin2
U1.IN1M = U1.OUT1

R2.pin1 = U1.OUT1
R2.pin2 = U1.IN2P
C2.pin1 = U1.IN2P
C2.pin2 = J3.pin2
U1.IN2M = U1.OUT2

U1.OUT2 = J2.signal
J1.shield = J3.pin2
J2.shield = J3.pin2

display()
write_netlist("filtre_actif_ada4004.net")
```

## 9. Checks of consistency (DRC)

A check is executed **automatically** before each `display()` / `write_netlist()`
(deactivatable via `display(check=False)`). He raises a `DRCError` on the errors
and imprime of warnings.

The voltage of a net is inferred of pins `set_power(...)` which y are connected.

| Check | Level | RULE |
|---|---|---|
| Conflit of outputs | **error** | deux pins `OUTPUT` on the same `Net` |
| Voltages incompatibles | **error** | deux pins `set_power` of voltages different on the same `Net` |
| Plans of alim isolated | **warning** | a `Net` connects of pins power of `plan` different (ex. `hand` and `at`) ; nets connected by a **0 Ω mounted** are merged for this check (0 Ω = fil, §9.1) |
| Voltage admissible | **error** | a capacitor whose `vrating` < difference of potentiel between its deux nets (when the deux voltages are connues) |
| Pin no connected | **error** | all IO without net is an error, **except if the IO is declared `NC`** (no connected explicitly, ex. pin fabricant « no connect » or option of circuit validated) |
| Net orphelin | warning | net named to a seule pin |
| Component no mounted | info | all component `mounted=False` is listed `NC` and **exclu of DRC** |
| Overflow of current | **error** | somme of `current_ma_max` components of a plan > `current_limit` of the source `set_power` of this plan |

Example of output :

```
DRCError: conflit of outputs on the net OUT : U1.OUT1 and U2.OUT1
DRCError: voltages incompatibles on the net VCC : 5.0V (J3.pin1) and 3.3V (J4.pin1)
Warning: plans 'hand' and 'at' connected (fil nu, or 0Ω rise RB between VCC and VCC_AUX)
DRCError: C3 (vrating=16V) between VCC (5.0V) and VEE (-12.0V) : 17.0V > 16V
Warning: J2.shield no connected
```

### 9.1 Pont 0 Ω between plans of power supply, component NC

**RULE DRC : a resistance 0 Ω rise is processed like a fil.** For the DRC, its deux
nets are merged : if the pins power of part and of other are on of `plan`
different, the warning « plans connected » is emitted ; idem for the check of voltages.

```python
RB = Resistor0603(value="0", tol="0%")
RB.pin1 = J3.pin1   # plan "hand", 5.0V
RB.pin2 = J4.pin1   # plan "at", 5.0V
# DRC: warning, because RB (0 Ω rise) = fil → the plans 'hand' and 'at' are connected
```

**Exception : the component no mounted (NC).** With `mounted=False`, the 0 Ω is a
**alternative no populated** (ex. option of power supply) : he is ignored by the DRC,
nets remain distincts for the checks, and the netlist the marque `NC` :

```python
RB = Resistor0603(value="0", tol="0%", mounted=False)
RB.pin1 = J3.pin1   # plan "hand"
RB.pin2 = J4.pin1   # plan "at"
# DRC: no warning (RB no rise) ; netlist: RB ... NC
```

The netlist garde in the deux case the component explicit between the deux nets, with the
marker `NC` when he not is not mounted :

```
RB    Resistor0603   value=0   tol=0%   footprint=R_0603_1608Metric   NC
```

## 10. Example : STM32L0 pilotant 64 LEDs RGB individuelles 8×8 (USB-C, UART, conso)

Architecture : **USB-C** (VBUS 5 V, limit 3000 my PD) → **LDO 3,3 V**
(limit 200 my) → **STM32L053** (decoupled by `decoupling_alimentation`) ;
a seul plan of alim (plan by default) ;
the **64 LEDs RGB WS2812B** (grille 8×8) are powered in 5 V and **chained in
serpentine** (DIN→DOUT) on a seule GPIO (`PA0`) — not of multiplexage HUB75 ;
pilotage externe in **UART via the USB-C** : pont USB-UART **FTDI FT232** on D+/D-,
UART crossed towards USART2, **protection ESD** (TVS USBLC6-2SC6 on D+/D-). Alternative
native : the STM32L0 has a peripheral USB device (CDC).

Libraries user :

- `userlib/usb.py` : `USBC` — pins `VBUS`, `GND`, `CC`, `DP`, `DM`.
- `userlib/regulator.py` : `LDO_3V3` — pins `VIN`, `VOUT`, `GND` +
  `decoupling_alimentation(instance)` (condos of input/output).
- `userlib/mcu.py` : `STM32L053` (LQFP-48) — `VDD`, `VSS`, `NRST`, GPIO `PA0..PA11`,
  `PB0`, `PB1`, `PB2`, `PB10`, `USART2_TX` (PA2), `USART2_RX` (PA3),
  `current_ma=4`, `current_ma_max=10`.
- `userlib/leds.py` : `WS2812B` — LED RGB adressable, pins `DIN`, `DOUT`, `VDD`, `GND` ;
  `current_ma=5`, `current_ma_max=40` by LED (full blanc 60 my/LED × 64 = 3,84 A impossible
  on USB-C 5 V/3 A → **limitation logicielle of brightness**, of where 40 my declared max).
- `userlib/esd.py` : `TVS_2CH` (USBLC6-2SC6) — `IO1`, `IO2`, `GND`, placed on D+/D-.
- `userlib/usb_uart.py` : `FT232` (FTDI, analyse pin by pin according to AGENTS.md) — pont
  USB-UART, pins `USBDP`, `USBDM` (resistances serial and pull-up 1,5 kΩ internes, nothing
  to add), `TXD`, `RXD`, `VCC` = VBUS 5 V (config bus-powered), `VCCIO` = 3,3 V (level
  UART of MCU), `V3V3OUT` (regulator interne : **100 nF mandatory** towards GND, in
  `decoupling_alimentation`), `TEST` = GND, `GND`/`AGND`, the others pins declared
  `NC` (RESET with POR interne, EEPROM interne, CBUS, handshake, oscillateur interne).
- Each component has a field **`mpns`** (list of references fabricants), ex.
  `["ERA3AHD103V", "CRCW060310K0FKEI", "RC0603FR-0710KL"]` — Used by the BOM (§10.2).
- **USB-C sink** : pull-down `Rcc` 5,1 kΩ on `CC` towards GND (mandatory for a device sink).

Script (`examples/stm32_led_matrix.py`) :

```python
from pcbc import display, display_bom, display_power, new_schematic, write_netlist
from userlib.esd import TVS_2CH
from userlib.leds import WS2812B
from userlib.mcu import STM32L053
from userlib.parts import Capacitor0603, Resistor0603_5k1
from userlib.regulator import LDO_3V3
from userlib.usb import USBC
from userlib.usb_uart import FT232

new_schematic("stm32_led_matrix_8x8")

J1 = USBC()
J1.VBUS.set_power(5.0, current_limit=3000)
J1.GND.set_power(0.0)

Rcc = Resistor0603_5k1()
Rcc.pin1 = J1.CC
Rcc.pin2 = J1.GND

U2 = LDO_3V3()
LDO_3V3.decoupling_alimentation(U2)
U2.VIN = J1.VBUS
U2.GND = J1.GND
U2.VOUT.set_power(3.3, current_limit=200)

U1 = STM32L053()
STM32L053.decoupling_alimentation(U1)
U1.VDD = U2.VOUT
U1.VSS = J1.GND
U1.VDD2 = U2.VOUT
U1.VSS2 = J1.GND

U3 = FT232()
FT232.decoupling_alimentation(U3)
U3.VCC = J1.VBUS
U3.VCCIO = U2.VOUT
U3.GND = J1.GND

D3 = TVS_2CH()
J1.DP = U3.USBDP
J1.DM = U3.USBDM
J1.DP = D3.IO1
J1.DM = D3.IO2
D3.GND = J1.GND

U3.TXD = U1.USART2_RX
U3.RXD = U1.USART2_TX

LEDS = [WS2812B() for _ in range(64)]
LEDS[0].DIN = U1.PA0
for i in range(63):
    LEDS[i].DOUT = LEDS[i + 1].DIN
for LED in LEDS:
    LED.VDD = J1.VBUS
    LED.GND = J1.GND
    c = Capacitor0603(value="100n", tol="10%", vrating="16V")
    c.pin1 = LED.VDD
    c.pin2 = LED.GND

display_power()
display_bom()
display()
write_netlist("stm32_led_matrix_8x8.kicad_net", format="sexpr")
```

### 10.1 Analyse of consommation (`display_power()`)

```
Analyse of consommation — schematic 'stm32_led_matrix_8x8' (plan by default)
rail 5.0V, source J1.VBUS, limit 3000 my
  64x WS2812B        typ 320 my   max 2560 my  (brightness limited, full blanc 3,84 A impossible)
  U2 LDO_3V3 (crossing)  max ~10 my
  U3 FT232 (VCC)     typ 15 my    max 30 my
  total max ~2600 my / 3000 my  OK
rail 3.3V, source U2.VOUT, limit 200 my
  U1 STM32L053   typ 4 my    max 10 my
  total max 10 my / 200 my  OK
```

The DRC raises an error if the total `current_ma_max` of a plan exceeds the `current_limit`
of its source (§9).

### 10.2 BOM (`display_bom()` / `write_bom(path)`)

Components mounted grouped by reference, with quantities, designators and `mpns` (CSV) :

```
qty;designators;value;tol;vrating;footprint;mpns
1;J1;USB-C 16P;;;USB_C_Receptacle_GCT_USB4085;USB4085-GF-A | USB4105-GF-A | TYPE-C-31-M-12
1;U1;STM32L053C8T6;;;;LQFP-48_7x7mm_P0.8mm;STM32L053C8T6 | STM32L053C8T6TR
1;U2;LDO 3.3V 200mA;;;;SOT-23-5;XC6206P332MR-G | AP2112K-3.3 | LDL1117S33R
1;D3;TVS 2 canaux 5V;;;;SOT-23-6;USBLC6-2SC6 | USBLC6-2SC6Y | SP0502BAHTG
64;D1..D64;WS2812B RGB 5050;5mA typ / 40mA max;;;LED_WS2812B_PLCC4_5.0x5.0mm;WS2812B | IN-PI05FCH | APA102-2020
64;C6..C69;100n;10%;16V;C_0603_1608Metric;GRM188R61H104KA93D | CL10B104KB8NNNC
1;Rcc;5.1k;1%;;R_0603_1608Metric;ERA3AHD512V | CRCW06035K10FKEA
4;C1,C2,C4,C5;100n;10%;16V;C_0603_1608Metric;GRM188R61H104KA93D | CL10B104KB8NNNC
...
```

### 10.3 Check approvisionnement and usage

Availability observed (Farnell / Mouser / Octopart / FindChIP — to re-check at moment
of the commande, the stocks varient) :

| Reference | Status observed |
|---|---|
| STM32L053C8T6(_TR) | Farnell (dp/2444630), Mouser, Octopart — actif |
| USB4085-GF-A | Farnell (dp/2924867), Mouser — in stock |
| XC6206P332MR-G | Farnell ~2 900 in stock + 12 000 entrants, Mouser — **200 my max** (not 300) |
| USBLC6-2SC6 | Mouser EU ~170 000 « CAN dispatch immediately », FindChIP, Octopart |
| FT232RL / FT232RQ | Farnell, Mouser, Octopart — large stock, pont USB-UART standard |
| SP0503BAHTG (alt. TVS 3 canaux) | Mouser, Octopart |
| ERA3AHD103V | dispo ; alternates CRCW060310K0FKEI (Vishay), RC0603FR-0710KL (Yageo) |
| GRM188R61H104KA93D (100n/50V) | dispo Murata ; alternates CL10B104KB8NNNC, C0603C104K5RACTU |
| GRM21BR61E106KA12L (10µ/25V 0805) | dispo Murata |

Checks of usage (powers) :

- STM32L053 : VDD 1,8–3,6 V → 3,3 V of LDO OK ; 100 nF by rail + 4,7 µF bulk OK.
- XC6206 : VIN 1,8–6 V, dropout ~0,68 V → 5 V USB → 3,3 V OK ; **200 my max** therefore
  `current_limit=200` (MCU ≤ 10 my : OK).
- Capacitors : vrating 16 V on rails 5 V / 3,3 V OK (DRC §9) ; 10 µF/25 V on VBUS 5 V OK.
- USB-C sink : pull-down 5,1 kΩ (Rd) on CC — added (`Rcc`).
- **Note** : WS2812B in 5 V with MCU in 3,3 V — VIH(DIN) = 0,7×5 V = 3,5 V > 3,3 V,
  level no garanti : on a seule row DIN, a translateur 74AHCT125 (1 canal) suffit ;
  alternative : LEDs 3,3 V or alim 3,3 V of LEDs.

## 11. Constraints and evolutions planned

- A `Net` connecte at minimum 2 pins ; nets to 1 pin are nets named orphelins.
- Extensions possibles : bus, leafs hierarchical, export KiCad/EasyEDA, computation automatique of fc of a filter.

## 12. State of board, historique and DRC geometric (module `board`)

The module `pcbc.board` handles the **geometry of the board** (placement, routing)
in a file JSON independent of script of schematic (`BoardState`), replayable to
each execution for not resume that the stage current.

- `BoardState(path)` : charge/sauvegarde the state (`board`, `constraints`, `placement`,
  `routing`, `drc`, `checkpoints`, `history`).
- Constraints of start : `set_board(w, h, layers, ipc_class)`, `fix_component(ref, x, y, rot)`,
  `add_keep_out(...)`.
- Placement : `place / move / rotate / unplace` (ex. rotate a component of 90° for
  router on the deux layers) ; `rotate` exchange the bounding box to 90/270°.
- Routing : `route_net / add_segment / remove_segment / add_via / remove_via / remove_net`
  (for refaire a trace autrement) ; each segment a a `layer` (`top`/`bottom`).
- **Historique** : each mutation is logged with its inverse → `undo()`,
  `revert_to(seq)`, more `checkpoint(name)` / `restore(name)`.
- DRC geometric Deterministic : `run_drc(state)` checks outline of board,
  no-overlap + clearance components, zones interdites, width of trace,
  drill/pad of via and clearance between traces of nets different on the same layer,
  according to the **class IPC** (`IPC_CLASSES` : 1/2/3). Waivers explicites via
  `state.waive(rule, ref=..., net=...)`. The violations itself stockent with
  `state.record_violations(...)`.
- Role of LLM (orchestrateur externe, ex. MCP) : he **propose** of patchs JSON
  (placement/routing) ; the library **applies, journalise and checks** (DRC).

### 12.1 Orchestration LLM (LangChain, optionnel) and analyse of image

- `BoardAgent(state, llm=...)` : boucle **prompt LLM -> patch JSON -> `apply_patch`
  -> `run_drc`** until DRC clean by stage (`run_stage("placement"|"routing")`),
  with checkpoint automatique. The LLM is a simple callable `str -> str` ;
  `default_llm()` the construit via **LangChain** (`init_chat_model`, import lazy :
  `pip install langchain langchain-mistralai`), goal all other callable convient.
- `render_svg(state, path)` : rendu SVG pur stdlib (outline, keep-out, components,
  traces by layer, vias) for inspection visuelle.
- `BoardAgent.vision_check(image_path, question)` : **analyse of image** — envoie the
  rendu of the board to a model vision (`vision_llm(prompt, image_path)`) for a
  check crossed humain/LLM (ex. "traces well centered on pads ?"), after
  conversion SVG -> PNG if the model not accepte that of raster.

### 12.2 Continuity electrical (connectivity check)

- The `footprint` of a component placed peut contenir its pads :
  `"pads": [{"net": "VCC", "x": -1.5, "y": 0, "size_mm": 1.2}, ...]` (offsets relatifs
  at the center, pivoted according to `rot`).
- `run_drc(state, expected_nets=[...])` checks the **continuity** by union-find :
  pads ↔ segments (same layer, distance ≤ size pad/2 + width trace/2) ↔ vias
  (connectent the deux layers). All pad of a net doit to be in the same composante
  connexe → otherwise violation `net_connectivity` ; a net of `expected_nets` without
  segment → violation `net_routed`.

### 12.3 Rules way KiCad/Allegro (net classes + custom rules)

- `add_net_class(name, clearance_mm=..., trace_width_mm=..., via_drill_mm=..., via_pad_mm=..., same_net_clearance_mm=...)`
  : class of nets named (equivalent net class KiCad / constraint set Allegro), surchargeant the class IPC globale.
- `assign_net_class(net, class_name)` ; `add_custom_rule(name, kind, min_mm, net_a=..., net_b=...)`
  with patterns fnmatch (ex. `"HV*"`), kind `clearance` (between deux nets) or `same_net_clearance`.
- The DRC solves rules by net (`class_rules`, `clearance_between`, `same_net_clearance`) :
  width of trace, via and clearance inter-nets tiennent compte of classes ; all the
  rules are logged (undoable).

### 12.4 Router Deterministic (A* on grille)

- `astar_route(state, start, goal, net=..., layer=..., grid_mm=0.1)` : path A* 8 directions
  on grille, obstacles = packages + keep-out + traces of others nets (clearance by
  class incluse), vias allowed (changement of layer, cost fixe). Returns
  `{"segments": [...], "vias": [...]}` or None.
- `connect_net(state, net)` : connects all pads of a net (A* + vias), each segment
  added via the historique (undoable). The continuity is also checked Side DRC
  (union-find which connects from now on the endpoints of segments contigus).

### 12.5 Export Gerber (RS-274X)

- `write_gerber(state, outdir, check=True)` : exporte `F.Cu.gbr`, `B.Cu.gbr`,
  `Edge.Cuts.gbr` (units mm, format 4.6, apertures circulaires for pads/vias/widths
  of trace, outline closed on Edge.Cuts). **Deterministic** : same state -> files
  identiques (not of timestamp). With `check=True`, the export is refused if the DRC
  (geometry + continuity) a of violations.
- Tests : golden files (`tests/golden/board1/*.gbr`) + test of Determinism.

### 12.6 Validation of end to end (`tests/test_e2e.py`)

Pipeline complet tested : BoardState (ex. filter RC of `examples/`) -> `connect_net`
(A*) -> `run_drc(expected_nets=...)` to 0 violation -> `write_gerber(check=True)` ->
**re-parse independent of files Gerber** (mini-parseur RS-274X) -> check that
each pad is flashed at good coordinates and that the continuity of each net is
found in the copper exported (union-find on flashs + draws + vias, 2 layers).

### 12.7 Plans (powers/masses)

- `add_plane(name, net, layer, region=None, clearance_mm=None)` ; `auto_planes(state, schematic)`
  inferred the plans of rails `set_power(..., plan=...)`. The plans of nets different on the
  same layer not doivent not itself chevaucher (DRC `plane_overlap`) — requirement key for the
  partitions isolated (ex. USB/ADuM). A plan connecte pads/vias of its net in its region.
- Document of specs complet : `SPECIFICATION_BOARD.md`.
