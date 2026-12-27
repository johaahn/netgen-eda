"""BoardProject : pont minimal entre le script de schéma et la carte.

Usage dans le script de conception (même fichier, contexte courant) :

    sch = new_schematic("rc")
    J1 = BNC(); R1 = Resistor0603_10k(); ...
    J1.signal = R1.pin1
    ...
    b = project(sch, "rc_board.json", width_mm=60, height_mm=40)
    b.preplace("J1", 5, 20, footprint=...)
    b.place("R1", 20, 20, footprint=...)
    b.route("SIG_IN"); b.route("SIG_OUT"); b.route("GND")
    b.check()                 # DRC complet (géométrie + continuité + nets attendus)
    write_netlist("rc.net")    # netlist
    b.gerber("gerber/")       # Gerber (refusé si DRC non clean)
"""

import os
from .geometry import board_grid_mm

from ..core.net import PinRef
from .drc import run_drc, board_rules
from .gerber_export import write_gerber
from .planes import auto_planes
from .router import connect_net
from .state import BoardState

_KICAD_LIB_ROOT = os.environ.get("KICAD_FOOTPRINTS_DIR", "kicad-footprints")


def set_kicad_lib_root(path):
    """Dossier racine des librairies d'empreintes KiCad (ex. clone de kicad-footprints)."""
    global _KICAD_LIB_ROOT
    _KICAD_LIB_ROOT = path


def kicad_lib_root():
    return _KICAD_LIB_ROOT


def default_footprint_for(comp):
    """Empreinte de secours générée depuis les broches du composant (pads en ligne,
    net = PinRef de chaque IO) quand la librairie KiCad n'est pas disponible."""
    ios = sorted(comp._ios.values(), key=lambda i: (0, int(i.number)) if i.number and i.number.isdigit() else (1, i.number or ""))
    n = max(1, len(ios))
    pads = [{"number": io.number, "net": comp._pinrefs[io.name],
             "x": (k - (n - 1) / 2) * 2.0, "y": 0, "size_mm": 1.0}
            for k, io in enumerate(ios)]
    return {"w_mm": max(3.0, n * 2.2), "h_mm": 4.0, "pads": pads}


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

    @property
    def expected_nets(self):
        """Nets de la netlist (nommés à la volée si anonymes), calculés à la demande."""
        return sorted({self.resolve_net(n) for n in self.schematic.nets})

    def __getattr__(self, name):
        # délégation transparente vers BoardState (place, preplace, add_plane, ...)
        return getattr(self.state, name)

    # --- résolution des objets netlist (Component / Net / PinRef) ---

    def resolve_net(self, obj):
        """Accepte un nom (str), un Net ou un PinRef -> nom de net.

        Un net anonyme est nommé d'après sa première broche (ex. "J1.signal").
        """
        from ..core.net import Net, PinRef
        if isinstance(obj, str):
            return obj
        if isinstance(obj, PinRef):
            net = obj.net
        elif isinstance(obj, Net):
            net = obj
        else:
            raise TypeError(f"net attendu (str/Net/PinRef), reçu {type(obj).__name__}")
        if net is None:
            raise ValueError("broche non connectée")
        if net.name is None:
            p = net.pins[0]
            net.name = f"{p.component.designator}.{p.io.name}"
        return net.name

    def resolve_ref(self, obj):
        """Accepte un designator (str) ou un Component -> designator."""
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

    # --- wrappers qui résolvent les objets avant délégation ---

    def _footprint_for(self, ref, footprint):
        """Footprint explicite, ou chargée depuis la librairie KiCad du composant,
        ou générée depuis ses broches si la librairie est absente."""
        if footprint is not None:
            from ..core.component import Component
            if isinstance(ref, Component) and "pads" in footprint:
                # Empreinte explicite (ex. extraite d'un .kicad_pcb amont) : les pads
                # n'ont pas de net -> tamponner depuis les IO du composant par numéro
                # de pad, sinon le routeur ne voit aucun pad du net.
                by_number = {}
                for io in ref._ios.values():
                    if io.number is not None:
                        by_number[str(io.number)] = ref._pinrefs[io.name]
                fp = dict(footprint)
                fp["pads"] = [
                    {**p, "net": p.get("net") if p.get("net") is not None
                     else by_number.get(str(p.get("number")))}
                    for p in fp["pads"]
                ]
                return self._resolve_footprint(fp)
            return self._resolve_footprint(footprint)
        from ..core.component import Component
        if isinstance(ref, Component):
            from .kicad_lib import footprint_from_component
            try:
                raw = footprint_from_component(ref, kicad_lib_root())
            except FileNotFoundError:
                raw = default_footprint_for(ref)
            return self._resolve_footprint(raw)
        return None

    def place(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.place(self.resolve_ref(ref), x, y, rot=rot,
                                footprint=self._footprint_for(ref, footprint), **kw)

    def preplace(self, ref, x=None, y=None, rot=None, angle=None, footprint=None, **kw):
        if angle is not None:
            rot = angle
        if rot is None:
            rot = 0
        return self.state.preplace(self.resolve_ref(ref), x, y, rot=rot,
                                    footprint=self._footprint_for(ref, footprint), **kw)

    def repair_near(self):
        """Répare les règles `near` non satisfaites (déjà appelé par auto_place)."""
        from .placement import repair_near
        return repair_near(self.state)

    def near(self, ref_a, ref_b, max_mm):
        """Règle de placement `near` : maintient ref_a et ref_b à moins de `max_mm`.
        Le placeur auto les attire fortement ; le DRC vérifie (max_component_distance)."""
        return self.state.add_near(self.resolve_ref(ref_a), self.resolve_ref(ref_b), max_mm)

    def priority(self, *nets):
        """Priorité de routage : `ng.priority("CLK", "USB_DP", "USB_DM")` route ces
        nets EN PREMIER, dans l'ordre déclaré (les plus critiques d'abord).
        Appliqué par route_all."""
        pr = [n if isinstance(n, str) else getattr(n, "name", str(n)) for n in nets]
        self.state.data["rules"].setdefault("route_priority", []).extend(pr)
        return pr

    def preplace_edge(self, ref, t=0.5, cutout=None, offset_mm=0.0, rot=None, angle=None,
                      footprint=None, near=None, **kw):
        """Connecteur en bord de carte (voir BoardState.preplace_edge) : position sur
        le contour à la fraction `t` du périmètre, normale sortante, verrouillé.
        `near=(x, y)` : positionnement approximatif, snap magnétique sur le bord
        le plus proche (toute forme de contour). `offset_mm` : dépassement (+) ou
        écart (-) par rapport au bord."""
        if angle is not None:
            rot = angle
        return self.state.preplace_edge(self.resolve_ref(ref), t=t, cutout=cutout,
                                         offset_mm=offset_mm, rot=rot, near=near,
                                         footprint=self._footprint_for(ref, footprint), **kw)

    def fix_component(self, ref, *a, **kw):
        return self.state.fix_component(self.resolve_ref(ref), *a, **kw)

    def net_options(self, net, **kw):
        name = self.resolve_net(net)
        r = self.state.net_options(name, **kw)
        # l'attribut est aussi posé sur l'objet Net (PinRef -> .net)
        obj = net
        if isinstance(net, PinRef) and getattr(net, "net", None) is not None:
            obj = net.net
        if kw.get("current_a") is not None and hasattr(obj, "current_a"):
            obj.current_a = float(kw["current_a"])
        if kw.get("voltage_v") is not None and hasattr(obj, "voltage_v"):
            obj.voltage_v = float(kw["voltage_v"])
        return r

    def waypoint(self, net, x, y, layer="top"):
        """Ajoute un point de passage (x, y, layer) au net : le routage passera
        par ce point (A* chaîné pad -> waypoints -> pads)."""
        name = self.resolve_net(net)
        opts = self.state.data["rules"].setdefault("net_options", {}).setdefault(name, {})
        opts.setdefault("waypoints", []).append({"x": float(x), "y": float(y), "layer": layer})
        return opts["waypoints"]

    def _rn(self, x):
        """Nom de net : objet Net/PinRef -> nom ; string (pattern) -> tel quel."""
        return x if isinstance(x, str) else self.resolve_net(x)

    def assign_net_class(self, net, class_name):
        return self.state.assign_net_class(self.resolve_net(net), class_name)

    def remove_net(self, net):
        return self.state.remove_net(self.resolve_net(net))

    def add_length_group(self, name, nets, tolerance_mm=0.5):
        return self.state.add_length_group(name, [self._rn(n) for n in nets], tolerance_mm)

    def add_impedance_rule(self, name, z0_ohm, net_pattern, tolerance_pct=10.0):
        return self.state.add_impedance_rule(name, z0_ohm, self._rn(net_pattern), tolerance_pct)

    def add_custom_rule(self, name, kind, min_mm, net_a=None, net_b=None):
        return self.state.add_custom_rule(
            name, kind, min_mm,
            net_a=None if net_a is None else self._rn(net_a),
            net_b=None if net_b is None else self._rn(net_b))

    def waive(self, rule, ref=None, net=None):
        return self.state.waive(
            rule,
            ref=None if ref is None else self.resolve_ref(ref),
            net=None if net is None else self.resolve_net(net))

    def _sync_object_attrs(self):
        """Recopie les attributs des objets du schéma (net.current_a,
        comp.max_current_a) dans l'état -> lus par le DRC (sans journal)."""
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
        # sérigraphie au niveau composant (comp.silk_text) -> board.silk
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

    def diff_pair(self, name, net_p, net_m, **kw):
        """Déclare une paire différentielle entre deux nets (objets Net/PinRef
        ou noms) : length matching auto + DRC skew/largeur."""
        return self.state.diff_pair(name, self.resolve_net(net_p),
                                    self.resolve_net(net_m), **kw)

    def route_diff_pair(self, name, grid_mm=0.1):
        """Route les deux nets de la paire puis length-matche (trombone)."""
        from .router import route_diff_pair as _rdp
        return _rdp(self.state, name, grid_mm=grid_mm)

    def route(self, net, grid_mm=0.1):
        return connect_net(self.state, self.resolve_net(net), grid_mm=grid_mm)

    def route_net(self, net, **kw):
        return self.state.route_net(self.resolve_net(net), **kw)

    def add_plane(self, name, net, **kw):
        return self.state.add_plane(name, self.resolve_net(net), **kw)

    def plane_strategy(self, stackup="4L"):
        from .planes import apply_plane_strategy
        return apply_plane_strategy(self.state, self.schematic, stackup=stackup)

    def auto_place(self, footprints=None, init_positions=None, **kw):
        if init_positions:
            init_positions = {self.resolve_ref(r): xy for r, xy in init_positions.items()}
        from .placement import auto_place as _ap
        placed = self.state.data["placement"]
        fixed = self.state.data["constraints"]["fixed_components"]
        fps = {}
        for c in self.schematic.components:
            ref = c.designator
            if ref in placed or ref in fixed:
                # déjà placé (ex. preplace) : sa VRAIE taille compte pour les
                # collisions, même s'il est fixe (sinon le Rust le voit en 2x2)
                fps[ref] = placed[ref].get("footprint") or self._footprint_for(c, None)
                continue
            f = (footprints or {}).get(c, (footprints or {}).get(ref))
            if f or getattr(c, "footprint", None):
                fps[ref] = self._footprint_for(c, f)
        if self.state.data["board"].get("grid_mm") is None and fps:
            from .placement import _gcd_of_pad_offsets
            from .drc import ipc_rules
            tw = board_rules(self.state.data["board"])["trace_width_mm"]
            clr = board_rules(self.state.data["board"])["clearance_mm"]
            # log condensé : UNE ligne par empreinte distincte (pas par composant),
            # avec un exemple de composant — pour identifier le coupable rapidement
            from math import gcd as _gcd
            g = 0
            empreintes = {}
            for c in self.schematic.components:
                f = fps.get(c.designator) or {}
                offs = tuple(sorted({round(abs(float(p.get(k, 0.0))), 2) for p in f.get("pads", []) for k in ("x", "y") if abs(float(p.get(k, 0.0))) > 1e-9}))
                if offs:
                    empreintes.setdefault(offs, []).append(c.designator)
                    for o in offs:
                        g = _gcd(g, int(round(o * 100)))
            for offs, refs in empreintes.items():
                print(f"GRILLE empreinte x{len(refs)} (ex. {refs[0]}): offsets min={offs[0]:.2f} mm, tous={list(offs)}")
            print(f"GRILLE largeur de piste (classe IPC): {tw} mm")
            print(f"GRILLE clearance (classe IPC): {clr} mm")
            g = _gcd(g, int(round(tw * 100)))
            g = _gcd(g, int(round(clr * 100)))  # règle d'or : la grille divise aussi le clearance
            g = g / 100.0 if g else None
            if g:
                g = g / 2.0  # puis divisé par 2 : deux pistes sur cellules voisines restent >= clearance
            if g:
                print(f"GRILLE finale = PGCD = {g} mm (posée sur board.grid_mm avant placement)")
                self.state.data["board"]["grid_mm"] = g
                # re-snap des composants déjà posés (preplace_edge) sur cette grille
                for ref, e in self.state.data["placement"].items():
                    e["x"] = round(e["x"] / g) * g
                    e["y"] = round(e["y"] / g) * g
        return _ap(self.state, self.schematic, footprints=fps or None,
                   init_positions=init_positions, **kw)

    def route(self, net, grid_mm=None, max_attempts=50, time_budget_ms=2000):
        """Route un net (A* + vias), journalisé. `time_budget_ms` : budget par
        appel A* (timeout court côté Rust)."""
        return connect_net(self.state, net, grid_mm=grid_mm, max_attempts=max_attempts,
                           time_budget_ms=time_budget_ms)  # grid_mm=None -> board.grid_mm

    def escape_fanout(self, grid_mm=None, fine_pitch_mm=1.0, max_dist_mm=4.0,
                      via_in_pad=False, nets=None):
        """Étape d'escape à lancer AVANT `route_all()` : pour chaque pad de
        composant fine-pitch, pose une via au point libre le plus proche hors
        des footprints (direction radiale) et route pad -> via en direct.
        Idempotente (pads déjà dotés d'une via ignorés) ; `route_all(...)`
        la relance de toute façon (option `escape=False` pour désactiver).
        `via_in_pad=True` (option utilisateur) : via traversante au centre
        des pads PTH uniquement, jamais sur les SMD."""
        from .router import escape_fanout_pass
        return escape_fanout_pass(self.state, grid_mm=grid_mm,
                                  fine_pitch_mm=fine_pitch_mm, max_dist_mm=max_dist_mm,
                                  via_in_pad=via_in_pad, nets=nets)

    PLACEMENT_RULES = ("board_outline", "cutout_clearance", "component_clearance",
                       "keep_out", "npth_clearance", "max_component_distance",
                       "pad_grid_alignment")  # NO-GO : pas de routage si un pad est hors grille

    def check_placement(self):
        """Passe DRC de placement uniquement (contour, cutouts, recouvrements,
        keep-out, NPTH) — erreurs bloquantes pour le routage. Retourne les
        violations de placement en erreur."""
        violations = run_drc(self.state)
        bad = [v for v in violations
               if v.severity == "error" and v.rule in self.PLACEMENT_RULES]
        for v in bad:
            print("PLACEMENT[%s] %s (ref=%s) : %s" % (v.rule, v.type, v.ref, v.message[:100]))
        return bad

    def _stitch_plane_pads(self):
        """Via de stitching : chaque pad d'un net servi par un plan et situé sur une
        autre couche reçoit un via traversant à sa position -> le DRC le connecte au plan."""
        from .drc import _pad_positions, layer_index, layer_order, ipc_rules
        state = self.state
        order = layer_order(state)
        rules = board_rules(state.data["board"])
        for pname, plane in state.data.get("planes", {}).items():
            if plane.get("layer") not in order:
                continue
            pli = layer_index(state, plane["layer"])
            net = plane["net"]
            for ref, entry in state.data["placement"].items():
                for pad in _pad_positions(ref, entry):
                    if pad["net"] != net:
                        continue
                    if layer_index(state, pad["layer"]) == pli:
                        continue  # pad déjà sur la couche du plan
                    entry_r = state.data["routing"]["nets"].setdefault(
                        net, {"segments": [], "vias": []})
                    if any(abs(v["x"] - pad["x"]) < 1e-9 and abs(v["y"] - pad["y"]) < 1e-9
                           for v in entry_r["vias"]):
                        continue
                    state.add_via(net, {"x": pad["x"], "y": pad["y"], "type": "through",
                                        "drill_mm": rules["via_drill_mm"],
                                        "pad_mm": rules["via_pad_mm"]})

    def route_all(self, grid_mm=None, skip_plane_nets=True, use_pathfinder=False,
                  pathfinder_iter=12, time_budget_ms=500, fanout=True, pth_multilayer=False,
                  escape=True, via_in_pad=False, retry_max_total_ms=60000, rescue_max_total_ms=60000):
        """Route tous les nets de la netlist (sauf ceux servis par un plan).

        Les paires différentielles déclarées (diff_pair) sont routées via
        route_diff_pair (P puis M + length matching), les autres nets
        individuellement. **Refuse de router si le placement a des erreurs**
        (passe DRC de placement en garde-fou). Grille auto = PGCD(pitches pads,
        clearance, trace) (règle d'or §0, plafonnée en cellules ; /2 si nécessaire,
        ça reste un multiple) sauf `grid_mm` explicite (forçage)."""
        self.state.data.setdefault("rules", {})["fanout"] = fanout
        self.state.data["rules"]["pth_multilayer"] = pth_multilayer
        if grid_mm is None:
            grid_mm = board_grid_mm(self.state.data["board"])
        bad = self.check_placement()
        if bad:
            raise ValueError(
                f"route_all annulé : {len(bad)} erreur(s) de placement "
                f"(voir ci-dessus) — corriger le placement d'abord "
                f"(auto_place/preplace/move).")
        plane_nets = {p["net"] for p in self.state.data["planes"].values()}
        if skip_plane_nets:
            self._stitch_plane_pads()  # pads des rails -> via vers la couche du plan
        # un net est aussi "servi par un plan" s'il contient une broche set_power :
        # le nommage tardif des nets peut ne pas correspondre au nom stocké dans le
        # plan (sinon un rail entier serait routé en pistes, grille affinée au pitch
        # des pads du connecteur -> A* interminable)
        from ..core.io import IOType as _IOT
        for net in self.schematic.nets:
            if net.name and any(pin.io.type in (_IOT.POWER, _IOT.GROUND) and pin.io.plan
                                 for pin in net.pins):
                plane_nets.add(net.name)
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
                    results[n] = self.route(n, grid_mm=grid_mm)
        singles = [net for net in self.expected_nets
                   if not (skip_plane_nets and net in plane_nets) and net not in paired_nets]
        # rails d'alim/masse d'abord : sur une forme contrainte (anneau) leurs pistes
        # peuvent fermer des couloirs et bloquer les signaux routés après
        from ..core.io import IOType
        power_nets = {net.name for net in self.schematic.nets
                      if any(pin.io.type in (IOType.POWER, IOType.GROUND) for pin in net.pins)}
        # ordre de routage : priorités déclarées (ng.priority) d'abord dans l'ordre,
        # puis rails d'alim, puis le reste par nom
        pr = self.state.data["rules"].get("route_priority", [])
        prank = {n: i for i, n in enumerate(pr)}
        # méthodologie façon KiCad : priorités déclarées d'abord, puis rails
        # d'alim, puis nets TRIÉS PAR LONGUEUR CROISSANTE (HPWL Manhattan) — les
        # nets courts d'abord libèrent moins de couloirs et passent mieux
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
            # PAS d'escape automatique ici : appeler ng.escape_fanout() AVANT
            # route_all() — elle est BLOQUANTE (RuntimeError) si un pad fine-pitch
            # n'a pas sa via d'escape.
            def _progress(done, total, name):
                pct = 100.0 * done / max(total, 1)
                bar = "#" * int(pct / 5) + "-" * (20 - int(pct / 5))
                print("\rroutage [%s] %d/%d (%.0f%%) %s" % (bar, done, total, pct, name), end="", flush=True)
                if done == total:
                    print()
            results.update(connect_nets_batch(self.state, singles, grid_mm=grid_mm,
                                             progress_cb=_progress))
        # retry des nets toujours non connectes À LA MÊME GRILLE (elle ne change jamais)
        from .drc import run_drc, board_rules
        from .router import length_match_groups
        import time as _t
        retry_deadline = _t.time() + retry_max_total_ms / 1000.0
        for factor in (1,):
            failing = sorted({v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                              if v.rule == "net_connectivity" and v.severity == "error"})
            if not failing:
                break
            for net in failing:
                if _t.time() > retry_deadline:
                    # budget global de retry épuisé : les nets restants passent au
                    # rescue puis seront rapportés, pas retentés à l'infini
                    results[net] = False
                    continue
                # retry avec budget strict (le deadline Rust est un vrai timeout) :
                # les derniers nets (souvent petits mais enclavés) passent alors
                results[net] = self.route(net, grid_mm=grid_mm,
                                          max_attempts=4, time_budget_ms=250)
        # passe de secours : congestion négociée (PathFinder) pour les derniers nets
        # encore coupés, avec rip-up des nets en conflit -> re-routage dur
        # budgets stricts : max_iter capé, time_budget_ms réel, deadline global
        failing = sorted({v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                          if v.rule == "net_connectivity" and v.severity == "error"})
        if failing:
            from .router import pathfinder_rescue
            pathfinder_rescue(self.state, failing, grid_mm=grid_mm,
                              max_iter=4, time_budget_ms=250,
                              max_total_ms=rescue_max_total_ms)
            # ne marquer OK que ce qui est réellement connecté (vérifié par DRC)
            still = {v.net for v in run_drc(self.state, expected_nets=self.expected_nets)
                     if v.rule == "net_connectivity" and v.severity == "error"}
            for net in failing:
                results[net] = net not in still
        results["_length_matched"] = length_match_groups(self.state)
        from .router import ROUTE_STATS as _RS
        failed = _RS.get("failed_nets", [])
        if failed:
            print("ROUTAGE ECHOUE sur %d net(s) :" % len(failed))
            for net, why in failed:
                print("  %s : %s" % (net, why))
        results["_failed_nets"] = [n for n, _ in failed]
        return results

    def suggest_layers(self, utilization_max=0.45):
        """Estime si les couches signal actuelles suffisent (heuristique).

        Demande = somme des longueurs de nets (routées, sinon estimation
        Manhattan entre pads) x (largeur + clearance). Offre = surface carte
        x nb couches signal x utilization_max. Retourne un dict avec
        l'utilisation estimée et le nombre de couches signal recommandé.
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
                "reason": ("densite de routage %.0f%% > %.0f%% : ajouter des couches signal"
                           % (util * 100, utilization_max * 100)) if recommended > n_sig
                          else "densite de routage %.0f%% OK sur %d couche(s) signal" % (util * 100, n_sig)}

    def stats(self):
        """Statistiques carte (densité footprints, HPWL estimé, routage) : calculées
        et affichées (une ligne), retournées sous forme de dict."""
        from .placement import placement_stats
        s = placement_stats(self.state, self.schematic)
        print("stats: %(n_components)d composants (%(n_fixed)d fixés) | densité footprint "
              "%(density_pct).1f%% (%(footprint_area_mm2).0f / %(board_area_mm2).0f mm2) | "
              "HPWL ~%(hpwl_mm).0f mm sur %(n_nets)d nets | pistes %(trace_length_mm).0f mm, "
              "%(n_vias)d vias, %(n_nets_routed)d nets routés | gap min %(min_component_gap_mm)s mm" % s)
        return s

    def check(self):
        """DRC complet ; affiche les stats puis retourne les violations (erreurs +
        warnings) et les stocke."""
        self._sync_object_attrs()
        self.stats()
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        self.state.record_violations(violations)
        return violations

    def drc_report(self):
        """Analyse des violations groupées par règle (avec exemple) — pour décider des
        retouches chirurgicales manuelles (`route_net` avec segments explicites,
        `remove_segment`/`remove_net`) avant de relancer `route_all()` (qui ne
        reroute que les nets encore non connectés). Retourne la liste groupée."""
        from .drc import summarize_violations
        violations = run_drc(self.state, expected_nets=self.expected_nets)
        summary = summarize_violations(violations)
        for item in summary:
            print("DRC[%s] x%d (%s) ex: %s" % (item["rule"], item["count"],
                                                item["severity"], item["example"][:100]))
        return summary

    def errors(self):
        """Violations de sévérité erreur uniquement (bloquent l'export Gerber)."""
        return [v for v in run_drc(self.state, expected_nets=self.expected_nets)
                if v.severity == "error"]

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
        """Logo SVG en sérigraphie (voir BoardState.add_logo)."""
        return self.state.add_logo(source, x, y, width_mm=width_mm, layer=layer, rot=rot)

    def fab(self, outdir="fab"):
        from .fab import fab_package
        self._sync_object_attrs()
        return fab_package(self.state, outdir, schematic=self.schematic)


def project(schematic, path="board_state.json", **board_kwargs):
    return BoardProject(schematic, path=path, **board_kwargs)


_current = None


def board(path="board_state.json", **board_kwargs):
    """Crée (ou recharge) la carte du contexte courant (schéma courant).

    Aucun schéma en parallèle : comme `new_schematic()`/`display()`, on travaille
    sur le schéma courant. Les appels suivants (`preplace`, `auto_place`,
    `route_all`, `check`, `gerber`, ...) visent cette carte via le module.
    """
    global _current
    from ..core.schematic import current_schematic
    _current = BoardProject(current_schematic(), path=path, **board_kwargs)
    return _current


def current_board():
    if _current is None:
        raise RuntimeError("aucune carte courante : appelez d'abord board(...) après new_schematic(...)")
    return _current
