"""Parseur minimal de fichiers .kicad_dru (règles DRC custom KiCad 8).

Supporte les contraintes utilisées par les tests DRC de KiCad :
  (constraint skew (max X) [(within_diff_pairs)])
  (constraint length (min A) (max B))
  (constraint clearance X)
  (constraint width X)
avec condition "A.hasNetclass('C')" ou "A.netClass == ...".

Convertit en règles pcbc (state.data['rules']) :
  - skew -> custom_rules kind="diff_pair_skew" {netclass, tolerance_mm, within}
  - length -> net_options[net]["length_min_mm"/"length_max_mm"]
  - clearance/width -> net_options[net]["clearance_mm"/"trace_width_mm"]
"""

import re

_UNIT_MM = {"mm": 1.0, "mil": 0.0254, "in": 25.4, "cm": 10.0, "m": 1000.0}


def _tokenize(text):
    text = re.sub(r";[^\n]*", "", text)
    return re.findall(r'\(|\)|"[^"]*"|[^\s()]+', text)


def _parse(tokens):
    tok = tokens.pop(0)
    if tok == "(":
        out = []
        while tokens[0] != ")":
            out.append(_parse(tokens))
        tokens.pop(0)
        return out
    if tok.startswith('"'):
        return tok[1:-1]
    return tok


def _num(v):
    m = re.match(r"^([0-9.eE+-]+)(mm|mil|in|cm|m)?$", str(v))
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2) or "mm"
    return val * _UNIT_MM.get(unit, 1.0)


def _constraint_args(node):
    """node = ['constraint', 'skew', ['max', '3mil'], ...] -> (kind, {param: value})"""
    kind = node[1] if len(node) > 1 else None
    params = {}
    for sub in node[2:]:
        if isinstance(sub, list) and sub:
            key = sub[0]
            if len(sub) > 1 and isinstance(sub[1], str):
                params[key] = _num(sub[1])
            else:
                params[key] = True
        elif isinstance(sub, str):
            params[sub] = True
    return kind, params


def parse_kicad_dru(path):
    """Retourne une liste de règles pcbc prêtes à merger dans state.data['rules']."""
    text = open(path, encoding="utf-8", errors="replace").read()
    tokens = _tokenize(text)
    forms = []
    while tokens:
        forms.append(_parse(tokens))
    rules = []
    for node in forms:
        if not isinstance(node, list) or not node or node[0] != "rule":
            continue
        name = node[1] if len(node) > 1 and isinstance(node[1], str) else "rule"
        condition = ""
        constraints = []
        for sub in node[2:]:
            if not isinstance(sub, list) or not sub:
                continue
            if sub[0] == "condition" and len(sub) > 1:
                condition = sub[1]
            elif sub[0] == "constraint":
                constraints.append(_constraint_args(sub))
        m = re.search(r"hasNetclass\('([^']+)'\)", condition) or re.search(r"netClass\s*==\s*'([^']+)'", condition)
        netclass = m.group(1) if m else None
        netclasses = [c.strip() for c in netclass.split(",")] if netclass else None
        netnames = re.findall(r"NetName\s*==\s*'([^']+)'", condition)
        for kind, params in constraints:
            entry = {"kind": kind, "name": name, "netclass": netclass,
                     "netclasses": netclasses, "netnames": netnames,
                     "source": "kicad_dru"}
            entry.update({k: v for k, v in params.items()})
            rules.append(entry)
    return rules


def apply_dru_rules(state, dru_rules):
    """Merge les règles dru dans state.data['rules'] (net_options / custom_rules)."""
    rules = state.data["rules"]
    net_class_of = rules.get("net_class_of", {})
    for r in dru_rules:
        kind = r["kind"]
        all_nets = list(state.data["routing"]["nets"].keys())
        ncs = r.get("netclasses") or ([r["netclass"]] if r.get("netclass") else None)
        if r.get("netnames"):
            nets = [n for n in r["netnames"] if n in all_nets]
        elif ncs:
            low = {c.lower() for c in ncs}
            nets = [n for n, c in net_class_of.items()
                    if set(str(c).split(",")) & set(ncs)
                    or ({"default"} & low and n not in net_class_of)]
            if "default" in low:
                nets += [n for n in all_nets if n not in net_class_of]
        else:
            nets = all_nets
        if kind == "skew":
            rules.setdefault("custom_rules", []).append({
                "kind": "diff_pair_skew",
                "name": r["name"],
                "netclass": r.get("netclass"),
                "tolerance_mm": float(r.get("max") or 0.25),
                "within_diff_pairs": bool(r.get("within_diff_pairs", False)),
            })
        elif kind == "length":
            for n in nets:
                opt = rules.setdefault("net_options", {}).setdefault(n, {})
                if r.get("min") is not None:
                    opt["length_min_mm"] = float(r["min"])
                if r.get("max") is not None:
                    opt["length_max_mm"] = float(r["max"])
        elif kind in ("clearance", "width", "track_width"):
            for n in nets:
                opt = rules.setdefault("net_options", {}).setdefault(n, {})
                if kind == "clearance":
                    if r.get("min") is not None:
                        opt["clearance_mm"] = float(r["min"])
                else:
                    if r.get("min") is not None:
                        opt["trace_width_min_mm"] = float(r["min"])
                    if r.get("max") is not None:
                        opt["trace_width_max_mm"] = float(r["max"])
