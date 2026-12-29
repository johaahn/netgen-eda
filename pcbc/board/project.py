"""BoardProject : pont minimal between the script of schematic and the board.

Usage in the script of design (same file, contexte current) :

    sch = new_schematic("rc")
    J1 = BNC(); R1 = Resistor0603_10k(); ...
    J1.signal = R1.pin1
    ...
    b = project(sch, "rc_board.json", width_mm=60, height_mm=40)
    b.preplace("J1", 5, 20, footprint=...)
    b.place("R1", 20, 20, footprint=...)
    b.route("SIG_IN"); b.route("SIG_OUT"); b.route("GND")
    b.check()                 # DRC complet (geometry + continuity + nets attendus)
    write_netlist("rc.net")    # netlist
    b.gerber("gerber/")       # Gerber (refused if DRC no clean)
"""

import copy
import math
import os
from .geometry import board_grid_mm

from ..core.net import PinRef
from .drc import run_drc, board_rules
from .gerber_export import write_gerber
from .planes import auto_planes
from .router import connect_net
from .state import BoardState

PROGRESS_CB = None  # hook externe route_all : cb(done, total, net, ok) for a progression live
PLACEMENT_PROGRESS_CB = None  # hook externe auto_place : cb(done, total, pct)


def _require_object(obj, what):
    """Garde-fou API 100 % objets : aucun nom en string n'est accepté comme
    cible d'option. Retrouver l'objet par son nom hiérarchique via
    `sch.find("STAGE1/VIN")` (seul point d'entrée string, pour le lookup)."""
    if isinstance(obj, str):
        raise TypeError(
            f"API objet uniquement : passer l'objet {what}, pas le nom {obj!r} — "
            f"utiliser sch.find({obj!r}) pour retrouver l'objet par son nom hiérarchique")
    return obj

_KICAD_LIB_ROOT = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")


def set_kicad_lib_root(path):
    """Folder root of librarys of footprints KiCad (ex. clone of kicad-footprints)."""
    global _KICAD_LIB_ROOT
    _KICAD_LIB_ROOT = path


def kicad_lib_root():
    return _KICAD_LIB_ROOT


def default_footprint_for(comp):
    """Footprint of secours generated from the pins of component (pads in row,
    net = PinRef of each IO) when the library KiCad not is not disponible."""
    ios = sorted(comp._ios.values(), key=lambda i: (0, int(i.number)) if i.number and i.number.isdigit() else (1, i.number or ""))
    n = max(1, len(ios))
    pads = [{"number": io.number, "net": comp._pinrefs[io.name],
             "x": (k - (n - 1) / 2) * 2.0, "y": 0, "size_mm": 1.0}
            for k, io in enumerate(ios)]
    return {"w_mm": max(3.0, n * 2.2), "h_mm": 4.0, "pads": pads}


def check_footprint_matches_component(comp, fp, where=""):
    """Cohérence footprint <-> composant, bloquante (ValueError) :
    - le nombre de pads doit matcher le nombre de pins (IO) ;
    - si les pads ont des numéros, ils doivent matcher exactement les numéros
      de pins (bijection) ; sinon les nets des pins doivent être présents dans
      les nets des pads.
    Sans ça, les nets des pins sans pad sont perdus silencieusement (le routeur
    ne voit aucun pad de ces nets)."""
    from ..core.component import Component
    if not isinstance(comp, Component) or not fp:
        return
    pads = fp.get("pads") or []
    ios = list(comp._ios.values())
    if not ios or not pads:
        return
    pad_nums = [p.get("number") for p in pads]
    io_nums = [io.number for io in ios]
    if all(n is not None for n in pad_nums) and all(n is not None for n in io_nums):
        # footprint et pins entièrement numérotés (cas KiCad) : chaque pin a au
        # moins un pad, chaque pad réfère à un pin (les numéros dupliqués sont
        # légitimes : shields/thermiques), et pas moins de pads que de pins
        io_set = {str(n) for n in io_nums}
        pad_set = {str(n) for n in pad_nums}
        if len(pads) < len(ios) or pad_set - io_set or io_set - pad_set:
            raise ValueError(
                f"footprint de {comp.designator} ({where}) : {len(pads)} pad(s) "
                f"numéros {sorted(pad_set)} pour {len(ios)} pin(s) "
                f"numéros {sorted(io_set)} — chaque pin doit avoir son pad")
    elif len(pads) == len(ios):
        # footprints sans numéros : les nets des pins doivent coller aux nets des pads
        def _norm_net(n):
            if n is None or isinstance(n, str):
                return n
            net = getattr(n, "net", n)  # PinRef -> Net
            name = getattr(net, "name", None)
            return name if name is not None else net
        pad_nets = {_norm_net(p.get("net")) for p in pads}
        missing = [io.name for io in ios
                   if _norm_net(comp._pinrefs[io.name]) is not None
                   and _norm_net(comp._pinrefs[io.name]) not in pad_nets]
        if missing:
            raise ValueError(
                f"footprint de {comp.designator} ({where}) : pins sans pad correspondant : "
                f"{missing}")


class BoardProject:
    def __init__(self, schematic, path="board_state.json", width_mm=100, height_mm=80,
                 layers=2, ipc_class="2", outline=None, ambient_pressure_hpa=1013.25,
                 mask_swell_mm=0.1, paste_shrink_pct=0.0, auto_planes_from_schematic=True,
                 grid_mm=None, design_rules=None):
        self.schematic = schematic
        self.state = BoardState(path)
        if not self.state.data["history"]:
            self.state.set_board(width_mm, height_mm, layers=layers, ipc_class=ipc_class,
                                 outline=outline, ambient_pressure_hpa=ambient_pressure_hpa,
                                 mask_swell_mm=mask_swell_mm, paste_shrink_pct=paste_shrink_pct,
                                 grid_mm=grid_mm, design_rules=design_rules)
        if auto_planes_from_schematic and not self.state.data["planes"]:
            auto_planes(self.state, schematic)
        self.sync_object_rules()
        _register_current(self)

    # --- synchro objets du schematic (Net/NetGroup/NetClass/DiffPair) -> rules du state ---

    def sync_net_object(self, net):
        """Pousse les consignes posées sur l'objet Net (width_mm, clearance_mm,
        current_a, voltage_v, ...) vers rules.net_options (clé = nom hiérarchique)."""
        from ..core.net import Net, PinRef
        if isinstance(net, PinRef):
            net = net.net
        if not isinstance(net, Net):
            return
        key = self.resolve_net(net)
        opts = {}
        for attr in ("width_mm", "clearance_mm", "via_drill_mm", "via_pad_mm",
                     "same_net_clearance_mm", "current_a", "voltage_v", "impedance"):
            v = getattr(net, attr, None)
            if v is not None:
                opts[attr] = float(v)
        if opts:
            self.state.data["rules"]["net_options"].setdefault(key, {}).update(opts)
        if net.length_tolerance_mm is not None or net.length_target_mm is not None:
            groups = self.state.data["rules"]["length_groups"]
            gname = f"len:{key}"
            g = next((g for g in groups if g["name"] == gname), None)
            if g is None:
                g = self.state.add_length_group(gname, [key],
                                                net.length_tolerance_mm or 0.5)
            elif key not in g["nets"]:
                g["nets"].append(key)

    def sync_group_object(self, group):
        """Pousse un objet NetGroup / NetClass / DiffPair vers les rules du state."""
        from ..core.net import NetClass, DiffPair
        keys = [self.resolve_net(n) for n in group.nets]
        label = group.label or f"{group.kind}:{id(group):x}"
        opts = group.options()
        if isinstance(group, NetClass):
            mapped = {}
            if "width_mm" in opts:
                mapped["trace_width_mm"] = opts.pop("width_mm")
            mapped.update(opts)
            self.state.add_net_class(label, **mapped)
            for k in keys:
                self.state.assign_net_class(k, label)
            return
        if isinstance(group, DiffPair):
            self.state.diff_pair(label, keys[0], keys[1],
                                 tolerance_mm=group.tolerance_mm or 0.25,
                                 spacing_mm=group.gap_mm)
            # width/impedance de la paire appliquées aux nets SAUF si le net a
            # sa propre consigne width (l'individuel gagne sur le groupe/paire)
            for n, k in zip(group.nets, keys):
                existing = self.state.data["rules"]["net_options"].get(k, {})
                if (group.width_mm is not None and getattr(n, "width_mm", None) is None
                        and "width_mm" not in existing):
                    self.state.net_options(k, width_mm=group.width_mm)
                if (group.impedance is not None and getattr(n, "impedance", None) is None
                        and "impedance" not in existing and "width_mm" not in existing):
                    self.state.net_options(k, impedance=group.impedance)
            group.label = label
            return
        self.state.set_net_group(label, keys, opts)
        group.label = group.label or label
        if group.length_tolerance_mm is not None:
            self.state.add_length_group(label, keys, group.length_tolerance_mm)

    def sync_object_rules(self):
        """Re-lit tous les objets règles du schematic (nets, groupes, classes,
        paires) et les pousse dans le state. Appelé à la création de la board
        et avant le routing/check."""
        sch = self.schematic
        for net in getattr(sch, "nets", []):
            self.sync_net_object(net)
        self._sync_object_attrs()
        for coll in ("net_classes", "groups", "diff_pairs"):
            for g in getattr(sch, coll, []):
                self.sync_group_object(g)

    @property
    def expected_nets(self):
        """Nets of the netlist (named to the flight if anonymes), COMPUTED to the request."""
        return sorted({self.resolve_net(n) for n in self.schematic.nets})

    @property
    def routable_nets(self):
        """Nets à router : expected_nets SANS la constante NC et sans les nets
        monopad (un seul pad = rien à router, par définition)."""
        from ..core.schematic import NC
        from .drc import _pad_positions
        count = {}
        for ref, e in self.state.data["placement"].items():
            for p in _pad_positions(ref, e):
                n = p.get("net")
                if n:
                    count[n] = count.get(n, 0) + 1
        return [n for n in self.expected_nets if n != NC and count.get(n, 0) >= 2]

    def __getattr__(self, name):
        # Delegation transparente towards BoardState (place, preplace, add_plane, ...)
        return getattr(self.state, name)

    # --- resolution of objects netlist (Component / Net / PinRef) ---

    def resolve_net(self, obj):
        """Accepte a nom (str), a net or a PinRef -> nom of net.

        A net anonyme is named of after its first pin (ex. "J1.signal").
        """
        from ..core.net import Net, PinRef
        if isinstance(obj, str):
            return obj
        if isinstance(obj, PinRef):
            net = obj.net
        elif isinstance(obj, Net):
            net = obj
        else:
            raise TypeError(f"net attendu (str/Net/PinRef), received {type(obj).__name__}")
        if net is None:
            raise ValueError("pin no connected")
        if net.name is None:
            p = net.pins[0]
            net.name = f"{p.component.designator}.{p.io.name}"
        return net.name

    def resolve_ref(self, obj):
        """Accepte a designator (str) or a Component -> designator."""
        from ..core.component import Component
        return obj.designator if isinstance(obj, Component) else obj

    def _resolve_footprint(self, footprint):
        if footprint is None:
            return None
        from ..core.net import PinRef
        fp = dict(footprint)
        if "pads" in fp:
            resolved = []
            for p in fp["pads"]:
                p = dict(p)
                net = p.get("net")
                if net is not None and not isinstance(net, str):
                    p["net"] = self.resolve_net(net) if (not isinstance(net, PinRef) or net.net is not None) else None
                resolved.append(p)
            fp["pads"] = resolved
        return fp

    # --- wrappers which solve the objects before Delegation ---

    def _footprint_for(self, ref, footprint):
        """Footprint explicit, or loaded from the library KiCad of component,
        or generated from its pins if the library is absente."""
        from ..core.component import Component
        comp = ref if isinstance(ref, Component) else next(
            (c for c in self.schematic.components if c.designator == ref), None)
        if footprint is not None:
            if comp is not None and "pads" in footprint:
                check_footprint_matches_component(comp, footprint, where="footprint explicite")
                # Footprint explicit (ex. extraite of a .kicad_pcb amont) : pads
                # not have not of net -> tamponner from the IO of component by number
                # of pad, otherwise the router not voit no pad of net.
                by_number = {}
                for io in comp._ios.values():
                    if io.number is not None:
                        by_number[str(io.number)] = comp._pinrefs[io.name]
                fp = dict(footprint)
                fp["pads"] = [
                    {**p, "net": p.get("net") if p.get("net") is not None
                     else by_number.get(str(p.get("number")))}
                    for p in fp["pads"]
                ]
                return self._resolve_footprint(fp)
            return self._resolve_footprint(footprint)
        if comp is not None:
            df = getattr(comp, "default_footprint", None)
            if df is not None:  # footprint propre au composant (ex. MountingHole)
                if hasattr(df, "to_dict"):
                    df = df.to_dict()
                return self._resolve_footprint(copy.deepcopy(df))
            from .kicad_lib import footprint_from_component
            try:
                raw = footprint_from_component(comp, kicad_lib_root())
            except FileNotFoundError:
                raw = default_footprint_for(comp)
            if raw and "pads" in raw:
                check_footprint_matches_component(comp, raw, where="footprint librairie/pins")
            return self._resolve_footprint(raw)
        return None

    def place(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        _require_object(ref, "Component")
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.place(self.resolve_ref(ref), x, y, rot=rot,
                                footprint=self._footprint_for(ref, footprint), **kw)

    def preplace(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        _require_object(ref, "Component")
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.preplace(self.resolve_ref(ref), x, y, rot=rot,
                                    footprint=self._footprint_for(ref, footprint), **kw)

    def repair_near(self):
        """Repairs rules `near` no satisfaites (already called by auto_place)."""
        from .placement import repair_near
        return repair_near(self.state)

    def near(self, ref_a, ref_b, max_mm):
        """RULE of placement `near` entre deux composants objets :
        `C1.near(R1, max_mm=2.0)` / `p.near(C1, R1, max_mm=2.0)`.
        The placeur auto the attire fortement ; the DRC checks (max_component_distance)."""
        _require_object(ref_a, "Component")
        _require_object(ref_b, "Component")
        return self.state.add_near(self.resolve_ref(ref_a), self.resolve_ref(ref_b), max_mm)

    def priority(self, *nets):
        """Priority of routing par objets : `ng.priority(clk, usb)` route ces
        nets/objets EN PREMIER, dans l'ordre déclaré. Applied by route_all."""
        from ..core.net import DiffPair
        pr = []
        for n in nets:
            if isinstance(n, DiffPair):
                pr.extend([self.resolve_net(n.net_p), self.resolve_net(n.net_m)])
            else:
                pr.append(self.resolve_net(_require_object(n, "Net/DiffPair")))
        self.state.data["rules"].setdefault("route_priority", []).extend(pr)
        return pr

    def preplace_edge(self, ref, t=0.5, cutout=None, offset_mm=0.0, rot=None, angle=None,
                      footprint=None, near=None, **kw):
        """Connector in edge of board (see BoardState.preplace_edge) : position on
        the outline to the fraction `t` of perimeter, normale sortante, locked.
        `near=(x, y)` : positionnement approximatif, snap magnetic on the edge
        the more close (all shape of outline). `offset_mm` : Overflow (+) or
        gap (-) by report at edge."""
        _require_object(ref, "Component")
        if angle is not None:
            rot = angle
        return self.state.preplace_edge(self.resolve_ref(ref), t=t, cutout=cutout,
                                         offset_mm=offset_mm, rot=rot, near=near,
                                         footprint=self._footprint_for(ref, footprint), **kw)

    def fix_component(self, ref, *a, **kw):
        _require_object(ref, "Component")
        return self.state.fix_component(self.resolve_ref(ref), *a, **kw)

    def net_options(self, net, **kw):
        """Consignes posées sur l'objet Net : préférer `vcc.width_mm = 0.5` /
        `vcc.route_options(...)` directement sur l'objet."""
        _require_object(net, "Net")
        name = self.resolve_net(net)
        r = self.state.net_options(name, **kw)
        # the attribute is also placed on the object Net (PinRef -> .net)
        obj = net
        if isinstance(net, PinRef) and getattr(net, "net", None) is not None:
            obj = net.net
        if kw.get("current_a") is not None and hasattr(obj, "current_a"):
            obj.current_a = float(kw["current_a"])
        if kw.get("voltage_v") is not None and hasattr(obj, "voltage_v"):
            obj.voltage_v = float(kw["voltage_v"])
        return r

    def waypoint(self, net, x, y, layer="top"):
        """Ajoute a point of passage (x, y, layer) at net : routing passera
        by this point (A* chained pad -> waypoints -> pads)."""
        _require_object(net, "Net")
        name = self.resolve_net(net)
        opts = self.state.data["rules"].setdefault("net_options", {}).setdefault(name, {})
        opts.setdefault("waypoints", []).append({"x": float(x), "y": float(y), "layer": layer})
        return opts["waypoints"]

    def _rn(self, x):
        """Nom of net : object Net/PinRef -> nom ; string (pattern) -> tel quel."""
        return x if isinstance(x, str) else self.resolve_net(x)

    def assign_net_class(self, net, net_class):
        """Affecte un net (objet) à une classe de nets (objet NetClass) :
        `p.assign_net_class(vbus, pwr)` ou `pwr.add(vbus)`."""
        _require_object(net, "Net")
        from ..core.net import NetClass
        if not isinstance(net_class, NetClass):
            raise TypeError("assign_net_class: passer l'objet NetClass (sch.net_class(...)), pas un nom")
        self.sync_group_object(net_class)
        if net not in net_class.nets:
            net_class.add(net)
        return self.state.assign_net_class(self.resolve_net(net), net_class.label)

    def remove_net(self, net):
        _require_object(net, "Net")
        return self.state.remove_net(self.resolve_net(net))

    def add_length_group(self, name, nets, tolerance_mm=0.5):
        """Groupe de length-matching par objets : préférer un groupe objet
        `bus = sch.group(); bus.add(n1, n2); bus.length_tolerance_mm = 0.5`."""
        from ..core.net import NetGroup
        if isinstance(name, NetGroup):
            g = name
            for n in nets:
                g.add(n)
            g.length_tolerance_mm = tolerance_mm
            self.sync_group_object(g)
            return self.state.add_length_group(g.label or f"group:{id(g)}",
                                               [self.resolve_net(n) for n in g.nets], tolerance_mm)
        return self.state.add_length_group(name, [self.resolve_net(_require_object(n, "Net")) for n in nets], tolerance_mm)

    def add_impedance_rule(self, name, z0_ohm, net, tolerance_pct=10.0):
        _require_object(net, "Net")
        return self.state.add_impedance_rule(name, z0_ohm, self.resolve_net(net), tolerance_pct)

    def add_custom_rule(self, name, kind, min_mm, net_a=None, net_b=None):
        return self.add_custom_rule_object(kind, min_mm, net_a=net_a, net_b=net_b, name=name)

    def add_custom_rule_object(self, kind, min_mm, net_a=None, net_b=None, name=None):
        """Règle custom par objets : `hv.clearance_to(gnd, 3.0)` ou
        `p.add_custom_rule_object('clearance', 3.0, net_a=hv, net_b=gnd)`."""
        from ..core.net import Rule
        if isinstance(kind, Rule):
            kind = kind.value
        ka = None if net_a is None else self.resolve_net(_require_object(net_a, "Net"))
        kb = None if net_b is None else self.resolve_net(_require_object(net_b, "Net"))
        nm = name or f"{kind}:{ka}/{kb}"
        return self.state.add_custom_rule(nm, kind, min_mm, net_a=ka, net_b=kb)

    def waive(self, rule, ref=None, net=None):
        from ..core.net import Rule
        _r = Rule.of(rule)
        rule = _r.value if isinstance(_r, Rule) else _r
        if ref is not None:
            _require_object(ref, "Component")
        if net is not None:
            _require_object(net, "Net")
        return self.state.waive(
            rule,
            ref=None if ref is None else self.resolve_ref(ref),
            net=None if net is None else self.resolve_net(net))

    def _sync_object_attrs(self):
        """Recopie the attributes of objects of schematic (net.current_a,
        comp.max_current_a) in the state -> lus by the DRC (without journal)."""
        opts = self.state.data["rules"]["net_options"]
        for n in self.schematic.nets:
            ca = getattr(n, "current_a", None)
            vv = getattr(n, "voltage_v", None)
            if vv is None:
                for pin in getattr(n, "pins", []):
                    io = getattr(pin, "io", None)
                    if io is not None and getattr(io, "voltage", None) is not None:
                        vv = max(vv or 0.0, float(io.voltage))
            if ca is not None or vv is not None:
                name = self.resolve_net(n)
                if ca is not None:
                    opts.setdefault(name, {})["current_a"] = float(ca)
                if vv is not None:
                    opts.setdefault(name, {})["voltage_v"] = float(vv)
        comp_cur = {}
        for comp in getattr(self.schematic, "components", []) or []:
            mca = getattr(comp, "max_current_a", None)
            if mca is not None:
                comp_cur[self.resolve_ref(comp)] = float(mca)
        if comp_cur:
            self.state.data["rules"]["component_current"] = comp_cur
        # silkscreen at the level of component (comp.silk_text) -> board.silk
        silk = self.state.data["board"].setdefault("silk", [])
        for comp in getattr(self.schematic, "components", []) or []:
            st = getattr(comp, "silk_text", None)
            if st and self.resolve_ref(comp) in self.state.data["placement"]:
                e = self.state.data["placement"][self.resolve_ref(comp)]
                entry = {"kind": "text", "text": str(st), "x": float(e["x"]),
                         "y": float(e["y"]) - 3.0, "size": 1.5,
                         "layer": e.get("layer", "top"), "rot": float(e.get("rot", 0))}
                if entry not in silk:
                    silk.append(entry)

    def diff_pair(self, net_p, net_m, label=None, **kw):
        """Déclare une paire différentielle par objets : `usb = sch.diff_pair(dp, dm)`
        (crée l'objet DiffPair), ou `p.diff_pair(dp, dm, gap_mm=0.15)` ici.
        Length matching auto + DRC skew/width."""
        _require_object(net_p, "Net")
        _require_object(net_m, "Net")
        pair = self.schematic.diff_pair(net_p, net_m, label=label)
        if kw.get("gap_mm") is not None or kw.get("spacing_mm") is not None:
            pair.gap_mm = kw.get("gap_mm", kw.get("spacing_mm"))
        if kw.get("width_mm") is not None:
            pair.width_mm = kw["width_mm"]
        if kw.get("impedance") is not None:
            pair.impedance = kw["impedance"]
        if kw.get("tolerance_mm") is not None:
            pair.tolerance_mm = kw["tolerance_mm"]
        self.sync_group_object(pair)
        return pair

    def route_diff_pair(self, pair, grid_mm=0.1):
        """Route la paire (objet DiffPair) puis length-matche (trombone)."""
        from ..core.net import DiffPair
        if isinstance(pair, DiffPair):
            return self.route_diff_pair_object(pair, grid_mm=grid_mm)
        return self.route_diff_pair_object(self._pair_by_label(pair), grid_mm=grid_mm)

    def _pair_by_label(self, label):
        for p in getattr(self.schematic, "diff_pairs", []):
            if p.label == label:
                return p
        raise KeyError(f"paire différentielle inconnue: {label!r} (utiliser sch.diff_pair(dp, dm))")

    def route_diff_pair_object(self, pair, grid_mm=0.1):
        """Route un objet DiffPair : enregistre la règle puis route P+M+trombone."""
        from .router import route_diff_pair as _rdp
        self.sync_group_object(pair)
        label = pair.label or f"diff:{self.resolve_net(pair.net_p)}/{self.resolve_net(pair.net_m)}"
        return _rdp(self.state, label, grid_mm=grid_mm)

    def route(self, net, grid_mm=None, max_attempts=50, time_budget_ms=2000):
        """Route a net (objet Net/PinRef) (A* + vias), logged. `time_budget_ms` :
        budget by call A* (timeout court Side Rust)."""
        _require_object(net, "Net")
        return connect_net(self.state, self.resolve_net(net), grid_mm=grid_mm,
                           max_attempts=max_attempts, time_budget_ms=time_budget_ms)  # grid_mm=None -> board.grid_mm

    def route_net(self, net, **kw):
        _require_object(net, "Net")
        return self.state.route_net(self.resolve_net(net), **kw)

    def add_plane(self, name, net, **kw):
        _require_object(net, "Net")
        return self.state.add_plane(name, self.resolve_net(net), **kw)

    def plane_strategy(self, stackup="4L"):
        from .planes import apply_plane_strategy
        return apply_plane_strategy(self.state, self.schematic, stackup=stackup)

    def auto_place(self, footprints=None, init_positions=None, progress_cb=None, **kw):
        if init_positions:
            init_positions = {self.resolve_ref(r): xy for r, xy in init_positions.items()}
        from .placement import auto_place as _ap
        placed = self.state.data["placement"]
        fixed = self.state.data["constraints"]["fixed_components"]
        fps = {}
        for c in self.schematic.components:
            ref = c.designator
            if ref in placed or ref in fixed:
                # already placed (ex. preplace) : its VRAIE size compte for the
                # collisions, same he is fixe (otherwise the Rust the voit in 2x2)
                fps[ref] = placed[ref].get("footprint") or self._footprint_for(c, None)
                continue
            f = (footprints or {}).get(c, (footprints or {}).get(ref))
            if f or getattr(c, "footprint", None):
                fps[ref] = self._footprint_for(c, f)
        # golden rule revised : grille FIXE (0,025 mm by default, adjustable by
        # the operator via board.grid_mm) — more of derivation GCD automatique.
        # Pads are snapped at ceil to the pose (state.place) : they fall
        # always on the grid, same if the footprint not in is not a multiple.
        cb = progress_cb if progress_cb is not None else PLACEMENT_PROGRESS_CB
        placed = _ap(self.state, self.schematic, footprints=fps or None,
                     init_positions=init_positions, progress_cb=cb, **kw)
        # DRC of placement bloquant en sortie of placement : not of routing possible
        # on a placement invalide (outline, cutout, overlap, grille pads...).
        bad = self.check_placement()
        if bad:
            raise ValueError(
                f"auto_place: {len(bad)} erreur(s) DRC de placement — placement invalide "
                f"(voir ci-dessus) ; corriger footprints/contraintes/preplace.")
        return placed

    def escape_fanout(self, grid_mm=None, fine_pitch_mm=1.0, max_dist_mm=4.0,
                      via_in_pad=False, nets=None, refs=None):
        """Stage of escape to run BEFORE `route_all()` : for each pad of
        component fine-pitch, pose a via at point libre the more close out
        of footprints (direction radiale) and route pad -> via in direct.
        Idempotente (pads already equipped of a via ignored) ; `route_all(...)`
        the relance of all way (option `escape=False` for deactivate).
        `via_in_pad=True` (option user) : via traversante at the center
        of pads PTH only, never on the SMD."""
        from .router import escape_fanout_pass
        return escape_fanout_pass(self.state, grid_mm=grid_mm,
                                  fine_pitch_mm=fine_pitch_mm, max_dist_mm=max_dist_mm,
                                  via_in_pad=via_in_pad, nets=nets, refs=refs)

    PLACEMENT_RULES = ("board_outline", "cutout_clearance", "component_clearance",
                       "keep_out", "npth_clearance", "max_component_distance",
                       "pad_grid_alignment", "net_clearance")  # NO-GO : not of routing if a pad is off grid or pad-to-pad < clearance

    def check_placement(self):
        """Passe DRC of placement only (outline, cutouts, overlaps,
        keep-out, NPTH) — errors bloquantes for routing. Returns the
        violations of placement in error."""
        violations = run_drc(self.state)
        bad = [v for v in violations
               if v.severity == "error" and v.rule in self.PLACEMENT_RULES]
        for v in bad:
            print("PLACEMENT[%s] %s (ref=%s) : %s" % (v.rule, v.type, v.ref, v.message[:100]))
        return bad

    def _stitch_plane_pads(self, grid_mm=None):
        """Via of stitching : each pad of a net servi by a plan and located on a
        other layer receives a via crossing -> the DRC the connecte at plan. The via
        is posed AT the pad if the pad is in the region of the plan, otherwise at the
        point of the region the more close of the pad (plans découpés en zones :
        a via on a pad hors zone traverserait the cuivre of a autre net) ; the routing
        of the net then connects pad -> via.
        `grid_mm` : grille de routage (celle de route_all) — jamais la grille board
        en nm (anti-OOM dans astar_core)."""
        from .drc import _pad_positions, layer_index, layer_order, ipc_rules
        from .geometry import inside_board
        from .planes import plane_contains
        state = self.state
        order = layer_order(state)
        rules = board_rules(state.data["board"])
        board = state.data["board"]
        from .placement import occupancy_grid_mm
        g = float(grid_mm) if grid_mm else occupancy_grid_mm(board)
        for pname, plane in state.data.get("planes", {}).items():
            if plane.get("layer") not in order:
                continue
            pli = layer_index(state, plane["layer"])
            net = plane["net"]
            vm = float(rules.get("via_pad_mm", 0.5)) / 2 + float(rules.get("clearance_mm", 0.2)) + 0.1
            _clr = float(rules.get("clearance_mm", 0.2))

            def _seg_pt_dist(x1, y1, x2, y2, px, py):
                dx, dy = x2 - x1, y2 - y1
                L2 = dx * dx + dy * dy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
                return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

            def _seg_free_of_others(px, py, vx, vy):
                # le dogbone pad->via ne doit croiser aucun via/segment d'un autre net
                steps = max(1, int(math.hypot(vx - px, vy - py) / (g / 2)))
                for i in range(steps + 1):
                    t = i / steps
                    x, y = px + t * (vx - px), py + t * (vy - py)
                    for nname, nentry in state.data["routing"]["nets"].items():
                        if nname == net:
                            continue
                        for v in nentry.get("vias", []):
                            if math.hypot(v["x"] - x, v["y"] - y) < float(v.get("pad_mm", 0.6)) / 2 + _clr + vm:
                                return False
                        for s in nentry.get("segments", []):
                            if _seg_pt_dist(s["from"][0], s["from"][1], s["to"][0], s["to"][1], x, y) \
                                    < float(s.get("width_mm", 0.2)) / 2 + _clr + vm:
                                return False
                return True

            # pads de tous les composants (hash spatial 4 mm) : un dogbone ne doit
            # pas passer à moins de pad/2 + clearance + via sur un pad étranger
            _PAD_CELL = 4.0
            _pad_hash = {}
            for _ref, _entry in state.data["placement"].items():
                for _p in _pad_positions(_ref, _entry):
                    if _p.get("net") == net:
                        continue
                    # pad non circulaire : rayon = demi-diagonale (couvre l'OBB
                    # tournée) ; sinon cercle de size_mm
                    if _p.get("shape") and _p["shape"] != "circle" and "w_mm" in _p:
                        qr = math.hypot(float(_p["w_mm"]), float(_p.get("h_mm", _p["w_mm"]))) / 2
                    else:
                        qr = _p.get("size_mm", 1.0) / 2
                    _pad_hash.setdefault((int(_p["x"] // _PAD_CELL), int(_p["y"] // _PAD_CELL)), []) \
                        .append((_p["x"], _p["y"], qr))

            def _seg_free_of_pads(px, py, vx, vy):
                steps = max(1, int(math.hypot(vx - px, vy - py) / (g / 2)))
                for i in range(steps + 1):
                    t = i / steps
                    x, y = px + t * (vx - px), py + t * (vy - py)
                    cx, cy = int(x // _PAD_CELL), int(y // _PAD_CELL)
                    for gx in (cx - 1, cx, cx + 1):
                        for gy in (cy - 1, cy, cy + 1):
                            for (qx, qy, qr) in _pad_hash.get((gx, gy), ()):
                                if math.hypot(qx - x, qy - y) < qr + _clr + vm:
                                    return False
                return True

            def _seg_inside_board(px, py, vx, vy):
                # le dogbone pad->via doit rester dans le board (outline + cutouts)
                # avec la marge DRC, sinon cutout_clearance/board_outline
                margin = _clr + vm + 0.1
                steps = max(1, int(math.hypot(vx - px, vy - py) / (g / 2)))
                for i in range(steps + 1):
                    t = i / steps
                    if not inside_board(state, px + t * (vx - px), py + t * (vy - py), margin=margin):
                        return False
                return True

            def _via_point_in_plane(px, py):
                """Point of the région of the plan the more close of (px, py), on the
                grid, in the board AND out of all the footprints (the via is never
                on a pad row : it would block the escape of the signaux voisins) ;
                the pad lui-same only if no alternative."""
                from .drc import _bbox
                boxes = [_bbox(e) for e in state.data["placement"].values()]

                def _free_of_others(x, y):
                    # pas de via/segment d'un AUTRE net à moins de via_pad/2 + clr (+ w/2)
                    for nname, nentry in state.data["routing"]["nets"].items():
                        if nname == net:
                            continue
                        for v in nentry.get("vias", []):
                            if math.hypot(v["x"] - x, v["y"] - y) < float(v.get("pad_mm", 0.6)) / 2 + _clr + vm:
                                return False
                        for s in nentry.get("segments", []):
                            if _seg_pt_dist(s["from"][0], s["from"][1], s["to"][0], s["to"][1], x, y) \
                                    < float(s.get("width_mm", 0.2)) / 2 + _clr + vm:
                                return False
                    return True

                def _free_of_boxes(x, y):
                    return all(not (b[0] - vm <= x <= b[2] + vm and b[1] - vm <= y <= b[3] + vm)
                               for b in boxes)

                if plane_contains(plane, board, px, py) and inside_board(state, px, py, margin=0.3) \
                        and _free_of_others(px, py):
                    return px, py, None  # via sur le pad si le pad est dans son plan
                # recherche grossière puis fine : balayage radial par pas de 2 mm
                # (plane_contains sur polygone est O(npts), fait UNE fois par anneau
                # grossier, pas à chaque cellule de la grille fine)
                r_max = min(60.0, max(float(board["width_mm"]), float(board["height_mm"])))
                coarse = []
                r = 2.0
                while r <= r_max and not coarse:
                    for k in range(32):
                        a = 2 * math.pi * k / 32
                        x = round((px + r * math.cos(a)) / g) * g
                        y = round((py + r * math.sin(a)) / g) * g
                        if plane_contains(plane, board, x, y) and inside_board(state, x, y, margin=0.3):
                            coarse.append((math.hypot(x - px, y - py), x, y))
                    r += 2.0
                # affinement fin autour du premier anneau grossier touché, en
                # préférant le candidat dont le dogbone droit évite les pads étrangers
                cands = []
                if coarse:
                    r0 = min(c[0] for c in coarse)
                    r = max(g, r0 - 2.0)
                    while r <= r0 + 2.0:
                        for k in range(32):
                            a = 2 * math.pi * k / 32
                            x = round((px + r * math.cos(a)) / g) * g
                            y = round((py + r * math.sin(a)) / g) * g
                            if plane_contains(plane, board, x, y) and inside_board(state, x, y, margin=0.3):
                                cands.append((math.hypot(x - px, y - py), x, y))
                        r += g
                cands.sort()
                best = None
                for d, x, y in cands[:64]:
                    if _free_of_others(x, y) and _seg_free_of_pads(px, py, x, y):
                        best = (d, x, y)
                        break
                if best is None and cands:
                    # 2e essai relaxé : le plus proche, même s'il frôle (un via de
                    # stitch un peu proche vaut mieux qu'un pad non connecté)
                    best = cands[0]
                if best is None:
                    return px, py, None  # repli : le pad lui-même
                vx, vy = best[1], best[2]
                # dogbone droit d'abord (les rails couvrent leur zone : le dogbone
                # est court) ; A* seulement si le droit n'est pas possible, et
                # seulement si le chemin reste court (un long dogbone A* serait
                # une piste qui traverse toute la carte et croise les signaux)
                if math.hypot(vx - px, vy - py) <= 40.0 and _seg_inside_board(px, py, vx, vy) \
                        and _seg_free_of_others(px, py, vx, vy) and _seg_free_of_pads(px, py, vx, vy):
                    return vx, vy, [{"from": [px, py], "to": [vx, vy], "layer": "top"}]
                path = None
                try:
                    from .router import astar_route, RouteTimeout
                    path = astar_route(state, (px, py), (vx, vy), net=net, layer="top",
                                       goal_layer="top", grid_mm=g, allow_via=False,
                                       max_expansions=60000, time_budget_ms=250)
                except RouteTimeout:
                    path = None
                if path and path.get("segments"):
                    plen = sum(math.hypot(s["to"][0] - s["from"][0], s["to"][1] - s["from"][1])
                               for s in path["segments"])
                    if plen <= 40.0:
                        return vx, vy, path["segments"]
                # dernier recours : segment droit seulement s'il ne croise aucun
                # pad étranger (sinon le DRC flaguerait un net_clearance) ; à la
                # place, via sur le pad sans dogbone (pas de piste qui chevauche)
                if _seg_free_of_pads(px, py, vx, vy):
                    return vx, vy, [{"from": [px, py], "to": [vx, vy], "layer": "top"}]
                return px, py, []

            for ref, entry in state.data["placement"].items():
                for pad in _pad_positions(ref, entry):
                    if pad["net"] != net:
                        continue
                    if layer_index(state, pad["layer"]) == pli:
                        continue  # pad already on the layer of plan
                    vx, vy, dogbone = _via_point_in_plane(float(pad["x"]), float(pad["y"]))
                    entry_r = state.data["routing"]["nets"].setdefault(
                        net, {"segments": [], "vias": []})
                    _via_exists = any(abs(v["x"] - vx) < 1e-9 and abs(v["y"] - vy) < 1e-9
                                      for v in entry_r["vias"])
                    if not _via_exists:
                        state.add_via(net, {"x": vx, "y": vy, "type": "through",
                                            "drill_mm": rules["via_drill_mm"],
                                            "pad_mm": rules["via_pad_mm"]})
                    # pad hors of the région of the plan : short piste directe pad -> via
                    # (on not route not the whole rail net : the via alone connecte at plan)
                    if dogbone:
                        for seg in dogbone:
                            seg = dict(seg)
                            seg.setdefault("layer", pad["layer"])
                            state.add_segment(net, seg)

    def route_all(self, grid_mm=None, skip_plane_nets=True, use_pathfinder=False,
                  pathfinder_iter=12, time_budget_ms=500, fanout=True, pth_multilayer=False,
                  escape=True, via_in_pad=False, retry_max_total_ms=60000, rescue_max_total_ms=60000,
                  total_budget_ms=30000, strict=True, progress_cb=None):
        """Route all nets of the netlist (except the ones servis by a plan).

        The differential pairs declared (diff_pair) are routed via
        route_diff_pair (P then M + length matching), the others nets
        individuellement. **Refuse of router if placement a errors**
        (passe DRC of placement in garde-fou). Grille auto = GCD(pitches pads,
        clearance, trace) (golden rule §0, capped in cellules ; /2 if necessary,
        it remains a multiple) except `grid_mm` explicit (forcing)."""
        self.state.data.setdefault("rules", {})["fanout"] = fanout
        self.state.data["rules"]["pth_multilayer"] = pth_multilayer
        if grid_mm is None:
            grid_mm = board_grid_mm(self.state.data["board"])
        bad = self.check_placement()
        if bad:
            raise ValueError(
                f"route_all cancelled : {len(bad)} error(s) of placement "
                f"(see IC-dessus) — corriger placement of abord "
                f"(auto_place/preplace/move).")
        plane_nets = {p["net"] for p in self.state.data["planes"].values()}
        if skip_plane_nets:
            self._stitch_plane_pads(grid_mm=grid_mm)  # pads of rails -> via towards the layer of plan
        # a net is also "servi by a plan" he contient a pin set_power :
        # the nommage tardif nets peut not not match at nom Stored in the
        # plan (otherwise a rail integer serait routed in traces, grille refined at pitch
        # of pads of connector -> A* interminable)
        from ..core.io import IOType as _IOT
        for net in self.schematic.nets:
            if net.name and any(pin.io.type in (_IOT.POWER, _IOT.GROUND) and pin.io.plan
                                 for pin in net.pins):
                plane_nets.add(net.name)
        self.sync_object_rules()
        by_name = {n.name: n for n in self.schematic.nets}
        pairs = [r for r in self.state.data["rules"]["custom_rules"]
                 if r.get("kind") == "diff_pair"]
        paired_nets = {n for r in pairs for n in r.get("nets", [])}
        results = {}
        for rule in pairs:
            nets = [n for n in rule.get("nets", []) if n not in plane_nets or not skip_plane_nets]
            if len(nets) == 2:
                results[rule["name"]] = self.route_diff_pair(rule["name"], grid_mm=grid_mm)
            else:
                for n in nets:
                    results[n] = self.route(by_name[n], grid_mm=grid_mm)
        singles = [net for net in self.routable_nets
                   if not (skip_plane_nets and net in plane_nets) and net not in paired_nets]
        # rails of alim/ground of abord : on a shape constraint (anneau) their traces
        # peuvent close of corridors and bloquer the signaux routed after
        from ..core.io import IOType
        power_nets = {net.name for net in self.schematic.nets
                      if any(pin.io.type in (IOType.POWER, IOType.GROUND) for pin in net.pins)}
        # ordre of routing : prioritys declared (ng.priority) of abord in the ordre,
        # then rails of alim, then the remains by nom
        pr = self.state.data["rules"].get("route_priority", [])
        prank = {n: i for i, n in enumerate(pr)}
        # Methodology way KiCad : prioritys declared of abord, then rails
        # of alim, then nets SORTED BY LENGTH CROISSANTE (HPWL Manhattan) — the
        # nets courts of abord free less of corridors and pass mieux
        from .drc import _pad_positions
        def _hpwl(net):
            pads = [p for ref, e in self.state.data["placement"].items()
                    for p in _pad_positions(ref, e) if p.get("net") == net]
            if len(pads) < 2:
                return 0.0
            xs = [p["x"] for p in pads]; ys = [p["y"] for p in pads]
            return (max(xs) - min(xs)) + (max(ys) - min(ys))
        singles.sort(key=lambda n: (n not in prank, prank.get(n, 0), n not in power_nets,
                                    _hpwl(n), n))
        if use_pathfinder and singles:
            from .router import pathfinder_route_all
            ok = pathfinder_route_all(self.state, singles, grid_mm=grid_mm,
                                      max_iter=pathfinder_iter,
                                      time_budget_ms=min(time_budget_ms, 300))
            for net in singles:
                results[net] = ok
        else:
            from .router import connect_nets_batch, escape_fanout_pass
            # NOT of escape automatique here : call ng.escape_fanout() BEFORE
            # route_all() — she is BLOQUANTE (RuntimeError) if a pad fine-pitch
            # not a not its via of escape.
            def _progress(done, total, name, ok=True):
                cb = progress_cb if progress_cb is not None else PROGRESS_CB
                if cb is not None:
                    cb(done, total, name, ok)
                    return
                pct = 100.0 * done / max(total, 1)
                bar = "#" * int(pct / 5) + "-" * (20 - int(pct / 5))
                state = "" if ok else " [FAILURE]"
                print("\rroutage [%s] %d/%d (%.0f%%) %s%s" % (bar, done, total, pct, name, state), end="", flush=True)
                if done == total:
                    print()
            # routage sequentiel net par net (chaque net voit les precedentes via
            # le delta ROUTED + halo) : plus robuste que le batch Rust sur les
            # cartes denses ; deadline globale = total_budget_ms
            import time as _t3
            _deadline = _t3.time() + total_budget_ms / 1000.0
            for _i, _net in enumerate(singles):
                if _t3.time() > _deadline:
                    results[_net] = False
                    continue
                _progress(_i, len(singles), _net)
                results[_net] = connect_net(self.state, _net, grid_mm=grid_mm,
                                            time_budget_ms=time_budget_ms,
                                            max_attempts=4)
            _progress(len(singles), len(singles), "")
        # retry nets always no connectes TO THE SAME GRILLE (she not change never)
        from .drc import run_drc, board_rules
        from .router import length_match_groups
        import time as _t
        retry_deadline = _t.time() + retry_max_total_ms / 1000.0
        for factor in (1,):
            failing = sorted({v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                              if v.rule == "net_connectivity" and v.severity == "error"
                              and v.net not in plane_nets})  # plans servis par cuivre, pas par A*
            if not failing:
                break
            for net in failing:
                if _t.time() > retry_deadline:
                    # budget global of retry exhausted : nets restants pass at
                    # rescue then seront reported, not retried to the infini
                    results[net] = False
                    continue
                # retry with budget strict (the deadline Rust is a true timeout) :
                # on ripped d'abord the net (ses segments partiels bloquent), puis
                # re-routage dur from zéro
                self.state.route_net(net, segments=[], vias=[])
                results[net] = self.route(by_name[net], grid_mm=grid_mm,
                                          max_attempts=6, time_budget_ms=3000)
        # passe of secours : congestion negotiated (PathFinder) for the derniers nets
        # still cut, with rip-up nets in conflit -> re-routing dur
        # budgets stricts : max_iter capped, time_budget_ms real, deadline global
        failing = sorted({v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                          if v.rule == "net_connectivity" and v.severity == "error"
                          and v.net not in plane_nets})
        if failing:
            from .router import pathfinder_rescue
            pathfinder_rescue(self.state, failing, grid_mm=grid_mm,
                              max_iter=4, time_budget_ms=1500,
                              max_total_ms=rescue_max_total_ms)
            # not marquer OK that this which is really connected (checked by DRC)
            still = {v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                     if v.rule == "net_connectivity" and v.severity == "error"}
            for net in failing:
                results[net] = net not in still
        # nettoyage des violations of clearance residuelles (croisements laisses
        # par la passe soft de secours) : on rip-up the nets impliqués and on
        # re-route en dur (bloquant) un par un — un net non re-routable reste
        # non route (connectivite), mais ne croise plus les autres.
        if strict:
            import time as _t2
            _clean_deadline = _t2.time() + min(rescue_max_total_ms, 8000) / 1000.0
            _err_count = lambda: sum(1 for v in run_drc(self.state, expected_nets=self.expected_nets)
                                     if v.severity == "error")
            _best = _err_count()
            for _round in range(3):
                if _t2.time() > _clean_deadline:
                    break
                _viol_pairs = [(v.net, v.message) for v in run_drc(self.state, expected_nets=self.expected_nets)
                               if v.rule in ("net_clearance", "voltage_clearance")
                               and v.severity == "error" and v.net in self.expected_nets
                               and v.net not in plane_nets]
                # les plans ne sont jamais rippés (leurs segments sont des stitchs pad->via)
                if not _viol_pairs:
                    break
                # on ne rip-up qu'UN SEUL net par passe : the plus court (moins of
                # segments) — l'autre reste en place et bloque dur le re-routage
                _segs = {n: len(self.state.data["routing"]["nets"].get(n, {}).get("segments", []))
                         for n, _m in _viol_pairs}
                _victim = min(_segs, key=lambda n: (_segs[n], n))
                _seq = self.state.data["history"][-1]["seq"] if self.state.data["history"] else 0
                self.state.route_net(_victim, segments=[], vias=[])
                self.route(by_name[_victim], grid_mm=grid_mm, max_attempts=4, time_budget_ms=1500)
                # garde-fou : si le rip-up + re-routage aggrave le DRC, on annule
                _now = _err_count()
                if _now > _best:
                    self.state.revert_to(_seq)
                    break
                _best = _now
        results["_length_matched"] = length_match_groups(self.state)
        from .router import ROUTE_STATS as _RS
        failed = _RS.get("failed_nets", [])
        if failed:
            print("ROUTING ECHOUE on %d net(s) :" % len(failed))
            for net, why in failed:
                print("  %s : %s" % (net, why))
        results["_failed_nets"] = [n for n, _ in failed]
        if strict:
            # DRC bloquant en sortie of routage : not of validation/gerber on a
            # routage en erreur (connectivity, clearance, plans...).
            remaining = [v for v in run_drc(self.state, expected_nets=self.expected_nets)
                         if v.severity == "error"]
            if remaining:
                raise ValueError(
                    f"route_all: {len(remaining)} erreur(s) DRC persistante(s) après "
                    f"routage : " + "; ".join(
                        f"{v.rule}({v.net or v.ref})" for v in remaining))
        return results

    def suggest_layers(self, utilization_max=0.45):
        """Estime if the layers signal actuelles suffisent (heuristique).

        Request = somme of lengths of nets (routed, otherwise estimation
        Manhattan between pads) x (width + clearance). Offre = area board
        x nb layers signal x utilization_max. Returns a dict with
        the utilisation estimated and the number of layers signal recommended.
        """
        from .drc import net_length_mm, ipc_rules, class_rules, _pad_positions
        board = self.state.data["board"]
        area = float(board["width_mm"]) * float(board["height_mm"])
        n_sig = len(self.state.data["board"].get("signal_layers") or ["top", "bottom"])
        clearance = board_rules(board)["clearance_mm"]
        demand = 0.0
        for net in self.expected_nets:
            entry = self.state.data["routing"]["nets"].get(net)
            if entry and entry.get("segments"):
                length = net_length_mm(self.state, net)
            else:
                pads = [p for ref, e in self.state.data["placement"].items()
                        for p in _pad_positions(ref, e) if p["net"] == net]
                length = 0.0
                for i in range(len(pads)):
                    for j in range(i + 1, len(pads)):
                        length += abs(pads[i]["x"] - pads[j]["x"]) + abs(pads[i]["y"] - pads[j]["y"])
                length = max(length, 1.0)
            w = float((entry or {}).get("width_mm", class_rules(self.state, net)["trace_width_mm"]))
            demand += length * (w + 2 * clearance)
        supply = area * n_sig
        util = demand / supply if supply > 0 else 1.0
        recommended = n_sig
        while util > utilization_max and recommended < 8:
            recommended += 1
            util = demand / (area * recommended)
        return {"signal_layers": n_sig, "recommended": recommended,
                "utilization": util, "demand_mm2": demand, "supply_mm2": supply,
                "reason": ("densite of routing %.0f%% > %.0f%% : add of layers signal"
                           % (util * 100, utilization_max * 100)) if recommended > n_sig
                          else "densite of routing %.0f%% OK on %d layer(s) signal" % (util * 100, n_sig)}

    def stats(self):
        """Statistiques board (density footprints, HPWL estimated, routing) : computed
        and displayed (a row), returned under shape of dict."""
        from .placement import placement_stats
        s = placement_stats(self.state, self.schematic)
        print("stats: %(n_components)d components (%(n_fixed)d fixed) | density footprint "
              "%(density_pct).1f%% (%(footprint_area_mm2).0f / %(board_area_mm2).0f mm2) | "
              "HPWL ~%(hpwl_mm).0f mm on %(n_nets)d nets | traces %(trace_length_mm).0f mm, "
              "%(n_vias)d vias, %(n_nets_routed)d nets routed | gap min %(min_component_gap_mm)s mm" % s)
        return s

    def check(self):
        """DRC complet ; prints the stats then returns the violations (errors +
        warnings) and the stocke."""
        self.sync_object_rules()
        self.stats()
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        return violations

    def drc_report(self):
        """Analyse of violations grouped by RULE (with example) — for decide of
        retouches chirurgicales manuelles (`route_net` with segments explicites,
        `remove_segment`/`remove_net`) before of relancer `route_all()` (which not
        reroute that nets still no connected). Returns the list grouped."""
        from .drc import summarize_violations
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        summary = summarize_violations(violations)
        for item in summary:
            print("DRC[%s] x%d (%s) ex: %s" % (item["rule"], item["count"],
                                                item["severity"], item["example"][:100]))
        return summary

    def errors(self):
        """Violations of severity error only (bloquent the export Gerber)."""
        return [v for v in run_drc(self.state, expected_nets=self.expected_nets)
                if v.severity == "error"]

    def render_png(self, path, **kw):
        """Rendu PNG de l'état courant (placement seul ou routage incomplet)."""
        from .render import render_png
        return render_png(self.state, path, **kw)

    def render_svg(self, path=None, **kw):
        """Rendu SVG de l'état courant (placement ou routage), retourne le SVG."""
        from .render import render_svg
        return render_svg(self.state, path, **kw)

    def gerber(self, outdir, check=True):
        self._sync_object_attrs()
        return write_gerber(self.state, outdir, check=check)

    def ipc2581(self, path):
        from .ipc2581 import write_ipc2581
        return write_ipc2581(self.state, path)

    def trace_report(self):
        from .drc import trace_report
        return trace_report(self.state)

    def ipc_report(self):
        from .drc import ipc_compliance_report
        self._sync_object_attrs()
        return ipc_compliance_report(self.state, expected_nets=self.expected_nets)

    def kicad_pcb(self, path):
        from .kicad_pcb import write_kicad_pcb
        return write_kicad_pcb(self.state, path)

    def view(self, outdir="gerber", wait=False):
        from .view import view as _view
        return _view(outdir, wait=wait)

    def add_logo(self, source, x, y, width_mm=None, layer="top", rot=0.0):
        """Logo SVG in silkscreen (see BoardState.add_logo)."""
        return self.state.add_logo(source, x, y, width_mm=width_mm, layer=layer, rot=rot)

    def fab(self, outdir="fab"):
        from .fab import fab_package
        self._sync_object_attrs()
        return fab_package(self.state, outdir, schematic=self.schematic)


def project(schematic, path="board_state.json", **board_kwargs):
    return BoardProject(schematic, path=path, **board_kwargs)


_current = None


def board(path="board_state.json", **board_kwargs):
    """Creates (or recharge) the board of the context current (schematic current).

    No schematic in parallel : like `new_schematic()`/`display()`, on travaille
    on the schematic current. The calls suivants (`preplace`, `auto_place`,
    `route_all`, `check`, `gerber`, ...) visent this board via the module.
    """
    global _current
    from ..core.schematic import current_schematic
    _current = BoardProject(current_schematic(), path=path, **board_kwargs)
    return _current


def current_board():
    global _current
    if _current is None:
        raise RuntimeError("no board courante : appelez of abord board(...) after new_schematic(...)")
    return _current


def _register_current(project):
    """La dernière board créée devient la board courante (cohérent avec
    current_schematic() : `R1.place(...)`/`sig.route()` visent cette board)."""
    global _current
    _current = project
