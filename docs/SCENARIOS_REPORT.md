# Rapport des scénarios par carte exemple (manuel, hors CI)

Généré par `examples/scenarios_report.py` (hors CI — les gros scénarios de
routage prennent plusieurs minutes) :

```
PYTHONPATH=.. python examples/scenarios_report.py > /tmp/report.txt 2>&1
PYTHONPATH=.. python examples/scenarios_report.py --examples hackrf,jetson --scenarios S0,S1
```

- **S0** = DRC amont : placement (+ routage) KiCad amont → DRC pcbc seule (garde-fou : 0 erreur)
- **S1** = `pcbc_route` : placement amont exact + routage PCBC (A*)
- **S2** = `pcbc_full` : placement automatique PCBC + routage PCBC
  (stm32 et hier n'ont pas de source amont : S2 uniquement)

Cellule = `nets routés / total, erreurs DRC`.

| Exemple | S0 | S1 | S2 |
|---|---|---|---|
| hackrf | 379 nets, DRC 0 err | **132/379** nets, DRC 526 err | placement KO (auto_place) |
| jetson | 122 nets, DRC 0 err | **25/122** nets, DRC 162 err | placement KO (auto_place) |
| orangecrab | 170 nets, DRC 0 err | ERR (placement_aid: 2 err. placement) | ERR (auto_place: 53 err. placement) |
| stm32_ring | - | - | **72/72** nets, DRC 0 err |
| stm32_square | - | - | ERR (auto_place: chevauchement J1/LED32, pré-existant) |
| hier | - | - | **3/3** nets, DRC 0 err |

## Lecture

- **S0 à 0 erreur partout** : le placement amont (positions/rotations/empreintes
  réelles) est fidèle — garde-fou validé avant tout routage PCBC.
- **S1 partiel sur les grosses cartes denses** (hackrf 132/379, jetson 25/122) :
  le routeur A* actuel ne passe pas tous les nets sur ces cartes très denses
  (cf. commentaires des exemples) — mesure connue, pas un régression.
- **S2** : stm32_ring et hier passent à 100 % ; hackrf/jetson/orangecrab/stm32_square
  butent au placement auto (chevauchements résiduels) — pas de routage dessus.
