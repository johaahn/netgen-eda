"""Compare pns vs kicad (bit-exact, nm) sur plusieurs nets EN PARALLÈLE.

Un processus par net : chacun construit S1, unroute le net, route avec les deux
moteurs et compare. Équivalent à cmp_many.py mais wall-clock divisé par le nombre
de cœurs.

Usage : setarch -R env PYTHONPATH=..:. python3 cmp_par.py [-j N] <net1> <net2> ...
"""
import copy
import os
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

from compare_net import build_s1, route_one  # noqa: E402


def work(net):
    ng = build_s1()
    plane = {p["net"] for p in ng.state.data["planes"].values()}
    if net in plane:
        return ("SKIP", net, "plan")
    orig = copy.deepcopy(ng.state.data["routing"])
    rp, sp, vp = route_one(ng, orig, net, "pns", 0.1)
    rk, sk, vk = route_one(ng, orig, net, "kicad", 0.1)
    same = (sp == sk and vp == vk)
    first = ""
    if not same:
        for i, (a, b) in enumerate(zip(sp, sk)):
            if a != b:
                first = f"seg#{i}: pns={a} kicad={b}"
                break
        else:
            first = f"len pns={len(sp)} kicad={len(sk)}"
    return ("OK  " if same else "DIFF", net, f"pns={len(sp)}s/{len(vp)}v kicad={len(sk)}s/{len(vk)}v {first}")


def main():
    args = sys.argv[1:]
    j = os.cpu_count() or 4
    if args and args[0] == "-j":
        j = int(args[1])
        args = args[2:]
    nets = args
    total = len(nets)
    print(f"[0/{total}] bit-exact 0/0  — démarrage de {total} nets en parallèle (j={min(j, total)})", flush=True)
    ok = done = 0
    results = []
    with Pool(min(j, total)) as pool:
        for tag, net, info in pool.imap_unordered(work, nets):
            done += 1
            if tag == "OK  ":
                ok += 1
            results.append((tag, net, info))
            print(f"[{done}/{total}] bit-exact {ok}/{done}  {tag} {net} {info}", flush=True)
    print(f"==> bit-exact: {ok}/{total}", flush=True)


if __name__ == "__main__":
    main()
