"""Nombre de segments initiaux identiques pns vs kicad. Usage: cmp_prefix.py <net>..."""
import sys, copy
import compare_net as cn

def main():
    for net in sys.argv[1:]:
        ng = cn.build_s1()
        orig = copy.deepcopy(ng.state.data["routing"])
        rp, sp, vp = cn.route_one(ng, orig, net, "pns", 0.05)
        rk, sk, vk = cn.route_one(ng, orig, net, "kicad", 0.05)
        n = 0
        for a, b in zip(sp, sk):
            if a != b:
                break
            n += 1
        print(f"{net}: prefix identique = {n} segments (pns={len(sp)}s/{len(vp)}v, kicad={len(sk)}s/{len(vk)}v)")
        if n < min(len(sp), len(sk)):
            print(f"   1er diff seg#{n}: pns={sp[n]} kicad={sk[n]}")
        elif len(sp) != len(sk):
            print(f"   longueurs diff: pns={len(sp)} kicad={len(sk)}")

if __name__ == "__main__":
    main()
