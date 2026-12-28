"""Génère `examples/hackrf_upstream_full.json` : TOUS les nets et composants
(footprints, pads, nets de pads, positions/rotations exactes en degrés) plus le
routage (segments/vias) et les zones cuivre extraits du .kicad_pcb amont
HackRF One :

    https://github.com/greatscottgadgets/hackrf
    hardware/hackrf-one/hackrf-one.kicad_pcb  (licence GPL-2.0)

Usage :
    python gen_hackrf_upstream.py [chemin/hackrf-one.kicad_pcb]

Le fichier par défaut est recherché dans un clone amont local ; sinon le
télécharger via le connecteur GitHub (greatscottgadgets/hackrf).

Normalisation (comme hackrf_upstream_layout.py) :
    x' = x - 60 ;  y' = 175 - y (Y inversé) ;  rot' = (-rot) mod 360
    F.Cu -> L1 ... B.Cu -> L4 (board 4 couches L1..L4)
Les rotations en degrés (ex. ±45°, ±135°) sont conservées TELLES QUELLES :
ce sont les composants tournés dont les pads ne sont pas sur la grille.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(HERE, "hackrf_upstream_full.json")

# Origine de la normalisation (outline amont 60..180 x 100..175 mm)
ORIGIN_X, ORIGIN_YMAX = 60.0, 175.0

# board 4 couches pcbc : L1=F.Cu, L2=In1.Cu, L3=In2.Cu, L4=B.Cu
LAYER_MAP = {"F.Cu": "L1", "In1.Cu": "L2", "In2.Cu": "L3", "B.Cu": "L4"}


def parse_sexpr(text):
    toks = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
        elif c in "()":
            toks.append(c)
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n:
                if text[j] == "\\":
                    buf.append(text[j + 1])
                    j += 2
                elif text[j] == '"':
                    break
                else:
                    buf.append(text[j])
                    j += 1
            toks.append(("str", "".join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in ' \t\r\n()"':
                j += 1
            toks.append(("atom", text[i:j]))
            i = j
    pos = 0

    def expr():
        nonlocal pos
        t = toks[pos]
        if t == "(":
            pos += 1
            lst = []
            while toks[pos] != ")":
                lst.append(expr())
            pos += 1
            return lst
        pos += 1
        kind, val = t
        if kind == "str":
            return val
        try:
            return float(val) if ("." in val or "e" in val.lower()) else int(val)
        except ValueError:
            return val

    out = []
    while pos < len(toks):
        out.append(expr())
    return out


def head(e):
    return e[0] if isinstance(e, list) and e else None


def norm_xy(x, y):
    return [round(x - ORIGIN_X, 6), round(ORIGIN_YMAX - y, 6)]


def norm_rot(rot):
    # rot' = rot tel quel (avec le flip Y des coordonnées absolues et des
    # offsets de pads, la rotation du footprint se conserve sans négation)
    return round(float(rot) % 360.0, 6)


def extract(path):
    root = parse_sexpr(open(path, encoding="utf-8").read())[0]
    assert head(root) == "kicad_pcb"

    nets = {}
    for e in root:
        if head(e) == "net" and isinstance(e[1], (int, float)):
            nets[int(e[1])] = str(e[2]) if len(e) > 2 else ""

    components = {}
    for e in root:
        if head(e) != "footprint":
            continue
        ref = value = None
        layer = "F.Cu"
        at = None
        pads = []
        for sub in e[2:]:
            h = head(sub)
            if h == "layer":
                layer = sub[1]
            elif h == "at":
                at = [float(sub[1]), float(sub[2]),
                      float(sub[3]) if len(sub) > 3 else 0.0]
            elif h == "fp_text" and sub[1] == "reference":
                ref = sub[2]
            elif h == "property" and sub[1] == "Reference":
                ref = sub[2]
            elif h == "property" and sub[1] == "Value":
                value = sub[2]
            elif h == "pad":
                num = str(sub[1])
                pshape = sub[3]
                pat = psize = pdrill = pnet = None
                for s2 in sub[4:]:
                    h2 = head(s2)
                    if h2 == "at":
                        pat = [float(s2[1]), float(s2[2]),
                               float(s2[3]) if len(s2) > 3 else 0.0]
                    elif h2 == "size":
                        psize = [float(s2[1]), float(s2[2])]
                    elif h2 == "drill":
                        pdrill = float(s2[1]) if isinstance(s2[1], (int, float)) \
                            else float(s2[1][0]) if isinstance(s2[1], list) else 0.0
                    elif h2 == "net":
                        pnet = str(s2[2]) if len(s2) > 2 else ""
                if pat is None:
                    continue
                # coordonnées RELATIVES du pad : Y inversé comme les positions
                # absolues (vérifié empiriquement contre les extrémités de traces
                # amont : rot' = rot tel quel + flip Y des offsets = 1353/1612 pads
                # alignés sur une extrémité de trace de leur net)
                px = round(float(pat[0]), 6)
                py = round(-float(pat[1]), 6)
                pad_angle = float(pat[2]) if len(pat) > 2 else 0.0
                w = h = None
                if psize:
                    w, h = psize
                    # L'angle du pad dans le .kicad_pcb est ABSOLU (rotation du
                    # footprint déjà incluse) : l'angle relatif au footprint est
                    # (a - rot_fp) mod 180, replié dans w/h (swap à 90°, carré
                    # conservateur sinon) car pcbc applique rot' = rot_fp aux formes.
                    rel = (pad_angle - float(at[2] if len(at) > 2 else 0.0)) % 180.0
                    if rel == 90.0:
                        w, h = h, w
                    elif rel != 0.0:
                        w = h = max(w, h)
                pad = {"number": num, "x": round(px, 6), "y": round(py, 6),
                       "net": pnet or None}
                if pshape == "circle":
                    pad["shape"] = "circle"
                    pad["size_mm"] = round(w, 6)
                else:
                    # oval KiCad = stade (capsule) : on garde w x h + shape "oval"
                    # (le DRC calcule la distance exacte au squelette, pas au rect)
                    pad["shape"] = "oval" if pshape == "oval" else "rect"
                    pad["w_mm"] = round(w, 6)
                    pad["h_mm"] = round(h, 6)
                if pdrill:
                    pad["drill_mm"] = round(pdrill, 6)
                pads.append(pad)
        if ref is None:
            continue
        # encombrement (courtyard) : AABB des pads gonflée, à défaut 2x2 mm
        if pads:
            xs = [p["x"] for p in pads]
            ys = [p["y"] for p in pads]
            ext = 0.5
            for p in pads:
                ext = max(ext, (p.get("w_mm") or p.get("size_mm", 0.5)) / 2,
                          (p.get("h_mm") or p.get("size_mm", 0.5)) / 2)
            w_mm = round(max(xs) - min(xs) + 2 * ext, 6)
            h_mm = round(max(ys) - min(ys) + 2 * ext, 6)
        else:
            w_mm = h_mm = 2.0
        components[ref] = {
            "value": value or "",
            "at": [round(at[0] - ORIGIN_X, 6), round(ORIGIN_YMAX - at[1], 6),
                   norm_rot(at[2] if len(at) > 2 else 0.0)],
            "layer": "bottom" if layer == "B.Cu" else "top",
            "w_mm": w_mm, "h_mm": h_mm,
            "pads": pads,
        }

    routes = {}
    for e in root:
        h = head(e)
        if h == "segment":
            net = str(nets.get(int(e[5][1]), "")) if len(e) > 5 and head(e[5]) == "net" else ""
            lay = LAYER_MAP.get(e[4][1], "L1") if head(e[4]) == "layer" else "L1"
            s = e[1]; t = e[2]
            routes.setdefault(net, {"segments": [], "vias": []})
            routes[net]["segments"].append({
                "from": norm_xy(float(s[1]), float(s[2])),
                "to": norm_xy(float(t[1]), float(t[2])),
                "layer": lay, "width_mm": round(float(e[3][1]), 6)})
        elif h == "via":
            at = size = drill = layers = net = None
            for s2 in e[1:]:
                h2 = head(s2)
                if h2 == "at":
                    at = [float(s2[1]), float(s2[2])]
                elif h2 == "size":
                    size = float(s2[1])
                elif h2 == "drill":
                    drill = float(s2[1])
                elif h2 == "layers":
                    layers = [s2[1], s2[2]]
                elif h2 == "net":
                    net = str(nets.get(int(s2[1]), ""))
            if at is None or not net:
                continue
            routes.setdefault(net, {"segments": [], "vias": []})
            routes[net]["vias"].append({
                "x": round(at[0] - ORIGIN_X, 6), "y": round(ORIGIN_YMAX - at[1], 6),
                "pad_mm": round(size, 6), "drill_mm": round(drill, 6),
                "from_layer": LAYER_MAP.get(layers[0], "L1") if layers else "L1",
                "to_layer": LAYER_MAP.get(layers[1], "L4") if layers else "L4"})

    zones = []
    for e in root:
        if head(e) != "zone":
            continue
        net = layer = None
        poly = None
        for sub in e[1:]:
            h = head(sub)
            if h == "net_name":
                net = str(sub[1])
            elif h == "net":
                net = str(sub[2]) if len(sub) > 2 else ""
            elif h == "layer":
                layer = LAYER_MAP.get(sub[1], sub[1])
            elif h == "polygon":
                pts = []
                for s2 in sub[1:]:
                    if head(s2) == "pts":
                        for p in s2[1:]:
                            if head(p) == "xy":
                                pts.append(norm_xy(float(p[1]), float(p[2])))
                poly = pts
        if net and poly:
            zones.append({"net": net, "layer": layer or "L1", "polygon": poly})

    named_nets = sorted({v for v in nets.values() if v})
    return {
        "source": "https://github.com/greatscottgadgets/hackrf "
                  "hardware/hackrf-one/hackrf-one.kicad_pcb (GPL-2.0)",
        "board": {"width_mm": 120.0, "height_mm": 75.0, "layers": 4},
        "nets": named_nets,
        "components": components,
        "routes": {k: v for k, v in routes.items() if v["segments"] or v["vias"]},
        "zones": zones,
    }


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else None
    if path is None:
        for cand in ("/tmp/hackrf-upstream/hardware/hackrf-one/hackrf-one.kicad_pcb",
                     os.path.join(HERE, "hackrf-one.kicad_pcb")):
            if os.path.exists(cand):
                path = cand
                break
    if path is None or not os.path.exists(path):
        sys.exit("indique le chemin du hackrf-one.kicad_pcb amont "
                 "(clone greatscottgadgets/hackrf, dossier hardware/hackrf-one)")
    data = extract(path)
    with open(DEFAULT_OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    n_pads = sum(len(c["pads"]) for c in data["components"].values())
    n_seg = sum(len(r["segments"]) for r in data["routes"].values())
    n_via = sum(len(r["vias"]) for r in data["routes"].values())
    print(f"{DEFAULT_OUT}: {len(data['components'])} composants ({n_pads} pads), "
          f"{len(data['nets'])} nets, {n_seg} segments, {n_via} vias, "
          f"{len(data['zones'])} zones, {os.path.getsize(DEFAULT_OUT)} octets")


if __name__ == "__main__":
    main()
