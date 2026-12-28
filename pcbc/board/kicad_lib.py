"""Chargeur of librarys KiCad : footprints .kicad_mod and symboles .kicad_sym.

Sources officielles : github.com/KiCad/kicad-footprints (folders *.pretty) and
github.com/KiCad/kicad-symbols. On parse the s-expr and on convertit in footprint
pcbc.board : {"w_mm","h_mm","pads":[{"number","x","y","w_mm","h_mm","drill_mm"}]}.
Pads are mapped on nets via the symbole (number of pin -> nom).
"""

import os


def parse_sexpr(text, max_depth=200):
    """Mini-parseur s-expr -> trees Python (list/str).

    Lève toujours ValueError sur entrée corrompue (jamais IndexError /
    RecursionError) : fin de fichier prématurée, parenthèse fermante en trop,
    ou imbrication au-delà de `max_depth`.
    """
    tokens = text.replace("(", " ( ").replace(")", " ) ").split()
    pos = 0

    def parse(depth=0):
        nonlocal pos
        if pos >= len(tokens):
            raise ValueError("fin de fichier inattendue (parenthese ouvrante non fermee)")
        if depth > max_depth:
            raise ValueError("profondeur maximale atteinte (fichier corrompu ?)")
        tok = tokens[pos]
        pos += 1
        if tok == "(":
            node = []
            while True:
                if pos >= len(tokens):
                    raise ValueError("fin de fichier inattendue (parenthese ouvrante non fermee)")
                if tokens[pos] == ")":
                    pos += 1
                    return node
                node.append(parse(depth + 1))
        if tok == ")":
            raise ValueError("parenthesis fermante inattendue")
        return _atom(tok)

    def _atom(tok):
        try:
            return int(tok)
        except ValueError:
            pass
        try:
            return float(tok)
        except ValueError:
            pass
        return tok.strip('"')

    return parse()


def _find(node, key):
    """Premier enfant direct of `node` whose the key is `key`."""
    if isinstance(node, list):
        if node and node[0] == key:
            return node
        for child in node:
            if isinstance(child, list) and child and child[0] == key:
                return child
    return None


def _find_all(node, key):
    out = []
    if isinstance(node, list):
        if node and node[0] == key:
            out.append(node)
        for child in node:
            out.extend(_find_all(child, key))
    return out


def _num(node, default=0.0):
    return float(node) if isinstance(node, (int, float)) else default


def load_kicad_mod(path):
    """Charge a .kicad_mod -> footprint {"w_mm","h_mm","pads":[...]}."""
    with open(path, encoding="utf-8") as f:
        tree = parse_sexpr(f.read())
    pads = []
    for pad in _find_all(tree, "pad"):
        number = str(pad[1]).strip('"')
        shape = pad[2] if len(pad) > 2 else "rect"
        at = _find(pad, "at")
        size = _find(pad, "size")
        drill = _find(pad, "drill")
        drill_v = _num(drill[1]) if drill and len(drill) > 1 else None
        pads.append({
            "number": number,
            "shape": str(shape).strip('"'),
            "x": _num(at[1]) if at and len(at) > 1 else 0.0,
            "y": _num(at[2]) if at and len(at) > 2 else 0.0,
            "w_mm": _num(size[1]) if size and len(size) > 1 else 0.0,
            "h_mm": _num(size[2]) if size and len(size) > 2 else 0.0,
            "size_mm": min(_num(size[1]), _num(size[2])) if size and len(size) > 2 else 1.0,
            "drill_mm": drill_v,
        })
    # encombrement : polygons of layer F.CrtYd, otherwise F.Fab, otherwise bbox of pads
    xs, ys = [], []
    for wanted in ("CrtYd", "Fab"):
        for poly in _find_all(tree, "fp_poly") + _find_all(tree, "fp_line") + _find_all(tree, "fp_rect") + _find_all(tree, "fp_circle"):
            layer = _find(poly, "layer")
            if layer and len(layer) > 1 and wanted in str(layer[1]):
                for pt in _find_all(poly, "xy") + _find_all(poly, "start") + _find_all(poly, "end"):
                    if len(pt) > 2:
                        xs.append(_num(pt[1]))
                        ys.append(_num(pt[2]))
        if xs:
            break
    if not xs:
        for p in pads:
            xs += [p["x"] - p["w_mm"] / 2, p["x"] + p["w_mm"] / 2]
            ys += [p["y"] - p["h_mm"] / 2, p["y"] + p["h_mm"] / 2]
    w = (max(xs) - min(xs)) if xs else 2.0
    h = (max(ys) - min(ys)) if ys else 2.0
    # pads in coordinates centered on the middle of the encombrement
    cx = (max(xs) + min(xs)) / 2 if xs else 0.0
    cy = (max(ys) + min(ys)) / 2 if ys else 0.0
    for p in pads:
        p["x"] -= cx
        p["y"] -= cy
    return {"w_mm": w, "h_mm": h, "pads": pads}


def load_kicad_sym_pins(path, symbol_name=None):
    """Charge a .kicad_sym -> {number of pin: nom} for the symbole requested."""
    with open(path, encoding="utf-8") as f:
        tree = parse_sexpr(f.read())
    for sym in _find_all(tree, "symbol"):
        name = str(sym[1]).strip('"')
        if symbol_name is not None and name != symbol_name:
            continue
        pins = {}
        for pin in _find_all(sym, "pin"):
            num = _find(pin, "number")
            nm = _find(pin, "name")
            if num is not None and nm is not None:
                pins[str(num[1]).strip('"')] = str(nm[1]).strip('"')
        return pins
    return {}


def kicad_footprint(lib_dir, name):
    """Charge `<name>.kicad_mod` in `lib_dir`, a of its `*.pretty`, or in
    recursive under `lib_dir` (root of a clone kicad-footprints)."""
    candidates = [
        os.path.join(lib_dir, name + ".kicad_mod"),
        os.path.join(lib_dir, name, "footprint.kicad_mod"),
    ]
    if os.path.isdir(lib_dir):
        for entry in sorted(os.listdir(lib_dir)):
            if entry.endswith(".pretty"):
                candidates.append(os.path.join(lib_dir, entry, name + ".kicad_mod"))
    for root, _dirs, files in os.walk(lib_dir):
        if name + ".kicad_mod" in files:
            candidates.append(os.path.join(root, name + ".kicad_mod"))
    for candidate in candidates:
        if os.path.exists(candidate):
            return load_kicad_mod(candidate)
    raise FileNotFoundError(f"footprint KiCad introuvable: {name} under {lib_dir}")


def footprint_for_component(lib_dir, kicad_fp_name, pin_net_names):
    """Convertit a footprint KiCad in footprint board, with nets solved by
    number of pin : pin_net_names = {"1": net_objet_ou_nom, ...}."""
    fp = kicad_footprint(lib_dir, kicad_fp_name)
    for pad in fp["pads"]:
        pad["net"] = pin_net_names.get(pad["number"])
    return fp


def footprint_from_component(comp, lib_root):
    """Construit the footprint board of a Component from its attribute
    `footprint` ("Lib:Nom" or "Nom"), in mappant each pad on the pin
    of IO of same number (pad["net"] = PinRef)."""
    lib, sep, fp_name = (comp.footprint or "").partition(":")
    if not sep:
        lib, fp_name = "", lib
    pretty = os.path.join(lib_root, lib + ".pretty") if lib else lib_root
    search_dir = pretty if os.path.isdir(pretty) else lib_root
    fp = kicad_footprint(search_dir, fp_name)
    for pad in fp["pads"]:
        io = next((i for i in comp._ios.values() if i.number == pad["number"]), None)
        pad["net"] = comp._pinrefs[io.name] if io is not None else None
    return fp


_PIN_TYPE_MAP = {
    "input": "entree", "output": "output", "bidirectional": "passive",
    "tri_state": "passive", "passive": "passive", "free": "passive",
    "power_in": "power", "power_out": "power", "open_collector": "output",
    "open_emitter": "output", "unspecified": "passive",
}


class KicadLib:
    """Library KiCad (symboles .kicad_sym + footprints .pretty) :

        lib = kcadlib("kicad-symbols/Device.kicad_sym", footprints_root="kicad-footprints")
        R1 = lib.get("Resistor", value="10k")   # Creates the component : pins + footprint
    """

    def __init__(self, symbols_path, footprints_root=None):
        self.symbols_path = symbols_path
        self.footprints_root = footprints_root
        if footprints_root:
            from .project import set_kicad_lib_root
            set_kicad_lib_root(footprints_root)
        with open(symbols_path, encoding="utf-8") as f:
            self._tree = parse_sexpr(f.read())

    def symbols(self):
        return [str(s[1]).strip('"') for s in _find_all(self._tree, "symbol")
                if len(s) > 1 and isinstance(s[1], str)]

    def _symbol_node(self, name):
        for sym in _find_all(self._tree, "symbol"):
            if len(sym) > 1 and str(sym[1]).strip('"') == name:
                return sym
        raise KeyError(f"symbole introuvable: {name} in {self.symbols_path}")

    def get(self, name, **comp_kwargs):
        """Creates a instance of component from the symbole : pins (IO with
        number), prefix (property Reference), and footprint (property Footprint,
        ex. "Resistor_SMD:R_0603_1608Metric") automatically attached."""
        from ..core.component import Component
        from ..core.io import IO, IOType
        sym = self._symbol_node(name)
        ref_prefix = None
        footprint = None
        for prop in _find_all(sym, "property"):
            if len(prop) > 2:
                key, val = str(prop[1]).strip('"'), str(prop[2]).strip('"')
                if key == "Reference":
                    ref_prefix = val
                elif key == "Footprint":
                    footprint = val
        ios = []
        for pin in _find_all(sym, "pin"):
            if len(pin) < 2:
                continue
            elec = str(pin[1]).strip('"')
            nm = _find(pin, "name")
            num = _find(pin, "number")
            raw_name = str(nm[1]).strip('"') if nm is not None and len(nm) > 1 else ""
            number = str(num[1]).strip('"') if num is not None and len(num) > 1 else None
            io_name = raw_name if raw_name not in ("~", "") else f"pin{number or len(ios) + 1}"
            ios.append(IO(io_name, IOType(_PIN_TYPE_MAP.get(elec, "passive")), number=number))
        cls = type(name, (Component,), {"ref_prefix": ref_prefix or name[0].upper()})
        comp = cls(ios=ios, footprint=footprint, **comp_kwargs)
        return comp


def kcadlib(symbols_path, footprints_root=None):
    """Ouvre a library of symboles KiCad ; `lib.get("Nom")` Creates the component
    complet (pins + footprint) in the schematic current."""
    return KicadLib(symbols_path, footprints_root=footprints_root)
