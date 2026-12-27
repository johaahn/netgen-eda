"""Impédance contrôlée — modèle microstrip (approximation Hammerstad)."""

import math


def _effective_er(er, w_over_h):
    if w_over_h <= 1.0:
        return (er + 1) / 2 + (er - 1) / 2 * (1 + 12 / w_over_h) ** -0.5
    return (er + 1) / 2 + (er - 1) / 2 * (1 + 12 / w_over_h) ** -0.5 \
        - 0  # même formule, w/h grand gérée par la formule Z0 ci-dessous


def microstrip_impedance(width_mm, h_mm, er, t_mm=0.035):
    """Z0 (ohm) d'une microstrip de largeur `width_mm`, substrat h_mm, er, cuivre t_mm."""
    # correction d'épaisseur de cuivre (Hammerstad)
    if t_mm > 0 and h_mm > 0:
        dw = (t_mm / math.pi) * math.log(1 + 4 * h_mm / t_mm) if t_mm < h_mm else 0.0
        w_eff = width_mm + dw
    else:
        w_eff = width_mm
    u = w_eff / h_mm
    eeff = _effective_er(er, u)
    if u <= 1.0:
        z0 = (60 / math.sqrt(eeff)) * math.log(8 / u + 0.25 * u)
    else:
        z0 = (120 * math.pi) / (math.sqrt(eeff) * (u + 1.393 + 0.667 * math.log(u + 1.444)))
    return z0


def width_for_impedance(z0_ohm, h_mm, er, t_mm=0.035):
    """Largeur de piste (mm) pour obtenir Z0 sur un substrat h_mm / er / cuivre t_mm.

    Inversion numérique par dichotomie de `microstrip_impedance`.
    """
    lo, hi = 0.01, 10 * h_mm
    for _ in range(80):
        mid = (lo + hi) / 2
        if microstrip_impedance(mid, h_mm, er, t_mm) > z0_ohm:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def stackup_of(state):
    """Stackup déclaré sur la carte : {er, h_mm, t_mm} (défaut FR4 2 couches)."""
    board = state.data["board"]
    stackup = board.get("stackup", {})
    return {
        "er": float(stackup.get("er", 4.5)),
        "h_mm": float(stackup.get("h_mm", 1.6)),
        "t_mm": float(stackup.get("t_mm", 0.035)),
    }
