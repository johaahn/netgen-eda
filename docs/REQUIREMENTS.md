# Carnet d'exigences (à relire à chaque étape)

## Architecture
- R1. **Un seul routeur, en Rust** (`pcbc_rust`), deux entrées et RIEN d'autre :
  `route(state, route_nets=[...], remove=[...])` (plusieurs nets, un seul, ou
  rip-up avant) et `unroute(state, nets=[...])`. Aucun code Python ne fait de
  logique de routage : le Python charge le state JSON, appelle `route` /
  `unroute`, sauve le JSON. Le DRC aussi a une entrée Rust unique : `drc_check`.
- R2. **Grille et buffers alloués une seule fois à l'amorçage** (par carte) :
  zéro allocation par itération d'A* (mécanisme `gen` / statiques REUSE, BASE,
  ROUTED, HALO). Pas de réallocation de grille entre les itérations.
- R3. **Une seule grille de routage** pour tout S2/S3 (grille fine, ex. 0,05 mm) ;
  pas de changement de grille en cours de route.
- R4. API routeur = `route()` / `unroute()` uniquement (voir R1).

## Routage
- R5. L'A* ne doit **jamais** produire d'erreur DRC : vérification exacte
  post-A* (géométrie continue) + retry avec obstacle élargi, interne au Rust.
- R6. DRC = 0 erreur en sortie de routage.
- R7. Le routeur ne refait jamais tout : on reprend toujours du dernier state
  sauvé ; on ne reteste que les nets en échec. Ne relancer depuis zéro que si
  le code du routeur change.
- R8. Pas de rip-up/reroute en boucle : l'humain route sans rip-up — c'est la
  stratégie (ordre, fanout, couches) qui fait 100 %, pas l'algorithme.

## Langage / netlist
- R9. Toute pin non connectée doit être rattachée à la constante `NC`
  (obligation, aucun pin oublié) ; les nets monopad et `NC` ne sont **pas**
  comptés dans les nets à router.
- R10. DRC de stade `design` : pin non connectée (et pas NC) → erreur ;
  deux pins `output` sur un même net → erreur.

## Scénarios
- R11. S1 = référence routée à la main. Exercice différentiel : rip chaque net de
  S1 et le re-router avec le routeur dans le contexte S1 ; tout échec = bug
  routeur. Objectif : 315/315. **S2/S3 ne démarrent que quand S1 est à 100 %.**
- R12. S2 = placement référence + routage auto. S3 = placement auto
  (`placement_source` = modèle) + routage auto, sans aucune référence S1/S2.
- R13. La méthodologie doit être **générique** : aucun nom de carte/net/composant
  dans les règles (docs/STRATEGY_INVENTORY.md, AGENTS.md §5).

## Tests
- R14. **Tous les tests sont e2e** : ils passent par les mêmes fonctions Rust
  que les scénarios complets (`route`, `unroute`, `drc_check`). Aucun mock, aucun
  hack pour faire passer un test.
- R15. **Les ~300 tests DRC de KiCad sont portés**, pas écartés : inventaire
  P0/P1/P2, chaque test = un state JSON → `drc_check` → assert. Ils complètent
  les 329 tests pcbc existants (qui restent à migrer sur l'API Rust unique).
