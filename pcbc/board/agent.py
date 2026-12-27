"""Orchestrateur LLM for placement/routing (LangChain, import optionnel).

The LLM propose of patchs JSON ; the library applies, journalise and checks
(DRC). LangChain not is required that if no LLM not is injected : happen a simple
callable `llm(prompt: str) -> str` suffit (tests, API directe, other framework).
"""

import json
import re

from .drc import run_drc
from .render import render_svg
from .state import BoardState

PROMPT_TEMPLATE = """Tu es the assistant of placement/routing of a board electronic.

Stage current : {stage}
Constraints of the board (JSON) : {board}
Placement actuel (JSON) : {placement}
Routing actuel (JSON) : {routing}
Violations DRC to corriger (JSON) : {violations}
Historique recent (JSON) : {history}

Rules :
- Answer ONLY by a patch JSON valide, without text around.
- Ops allowed : place, move, rotate, unplace, route_net, add_segment,
  remove_segment, add_via, remove_via, remove_net, waive.
- Geometry in mm, grille of 0.1 mm, segments orthogonaux or 45°,
  layer "top" or "bottom", vias explicites between layers.
- Not modifie that this which is necessary for corriger the violations.

Patch JSON :"""


def default_llm(model="mistral-large-latest", temperature=0.0, **kwargs):
    """Construit a callable LLM via LangChain (import lazy, dependency optionnelle)."""
    try:
        from langchain.chat_models import init_chat_model
    except ImportError as e:
        raise ImportError(
            "LangChain is required for default_llm : pip install langchain langchain-mistralai, "
            "or injectez your propre callable llm=..."
        ) from e
    chat = init_chat_model(model, temperature=temperature, **kwargs)

    def llm(prompt):
        return chat.invoke(prompt).content

    return llm


def extract_patch(text):
    """Extrait the premier block JSON of a response LLM (tolerates the tags ```json)."""
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return json.loads(match.group(0))
    raise ValueError(f"no patch JSON found in the response LLM: {text[:200]!r}")


_OPS = {
    "place", "move", "rotate", "unplace", "route_net",
    "add_segment", "remove_segment", "add_via", "remove_via",
    "remove_net", "waive",
}


def apply_patch(state, patch):
    """Applies a patch LLM on the BoardState (each op is logged).

    Returns the list of ops applied. Raises ValueError on op unknown.
    """
    if isinstance(patch, str):
        patch = extract_patch(patch)
    ops = patch.get("ops") if isinstance(patch, dict) else patch
    if not isinstance(ops, list):
        raise ValueError("patch invalide: 'ops' doit to be a list")
    applied = []
    for op in ops:
        name = op.get("op")
        if name not in _OPS:
            raise ValueError(f"op unknown: {name!r} (allowed: {sorted(_OPS)})")
        args = {k: v for k, v in op.items() if k != "op"}
        getattr(state, name)(**args)
        applied.append(name)
    return applied


class BoardAgent:
    """Boucle LLM -> patch -> DRC above of a BoardState.

    - `llm` : callable `str -> str` (LangChain via `default_llm`, or other).
    - `vision_llm` : callable optionnel (prompt, image_path) for a
      check visuelle of rendu SVG/PNG of the board.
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
        """A cycle : prompt LLM -> patch -> applies -> DRC -> returns the violations."""
        raw = self.llm(self._prompt(stage))
        patch = extract_patch(raw)
        apply_patch(self.state, patch)
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        return violations

    def run_stage(self, stage, checkpoint=None):
        """Iterates until DRC clean (or max_iterations). Returns the violations finales."""
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        iterations = 0
        while violations and iterations < self.max_iterations:
            violations = self.step(stage)
            iterations += 1
        if checkpoint and not violations:
            self.state.checkpoint(checkpoint)
        return violations

    def vision_check(self, image_path, question="The board respecte-t-she the good pratiques of placement ?"):
        """Analyse of image : envoie the rendu of the board to a model vision.

        The SVG is of abord rendu via `render_svg` ; convertir in PNG Side
        appelant if the model vision not accepte that of images raster.
        """
        if self.vision_llm is None:
            raise ValueError("vision_llm no provided to BoardAgent")
        render_svg(self.state, image_path)
        return self.vision_llm(question, image_path)
