# NetGen-EDA — Spécification d'architecture

Génération programmatique de schémas électroniques et de netlists en Python.

## 1. Objectifs

- Décrire chaque composant par un **objet Python** organisé en **chaînes d'héritage**.
- Chaque composant possède une **liste d'IO** (nom + type : `passive`, `entrée`, `sortie`, plus `alimentation`/`masse`).
- Des **fonctions de classe** (ex. `decouplage_alimentation(**nets_alim)`) ajoutent automatiquement
  les composants associés (condensateurs de découplage, etc.) connectés aux nets passés en keyword.
- Les **fils sont des objets `Net`** pouvant relier plusieurs composants (2..n broches).
- À l'exécution du script, on génère une **netlist**, affichable à l'écran ou écrivable dans un fichier.
- **Séparation stricte** en trois couches : cœur, librairie de composants, mapping + script utilisateur.

## 2. Chaîne d'héritage des composants

Exemple pour une résistance :

```
Component                          (classe abstraite de base)
└── PassiveComponent               (composant passif à 2 broches)
    └── Resistor                   (résistance générique, valeur en attribut)
        └── Resistor0603           (mapping empreinte : footprint 0603)
            └── Resistor0603_1k_1p  (référence fabricant : MPN, valeur 1 kΩ, 1 %)
```

Règles :

- Chaque niveau n'ajoute que ce qui le caractérise (valeur par défaut, empreinte, MPN...).
- La référence fabricant (dernier niveau) est instanciable ; les niveaux intermédiaires peuvent
  rester abstraits.
- Le **designator** (R1, C12...) n'est pas dans la chaîne : il est attribué à l'instanciation
  par le `Schematic` (compteur par préfixe de classe).

## 3. Modèle de données (cœur)

### 3.1 `IOType` (énumération)

| Valeur      | Rôle                                             |
|-------------|--------------------------------------------------|
| `PASSIVE`   | Broche passive (R, C, L...)                     |
| `INPUT`     | Entrée                                           |
| `OUTPUT`    | Sortie                                           |
| `POWER`     | Entrée d'alimentation                            |
| `GROUND`    | Masse                                            |
| `NC`        | Non connectée                                    |

### 3.2 `IO`

- `name: str` — nom de la broche (ex. `pin1`, `signal`, `VCC`, `GPIO1`).
- `type: IOType`
- `number: str | None` — numéro de pad physique (optionnel, renseigné par le mapping).
- `set_power(voltage, plan="main", current_limit=None)` — déclare la broche comme **source
  d'alimentation** : type `POWER`, `voltage` en volts (ex. `5.0`, `0.0` pour la masse),
  `plan` = nom du plan d'alimentation (voir DRC §9), `current_limit` = courant max de la
  source en mA (ex. 500 pour USB 2.0, 3000 pour USB-C PD). Exemple :
  `J3.pin1.set_power(5.0, plan="usb", current_limit=3000)`, `J3.pin2.set_power(0.0)`.
  La tension du net connecté est déduite de ces broches.

### 3.3 `Net`

Un fil = un objet `Net` nommé, reliant plusieurs broches.

- `name: str` (ex. `VDD_3V3`, `SPI1_MOSI`)
- `pins: list[tuple[Component, IO]]`
- `connect(component, io)` — ajoute une broche au net (lève une erreur si le type d'IO
  est incompatible, ex. deux `OUTPUT` sur le même net).
- Un `Net` peut être **global** (partagé entre plusieurs feuilles) ou local au `Schematic`.

### 3.4 `Component`

- `ios: list[IO]` — déclarés au niveau de la classe, exposés comme **attributs de broches**
  (ex. `R1.pin1`, `U1.VDD`) : la broche se manipule directement, sans passer par son nom en chaîne.
- `value: str | None`, `tol: str | None` (tolérance, ex. `"1%"`, `"10%"`),
  `vrating: str | None` (tension admissible, ex. `"50V"`, typiquement pour les condensateurs),
  `footprint: str | None`
- `mpns: list[str]` — **références fabricants** (une ou plusieurs, ex.
  `["ERA3AHD103V", "RC0603FR-0710KL"]`) ; utilisées par la BOM (§3.6.2).
- `mounted: bool = True` — `mounted=False` déclare un composant **non monté (NC / DNP)** :
  il reste dans la netlist (marqué `NC`) mais est **exclu de tous les contrôles DRC** (§9).
- `current_ma: float | None` — consommation **typique** (mA) tirée sur son alim `VCC`.
- `current_ma_max: float | None` — consommation **pire cas** (mA), utilisée par le DRC (§9)
  et l'analyse de puissance (§3.6).
- `designator: str` — attribué par le `Schematic` (ex. `R1`).

### 3.4.1 Connexion par assignation de broche (syntaxe légère)

```python
R1.pin1 = C1.pin2        # les deux broches rejoignent le même Net (créé ou fusionné auto)
C1.pin2 = "GND"          # broche connectée au net nommé "GND" (créé si absent)
```

- Assigner une **broche** à une autre broche : les deux sont placées sur le même `Net` ;
  si l'une des deux était déjà sur un net, les deux nets sont **fusionnés** (union transitive).
- Assigner une **chaîne** : la broche rejoint le net portant ce nom ; deux broches assignées
  à la même chaîne partagent le même net.
- Le contrôle de types s'applique à la fusion : fusionner deux nets contenant chacun une
  broche `OUTPUT` est une erreur.

### 3.5 Fonctions de classe d'ajout de composants

Exemple : `decoupling_alimentation` déclarée sur les classes de circuits intégrés
(ex. `MCU`, `Regulator`) :

```python
MCU.decoupling_alimentation(u1)
# crée C1, C2... et fait :  C1.pin1 = u1.VCC ; C1.pin2 = u1.VSS
```

Principe : la fonction de classe instancie les composants de découplage et les connecte
**entre les broches d'alimentation de l'instance** (`VCC`/`VSS`) par assignation de broches.
L'alimentation elle-même arrive par une broche `set_power(...)` (ex. `u1.VCC = J3.pin1`
avec `J3.pin1.set_power(3.3)`).

### 3.6 `Schematic` — contexte courant

Le schéma n'est **pas un objet que l'on passe partout** : il reste dans le **contexte courant**.

- `new_schematic(name)` — crée un schéma et l'active comme contexte courant
  (un schéma anonyme par défaut existe dès l'import). Les tensions d'alimentation ne se
  déclarent pas ici mais sur les broches via `IO.set_power(...)` (§3.2).
- Tout composant instancié s'enregistre **automatiquement** dans le schéma courant à sa
  création (`Component.__init__` appelle `current_schematic().add(self)`) et reçoit son
  designator (compteur par préfixe de classe : `R1`, `C1`, `J1`...).
- `current_schematic()` — accès au schéma actif (utile pour plusieurs schémas :
  `new_schematic("carte2")` bascule le contexte ; un `with Schematic("...") as sch:`
  permet aussi un contexte imbriqué).
- `display(format=None)` — affiche la netlist du schéma courant sur stdout.
- `write_netlist(path, format=None)` — écrit la netlist du schéma courant dans un fichier.
- `netlist(format=None) -> str` — génère la netlist du schéma courant (voir §5).
- `power_analysis() -> dict` — bilan de consommation par plan d'alimentation :
  pour chaque plan, somme des `current_ma` / `current_ma_max` des composants alimentés,
  comparée au `current_limit` de la source `set_power` (voir §3.6.1).
- `display_power()` — affiche ce bilan sur stdout.
- `bom() -> list[dict]` — **nomenclature (BOM)** : regroupe les composants montés par
  (classe, value, tol, vrating, footprint, mpns) avec quantité et designators.
- `display_bom()` — affiche la BOM sur stdout (format CSV) :
  `qty;designators;value;tol;vrating;footprint;mpns`.
- `write_bom(path)` — écrit la BOM dans un fichier : **`.csv`** (CSV point-virgule) ou
  **`.xlsx`** (Excel, writer XLSX interne sans dépendance externe), selon l'extension.
- `format` : `"kicad"` (legacy `$PACKAGES/$NETS`, KiCad ≤ 5) ou `"sexpr"` (S-expression
  `(export ...)`, KiCad ≥ 6). Si `None`, le format est déduit de l'extension :
  `.kicad_net` → `"sexpr"`, sinon `"kicad"`.

## 4. Architecture : librairie cœur + bibliothèques utilisateur

La librairie livrée ne contient **que le cœur et les composants génériques**.
Le mapping (empreintes, références fabricant, connecteurs spécifiques) est une
**bibliothèque de l'utilisateur**, externe à la librairie. Plusieurs bibliothèques
utilisateur peuvent coexister et être chargées dans le même schéma.

```
netgen_eda/                     # LIBRAIRIE LIVRÉE (installable)
├── core/
│   ├── io.py                   #   IOType, IO
│   ├── net.py                  #   Net
│   ├── component.py            #   Component (base, IOS, connect, net_of)
│   ├── schematic.py            #   Schematic (add, net, netlist, display, write_netlist)
│   └── library.py              #   register_library(path) : charge une bibliothèque utilisateur
└── components/                 #   composants génériques livrés (hérite du core)
    ├── passives.py             #   PassiveComponent, Resistor, Capacitor, Inductor...
    └── ics.py                  #   MCU, Regulator... + fonctions de classe (decoupling_alimentation)

Signatures des classes de base passives (les keywords `tol` et `footprint` sont acceptés
par toutes les classes, surchargeables à l'instanciation ou fixés dans la sous-classe) :

```python
class Resistor(PassiveComponent):
    def __init__(self, value=None, tol="5%", footprint=None, mounted=True, **kw): ...

class Capacitor(PassiveComponent):
    def __init__(self, value=None, tol="10%", vrating=None, footprint=None, mounted=True, **kw): ...

# Côté bibliothèque utilisateur : footprint fixé dans la sous-classe, tol/vrating surchargeables
Resistor0603(value="10k", tol="1%")                       # footprint hérité de Resistor0603
Capacitor0603(value="100n", vrating="50V", tol="10%")     # idem
Resistor(value="10k", tol="1%", footprint="R_0805_2012Metric")  # footprint ponctuel, autre boîtier
```

Bibliothèques utilisateur (ex. dans examples/, sur PYTHONPATH ou enregistrées) :
userlib/
├── connectors.py               #   BNC, Jack, bornier... (définis par l'utilisateur)
└── parts.py                    #   Resistor0603_10k, Capacitor0603_100n... (mapping empreinte + MPN)

examples/
└── rc_filter_bnc.py            #   SCRIPT UTILISATEUR : filtre RC à 2 BNC (voir §8)
```

### 4.1 Chargement de plusieurs bibliothèques utilisateur

```python
from netgen_eda.core.library import register_library

register_library("userlib")            # bibliothèque par défaut de l'utilisateur
register_library("userlib_haute_tension")  # une seconde bibliothèque ; en cas de conflit
                                          # de nom de classe, la dernière enregistrée prime
```

Dépendances unidirectionnelles : `components` → `core` ; les bibliothèques utilisateur
→ `netgen_eda`. Le script utilisateur importe le core et enregistre ses bibliothèques,
il ne modifie jamais le code livré.

## 5. Formats de netlist (KiCad, legacy + S-expression)

Deux formats sont supportés, choisie via `format=` ou l'extension du fichier
(`.kicad_net` → `"sexpr"`, sinon `"kicad"`).

### 5.1 `"kicad"` — format legacy (KiCad ≤ 5, `.net`)

```
$PACKAGES
'<lib>:<composant>' ! '<empreinte ou MPN>' ; <designator>
...

$NETS
'/<nom du net>' ; <designator>.<numéro de broche>  <designator>.<numéro de broche> ...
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

### 5.3 Règles communes de mapping

- composant → `(comp (ref ...))` / ligne `$PACKAGES` : classe dans `lib:part` / `libsource`,
  empreinte (ou MPN) dans `footprint` / entre `!` ; `value`, `tol`, `vrating` en attributs.
  Un composant non monté (`mounted=False`) est marqué `# NC` (legacy) ou
  `(property "DNP" "yes")` (sexpr).
- net → `(net (code ...) (name "/NOM"))` / `'​/NOM'` ; broches en `<designator>.<number>`
  (`(node (ref ...) (pin ...))`), numéro de pad de l'IO, sinon nom de la broche.
- nets anonymes (pin-à-pin sans nom) : `/N$1`, `/N$2`... dans les deux formats.
- nets orphelins (une seule broche) : listés normalement.

Exemple legacy (filtre RC, §7) :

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

Exemple sexpr équivalent (extrait) :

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

## 6. Exemple de script utilisateur

```python
from netgen_eda import display, new_schematic, write_netlist
from netgen_eda.components.ics import MCU_STM32F103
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

display()                       # affiche la netlist du schéma courant
write_netlist("alim_3v3.net")  # écrit la netlist dans un fichier
```

## 7. Exemple : filtre RC à 2 connecteurs BNC

Schéma : `BNC entrée (J1) → R1 → nœud OUT → C1 → GND`, `BNC sortie (J2)` sur le nœud OUT,
les blindages des deux BNC sur GND.

Bibliothèque utilisateur (`examples/userlib/`) :

- `connectors.py` : classe `BNC(Component)` avec les IO `signal` et `shield`.
  Le type de `signal` dépend du rôle : `OUTPUT` pour une entrée, `INPUT` pour une sortie.
- `parts.py` : `Resistor0603_10k` et `Capacitor0603_100n`, héritant respectivement de
  `Resistor0603` / `Capacitor0603` (empreinte 0603) avec MPN fabricant.

Script (`examples/rc_filter_bnc.py`) :

```python
from netgen_eda import display, new_schematic, write_netlist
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

`C1.pin1 = R1.pin2` rejoint automatiquement le net déjà formé par `R1.pin2 = J2.signal`
(fusion transitive des nets). Netlist générée : format KiCad, voir §5.

Netlist générée :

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

## 8. Exemple : filtre actif passe-bande à ADA4004-2

Deux étages successifs sur le double AOP ADA4004-2 (SOIC-8) : **passe-haut** (U1A en suiveur :
C1 série, R1 vers GND) puis **passe-bas** (U1B en suiveur : R2 série, C2 vers GND).
Bandes : fc haut ≈ 1/(2π·R1·C1) = 159 Hz, fc bas ≈ 1/(2π·R2·C2) = 10,6 kHz.

- `userlib/ics.py` : `ADA4004_2(Component)` avec les broches `IN1P/IN1M/OUT1`, `IN2P/IN2M/OUT2`,
  `VCC`, `VSS`, et la fonction de classe `decoupling_alimentation(u1)` qui pose un
  100 nF/50 V (0603, ±10 %) et un 10 µF/25 V (0805, ±20 %) entre `u1.VCC` et `u1.VSS`.
- `userlib/connectors.py` : `Alim2P`, connecteur d'alim 2 broches (`pin1`, `pin2`).
- Alimentation déclarée sur le connecteur : `J3.pin1.set_power(5.0, plan="main")`,
  `J3.pin2.set_power(0.0)` (GND), puis `U1.VCC = J3.pin1`, `U1.VSS = J3.pin2`.
- Tolérances et tensions admissibles passées à l'instanciation :
  `Resistor0603(value="10k", tol="1%")`, `Capacitor0603(value="100n", tol="10%", vrating="50V")`.

Script (`examples/filtre_actif_ada4004.py`) :

```python
from netgen_eda import display, new_schematic, write_netlist
from userlib.connectors import Alim2P, BNC
from userlib.ics import ADA4004_2
from userlib.parts import Capacitor0603, Resistor0603

new_schematic("filtre_actif_ada4004")

J1 = BNC(role="input")
J2 = BNC(role="output")
J3 = Alim2P()
J3.pin1.set_power(5.0, plan="main")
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

## 9. Vérifications de cohérence (DRC)

Un contrôle est exécuté **automatiquement** avant chaque `display()` / `write_netlist()`
(désactivable via `display(check=False)`). Il lève une `DRCError` sur les erreurs
et imprime des avertissements.

La tension d'un net est déduite des broches `set_power(...)` qui y sont connectées.

| Contrôle | Niveau | Règle |
|---|---|---|
| Conflit de sorties | **erreur** | deux broches `OUTPUT` sur le même `Net` |
| Tensions incompatibles | **erreur** | deux broches `set_power` de tensions différentes sur le même `Net` |
| Plans d'alim isolés | **avertissement** | un `Net` relie des broches power de `plan` différents (ex. `main` et `aux`) ; les nets reliés par un **0 Ω monté** sont fusionnés pour ce contrôle (0 Ω = fil, §9.1) |
| Tension admissible | **erreur** | un condensateur dont `vrating` < différence de potentiel entre ses deux nets (quand les deux tensions sont connues) |
| Broche non connectée | **erreur** | toute IO sans net est une erreur, **sauf si l'IO est déclarée `NC`** (non connectée explicitement, ex. pin fabricant « no connect » ou option de montage validée) |
| Net orphelin | avertissement | net nommé à une seule broche |
| Composant non monté | info | tout composant `mounted=False` est listé `NC` et **exclu du DRC** |
| Dépassement de courant | **erreur** | somme des `current_ma_max` des composants d'un plan > `current_limit` de la source `set_power` de ce plan |

Exemple de sortie :

```
DRCError: conflit de sorties sur le net OUT : U1.OUT1 et U2.OUT1
DRCError: tensions incompatibles sur le net VCC : 5.0V (J3.pin1) et 3.3V (J4.pin1)
Avertissement: plans 'main' et 'aux' reliés (fil nu, ou 0Ω montée RB entre VCC et VCC_AUX)
DRCError: C3 (vrating=16V) entre VCC (5.0V) et VEE (-12.0V) : 17.0V > 16V
Avertissement: J2.shield non connectée
```

### 9.1 Pont 0 Ω entre plans d'alimentation, composant NC

**Règle DRC : une résistance 0 Ω montée est traitée comme un fil.** Pour le DRC, ses deux
nets sont fusionnés : si les broches power de part et d'autre sont sur des `plan`
différents, l'avertissement « plans reliés » est émis ; idem pour le contrôle des tensions.

```python
RB = Resistor0603(value="0", tol="0%")
RB.pin1 = J3.pin1   # plan "main", 5.0V
RB.pin2 = J4.pin1   # plan "aux", 5.0V
# DRC: avertissement, car RB (0 Ω montée) = fil → les plans 'main' et 'aux' sont reliés
```

**Exception : le composant non monté (NC).** Avec `mounted=False`, le 0 Ω est une
**alternative non peuplée** (ex. option d'alimentation) : il est ignoré par le DRC,
les nets restent distincts pour les contrôles, et la netlist le marque `NC` :

```python
RB = Resistor0603(value="0", tol="0%", mounted=False)
RB.pin1 = J3.pin1   # plan "main"
RB.pin2 = J4.pin1   # plan "aux"
# DRC: aucun avertissement (RB non montée) ; netlist: RB ... NC
```

La netlist garde dans les deux cas le composant explicite entre les deux nets, avec le
marqueur `NC` quand il n'est pas monté :

```
RB    Resistor0603   value=0   tol=0%   footprint=R_0603_1608Metric   NC
```

## 10. Exemple : STM32L0 pilotant 64 LEDs RGB individuelles 8×8 (USB-C, UART, conso)

Architecture : **USB-C** (VBUS 5 V, limite 3000 mA PD) → **LDO 3,3 V**
(limite 200 mA) → **STM32L053** (découplé par `decoupling_alimentation`) ;
un seul plan d'alim (plan par défaut) ;
les **64 LEDs RGB WS2812B** (grille 8×8) sont alimentées en 5 V et **chaînées en
serpentine** (DIN→DOUT) sur une seule GPIO (`PA0`) — pas de multiplexage HUB75 ;
pilotage externe en **UART via l'USB-C** : pont USB-UART **FTDI FT232** sur D+/D-,
UART croisé vers USART2, **protection ESD** (TVS USBLC6-2SC6 sur D+/D-). Alternative
native : le STM32L0 possède un périphérique USB device (CDC).

Bibliothèques utilisateur :

- `userlib/usb.py` : `USBC` — broches `VBUS`, `GND`, `CC`, `DP`, `DM`.
- `userlib/regulator.py` : `LDO_3V3` — broches `VIN`, `VOUT`, `GND` +
  `decoupling_alimentation(instance)` (condos d'entrée/sortie).
- `userlib/mcu.py` : `STM32L053` (LQFP-48) — `VDD`, `VSS`, `NRST`, GPIO `PA0..PA11`,
  `PB0`, `PB1`, `PB2`, `PB10`, `USART2_TX` (PA2), `USART2_RX` (PA3),
  `current_ma=4`, `current_ma_max=10`.
- `userlib/leds.py` : `WS2812B` — LED RGB adressable, broches `DIN`, `DOUT`, `VDD`, `GND` ;
  `current_ma=5`, `current_ma_max=40` par LED (plein blanc 60 mA/LED × 64 = 3,84 A impossible
  sur USB-C 5 V/3 A → **limitation logicielle de luminosité**, d'où 40 mA declared max).
- `userlib/esd.py` : `TVS_2CH` (USBLC6-2SC6) — `IO1`, `IO2`, `GND`, placée sur D+/D-.
- `userlib/usb_uart.py` : `FT232` (FTDI, analyse pin par pin selon AGENTS.md) — pont
  USB-UART, broches `USBDP`, `USBDM` (résistances série et pull-up 1,5 kΩ internes, rien
  à ajouter), `TXD`, `RXD`, `VCC` = VBUS 5 V (config bus-powered), `VCCIO` = 3,3 V (niveau
  UART du MCU), `V3V3OUT` (régulateur interne : **100 nF obligatoire** vers GND, dans
  `decoupling_alimentation`), `TEST` = GND, `GND`/`AGND`, les autres broches déclarées
  `NC` (RESET avec POR interne, EEPROM interne, CBUS, handshake, oscillateur interne).
- Chaque composant possède un champ **`mpns`** (liste de références fabricants), ex.
  `["ERA3AHD103V", "CRCW060310K0FKEI", "RC0603FR-0710KL"]` — utilisé par la BOM (§10.2).
- **USB-C sink** : pull-down `Rcc` 5,1 kΩ sur `CC` vers GND (obligatoire pour un device sink).

Script (`examples/stm32_led_matrix.py`) :

```python
from netgen_eda import display, display_bom, display_power, new_schematic, write_netlist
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
for led in LEDS:
    led.VDD = J1.VBUS
    led.GND = J1.GND
    c = Capacitor0603(value="100n", tol="10%", vrating="16V")
    c.pin1 = led.VDD
    c.pin2 = led.GND

display_power()
display_bom()
display()
write_netlist("stm32_led_matrix_8x8.kicad_net", format="sexpr")
```

### 10.1 Analyse de consommation (`display_power()`)

```
Analyse de consommation — schéma 'stm32_led_matrix_8x8' (plan par défaut)
rail 5.0V, source J1.VBUS, limite 3000 mA
  64x WS2812B        typ 320 mA   max 2560 mA  (luminosité limitée, plein blanc 3,84 A impossible)
  U2 LDO_3V3 (traversant)  max ~10 mA
  U3 FT232 (VCC)     typ 15 mA    max 30 mA
  total max ~2600 mA / 3000 mA  OK
rail 3.3V, source U2.VOUT, limite 200 mA
  U1 STM32L053   typ 4 mA    max 10 mA
  total max 10 mA / 200 mA  OK
```

Le DRC lève une erreur si le total `current_ma_max` d'un plan dépasse le `current_limit`
de sa source (§9).

### 10.2 BOM (`display_bom()` / `write_bom(path)`)

Composants montés regroupés par référence, avec quantités, designators et `mpns` (CSV) :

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

### 10.3 Vérification approvisionnement et usage

Disponibilité constatée (Farnell / Mouser / Octopart / FindChIP — à re-vérifier au moment
de la commande, les stocks varient) :

| Référence | Statut constaté |
|---|---|
| STM32L053C8T6(_TR) | Farnell (dp/2444630), Mouser, Octopart — actif |
| USB4085-GF-A | Farnell (dp/2924867), Mouser — en stock |
| XC6206P332MR-G | Farnell ~2 900 en stock + 12 000 entrants, Mouser — **200 mA max** (pas 300) |
| USBLC6-2SC6 | Mouser EU ~170 000 « can dispatch immediately », FindChIP, Octopart |
| FT232RL / FT232RQ | Farnell, Mouser, Octopart — large stock, pont USB-UART standard |
| SP0503BAHTG (alt. TVS 3 canaux) | Mouser, Octopart |
| ERA3AHD103V | dispo ; alternates CRCW060310K0FKEI (Vishay), RC0603FR-0710KL (Yageo) |
| GRM188R61H104KA93D (100n/50V) | dispo Murata ; alternates CL10B104KB8NNNC, C0603C104K5RACTU |
| GRM21BR61E106KA12L (10µ/25V 0805) | dispo Murata |

Vérifications d'usage (alimentations) :

- STM32L053 : VDD 1,8–3,6 V → 3,3 V du LDO OK ; 100 nF par rail + 4,7 µF bulk OK.
- XC6206 : VIN 1,8–6 V, dropout ~0,68 V → 5 V USB → 3,3 V OK ; **200 mA max** donc
  `current_limit=200` (MCU ≤ 10 mA : OK).
- Condensateurs : vrating 16 V sur rails 5 V / 3,3 V OK (DRC §9) ; 10 µF/25 V sur VBUS 5 V OK.
- USB-C sink : pull-down 5,1 kΩ (Rd) sur CC — ajouté (`Rcc`).
- **Remarque** : WS2812B en 5 V avec MCU en 3,3 V — VIH(DIN) = 0,7×5 V = 3,5 V > 3,3 V,
  niveau non garanti : sur une seule ligne DIN, un translateur 74AHCT125 (1 canal) suffit ;
  alternative : LEDs 3,3 V ou alim 3,3 V des LEDs.

## 11. Contraintes et évolutions prévues

- Un `Net` connecte au minimum 2 broches ; les nets à 1 broche sont des nets nommés orphelins.
- Extensions possibles : bus, feuilles hiérarchiques, export KiCad/EasyEDA, calcul automatique des fc d'un filtre.

## 12. État de carte, historique et DRC géométrique (module `board`)

Le module `netgen_eda.board` gère la **géométrie de la carte** (placement, routage)
dans un fichier JSON indépendant du script de schéma (`BoardState`), rejouable à
chaque exécution pour ne reprendre que l'étage courant.

- `BoardState(path)` : charge/sauvegarde l'état (`board`, `constraints`, `placement`,
  `routing`, `drc`, `checkpoints`, `history`).
- Contraintes de départ : `set_board(w, h, layers, ipc_class)`, `fix_component(ref, x, y, rot)`,
  `add_keep_out(...)`.
- Placement : `place / move / rotate / unplace` (ex. tourner un composant de 90° pour
  router sur les deux couches) ; `rotate` échange la bounding box à 90/270°.
- Routage : `route_net / add_segment / remove_segment / add_via / remove_via / remove_net`
  (pour refaire une piste autrement) ; chaque segment a un `layer` (`top`/`bottom`).
- **Historique** : chaque mutation est journalisée avec son inverse → `undo()`,
  `revert_to(seq)`, plus `checkpoint(name)` / `restore(name)`.
- DRC géométrique déterministe : `run_drc(state)` vérifie contour de carte,
  non-recouvrement + clearance des composants, zones interdites, largeur de piste,
  perçage/pad de via et clearance entre pistes de nets différents sur la même couche,
  selon la **classe IPC** (`IPC_CLASSES` : 1/2/3). Dérogations explicites via
  `state.waive(rule, ref=..., net=...)`. Les violations se stockent avec
  `state.record_violations(...)`.
- Rôle du LLM (orchestrateur externe, ex. MCP) : il **propose** des patchs JSON
  (placement/routage) ; la librairie **applique, journalise et vérifie** (DRC).

### 12.1 Orchestration LLM (LangChain, optionnel) et analyse d'image

- `BoardAgent(state, llm=...)` : boucle **prompt LLM -> patch JSON -> `apply_patch`
  -> `run_drc`** jusqu'à DRC clean par étage (`run_stage("placement"|"routing")`),
  avec checkpoint automatique. Le LLM est un simple callable `str -> str` ;
  `default_llm()` le construit via **LangChain** (`init_chat_model`, import lazy :
  `pip install langchain langchain-mistralai`), mais tout autre callable convient.
- `render_svg(state, path)` : rendu SVG pur stdlib (contour, keep-out, composants,
  pistes par couche, vias) pour inspection visuelle.
- `BoardAgent.vision_check(image_path, question)` : **analyse d'image** — envoie le
  rendu de la carte à un modèle vision (`vision_llm(prompt, image_path)`) pour un
  contrôle croisé humain/LLM (ex. "pistes bien centrées sur les pads ?"), après
  conversion SVG -> PNG si le modèle n'accepte que du raster.

### 12.2 Continuité électrique (connectivity check)

- Le `footprint` d'un composant placé peut contenir ses pads :
  `"pads": [{"net": "VCC", "x": -1.5, "y": 0, "size_mm": 1.2}, ...]` (offsets relatifs
  au centre, pivotés selon `rot`).
- `run_drc(state, expected_nets=[...])` vérifie la **continuité** par union-find :
  pads ↔ segments (même couche, distance ≤ taille pad/2 + largeur piste/2) ↔ vias
  (connectent les deux couches). Tout pad d'un net doit être dans la même composante
  connexe → sinon violation `net_connectivity` ; un net de `expected_nets` sans
  segment → violation `net_routed`.

### 12.3 Règles façon KiCad/Allegro (net classes + custom rules)

- `add_net_class(name, clearance_mm=..., trace_width_mm=..., via_drill_mm=..., via_pad_mm=..., same_net_clearance_mm=...)`
  : classe de nets nommée (équivalent net class KiCad / constraint set Allegro), surchargeant la classe IPC globale.
- `assign_net_class(net, class_name)` ; `add_custom_rule(name, kind, min_mm, net_a=..., net_b=...)`
  avec patterns fnmatch (ex. `"HV*"`), kind `clearance` (entre deux nets) ou `same_net_clearance`.
- Le DRC résout les règles par net (`class_rules`, `clearance_between`, `same_net_clearance`) :
  largeur de piste, via et clearance inter-nets tiennent compte des classes ; toutes les
  règles sont journalisées (undoable).

### 12.4 Routeur déterministe (A* sur grille)

- `astar_route(state, start, goal, net=..., layer=..., grid_mm=0.1)` : chemin A* 8 directions
  sur grille, obstacles = boîtiers + keep-out + pistes des autres nets (clearance par
  classe incluse), vias autorisés (changement de couche, coût fixe). Retourne
  `{"segments": [...], "vias": [...]}` ou None.
- `connect_net(state, net)` : relie tous les pads d'un net (A* + vias), chaque segment
  ajouté via l'historique (undoable). La continuité est aussi vérifiée côté DRC
  (union-find qui relie désormais les extrémités de segments contigus).

### 12.5 Export Gerber (RS-274X)

- `write_gerber(state, outdir, check=True)` : exporte `F.Cu.gbr`, `B.Cu.gbr`,
  `Edge.Cuts.gbr` (unités mm, format 4.6, apertures circulaires pour pads/vias/largeurs
  de piste, contour fermé sur Edge.Cuts). **Déterministe** : même état -> fichiers
  identiques (pas de timestamp). Avec `check=True`, l'export est refusé si le DRC
  (géométrie + continuité) a des violations.
- Tests : golden files (`tests/golden/board1/*.gbr`) + test de déterminisme.

### 12.6 Validation de bout en bout (`tests/test_e2e.py`)

Pipeline complet testé : BoardState (ex. filtre RC de `examples/`) -> `connect_net`
(A*) -> `run_drc(expected_nets=...)` à 0 violation -> `write_gerber(check=True)` ->
**re-parse indépendant des fichiers Gerber** (mini-parseur RS-274X) -> vérification que
chaque pad est flashé aux bonnes coordonnées et que la continuité de chaque net est
retrouvée dans le cuivre exporté (union-find sur flashs + draws + vias, 2 couches).

### 12.7 Plans (alimentations/masses)

- `add_plane(name, net, layer, region=None, clearance_mm=None)` ; `auto_planes(state, schematic)`
  déduit les plans des rails `set_power(..., plan=...)`. Les plans de nets différents sur la
  même couche ne doivent pas se chevaucher (DRC `plane_overlap`) — exigence clé pour les
  partitions isolées (ex. USB/ADuM). Un plan connecte les pads/vias de son net dans sa région.
- Document de specs complet : `SPECIFICATION_BOARD.md`.
