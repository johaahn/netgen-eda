# Inventaire de stratégie de routage (extrait carte de référence, 100 % générique)

## 1. Ordre de routage observé

Les nets courts (HPWL faible) sont routés en direct, sans via, sur la couche externe.
Règle générique : **nets courts d'abord (HPWL croissant), puis les longs ;
les paires différentielles et les rails avec leur propre stratégie.**

## 2. Couches

- L1 : 75 % des segments
- L4 : 24 % des segments
- L2 : 1 % des segments
- L3 : 0 % des segments

Règle générique : **signaux uniquement sur les couches externes** ; couches internes
réservées aux plans. Changement de couche uniquement par via (au croisement ou en
échappement de pad).

## 3. Fanout / échappement de footprint

- SMD standard (pitch 1.07 mm) : 146 via(s) d'échappement posés à < 1 mm d'un pad
- fine-pitch (pitch 0.50 mm, 6 pads) : 11 via(s) d'échappement posés à < 1 mm d'un pad
- SMD standard (pitch 0.90 mm) : 3 via(s) d'échappement posés à < 1 mm d'un pad
- fine-pitch (pitch 0.00 mm, 15 pads) : 2 via(s) d'échappement posés à < 1 mm d'un pad
- SMD standard (pitch 0.70 mm) : 2 via(s) d'échappement posés à < 1 mm d'un pad
- fine-pitch (pitch 0.50 mm, 100 pads) : 1 via(s) d'échappement posés à < 1 mm d'un pad

Règles génériques :
- **fine-pitch (pitch ≤ 0,65 mm)** : via d'échappement sur CHAQUE pad, posé AVANT le batch ;
  le couloir entre pads (p − pad − 2·clearance − w) est ≤ 0, aucune piste droite ne passe.
- **traversant (PTH)** : via-in-pad.
- **SMD standard / gros composants** : pas de fanout systématique ; sortie perpendiculaire
  à la rangée de pads, piste droite courte puis diagonale 45°.

## 4. Directions et largeurs

- 1er segment 45° : 175 nets
- 1er segment ortho : 142 nets
- 1er segment autre : 1 nets

Règles génériques : diagonales 45° privilégiées entre rangées de pads (couloir ~ p·√2/2) ;
largeur de piste = minimum de la classe (pas plus) quand la clearance domine.

## 5. Largeurs par classe de composant

- SMD standard (pitch 1.07 mm) : {0.2032: 968, 0.508: 423, 0.254: 255}
- SMD standard (pitch 1.27 mm) : {0.2032: 31}
- fine-pitch (pitch 0.00 mm, 67 pads) : {0.2032: 70}
- fine-pitch (pitch 0.13 mm, 17 pads) : {0.2032: 35}
- fine-pitch (pitch 0.65 mm, 2 pads) : {0.3048: 8}
- gros composant (2 pads, pitch 1.52 mm) : {0.254: 20}
- gros composant (2 pads, pitch 2.03 mm) : {1.016: 18, 0.508: 13, 1.27: 10}
- gros composant (2 pads, pitch 2.50 mm) : {0.2032: 12}
- gros composant (2 pads, pitch 2.80 mm) : {0.3048: 4, 0.508: 4}
- gros composant (3 pads, pitch 1.78 mm) : {0.508: 4}
- mono-pad ( trou/point de test ) : {0.2032: 460, 0.254: 9, 0.508: 2}
- traversant/PTH (16 pads, pitch 2.54 mm) : {0.2032: 42}
- traversant/PTH (2 pads, pitch 2.54 mm) : {0.2032: 34}
- traversant/PTH (20 pads, pitch 2.54 mm) : {0.2032: 150}
- traversant/PTH (22 pads, pitch 2.54 mm) : {0.2032: 343}
- traversant/PTH (26 pads, pitch 2.54 mm) : {0.2032: 279, 0.254: 14}
- traversant/PTH (6 pads, pitch 2.54 mm) : {0.2032: 95}

## 6. Profiling du coût de routage (exercice différentiel S1)

- nets re-routés par l'A* dans le contexte S1 : **275/315**
- temps par net : médian 2.1 s, p90 13.9 s, max 218.1 s, total 44 min
- les nets les plus lents sont les échecs (A* explore toute la grille avant nopath)
  et les retries de vérification exacte : **optimisation = couper tôt** (budget +
  expansions) plutôt que laisser tourner, et profiler chaque net en échec (cause dominante)
  au lieu de re-essayer à l'aveugle.

