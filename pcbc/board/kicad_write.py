"""Writing of librarys compatibles KiCad (ouvrables in KiCad 8) :

- `ng.lib("mylib")` : `ComponentLib` Python -> `lib.add(...)` -> `lib.save(...)`
  product a `.kicad_sym` (format KiCad 8 complet : version/generator, unit
  graphique, propertys Reference/Footprint, pins with at/length/name/number)
  and possibly a folder `*.pretty` of `.kicad_mod` for the footprints
  construites with `ng.footprint(...)`.
- Round-trip garanti with the lecteur : `kcadlib(path).get(name)` relit the
  file Written (same pins, prefix, footprint).
"""

import os

from .footprint import Footprint

# IOType pcbc -> type electrical KiCad
_ELEC_MAP = {
    "passive": "passive",
    "entree": "input",
    "output": "output",
    "input": "input",
    "output": "output",
    "power": "power_in",
    "ground": "power_in",
    "power_in": "power_in",
    "power_out": "power_out",
    "nc": "no_connect",
    "no_connect": "no_connect",
}

_SYM_VERSION = "20231120"
_MOD_VERSION = "20221018"


def _q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _pin_line(number, name, elec, x, y, angle):
    return (
        f'    (pin {elec} line (at {x:.3f} {y:.3f} {angle}) (length 2.54)\n'
        f'      (name {_q(name)} (effects (font (size 1.27 1.27))))\n'
        f'      (number {_q(number)} (effects (font (size 1.27 1.27)))))'
    )


def symbol_to_kicad_sym(sym):
    """A symbole -> text s-expr of a (symbol ...) KiCad 8 complet."""
    name = sym["name"]
    w = sym.get("symbol_w_mm", 5.08)
    h = sym.get("symbol_h_mm", 5.08)
    lines = [
        f'  (symbol {_q(name)}',
        '    (pin_names (offset 1.016))',
        '    (in_bom yes)',
        '    (on_board yes)',
        f'    (property "Reference" {_q(sym.get("ref", name[0].upper()))} '
        f'(at 0 {h / 2 + 1.27:.2f} 0) (effects (font (size 1.27 1.27))))',
        f'    (property "Value" {_q(sym.get("value", name))} '
        f'(at 0 {-h / 2 - 1.27:.2f} 0) (effects (font (size 1.27 1.27))))',
    ]
    if sym.get("footprint"):
        lines.append(
            f'    (property "Footprint" {_q(sym["footprint"])} (at 0 0 0) '
            '(effects (font (size 1.27 1.27)) hide yes))'
        )
    if sym.get("datasheet"):
        lines.append(
            f'    (property "Datasheet" {_q(sym["datasheet"])} (at 0 0 0) '
            '(effects (font (size 1.27 1.27)) hide yes))'
        )
    if sym.get("description"):
        lines.append(
            f'    (property "Description" {_q(sym["description"])} (at 0 0 0) '
            '(effects (font (size 1.27 1.27)) hide yes))'
        )
    lines.append(f'    (symbol {_q(name + "_0_1")}')
    lines.append(
        f'      (rectangle (start {-w / 2:.3f} {-h / 2:.3f}) (end {w / 2:.3f} {h / 2:.3f}) '
        '(stroke (width 0.254) (type default)) (fill (type background)))'
    )
    pins = sym.get("pins", [])
    n = max(1, len(pins))
    for i, (number, pname, elec) in enumerate(pins):
        y = (i - (n - 1) / 2.0) * 2.54
        if i % 2 == 0:
            lines.append(_pin_line(number, pname, _ELEC_MAP.get(elec, "passive"), -w / 2 - 2.54, y, 0))
        else:
            lines.append(_pin_line(number, pname, _ELEC_MAP.get(elec, "passive"), w / 2 + 2.54, y, 180))
    lines.append('    )')
    lines.append('  )')
    return "\n".join(lines)


def write_kicad_sym(symbols, path):
    """Written a library of symboles .kicad_sym complete (KiCad 8)."""
    body = "\n".join(symbol_to_kicad_sym(s) for s in symbols)
    content = (
        "(kicad_symbol_lib\n"
        f'  (version {_SYM_VERSION})\n'
        '  (generator "pcbc")\n'
        f"{body}\n"
        ")\n"
    )
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return content


def _uuid(tag):
    """UUID déterministe dérivé d'une chaîne (déterminisme des exports)."""
    import hashlib
    u = hashlib.md5(tag.encode()).hexdigest()
    return f"{u[0:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:32]}"


def footprint_to_kicad_mod(fp, name):
    """A Footprint (builder §21) -> text .kicad_mod (KiCad 8)."""
    w, h = fp.w_mm, fp.h_mm
    m = 0.25  # marge courtyard
    tht = any("drill_mm" in p for p in fp.pads)
    attr = "through_hole" if tht else "smd"
    lines = [
        f'(footprint {_q(name)}',
        f'  (version {_MOD_VERSION})',
        '  (generator "pcbc")',
        '  (layer "F.Cu")',
        f'  (uuid {_uuid("pcbc-fp:" + name)})',
        f'  (attr smd)',
        f'  (fp_text reference "REF**" (at 0 {-h / 2 - 1.5:.2f}) (layer "F.SilkS") '
        '(effects (font (size 1 1) (thickness 0.15))))',
        f'  (fp_text value {_q(name)} (at 0 {h / 2 + 1.5:.2f}) (layer "F.FabS") '
        '(effects (font (size 1 1) (thickness 0.15))))',
        f'  (fp_rect (start {-w / 2 - m:.3f} {-h / 2 - m:.3f}) (end {w / 2 + m:.3f} {h / 2 + m:.3f}) '
        '(stroke (width 0.05) (type solid)) (fill none) (layer "F.CrtYd"))',
    ]
    tht = any("drill_mm" in p for p in fp.pads)
    for pad in fp.pads:
        at = f'(at {pad["x"]:.3f} {pad["y"]:.3f})'
        drill = f' (drill {pad["drill_mm"]:.3f})' if "drill_mm" in pad else ""
        puid = _uuid(f"pcbc-pad:{name}:{pad['number']}")
        if pad.get("shape") == "rect":
            lines.append(
                f'  (pad {_q(pad["number"])} smd rect {at} (size {pad["w_mm"]:.3f} {pad["h_mm"]:.3f})'
                f' (layers "F.Cu" "F.Paste" "F.Mask") (uuid {puid}))'
            )
        else:
            d = pad["size_mm"]
            kind = "thru_hole" if drill else "smd"
            layers = '"F.Cu" "B.Cu" "F.Mask" "B.Mask"' if drill else '"F.Cu" "F.Paste" "F.Mask"'
            lines.append(
                f'  (pad {_q(pad["number"])} {kind} circle {at} (size {d:.3f} {d:.3f}){drill}'
                f' (layers {layers}) (uuid {puid}))'
            )
    lines.append(")")
    return "\n".join(lines) + "\n"


def write_kicad_mod(fp, name, path):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    content = footprint_to_kicad_mod(fp, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    return content


class ComponentLib:
    """Library of components created in Python, exportable in .kicad_sym (+ .pretty).

        lib = ng.lib("mylib")
        lib.add("Resistor0603", ref="R", value="Resistor",
               footprint="Resistor_SMD:R_0603_1608Metric",
               pins=[("1", "~", "passive"), ("2", "~", "passive")])
        lib.add("MyConn", ref="J", pins=[("1", "SIG", "passive")],
               fp=ng.footprint(8, 8).pad("1", x=0, y=-3, size_mm=1.6))
        lib.save("userlib.kicad_sym", pretty_dir="mylib.pretty")
    """

    def __init__(self, name):
        self.name = name
        self.symbols = []

    def add(self, name, ref=None, pins=(), footprint=None, fp=None, value=None,
            datasheet=None, description=None, **props):
        """Ajoute a component. `pins` = [(number, nom, type_elec), ...].
        `fp` = object Footprint (§21) : Written also a .kicad_mod in pretty_dir
        and renseigne the property Footprint "<lib>:<name>"."""
        sym = {
            "name": name,
            "ref": ref or name[0].upper(),
            "pins": [(str(n), str(pn), str(el)) for n, pn, el in pins],
            "value": value or name,
            "datasheet": datasheet,
            "description": description or f"{name} (pcbc lib {self.name})",
            "footprint": footprint,
            "fp": fp if isinstance(fp, Footprint) else None,
        }
        if sym["fp"] is not None and footprint is None:
            sym["footprint"] = f"{self.name}:{name}"
        for k, v in props.items():
            sym[k] = v
        self.symbols.append(sym)
        return sym

    def save(self, sym_path, pretty_dir=None):
        """Written the .kicad_sym ; if `pretty_dir`, Written also the .kicad_mod
        of symboles ayant a `fp` (folder <lib>.pretty). Returns the paths."""
        write_kicad_sym(self.symbols, sym_path)
        written = [sym_path]
        if pretty_dir is not None:
            os.makedirs(pretty_dir, exist_ok=True)
            for sym in self.symbols:
                if sym.get("fp") is not None:
                    fp_name = sym["footprint"].split(":", 1)[1]
                    p = os.path.join(pretty_dir, fp_name + ".kicad_mod")
                    write_kicad_mod(sym["fp"], fp_name, p)
                    written.append(p)
        return written


def lib(name):
    """Creates a library of components Python exportable KiCad : `ng.lib(...)`."""
    return ComponentLib(name)
