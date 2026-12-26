"""Land patterns inspirés de l'IPC-7351 (valeurs nominales approchées, publiques) : empreintes standard
par boîtier, générées directement au niveau langage.

    fp = ng.land_pattern("0603")                    # 2 pads, pitch nominal
    fp = ng.land_pattern("SOIC-8", nets=[...])      # 8 pads, 2 rangées
    ng.preplace(U1, x=10, y=10, footprint=fp)

Cotes nominales (body = boîtier, pitch = entraxe des pads, pad = w x h,
courtyard = encombrement + marge). Les valeurs min/max réelles de l'IPC-7351
sont plus fines ; ici ce sont les cotes nominales usuelles (comme KiCad).
"""

from .footprint import Footprint

# Boîtiers connus : cotes du boîtier (body) + entraxe des terminaisons (pitch).
# La taille des pads est CALCULÉE (filets IPC-7351), pas tabulée.
LAND_PATTERNS = {
    "0402": {"body": (1.00, 0.50), "pitch": 0.50},
    "0603": {"body": (1.60, 0.80), "pitch": 0.90},
    "0805": {"body": (2.00, 1.25), "pitch": 1.45},
    "1206": {"body": (3.20, 1.60), "pitch": 2.80},
    # 2 rangées : SOIC-8 (body 4.9 x 3.9, pitch 1.27, rangées à ±1.905)
    "SOIC-8": {"body": (4.90, 3.90), "pitch": 1.27, "rows": 2, "row_span": 3.81, "npins": 8},
    # QFN-16 3x3 : pitch 0.5 + thermal pad
    "QFN-16_3x3": {"body": (3.00, 3.00), "pitch": 0.50, "rows": 4, "row_span": 2.60,
                   "npins": 16, "thermal": (1.60, 1.60)},
}

# Filets de soudure usuels inspirés de l'IPC-7351 (nominal, mm) : toe = extérieur, heel = intérieur,
# side = latéral. Utilisés pour dériver la taille des pads.
FILLETS_2PIN = {"toe": 0.35, "heel": 0.15, "side": 0.10}
FILLETS_IC = {"toe": 0.60, "heel": 0.25, "side": 0.05}


def land_pattern_2pin(body_w, body_h, pitch, nets=None, fillets=None):
    """Land pattern 2 broches dérivé des cotes (méthode usuelle inspirée de l'IPC-7351) :
    - pad en x (longueur) = body_w/2 + toe + heel  (le pad dépasse du boîtier
      côté extérieur (toe) et remonte sous la terminaison côté intérieur (heel)) ;
    - pad en y (largeur) = body_h + 2 * side ;
    - entraxe des pads = pitch (entraxe des terminaisons)."""
    f = dict(FILLETS_2PIN)
    if fillets:
        f.update(fillets)
    pad_x = body_w / 2.0 + f["toe"] + f["heel"]
    pad_y = body_h + 2 * f["side"]
    fp = Footprint(pitch + pad_x + 0.5, pad_y + 0.5)
    nets = list(nets) if nets else [None, None]
    for i, x in enumerate((-pitch / 2.0, pitch / 2.0)):
        fp.pad(str(i + 1), net=nets[i] if i < len(nets) else None,
               x=x, y=0, shape="rect", w_mm=pad_x, h_mm=pad_y)
    return fp


def land_pattern_ic(body_w, body_h, pitch, npins, row_span, nets=None,
                     thermal=None, fillets=None):
    """Land pattern CI 2 rangées (SOIC/QFN) dérivé des cotes (méthode usuelle inspirée IPC-7351) :
    - pad en x (largeur) = pitch * 0.5 ; pad en y (longueur) = body_h/2 - row_span/2
      + toe + heel... ici : (body_h - row_span)/2 + toe + heel côté rangée ;
    - rangées écartées de row_span ; thermal pad optionnel (QFN)."""
    f = dict(FILLETS_IC)
    if fillets:
        f.update(fillets)
    pad_w = pitch * 0.5
    pad_h = (body_h - row_span) / 2.0 + f["toe"] + f["heel"]
    fp = Footprint(body_w + 2 * pad_w + 0.5, body_h + 2 * f["side"] + 0.5)
    per_row = npins // 2
    nets = list(nets) if nets else [None] * npins
    for i in range(npins):
        row = 0 if i < per_row else 1
        idx = i if row == 0 else i - per_row
        x = (idx - (per_row - 1) / 2.0) * pitch
        y = -row_span / 2 if row == 0 else row_span / 2
        fp.pad(str(i + 1), net=nets[i] if i < len(nets) else None,
               x=x, y=y, shape="rect", w_mm=pad_w, h_mm=pad_h)
    if thermal:
        fp.pad("TP", net=None, x=0, y=0, shape="rect", w_mm=thermal[0], h_mm=thermal[1])
    return fp


def land_pattern(name, nets=None):
    """Footprint IPC-7351 nominal pour le boîtier `name` (ex. "0603", "SOIC-8").
    `nets` : liste de nets (ou PinRef) assignés aux pads dans l'ordre 1..n."""
    if name not in LAND_PATTERNS:
        raise ValueError(f"land pattern inconnu: {name!r} (dispo: {sorted(LAND_PATTERNS)})")
    spec = LAND_PATTERNS[name]
    bw, bh = spec["body"]
    if spec.get("rows", 1) == 1:
        return land_pattern_2pin(bw, bh, spec["pitch"], nets=nets)
    return land_pattern_ic(bw, bh, spec["pitch"], spec["npins"], spec["row_span"],
                            nets=nets, thermal=spec.get("thermal"))
