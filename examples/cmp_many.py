"""Compare pns vs kicad (bit-exact, nm) sur une liste de nets depuis S1.
Usage : setarch -R env PYTHONPATH=..:. python3 cmp_many.py <net1> <net2> ..."""
import sys, os, copy
sys.path.insert(0, os.path.join(os.getcwd(), "..")); sys.path.insert(0, os.getcwd())
from compare_net import build_s1, route_one

def main():
    nets = sys.argv[1:]
    ng = build_s1()
    plane = {p["net"] for p in ng.state.data["planes"].values()}
    nets = [n for n in nets if n not in plane]
    orig = copy.deepcopy(ng.state.data["routing"])
    ok = 0
    for n in nets:
        rp, sp, vp = route_one(ng, orig, n, "pns", 0.1)
        rk, sk, vk = route_one(ng, orig, n, "kicad", 0.1)
        same = (sp == sk and vp == vk)
        ok += same
        print(("OK  " if same else "DIFF"), n, f"pns={len(sp)}s/{len(vp)}v kicad={len(sk)}s/{len(vk)}v")
    print(f"bit-exact: {ok}/{len(nets)}")

if __name__ == "__main__":
    main()
