from contextlib import contextmanager

from .io import IOType
from .net import Net, NetGroup, NetClass, DiffPair


class DRCError(Exception):
    pass


# Constante de net pour les broches non connectées : toute pin de type
# IOType.NC y est rattachée automatiquement (aucun pin oublié), et ce net
# n'est jamais routé (il ne compte pas dans les nets à router).
NC = "NC"


_current = None


def current_schematic():
    global _current
    if _current is None:
        _current = Schematic()
    return _current


def new_schematic(name):
    global _current
    _current = Schematic(name)
    return _current


class Schematic:
    def __init__(self, name=""):
        self.name = name
        self.components = []
        self.nets = []
        self.groups = []        # objets NetGroup déclarés (toutes feuilles)
        self.net_classes = []   # objets NetClass
        self.diff_pairs = []    # objets DiffPair
        self._counters = {}
        self._sheets = []       # pile des feuilles hiérarchiques courantes

    def __enter__(self):
        global _current
        self._prev = _current
        _current = self
        return self

    def __exit__(self, *exc):
        global _current
        _current = self._prev
        return False

    def add(self, comp):
        prefix = comp.ref_prefix or next(
            (c for c in comp.__class__.__name__ if c.isalpha()), "X"
        ).upper()
        self._counters[prefix] = self._counters.get(prefix, 0) + 1
        comp.designator = f"{prefix}{self._counters[prefix]}"
        comp.sheet_path = tuple(self._sheets)
        self.components.append(comp)
        return comp

    # --- feuilles hiérarchiques : les noms dérivés en slashes ne servent que
    # pour le debug / la netlist / le Gerber et la recherche find() ---

    @property
    def sheet_path(self):
        return list(self._sheets)

    @contextmanager
    def sheet(self, ref):
        """Ouvre une feuille hiérarchique : `with sch.sheet("STAGE1"): ...`.
        Les nets créés dedans ont un nom dérivé "STAGE1/..." (slashes)."""
        self._sheets.append(str(ref))
        try:
            yield self
        finally:
            self._sheets.pop()

    def net(self, name):
        full = "/".join(self._sheets + [name]) if self._sheets else name
        for n in self.nets:
            if n.name == full:
                return n
        n = Net(full, local_name=name, sheet_path=self._sheets)
        self.nets.append(n)
        return n

    def group(self, label=None, nets=()):
        """Crée un groupe de nets sous forme d'objet (enregistré sur le schematic)."""
        g = NetGroup(label=label, nets=nets)
        self.groups.append(g)
        return g

    def net_class(self, label=None):
        """Crée une classe de nets sous forme d'objet."""
        c = NetClass(label=label)
        self.net_classes.append(c)
        return c

    def diff_pair(self, net_p, net_m, label=None):
        """Crée une paire différentielle sous forme d'objet."""
        from .net import PinRef
        if isinstance(net_p, PinRef):
            net_p = net_p.net
        if isinstance(net_m, PinRef):
            net_m = net_m.net
        p = DiffPair(net_p, net_m, label=label)
        self.diff_pairs.append(p)
        return p

    def find(self, path):
        """Retrouve un objet par son nom hiérarchique (seul point d'entrée string) :
        `sch.find("STAGE1/VIN")` -> Net, `sch.find("POWER")` -> NetGroup/NetClass,
        `sch.find("STAGE1/R1")` -> Component. Lève KeyError si introuvable."""
        for n in self.nets:
            if n.name == path:
                return n
        for coll in (self.groups, self.net_classes, self.diff_pairs):
            for g in coll:
                if g.label == path:
                    return g
        for c in self.components:
            hier = "/".join(list(getattr(c, "sheet_path", ())) + [c.designator or ""])
            if c.designator == path or hier == path:
                return c
        raise KeyError(f"find: aucun objet nommé {path!r}")

    def __getitem__(self, path):
        return self.find(path)

    def _merge(self, na, nb):
        if na is nb:
            return na
        if na.name is None and nb.name is not None:
            na.name = nb.name
        for p in nb.pins:
            p.net = na
        na.pins.extend(nb.pins)
        if nb in self.nets:
            self.nets.remove(nb)
        return na

    def _attach(self, pinref, net):
        if pinref.net is not None and pinref.net is not net:
            net = self._merge(pinref.net, net)
        if pinref not in net.pins:
            net.pins.append(pinref)
        pinref.net = net
        return net

    def connect_pins(self, a, b):
        na, nb = a.net, b.net
        if na is None and nb is None:
            na = Net()
            self.nets.append(na)
        elif na is None:
            na = nb
        elif nb is None:
            nb = na
        elif na is not nb:
            na = self._merge(na, nb)
        self._attach(a, na)
        self._attach(b, na)

    def connect_pin_name(self, pinref, name):
        self._attach(pinref, self.net(name))

    def _net_voltage(self, net):
        for p in net.pins:
            if p.io.type == IOType.POWER and p.io.voltage is not None:
                return p.io.voltage
        return None

    def _net_plan(self, net):
        for p in net.pins:
            if p.io.plan is not None:
                return p.io.plan
        return None

    def _drc_groups(self, mounted):
        parent = {id(n): n for n in self.nets}

        def find(n):
            root = n
            while parent[id(root)] is not root:
                root = parent[id(root)]
            return root

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra is not rb:
                parent[id(ra)] = rb

        for c in mounted:
            v = str(c.value).strip().lower() if c.value is not None else ""
            if v in ("0", "0r", "0ohm", "0ω"):
                nets = [p.net for p in c.pins if p.net is not None]
                for n in nets[1:]:
                    union(nets[0], n)
        groups = {}
        for n in self.nets:
            groups.setdefault(id(find(n)), []).append(n)
        return list(groups.values())

    def check(self):
        errors = []
        warnings = []
        mounted = [c for c in self.components if c.mounted]

        # obligation du langage : une pin non connectée doit être de type NC,
        # et est rattachée à la constante NC (aucun pin oublié, net non routé)
        for c in mounted:
            for p in c.pins:
                if p.io.type == IOType.NC and p.net is None:
                    self._attach(p, self.net(NC))
        for c in mounted:
            for p in c.pins:
                if p.io.type != IOType.NC and p.net is None:
                    errors.append(f"{c.designator}.{p.io.name} no connected")

        for group in self._drc_groups(mounted):
            pins = [p for n in group for p in n.pins]
            outputs = [p for p in pins if p.io.type == IOType.OUTPUT]
            if len(outputs) > 1:
                names = ", ".join(str(p) for p in outputs)
                errors.append(f"conflit of outputs on the net {group[0].name or 'N$'}: {names}")
            volts = {p.io.voltage for p in pins if p.io.type == IOType.POWER and p.io.voltage is not None}
            if len(volts) > 1:
                errors.append(
                    f"voltages incompatibles on the net {group[0].name}: {sorted(volts)} V"
                )
            plans = {p.io.plan for p in pins if p.io.plan is not None}
            if len(plans) > 1:
                warnings.append(f"net {group[0].name} connects the plans {sorted(plans)}")

        for n in self.nets:
            if n.name is not None and len(n.pins) == 1:
                warnings.append(f"net orphelin {n.name}: {n.pins[0]}")

        for c in mounted:
            if c.vrating:
                vr = float(str(c.vrating).rstrip("Vv"))
                nets = [p.net for p in c.pins if p.net is not None]
                volts = [self._net_voltage(n) for n in nets]
                if len(volts) == 2 and None not in volts and vr < abs(volts[0] - volts[1]):
                    errors.append(
                        f"{c.designator} (vrating={c.vrating}) between {volts[0]}V and {volts[1]}V"
                    )

        for n in self.nets:
            sources = [p for p in n.pins if p.io.type == IOType.POWER and p.io.voltage is not None]
            if not sources:
                continue
            limit = sources[0].io.current_limit
            source_comp = sources[0].component
            load = 0
            for c in mounted:
                if c is source_comp:
                    continue
                if any(p.net is n and p.io.type == IOType.POWER for p in c.pins):
                    load += c.current_ma_max or 0
            if limit is not None and load > limit:
                errors.append(
                    f"net {n.name}: consommation max {load} my > limit {limit} my of {sources[0]}"
                )
        return errors, warnings

    def _run_check(self, check):
        if not check:
            return
        errors, warnings = self.check()
        for w in warnings:
            print(f"Warning: {w}")
        if errors:
            raise DRCError("\n".join(f"DRCError: {e}" for e in errors))

    def _net_display_name(self, net, anon_counter):
        if net.name:
            return "/" + net.name
        anon_counter[0] += 1
        return f"/N${anon_counter[0]}"

    def netlist(self, format=None):
        fmt = format or "kicad"
        anon = [0]
        net_names = {id(n): self._net_display_name(n, anon) for n in self.nets}
        if fmt == "kicad":
            lines = ["$PACKAGES"]
            for c in self.components:
                lib = c.__class__.__module__.split(".")[0]
                fp = c.footprint or (c.mpns[0] if c.mpns else "")
                line = f"'{lib}:{c.__class__.__name__}' ! '{fp}' ; {c.designator}"
                if not c.mounted:
                    line += "  # NC"
                lines.append(line)
            lines.append("")
            lines.append("$NETS")
            for n in self.nets:
                pins = "  ".join(
                    f"{p.component.designator}.{p.io.number or p.io.name}" for p in n.pins
                )
                lines.append(f"'{net_names[id(n)]}' ; {pins}")
            lines.append("$END")
            return "\n".join(lines) + "\n"
        if fmt == "sexpr":
            lines = ['(export (version "D")', "  (components"]
            for c in self.components:
                lib = c.__class__.__module__.split(".")[0]
                line = (
                    f'    (comp (ref "{c.designator}") (value "{c.value or c.__class__.__name__}")'
                    f' (footprint "{lib}:{c.footprint or (c.mpns[0] if c.mpns else "")}")'
                )
                if not c.mounted:
                    line += ' (property "DNP" "yes")'
                lines.append(line + ")")
            lines.append("  )")
            lines.append("  (nets")
            for i, n in enumerate(self.nets, 1):
                nodes = " ".join(
                    f'(node (ref "{p.component.designator}") (pin "{p.io.number or p.io.name}"))'
                    for p in n.pins
                )
                lines.append(f'    (net (code "{i}") (name "{net_names[id(n)]}") {nodes})')
            lines.append("  )")
            lines.append(")")
            return "\n".join(lines) + "\n"
        raise ValueError(f"format inconnu: {fmt}")

    def display(self, format=None, check=True):
        self._run_check(check)
        print(self.netlist(format))

    def write_netlist(self, path, format=None, check=True):
        self._run_check(check)
        if format is None:
            format = "sexpr" if str(path).endswith(".kicad_net") else "kicad"
        with open(path, "w") as f:
            f.write(self.netlist(format))

    def bom(self):
        groups = {}
        for c in self.components:
            if not c.mounted:
                continue
            key = (
                c.__class__.__name__, c.value, c.tol, c.vrating, c.footprint, tuple(c.mpns),
            )
            g = groups.setdefault(key, {"qty": 0, "designators": [], "class": c.__class__.__name__,
                                       "value": c.value, "tol": c.tol, "vrating": c.vrating,
                                       "footprint": c.footprint, "mpns": list(c.mpns),
                                       "datasheets": []})
            g["qty"] += 1
            g["designators"].append(c.designator)
            if c.datasheet and c.datasheet not in g["datasheets"]:
                g["datasheets"].append(c.datasheet)
        return list(groups.values())

    def display_bom(self):
        print("qty;designators;class;value;tol;vrating;footprint;mpns;datasheet")
        for g in self.bom():
            des = g["designators"]
            des_str = des[0] if len(des) == 1 else f"{des[0]}..{des[-1]}"
            print(
                f"{g['qty']};{des_str};{g['class']};{g['value']};{g['tol']};"
                f"{g['vrating']};{g['footprint']};{' | '.join(g['mpns'])};"
                f"{' | '.join(g['datasheets'])}"
            )

    def _bom_rows(self):
        headers = ["qty", "designators", "class", "value", "tol", "vrating", "footprint", "mpns",
                   "datasheet"]
        rows = []
        for g in self.bom():
            des = g["designators"]
            des_str = des[0] if len(des) == 1 else f"{des[0]}..{des[-1]}"
            rows.append([
                g["qty"], des_str, g["class"], g["value"], g["tol"],
                g["vrating"], g["footprint"], " | ".join(g["mpns"]),
                " | ".join(g["datasheets"]),
            ])
        return headers, rows

    def write_bom(self, path):
        if str(path).endswith(".xlsx"):
            from .xlsx import write_xlsx
            write_xlsx(path, *self._bom_rows())
            return
        headers, rows = self._bom_rows()
        with open(path, "w") as f:
            f.write(";".join(headers) + "\n")
            for r in rows:
                f.write(";".join("" if v is None else str(v) for v in r) + "\n")

    def power_analysis(self):
        rails = []
        for n in self.nets:
            sources = [p for p in n.pins if p.io.type == IOType.POWER and p.io.voltage is not None]
            if not sources:
                continue
            src = sources[0]
            loads = []
            for c in self.components:
                if not c.mounted or c is src.component:
                    continue
                if any(p.net is n and p.io.type == IOType.POWER for p in c.pins):
                    loads.append((c.designator, c.current_ma, c.current_ma_max))
            rails.append({
                "net": n.name or "N$",
                "voltage": src.io.voltage,
                "plan": src.io.plan,
                "source": str(src),
                "limit": src.io.current_limit,
                "loads": loads,
                "total_typ": sum(l[1] or 0 for l in loads),
                "total_max": sum(l[2] or 0 for l in loads),
            })
        return rails

    def display_power(self):
        print(f"Analyse of consommation — schematic '{self.name}'")
        for r in self.power_analysis():
            print(
                f"rail {r['voltage']}V (net {r['net']}), source {r['source']}, "
                f"limit {r['limit']} my, plan '{r['plan']}'"
            )
            for des, typ, mx in r["loads"]:
                print(f"  {des}   typ {typ or 0} my   max {mx or 0} my")
            ok = "OK" if r["limit"] is None or r["total_max"] <= r["limit"] else "DEPASSEMENT"
            print(f"  total max {r['total_max']} my / {r['limit']} my  {ok}")
