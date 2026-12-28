from ..core.component import Component
from ..core.io import IO, IOType


class MountingHole(Component):
    """Trou de fixation.

    - `plated=True` (défaut) : trou **métallisé** (PTH) — composant à part
      entière du design : pin `MH` (reliable par ex. à GND), présent dans la
      BOM, le perçage est PLATED dans le drill Excellon.
    - `plated=False` : trou **non métallisé** (NPTH) — uniquement au niveau
      placement (géométrie perçage NPTH + cavité STEP), exclu de la BOM
      (`mounted=False`), sans pin.

    `diameter_mm` = diamètre du perçage, `pad_mm` = diamètre du pad cuivre
    (défaut diamètre + 1.0 mm de anneau).
    """

    ref_prefix = "H"

    def __init__(self, diameter_mm=3.2, plated=True, pad_mm=None, value=None, **kw):
        from ..board.footprint import Footprint
        d = float(diameter_mm)
        if d <= 0:
            raise ValueError("MountingHole: diameter_mm doit être > 0")
        pad_d = float(pad_mm) if pad_mm is not None else d + 1.0
        if pad_d <= d:
            raise ValueError("MountingHole: pad_mm doit être > diameter_mm")
        if plated:
            ios = [IO("MH", IOType.GROUND, number="1")]
            kw.setdefault("mounted", True)
        else:
            ios = []
            kw["mounted"] = False  # NPTH : uniquement placement, pas dans la BOM
        super().__init__(ios=ios, value=value if value is not None else f"M{d:g}", **kw)
        fp = Footprint(pad_d, pad_d)
        fp.pad("1", x=0.0, y=0.0, size_mm=pad_d, drill_mm=d, plated=plated)
        self.default_footprint = fp
