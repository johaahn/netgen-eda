"""Orchestrateur LLM pour le placement/routage (LangChain, import optionnel).

Le LLM propose des patchs JSON ; la librairie applique, journalise et vérifie
(DRC). LangChain n'est requis que si aucun LLM n'est injecté : passer un simple
callable `llm(prompt: str) -> str` suffit (tests, API directe, autre framework).
"""

import json
import re

from .drc import run_drc
from .render import render_svg
from .state import BoardState

PROMPT_TEMPLATE = """Tu es l'assistant de placement/routage d'une carte électronique.

Étage courant : {stage}
Contraintes de la carte (JSON) : {board}
Placement actuel (JSON) : {placement}
Routage actuel (JSON) : {routing}
Violations DRC à corriger (JSON) : {violations}
Historique récent (JSON) : {history}

Règles :
- Réponds UNIQUEMENT par un patch JSON valide, sans texte autour.
- Ops autorisées : place, move, rotate, unplace, route_net, add_segment,
  remove_segment, add_via, remove_via, remove_net, waive.
- Géométrie en mm, grille de 0.1 mm, segments orthogonaux ou 45°,
  layer "top" ou "bottom", vias explicites entre couches.
- Ne modifie que ce qui est nécessaire pour corriger les violations.

Patch JSON :"""


def default_llm(model="mistral-large-latest", temperature=0.0, **kwargs):
    """Construit un callable LLM via LangChain (import lazy, dépendance optionnelle)."""
    try:
        from langchain.chat_models import init_chat_model
    except ImportError as e:
        raise ImportError(
            "LangChain est requis pour default_llm : pip install langchain langchain-mistralai, "
            "ou injectez votre propre callable llm=..."
        ) from e
    chat = init_chat_model(model, temperature=temperature, **kwargs)

    def llm(prompt):
        return chat.invoke(prompt).content

    return llm


def extract_patch(text):
    """Extrait le premier bloc JSON d'une réponse LLM (tolère les balises ```json)."""
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"aucun patch JSON trouvé dans la réponse LLM: {text[:200]!r}")


_OPS = {
    "place", "move", "rotate", "unplace", "route_net",
    "add_segment", "remove_segment", "add_via", "remove_via",
    "remove_net", "waive",
}


def apply_patch(state, patch):
    """Applique un patch LLM sur le BoardState (chaque op est journalisée).

    Retourne la liste des ops appliquées. Lève ValueError sur op inconnue.
    """
    if isinstance(patch, str):
        patch = extract_patch(patch)
    ops = patch.get("ops") if isinstance(patch, dict) else patch
    if not isinstance(ops, list):
        raise ValueError("patch invalide: 'ops' doit être une liste")
    applied = []
    for op in ops:
        name = op.get("op")
        if name not in _OPS:
            raise ValueError(f"op inconnue: {name!r} (autorisées: {sorted(_OPS)})")
        args = {k: v for k, v in op.items() if k != "op"}
        getattr(state, name)(**args)
        applied.append(name)
    return applied


class BoardAgent:
    """Boucle LLM -> patch -> DRC au-dessus d'un BoardState.

    - `llm` : callable `str -> str` (LangChain via `default_llm`, ou autre).
    - `vision_llm` : callable optionnel (prompt, image_path) pour une
      vérification visuelle du rendu SVG/PNG de la carte.
    """

    def __init__(self, state, llm=None, vision_llm=None, max_iterations=5, expected_nets=None):
        self.state = state if isinstance(state, BoardState) else BoardState(state)
        self.llm = llm or default_llm()
        self.vision_llm = vision_llm
        self.max_iterations = max_iterations
        self.expected_nets = expected_nets

    def _prompt(self, stage):
        d = self.state.data
        tail = d["history"][-20:]
        return PROMPT_TEMPLATE.format(
            stage=stage,
            board=json.dumps(d["board"], ensure_ascii=False),
            placement=json.dumps(d["placement"], ensure_ascii=False),
            routing=json.dumps(d["routing"], ensure_ascii=False),
            violations=json.dumps(d["drc"]["violations"], ensure_ascii=False),
            history=json.dumps(tail, ensure_ascii=False),
        )

    def step(self, stage):
        """Un cycle : prompt LLM -> patch -> applique -> DRC -> retourne les violations."""
        raw = self.llm(self._prompt(stage))
        patch = extract_patch(raw)
        apply_patch(self.state, patch)
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        return violations

    def run_stage(self, stage, checkpoint=None):
        """Itère jusqu'à DRC clean (ou max_iterations). Retourne les violations finales."""
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        iterations = 0
        while violations and iterations < self.max_iterations:
            violations = self.step(stage)
            iterations += 1
        if checkpoint and not violations:
            self.state.checkpoint(checkpoint)
        return violations

    def vision_check(self, image_path, question="La carte respecte-t-elle les bonnes pratiques de placement ?"):
        """Analyse d'image : envoie le rendu de la carte à un modèle vision.

        Le SVG est d'abord rendu via `render_svg` ; convertir en PNG côté
        appelant si le modèle vision n'accepte que des images raster.
        """
        if self.vision_llm is None:
            raise ValueError("vision_llm non fourni à BoardAgent")
        render_svg(self.state, image_path)
        return self.vision_llm(question, image_path)
