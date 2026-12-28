"""Footprints at the level of langage : builder `Footprint` chainable, without dict inline.

    fp = ng.footprint(4.0, 2.0)              # encombrement w_mm x h_mm
    fp.pad("1", net=R1.pin1, x=-2, y=0, size_mm=1.0)      # pad rond
    fp.pad("2", net=gnd,      x= 2, y=0, shape="rect", w_mm=1.6, h_mm=0.8)  # pad rect
    ng.preplace(R1, x=10, y=10, footprint=fp)           # accepte the object Footprint
"""


class Footprint:
    """Footprint of component : encombrement (w_mm x h_mm) + pads.

    The dict product (`to_dict()`) is exactement the structure `footprint`
    attendue by `place`/`preplace` : `{"w_mm", "h_mm", "pads": [...]}`.
    """

    def __init__(self, w_mm, h_mm):
        self.w_mm = float(w_mm)
        self.h_mm = float(h_mm)
        if self.w_mm <= 0 or self.h_mm <= 0:
            raise ValueError("Footprint: w_mm and h_mm doivent to be > 0")
        self.pads = []

    def pad(self, number, net=None, x=0.0, y=0.0, size_mm=None,
            shape="circle", w_mm=None, h_mm=None, drill_mm=None,
            mask=True, mask_opening_mm=None, plated=True):
        """Ajoute a pad (chainable). Rond : `size_mm` ; rectangulaire :
        `shape="rect", w_mm=..., h_mm=...`. `drill_mm` = pad crossing (THT) ;
        `plated=False` = trou non métallisé (NPTH, ex. trou de fixation)."""
        if shape == "circle":
            if size_mm is None:
                size_mm = 1.0
            if float(size_mm) <= 0:
                raise ValueError("Footprint.pad: size_mm doit to be > 0")
            pad = {"number": str(number), "net": net,
                   "x": float(x), "y": float(y), "size_mm": float(size_mm)}
        elif shape == "rect":
            if w_mm is None or h_mm is None or float(w_mm) <= 0 or float(h_mm) <= 0:
                raise ValueError("Footprint.pad: rect exige w_mm > 0 and h_mm > 0")
            pad = {"number": str(number), "net": net,
                   "x": float(x), "y": float(y), "shape": "rect",
                   "w_mm": float(w_mm), "h_mm": float(h_mm)}
        else:
            raise ValueError(f"Footprint.pad: shape inconnu {shape!r} (circle|rect)")
        if drill_mm is not None:
            if float(drill_mm) <= 0 or float(drill_mm) >= pad.get("size_mm", pad.get("w_mm", 1.0)):
                raise ValueError("Footprint.pad: 0 < drill_mm < diameter of pad required")
            pad["drill_mm"] = float(drill_mm)
            if not plated:
                pad["plated"] = False
        if mask is False:
            pad["mask"] = False          # pad exposed : ouverture masque forced
        if mask_opening_mm is not None:
            pad["mask_opening_mm"] = float(mask_opening_mm)
        self.pads.append(pad)
        return self

    def to_dict(self):
        return {
            "w_mm": self.w_mm,
            "h_mm": self.h_mm,
            "pads": [dict(p) for p in self.pads],
        }


def footprint(w_mm, h_mm):
    """Creates a builder of footprint (encombrement w_mm x h_mm), chainable :
    `ng.footprint(4, 2).pad("1", net=..., x=-2, size_mm=1).pad("2", ...)`."""
    return Footprint(w_mm, h_mm)
