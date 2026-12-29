# Carnet d'exigences (à relire à chaque étape)

## Architecture
- R1. **Un seul routeur, en Rust** (`pcbc_rust`). Aucun code Python ne fait de
  logique de routage (payload, chaînage, vérification) : le Python charge le
  state JSON, appelle `route_nets` / `remove_nets`, sauve le JSON.
- R2. **Grille et buffers alloués une seule fois à l'amorçage** (par carte) :
  zéro allocation par itération d'A* (mécanisme `gen` / statiques REUSE, BASE,
  ROUTED, HALO). Pas de réallocation de grille entre les itérations.
- R3. **Une seule grille de routage** pour tout S2/S3 (grille fine, ex. 0,05 mm) ;
  pas de changement de grille en cours de route.
- R4. API routeur : router **plusieurs nets d'un coup**, **un seul net**, ou
  **enlever un net** (rip-up) — `route_nets(state, nets=[...])`,
  `route_nets(state, nets=["X"])`, `remove_nets(state, nets=[...])`.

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
