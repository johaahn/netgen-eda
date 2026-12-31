#!/usr/bin/env python3
"""Diff de netlists (legacy KiCad ou S-expression .kicad_net).

Usage :
    python3 tools/netlist_diff.py <new.net>                # old = vide
    python3 tools/netlist_diff.py <old.net> <new.net>      # diff old -> new

Une ligne par net, tri naturel (U1.2 avant U1.11) :
    ++ /NET  pins...          net ajouté
    -- /NET  pins...          net supprimé
    == /NET  +pins... -pins   net modifié : uniquement les différences,
                              groupées d'abord les ajouts (+) puis les retraits (-)
       /NET  pins...          net inchangé (caché avec --changes-only)
"""
import argparse
import re
import sys


def natural_key(s):
    """Tri naturel : les chunks numériques comparés comme entiers (2 < 11)."""
    return tuple(
        (0, int(p)) if p.isdigit() else (1, p.lower(), p)
        for p in re.findall(r"\d+|\D+", s)
    )


def parse_legacy(text):
    nets = {}
    in_nets = False
    for line in text.splitlines():
        s = line.strip()
        if s == "$NETS":
            in_nets = True
            continue
        if s == "$END":
            break
        if not in_nets or not s or ";" not in s:
            continue
        name, _, pins = s.partition(";")
        name = name.strip().strip("'").strip('"')
        nets[name] = frozenset(pins.split())
    return nets


def _sexpr_tokens(text):
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in "()":
            yield c
            i += 1
        elif c.isspace():
            i += 1
        elif c == '"':
            j = i + 1
            buf = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    j += 1
                buf.append(text[j])
                j += 1
            yield "".join(buf)
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            yield text[i:j]
            i = j


def _sexpr_parse(text):
    stack = [[]]
    for tok in _sexpr_tokens(text):
        if tok == "(":
            node = []
            stack[-1].append(node)
            stack.append(node)
        elif tok == ")":
            stack.pop()
        else:
            stack[-1].append(tok)
    return stack[0]


def parse_sexpr(text):
    nets = {}

    def walk(node):
        if not isinstance(node, list) or not node:
            return
        if node[0] == "net":
            name = None
            pins = set()
            for child in node[1:]:
                if not isinstance(child, list) or not child:
                    continue
                if child[0] == "name" and len(child) > 1:
                    name = child[1]
                elif child[0] == "node":
                    ref = pin = None
                    for sub in child[1:]:
                        if isinstance(sub, list) and len(sub) >= 2:
                            if sub[0] == "ref":
                                ref = sub[1]
                            elif sub[0] == "pin":
                                pin = sub[1]
                    if ref and pin:
                        pins.add(f"{ref}.{pin}")
            if name is not None:
                nets[name] = frozenset(pins)
        else:
            for child in node:
                walk(child)

    walk(_sexpr_parse(text))
    return nets


def parse_netlist(text):
    if "$NETS" in text:
        return parse_legacy(text)
    return parse_sexpr(text)


def diff(old, new, changes_only=False):
    lines = []
    for name in sorted(set(old) | set(new), key=natural_key):
        if name not in old:
            pins = sorted(new[name], key=natural_key)
            lines.append("++ %s  %s" % (name, "  ".join(pins)))
        elif name not in new:
            pins = sorted(old[name], key=natural_key)
            lines.append("-- %s  %s" % (name, "  ".join(pins)))
        else:
            added = new[name] - old[name]
            removed = old[name] - new[name]
            if not added and not removed:
                if not changes_only:
                    pins = sorted(new[name], key=natural_key)
                    lines.append("   %s  %s" % (name, "  ".join(pins)))
                continue
            marked = ["+" + p for p in sorted(added, key=natural_key)]
            marked += ["-" + p for p in sorted(removed, key=natural_key)]
            lines.append("== %s  %s" % (name, "  ".join(marked)))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Diff de netlists (legacy KiCad ou .kicad_net)."
    )
    ap.add_argument(
        "files",
        nargs="+",
        metavar="NETLIST",
        help="1 fichier : NEW comparé à une netlist vide ; 2 fichiers : OLD NEW",
    )
    ap.add_argument(
        "-c",
        "--changes-only",
        action="store_true",
        help="n'affiche pas les nets inchangés",
    )
    args = ap.parse_args(argv)
    if len(args.files) > 2:
        ap.error("1 ou 2 fichiers maximum")
    with open(args.files[-1], encoding="utf-8") as f:
        new = parse_netlist(f.read())
    old = {}
    if len(args.files) == 2:
        with open(args.files[0], encoding="utf-8") as f:
            old = parse_netlist(f.read())
    print(diff(old, new, changes_only=args.changes_only))
    return 0


if __name__ == "__main__":
    sys.exit(main())
