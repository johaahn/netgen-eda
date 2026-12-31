#!/usr/bin/env python3
"""netlist2py : genere un script de design pcbc (Python) a partir d'une netlist.

Formats d'entree :
  - KiCad classic `.net`  ($PACKAGES / $NETS / $END)
  - KiCad s-expression `.kicad_net`

Le script genere :
  - reconstruit le schema (composants generiques, IOs = pads du footprint
    trouve dans la librairie KiCad --footprints) ;
  - reconnecte tous les nets de la netlist ;
  - resout les footprints depuis la meme librairie KiCad (set_kicad_lib_root)
    pour le placement/routage : board + auto_place + route_all + check.

Usage :
  python tools/netlist2py.py design.net -o gen_design.py \
      --footprints examples/kicad-footprints \
      --power "J1.A4=VBUS:5.0" --power "J1.A1=GND:0.0" --power "U1.3=V3V3:3.3"

--power REF.PIN=NET:VOLT[:PLAN] : declare une pin d'alimentation (set_power),
ce qui fait aussi apparaitre le plan correspondant (auto_planes).
"""

import argparse
import os
import re
import sys


# ---------------------------------------------------------------- parsing

def parse_net_classic(text):
    """-> (packages, nets) ; packages = [(libclass, footprint, ref, nc)],
    nets = [(netname, [(ref, pin), ...])]"""
    packages, nets = [], []
    section = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line == "$PACKAGES":
            section = "pkg"
            continue
        if line == "$NETS":
            section = "nets"
            continue
        if line == "$END":
            break
        if section == "pkg":
            m = re.match(r"'([^']*)'\s*!\s*'([^']*)'\s*;\s*(\S+)(.*)$", line)
            if m:
                nc = "# NC" in m.group(4)
                packages.append((m.group(1), m.group(2), m.group(3), nc))
        elif section == "nets":
            m = re.match(r"'([^']*)'\s*;\s*(.*)$", line)
            if m:
                pins = []
                for tok in m.group(2).split():
                    ref, _, pin = tok.partition(".")
                    pins.append((ref, pin))
                nets.append((m.group(1), pins))
    return packages, nets


def _sexpr(text, i=0):
    """Mini parseur s-expression -> listes Python."""
    toks = []
    n = len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == "(":
            sub, i = _sexpr(text, i + 1)
            toks.append(sub)
        elif c == ")":
            return toks, i + 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n and text[j] != '"':
                if text[j] == "\\":
                    j += 1
                buf.append(text[j])
                j += 1
            toks.append("".join(buf))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in "()":
                j += 1
            toks.append(text[i:j])
            i = j
    return toks, i


def _find_all(node, key):
    out = []
    for e in node:
        if isinstance(e, list) and e:
            if e[0] == key:
                out.append(e)
            out.extend(_find_all(e, key))
    return out


def _find(node, key):
    for e in node:
        if isinstance(e, list) and e and e[0] == key:
            return e
    return None


def parse_net_sexpr(text):
    root, _ = _sexpr(text)
    packages, nets = [], []
    for comp in _find_all(root, "components"):
        for c in _find_all(comp, "comp"):
            ref = _find(c, "ref")
            fp = _find(c, "footprint")
            dnp = any(p[0] == "property" and len(p) > 2 and p[1] == "DNP"
                      for p in c if isinstance(p, list))
            packages.append((
                _find(c, "value")[1] if _find(c, "value") else "",
                fp[1] if fp else "",
                ref[1] if ref else "?",
                dnp,
            ))
    for nets_node in _find_all(root, "nets"):
        for net in _find_all(nets_node, "net"):
            name = _find(net, "name")
            pins = []
            for node in _find_all(net, "node"):
                r = _find(node, "ref")
                p = _find(node, "pin")
                pins.append((r[1] if r else "?", p[1] if p else "?"))
            nets.append((name[1] if name else "", pins))
    return packages, nets


def parse_netlist(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.endswith(".kicad_net") or text.lstrip().startswith("(export"):
        return parse_net_sexpr(text)
    return parse_net_classic(text)


# ------------------------------------------------------- footprints (standalone)

def kicad_mod_pad_numbers(mod_path):
    """Numeros de pads d'un .kicad_mod, sans dependre de pcbc."""
    with open(mod_path, encoding="utf-8") as f:
        tree, _ = _sexpr(f.read())
    return [str(p[1]).strip('"') for p in _find_all(tree, "pad")]


def footprint_pad_numbers(lib_root, fp_name):
    """Cherche <fp_name>.kicad_mod sous lib_root (recursif, *.pretty)."""
    if not fp_name or not os.path.isdir(lib_root):
        return None
    name = fp_name.partition(":")[2] or fp_name
    for root, _dirs, files in os.walk(lib_root):
        if name + ".kicad_mod" in files:
            return kicad_mod_pad_numbers(os.path.join(root, name + ".kicad_mod"))
    return None


# ---------------------------------------------------------------- generation

def _py_ident(s):
    return re.sub(r"\W", "_", str(s))


def _pin_attr(pin):
    p = _py_ident(pin)
    return p if not p[:1].isdigit() else "P" + p


def generate(packages, nets, out_name, footprints_dir, power, board_wh, grid_mm,
             engine="astar"):
    # pins utilises par composant dans la netlist
    used = {}
    for _name, pins in nets:
        for ref, pin in pins:
            used.setdefault(ref, set()).add(pin)

    comps = []  # (ref, fp_name, pad_numbers, nc)
    for _libclass, fp_name, ref, nc in packages:
        pads = footprint_pad_numbers(footprints_dir, fp_name)
        if pads is None:
            pads = sorted(used.get(ref, ()), key=lambda p: (len(p), p))
        # pins referencees dans la netlist mais absentes du footprint (ex. IO
        # sans numero de pad) -> IO supplementaire sans number
        extra = sorted(used.get(ref, set()) - set(pads), key=lambda p: (len(p), p))
        comps.append((ref, fp_name, pads, extra, nc))

    power_by_refpin = {}
    for spec in power:
        refpin, _, rest = spec.partition("=")
        netname, _, voltplan = rest.partition(":")
        volt, _, plan = voltplan.partition(":")
        ref, _, pin = refpin.partition(".")
        power_by_refpin[(ref, pin)] = (netname, float(volt), plan or "hand")

    L = []
    A = L.append
    A('# Design genere automatiquement depuis une netlist par tools/netlist2py.py.')
    A('# Ne pas editer a la main : modifier la netlist et regenerer.')
    A('')
    A('import os')
    A('import re')
    A('import sys')
    A('')
    A('')
    A('def _py_ident(s):')
    A('    return re.sub(r"\\W", "_", str(s))')
    A('')
    A('')
    A('def _pin_attr(pin):')
    A('    p = _py_ident(pin)')
    A('    return p if not p[:1].isdigit() else "P" + p')
    A('')
    A('import pcbc as ng')
    A('from pcbc import new_schematic, write_netlist')
    A('from pcbc.core.component import Component')
    A('from pcbc.core.io import IO, IOType')
    A('from pcbc.board.project import set_kicad_lib_root')
    A('')
    A(f'set_kicad_lib_root({os.path.abspath(footprints_dir)!r})')
    A('')
    A('')
    A('def build_schematic():')
    A(f'    sch = new_schematic({out_name!r})')
    A('')
    A('    def _mk(ref, fp_name, pads, extra):')
    A('        ios = [IO(_pin_attr(p), IOType.PASSIVE, number=str(p)) for p in pads]')
    A('        ios += [IO(_pin_attr(p), IOType.PASSIVE) for p in extra]')
    A('        c = Component(ios=ios, value=fp_name, footprint=fp_name or None)')
    A('        c.designator = ref')
    A('        return c')
    A('')
    refs = {}
    for ref, fp_name, pads, extra, nc in comps:
        refs[ref] = ref
        A(f'    {ref} = _mk({ref!r}, {fp_name!r}, {pads!r}, {extra!r})')
    A('')
    A('    # --- nets (noms nettoyes ; la netlist d\'origine est en commentaire) ---')
    net_names = {}
    for name, pins in nets:
        if name.upper() in ("/NC", "NC", ""):
            continue
        clean = _py_ident(name.lstrip("/")) or "ANON"
        base, k = clean, 1
        while clean in net_names.values():
            k += 1
            clean = f"{base}_{k}"
        net_names[name] = clean
        A(f'    # netlist: {name!r}')
        for ref, pin in pins:
            if ref not in refs:
                continue
            A(f'    {ref}.{_pin_attr(pin)} = {clean!r}')
    A('')
    A('    # --- alimentations (set_power -> plans auto) ---')
    for (ref, pin), (netname, volt, plan) in sorted(power_by_refpin.items()):
        if ref in refs:
            A(f'    {ref}.{_pin_attr(pin)}.set_power({volt!r}, plan={plan!r})')
            if netname and netname not in net_names.values():
                pass  # le nom de net est pose par la connexion ci-dessus
    A('')
    A('    return sch')
    A('')
    A('')
    A('def main():')
    A('    sch = build_schematic()')
    A(f'    w, h = {board_wh!r}')
    A('    b = ng.board("gen_board.json", width_mm=w, height_mm=h)')
    A('    state = ng.current_board().state')
    A('')
    A('    # placement : 1er connecteur fixe au bord, le reste en grille')
    A('    comps = list(sch.components)')
    A('    anchors = [c for c in comps if (c.designator or "")[0] in "JMH"]')
    A('    rest = [c for c in comps if c not in anchors]')
    A('    if anchors:')
    A('        ng.preplace(anchors[0], x=6, y=h / 2, angle=90)')
    A('    import math')
    A('    cols = max(1, int(math.sqrt(len(rest) * w / max(h, 1))))')
    A('    hints = {}')
    A('    for i, c in enumerate(rest):')
    A('        hints[c] = (12 + (i % cols) * ((w - 20) / max(cols - 1, 1)),')
    A('                    10 + (i // cols) * 12)')
    A('    ng.auto_place(iterations=300, init_positions=hints)')
    A('')
    A('    # vias vers les plans pour les nets d\'alimentation (apres placement)')
    A('    from pcbc.board.drc import _pad_positions')
    A('    for e in state.data["placement"].values():')
    A('        for p in (e.get("footprint") or {}).get("pads", []):')
    A('            if p.get("drill_mm") is None:')
    A('                p["drill_mm"] = 0.0')
    A('    plane_nets = {p["net"] for p in state.data["planes"].values()}')
    A('    for net in plane_nets:')
    A('        vias = [{"x": p["x"], "y": p["y"], "drill_mm": 0.3, "pad_mm": 0.6}')
    A('                for ref, e in state.data["placement"].items()')
    A('                for p in _pad_positions(ref, e) if p.get("net") == net]')
    A('        state.route_net(net, vias=vias)')
    A('')
    A(f'    ENGINE = {engine!r}')
    A(f'    GRID = {grid_mm!r}')
    A('    plane_nets = {p["net"] for p in state.data["planes"].values()}')
    A('    named = [n.name for n in sch.nets if n.name and n.name not in plane_nets]')
    A('    if ENGINE == "astar":')
    A('        ng.route_all(grid_mm=GRID, time_budget_ms=500)')
    A('    else:')
    A('        # moteurs PNS : engine="pns" (port Rust) ou engine="kicad" (oracle C++ vendor)')
    A('        if ENGINE == "kicad":')
    A('            from pcbc.board.pns_kicad import route_kicad')
    A('            results = route_kicad(state, named, grid_mm=GRID)')
    A('        else:')
    A('            import json')
    A('            from pcbc.board.router_rust import pcbc_rust')
    A('            out = json.loads(pcbc_rust.route(json.dumps(')
    A('                {"state": state.data, "route_nets": named, "grid": GRID, "engine": ENGINE}), None))')
    A('            results = out["results"]')
    A('        for net, r in results.items():')
    A('            if not r.get("ok"):')
    A('                continue')
    A('            e = state.data["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})')
    A('            e["segments"] = [{"from": s["from"], "to": s["to"], "layer": s.get("layer", "top"),')
    A('                              "width_mm": s.get("width_mm", 0.2)} for s in r.get("segments", [])]')
    A('            for v in r.get("vias", []):')
    A('                e["vias"].append({"x": v["x"], "y": v["y"], "drill_mm": v.get("drill_mm", 0.3),')
    A('                                  "pad_mm": v.get("pad_mm", 0.6)})')
    A('        print(f"PNS {ENGINE}: " + str(sum(1 for r in results.values() if r.get("ok"))) + "/" + str(len(named)) + " nets OK")')
    A('    violations = ng.check()')
    A('    errors = [v for v in violations if getattr(v, "severity", None) == "error"]')
    A('    placed = len(state.data.get("placement", {}))')
    A('    nets_r = state.data.get("routing", {}).get("nets", {})')
    A('    routed = sum(1 for n in nets_r.values() if n.get("segments") or n.get("vias"))')
    A('    multi = [n for n in sch.nets if len(n.pins) >= 2]  # nets 1 pin = points de test')
    A('    total_nets = len(multi)')
    A('    print(f"PLACED {100.0 * placed / max(len(sch.components), 1):.1f}% ({placed}/{len(sch.components)})")')
    A('    print(f"ROUTED {100.0 * routed / max(total_nets, 1):.1f}% ({routed}/{total_nets} nets multi-pads avec cuivre/vias)")')
    A('    print(f"DRC: {len(errors)} error(s)")')
    A('    for v in violations[:10]:')
    A('        print("DRC:", v.severity, v.rule, v.net, v.message[:80])')
    A(f'    write_netlist({out_name + ".gen.net"!r})')
    A('    return 0 if (placed == len(sch.components) and not errors) else 1')
    A('')
    A('')
    A('if __name__ == "__main__":')
    A('    sys.exit(main())')
    A('')
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="netlist (.net/.kicad_net) -> script pcbc")
    ap.add_argument("netlist")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--footprints", required=True,
                    help="racine de la librairie de footprints KiCad (KICAD_FOOTPRINTS_DIR)")
    ap.add_argument("--name", default=None, help="nom du schema genere")
    ap.add_argument("--power", action="append", default=[],
                    help="REF.PIN=NET:VOLT[:PLAN], ex. --power J1.A1=GND:0.0")
    ap.add_argument("--board", default="160x130", help="WxH en mm (defaut 160x130)")
    ap.add_argument("--grid-mm", type=float, default=0.5)
    ap.add_argument("--engine", default="astar", choices=("astar", "pns", "kicad"),
                    help='moteur de routage: "astar" (A* Rust, defaut), "pns" (port PNS Rust), '
                         '"kicad" (oracle PNS KiCad vendor, libpns_oracle.so)')
    args = ap.parse_args(argv)

    packages, nets = parse_netlist(args.netlist)
    name = args.name or os.path.splitext(os.path.basename(args.netlist))[0]
    w, h = (float(v) for v in args.board.lower().split("x"))
    code = generate(packages, nets, name, args.footprints, args.power, (w, h),
                    args.grid_mm, engine=args.engine)
    with open(args.output, "w", encoding="utf-8") as f:
        f.write(code)
    print(f"genere {args.output}: {len(packages)} composants, "
          f"{sum(1 for n, _ in nets if n.upper() not in ('/NC', 'NC', ''))} nets")
    return 0


if __name__ == "__main__":
    sys.exit(main())
