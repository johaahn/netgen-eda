# AGENTS.md — NetGen-EDA

Règles de travail pour toute conception de schéma avec cette librairie (spec : `SPECIFICATION.md`).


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

## 0. RÈGLE D'OR — Grille = pas minimum des composants

> **La grille de routage s'aligne sur le pas (pitch) minimum des pads des composants
> de la carte : `grid_mm <= pitch_min / 2` (idéalement un diviseur commun de tous les
> pas). Les rotations sont des multiples de 90° uniquement, donc les pads tombent
> exactement sur la grille (vérifié par le check DRC `pad_grid_alignment`).
>
> **FORMULE EN GROS : `grid = PGCD(pitches_pads, clearance_mm, trace_width_mm)`**
> Diviseur commun de tout. La grille doit rendre **clearance et largeur de piste
> entiers en pixels**, sinon le halo des pads est arrondi et la DRC géométrique
> exacte (pad↔piste) trouve des near-miss < clearance. On ne divise par 2 que SI
> NÉCESSAIRE (ça reste un multiple). Ex. usb_arm : PGCD(0.1524, 0.254) = 0.0254 mm
> (clearance = 6 px, trace = 10 px). Plafond : si la grille calculée dépasse
> ~64 M de cellules, on la double (multiple).**
>
> Conséquence : un composant dont le pas n'est pas un multiple de la grille commune
> est **remplacé par un boîtier au pas compatible** (on ne réduit jamais les pads :
> ils sont fixés par l'empreinte). Ne jamais router à une grille plus fine que
> nécessaire : la fenêtre A* est allouée à cette grille pour toutes les couches.

## 1. Analyse d'un composant (obligatoire avant de l'utiliser)

1. **Chaque broche doit être analysée** : lister toutes les IO, leur type, et leur
   connexion prévue dans le schéma. **Aucune broche ne doit rester non connectée**,
   sauf si c'est explicite (IO déclarée `NC` dans la classe du composant, ou option de
   montage documentée — ex. pad exposé soudé au GND, pin "no connect" du fabricant).
2. **Lire la datasheet** du composant (références fabricants `mpns`) : vérifier
   l'alimentation (tension min/max, rails multiples), les niveaux logiques, les
   condensateurs recommandés, les résistances de terminaison/pull-up/pull-down
   obligatoires (ex. 5,1 kΩ Rd sur CC d'un USB-C sink).
3. **Consulter le montage de la carte d'évaluation** (eval board) du fabricant pour
   valider le schéma d'application (découplage, ESD, filtrage).
4. **Proposer la datasheet** retenue (fabricant + référence exacte) dans la classe du
   composant (champ `mpns`, plusieurs références possibles).
5. **Si le composant a des options de montage** (package, pad exposé, config par
   straps, variantes de tension...), **demander à l'utilisateur** avant de figer le choix.

## 2. Préconisations de bon sens électronique

- **Alimentation** : chaque rail déclaré par `set_power(voltage, plan=..., current_limit=...)` ;
  vérifier le bilan de consommation (`display_power()`) contre les limites ; un 0 Ω monté
  est un fil pour le DRC, un 0 Ω non monté (`mounted=False`) est ignoré du DRC.
- **Tensions admissibles** : `vrating` des condensateurs > tension max du net (DRC).

### 2.1 Découplage des pins d'alimentation (règles impératives)

1. **Toute pin d'alimentation (`POWER`) reçoit son condensateur de découplage dédié**,
   typiquement **100 nF céramique X5R/X7R**, placé au plus près de la pin, entre la pin
   et le GND — une capa **par pin d'alim**, pas une seule pour le composant.
2. **Bulk par rail** : 4,7–10 µF par rail d'alimentation, proche du point d'injection.
3. **Broches de sortie de régulateur interne** (ex. `V3V3OUT` du FT232) : le condensateur
   exigé par la datasheet est **obligatoire** (ex. 100 nF sur 3V3OUT) même si la broche
   n'alimente rien d'autre.
4. **Marge de tension** : `vrating` du condensateur ≥ 1,5–2× la tension nominale du rail
   (le DRC contrôle ce point, §9 de la spec).
5. Les condensateurs de découplage sont ajoutés par la fonction de classe
   `decoupling_alimentation(instance)` de chaque composant — ne pas les oublier à la main.
6. Ne jamais déouder une pin d'alim « parce qu'elle est proche d'une autre » : chaque
   pin POWER a sa capa.
- **ESD** : TVS au plus près du connecteur sur toute ligne allant vers l'extérieur
  (USB D+/D-, UART, etc.).
- **Niveaux logiques** : vérifier VOH/VIH entre étages (ex. 3,3 V vers entrée 5 V
  HUB75 non garanti → translateur de niveau 74AHCT).
- **Signaux externes** : résistance série sur les sorties vers connecteur si besoin.
- **Masse** : plan de masse unique, retour de masse court pour les signaux rapides.
- **Connecteurs** : blindage/masse relié au GND ; pull-down CC pour USB-C sink.
- **BOM** : renseigner `mpns` (1..n références fabricants vérifiées en stock chez
  Farnell/Mouser/Octopart/FindChIP) ; marquer `mounted=False` les composants non peuplés.
- **Netlist** : générer en KiCad legacy (`kicad`) ou S-expression (`sexpr`, `.kicad_net`) ;
  lancer le DRC avant export (conflits de sorties, tensions, plans, surintensité,
  broches non connectées = erreur sauf `NC` explicite).

## 3. Organisation du dépôt

- `SPECIFICATION.md` : spec vivante (modèle, DRC, formats, exemples).
- `RFC_LANGUAGE.md` : **RFC-0001 du langage Python de conception de cartes** —
  document de référence à donner à tout utilisateur de la librairie (humain ou
  agent IA) : couches schéma/board, objets vs chaînes, placement, routage, DRC,
  masque/sérigraphie/logo, exports et livraison EMS, exemple complet, checklist.
- `examples/userlib/` : bibliothèques utilisateur (composants + mapping), jamais
  dans la librairie livrée.
- `examples/*.py` : scripts de conception, style DSL léger (`R1.pin1 = C1.pin2`,
  `set_power`, `new_schematic` implicite).

## 4. Règle de travail de session (à suivre systématiquement)

Avant TOUTE évolution/feature du code, suivre impérativement :

1. **Présenter le plan d'abord** (quoi, API proposée, fichiers touchés, tests prévus) et
   **attendre la validation de l'utilisateur** avant d'écrire du code ;
2. **Spécification d'abord** : mettre à jour `SPECIFICATION_BOARD.md` (ou `SPECIFICATION.md`)
   dans la même livraison que le code, **et** `RFC_LANGUAGE.md` (RFC-0001) dès qu'une
   API du langage change (nouvelle fonction, option, comportement) ;
3. **Tests unitaires + e2e maintenus** : chaque feature a des tests unitaires et, quand
   c'est un scénario exigé, un e2e jusqu'aux livrables re-parsés (`tests/test_e2e.py`) ;
4. **Cadrage légal** : pour les normes (IPC…), formuler « conforme aux règles usuelles
   inspirées de l'IPC-xxxx » — jamais de logo/marque ni de certification revendiquée,
   jamais de reproduction verbatim des tables copyrightées ;
5. Livraison par branche `vibe/<slug>-<suffix>` + PR draft, merge après validation ;
6. **Debug : ne JAMAIS relancer N fois le même routage avec des filtres différents**
   (grep/tail en pipe). Une seule exécution -> sortie écrite dans un FICHIER
   (ex. `/tmp/dbg_run.txt`), puis on parse/filtre ce fichier à volonté
   (jq/python sur le JSON de violations). Objectif : DRC = 0 en sortie de routage.
7. **Aucune commande exécutée ne dépasse 60 s, jamais** : ni `sleep` d'attente, ni run
   de routage non borné. Tout appel de routage est capé à 60 s (`TIME_BUDGET_CAP_MS`,
   `netgen_eda/board/router.py`) — la durée ne résout pas les problèmes de design ;
   si un appel bute sur les 60 s, on investigue la SOURCE (obstacle, ordre de
   routage, escape manquant), pas le budget. Les runs longs vont en arrière-plan
   avec sortie vers un fichier, et on ne fait que des lectures instantanées ensuite.
