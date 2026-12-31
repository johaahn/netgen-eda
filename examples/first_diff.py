"""Analyse batch : pour chaque net tracée, trouve le premier pas de walkaround
où la ligne Rust diverge de la ligne oracle (par policy).

Usage : python3 first_diff.py <net1> <net2> ...
Lit /tmp/tr_<net>_pns.log et /tmp/tr_<net>_oracle.log.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def norm(line):
    return tuple((int(a), int(b)) for a, b in re.findall(r"\((-?\d+),\s*(-?\d+)\)", line))


def rust_steps(path):
    """(pol, line) par DBG step, dans l'ordre."""
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("DBG step pol="):
            m = re.match(r"DBG step pol=(\d+) line=(\[.*?\]) obs=", line)
            if m:
                out.append((int(m.group(1)), norm(m.group(2))))
    return out


def oracle_steps(path):
    """(pol, line) par 'TRACE current (policy N...)', dédup consécutifs."""
    out = []
    prev = None
    for line in open(path, encoding="utf-8", errors="replace"):
        if line.startswith("TRACE current (policy"):
            pol = int(re.match(r"TRACE current \(policy (\d)", line).group(1))
            v = (pol, norm(line))
            if v != prev:
                out.append(v)
                prev = v
    return out


def first_divergence(rust, oracle):
    """Aligne les séquences par policy : compare les lignes successives de chaque
    policy. Retourne (pol, index, rust_line, oracle_line)."""
    for pol in (0, 1):
        r = [l for p, l in rust if p == pol]
        o = [l for p, l in oracle if p == pol]
        for i, (a, b) in enumerate(zip(r, o)):
            if a != b:
                return pol, i, a, b
        if len(r) != len(o):
            return pol, min(len(r), len(o)), None, None
    return None


def first_point_diff(a, b):
    for i, (pa, pb) in enumerate(zip(a, b)):
        if pa != pb:
            return i, pa, pb
    return min(len(a), len(b)), None, None


def main():
    for net in sys.argv[1:]:
        safe = net.replace("/", "_")
        rp = f"/tmp/tr_{safe}_pns.log"
        ro = f"/tmp/tr_{safe}_oracle.log"
        if not (os.path.exists(rp) and os.path.exists(ro)):
            print(f"{net}: traces manquantes")
            continue
        rust = rust_steps(rp)
        oracle = oracle_steps(ro)
        d = first_divergence(rust, oracle)
        if d is None:
            print(f"{net}: walkaround identique ({len(rust)} steps rust / {len(oracle)} oracle) -> divergence ailleurs (hug/optimize)")
        else:
            pol, i, a, b = d
            print(f"{net}: divergence pol={pol} step={i}")
            if a is not None:
                i, pa, pb = first_point_diff(a, b)
                print(f"  1er point diff idx={i}: rust={pa} oracle={pb}")
                print(f"  rust  n={len(a)}: ...{a[max(0,i-2):i+3]}...")
                print(f"  oracle n={len(b)}: ...{b[max(0,i-2):i+3]}...")
            else:
                print(f"  longueurs: rust={len([l for p,l in rust if p==pol])} oracle={len([l for p,l in oracle if p==pol])}")


if __name__ == "__main__":
    main()
