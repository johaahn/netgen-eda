import copy
import json
import math
from .geometry import board_grid_mm
import os

STATE_VERSION = 1


class BoardState:
    """State persistant of a board (placement / routing / DRC) in JSON.

    Independent of script Python describing the schematic : the file JSON is the
    source of truth geometric, rechargeable to each execution for not
    resume that the stage current (placement, routing, DRC).

    Each mutation is logged in ``history`` with its inverse, this which
    permet of annuler a changement (``undo``), of revenir to a sequence data
    (``revert_to``) or of retirer a trace / a segment for the refaire
    autrement (``remove_net``, ``remove_segment``).
    """

    def __init__(self, path=None):
        self.path = path
        self.data = {
            "version": STATE_VERSION,
            "board": {
                "width_mm": 100.0,
                "height_mm": 80.0,
                "layers": 2,
                "ipc_class": "2",
                "outline": None,
                "cutouts": [],
                "npth": [],
                "silk": [],
                "mask_swell_mm": 0.1,
                "paste_shrink_pct": 0.0,
            },
            "constraints": {"fixed_components": {}, "keep_out": [], "routing_keep_out": [],
                            "mask_openings": [], "mask_keep_out": [], "paste_keep_out": []},
            "placement": {},
            "routing": {"nets": {}},
            "drc": {"violations": [], "waivers": []},
            "rules": {"net_classes": {"default": {}}, "net_class_of": {}, "custom_rules": [],
                      "length_groups": [], "net_options": {}, "net_groups": []},
            "planes": {},
            "checkpoints": [],
            "snapshots": {},
            "history": [],
        }
        if path is not None and os.path.exists(path):
            self.load(path)

    # ------------------------------------------------------------------
    # persistance
    # ------------------------------------------------------------------

    def load(self, path):
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        for key, value in self.data.items():
            if key in loaded:
                self.data[key] = loaded[key]
        self.path = path
        return self

    def save(self, path=None):
        path = path or self.path
        if path is None:
            raise ValueError("BoardState.save: no path provided")
        self.data["version"] = STATE_VERSION
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        self.path = path
        return path

    # ------------------------------------------------------------------
    # historique
    # ------------------------------------------------------------------

    def _log(self, action, stage, detail, undo_ops):
        entry = {
            "seq": len(self.data["history"]) + 1,
            "action": action,
            "stage": stage,
            "detail": detail,
            "undo": undo_ops,
        }
        self.data["history"].append(entry)
        return entry

    def _apply_undo(self, undo_ops):
        for op in undo_ops:
            kind = op["op"]
            if kind == "board":
                self.data["board"] = op["value"]
            elif kind == "npth":
                holes = self.data["board"].setdefault("npth", [])
                holes.insert(min(op["index"], len(holes)), op["hole"])
            elif kind == "npth_remove":
                holes = self.data["board"].setdefault("npth", [])
                if op["index"] < len(holes):
                    holes.pop(op["index"])
            elif kind == "cutout":
                cuts = self.data["board"].setdefault("cutouts", [])
                cuts.insert(min(op["index"], len(cuts)), op["cutout"])
            elif kind == "clist_remove":
                lst = self.data["constraints"].setdefault(op["list"], [])
                if op["index"] < len(lst):
                    lst.pop(op["index"])
            elif kind == "cutout_remove":
                cuts = self.data["board"].setdefault("cutouts", [])
                if op["index"] < len(cuts):
                    cuts.pop(op["index"])
            elif kind == "placement":
                if op["value"] is None:
                    self.data["placement"].pop(op["ref"], None)
                else:
                    self.data["placement"][op["ref"]] = op["value"]
            elif kind == "fixed":
                if op["value"] is None:
                    self.data["constraints"]["fixed_components"].pop(op["ref"], None)
                else:
                    self.data["constraints"]["fixed_components"][op["ref"]] = op["value"]
            elif kind == "keep_out":
                keep_out = self.data["constraints"]["keep_out"]
                if op["index"] < len(keep_out):
                    keep_out.insert(op["index"], op["zone"])
            elif kind == "net":
                if op["value"] is None:
                    self.data["routing"]["nets"].pop(op["net"], None)
                else:
                    self.data["routing"]["nets"][op["net"]] = op["value"]
            elif kind == "segment":
                segments = self.data["routing"]["nets"][op["net"]]["segments"]
                segments.insert(min(op["index"], len(segments)), op["segment"])
            elif kind == "segment_remove":
                segments = self.data["routing"]["nets"][op["net"]]["segments"]
                if op["index"] < len(segments):
                    segments.pop(op["index"])
            elif kind == "via":
                vias = self.data["routing"]["nets"][op["net"]]["vias"]
                vias.insert(min(op["index"], len(vias)), op["via"])
            elif kind == "via_remove":
                vias = self.data["routing"]["nets"][op["net"]]["vias"]
                if op["index"] < len(vias):
                    vias.pop(op["index"])
            elif kind == "net_class":
                if op["value"] is None:
                    self.data["rules"]["net_classes"].pop(op["name"], None)
                else:
                    self.data["rules"]["net_classes"][op["name"]] = op["value"]
            elif kind == "net_class_of":
                if op["value"] is None:
                    self.data["rules"]["net_class_of"].pop(op["net"], None)
                else:
                    self.data["rules"]["net_class_of"][op["net"]] = op["value"]
            elif kind == "custom_rule":
                rules = self.data["rules"]["custom_rules"]
                if op["index"] < len(rules):
                    rules.pop(op["index"])
            elif kind == "plane":
                if op["value"] is None:
                    self.data["planes"].pop(op["name"], None)
                else:
                    self.data["planes"][op["name"]] = op["value"]
            elif kind == "routing_keep_out":
                zones = self.data["constraints"]["routing_keep_out"]
                if op["index"] < len(zones):
                    zones.pop(op["index"])
            elif kind == "length_group":
                groups = self.data["rules"]["length_groups"]
                if op["index"] < len(groups):
                    groups.pop(op["index"])
            elif kind == "net_options":
                opts = self.data["rules"]["net_options"]
                if op["value"] is None:
                    opts.pop(op["net"], None)
                else:
                    opts[op["net"]] = op["value"]
            else:
                raise ValueError(f"BoardState: operation of undo unknown: {kind}")

    def undo(self):
        """Annule the last mutation logged and renvoie its input."""
        if not self.data["history"]:
            return None
        entry = self.data["history"].pop()
        self._apply_undo(entry["undo"])
        return entry

    def revert_to(self, seq):
        """Annule all the mutations of sequence > ``seq``."""
        reverted = []
        while self.data["history"] and self.data["history"][-1]["seq"] > seq:
            reverted.append(self.undo())
        return reverted

    def history(self):
        return list(self.data["history"])

    # ------------------------------------------------------------------
    # planches and constraints
    # ------------------------------------------------------------------

    def set_board(self, width_mm, height_mm, layers=2, ipc_class="2", outline=None,
                  ambient_pressure_hpa=1013.25, mask_swell_mm=0.1, paste_shrink_pct=0.0,
                  grid_mm=None, design_rules=None):
        """grid_mm : grille UNIQUE and fixe of the board (placement, occupation, routing),
        chosen like divisor common of not components (golden rule)."""
        old = copy.deepcopy(self.data["board"])
        self.data["board"].update(
            {
                "width_mm": float(width_mm),
                "height_mm": float(height_mm),
                "layers": int(layers),
                "ipc_class": str(ipc_class),
                "ambient_pressure_hpa": float(ambient_pressure_hpa),
                "mask_swell_mm": float(mask_swell_mm),
                "paste_shrink_pct": float(paste_shrink_pct),
                "grid_mm": float(grid_mm) if grid_mm is not None else None,
            }
        )
        if grid_mm is not None:
            # grille placed explicitly by the operator (ex. 0.025) : rules
            # 2N+1 (pad_size_grid, snap of sizes of pad to the pose) apply
            self.data["board"]["grid_operator"] = float(grid_mm)
        if design_rules is not None:
            self.data["board"]["design_rules"] = {k: float(v) for k, v in design_rules.items()}
        if outline is not None:
            self.data["board"]["outline"] = self._validate_outline(outline)
        self._log(
            "set_board",
            "board",
            {"width_mm": width_mm, "height_mm": height_mm, "ipc_class": ipc_class,
             "outline": outline},
            [{"op": "board", "value": old}],
        )

    @staticmethod
    def _validate_outline(items):
        """Outline closed : points [x, y] and/or arcs
        {"arc": {"to": [x, y], "center": [cx, cy], "clockwise": bool}}.
        The premier element doit to be a point."""
        out = []
        for item in items:
            if isinstance(item, dict) and "arc" in item:
                arc = item["arc"]
                out.append({"arc": {
                    "to": [float(arc["to"][0]), float(arc["to"][1])],
                    "center": [float(arc["center"][0]), float(arc["center"][1])],
                    "clockwise": bool(arc.get("clockwise", False)),
                }})
            else:
                out.append([float(item[0]), float(item[1])])
        if len(out) < 3 or isinstance(out[0], dict):
            raise ValueError(
                "BoardState: outline = at less 3 elements, the premier being a point [x, y]"
            )
        return out

    def add_cutout(self, points):
        """Internal cutout (ex. encoche of connector) : polygon closed of
        points [x, y] absolus, drawn on Edge.Cuts, no drilled (not of drill).
        Logged (undoable)."""
        pts = [[float(x), float(y)] for x, y in points]
        if len(pts) < 3:
            raise ValueError("add_cutout: polygon of at less 3 points [x, y]")
        cuts = self.data["board"].setdefault("cutouts", [])
        cuts.append(pts)
        self._log(
            "add_cutout",
            "board",
            {"cutout": pts},
            [{"op": "cutout_remove", "index": len(cuts) - 1}],
        )
        return pts

    def remove_cutout(self, index):
        cuts = self.data["board"].setdefault("cutouts", [])
        if not 0 <= index < len(cuts):
            raise IndexError(f"remove_cutout: index {index} outside {len(cuts)} Cutouts")
        cut = cuts.pop(index)
        self._log(
            "remove_cutout",
            "board",
            {"index": index, "cutout": cut},
            [{"op": "cutout", "index": index, "cutout": cut}],
        )
        return cut

    def set_outline(self, points=None):
        """Outline of board exotique (layer Edge.Cuts) : list closed of points
        [x, y] in mm and/or of arcs {"arc": {"to": [x, y], "center": [cx, cy],
        "clockwise": bool}}. `points=None` revient at rectangle width x height.
        `width_mm`/`height_mm` remain the box englobante (placement, plans)."""
        old = copy.deepcopy(self.data["board"])
        if points is None:
            self.data["board"]["outline"] = None
        else:
            self.data["board"]["outline"] = self._validate_outline(points)
        self._log(
            "set_outline",
            "board",
            {"outline": self.data["board"]["outline"]},
            [{"op": "board", "value": old}],
        )
        return self.data["board"]["outline"]

    def add_npth(self, x, y, diameter_mm=None, shape=None):
        """Hole no metallized (NPTH). Shapes :
        - `add_npth(x, y, diameter_mm=3.2)` : hole rond ;
        - `add_npth(x, y, shape={"type": "slot", "width_mm": 3, "length_mm": 8, "angle": 90})` ;
        - `add_npth(x, y, shape={"type": "polygon", "points": [[...], ...]})` (relatifs to x, y).
        """
        if shape is None:
            if diameter_mm is None:
                raise ValueError("add_npth: indiquer diameter_mm=... or shape=...")
            shape = {"type": "circle", "diameter_mm": float(diameter_mm)}
        else:
            shape = dict(shape)
            if shape.get("type") not in ("circle", "slot", "polygon"):
                raise ValueError(f"add_npth: type of shape inconnu {shape.get('type')!r}")
        if shape["type"] == "circle" and float(shape["diameter_mm"]) <= 0:
            raise ValueError("add_npth: diameter_mm doit to be > 0")
        if shape["type"] == "slot" and (float(shape["width_mm"]) <= 0 or float(shape["length_mm"]) < float(shape["width_mm"])):
            raise ValueError("add_npth: slot = width_mm > 0 and length_mm >= width_mm")
        hole = {"x": float(x), "y": float(y), "shape": shape}
        holes = self.data["board"].setdefault("npth", [])
        holes.append(hole)
        self._log(
            "add_npth",
            "board",
            {"hole": hole},
            [{"op": "npth_remove", "index": len(holes) - 1}],
        )
        return hole

    def add_npth_slot(self, x, y, width_mm, length_mm, angle=0.0):
        """Hole oblong (capsule) no metallized, `length_mm` = length totale."""
        return self.add_npth(
            x, y,
            shape={"type": "slot", "width_mm": float(width_mm),
                   "length_mm": float(length_mm), "angle": float(angle)},
        )

    def remove_npth(self, index):
        holes = self.data["board"].setdefault("npth", [])
        if not 0 <= index < len(holes):
            raise IndexError(f"remove_npth: index {index} outside {len(holes)} holes")
        hole = holes.pop(index)
        self._log(
            "remove_npth",
            "board",
            {"index": index, "hole": hole},
            [{"op": "npth", "index": index, "hole": hole}],
        )
        return hole

    def _add_silk(self, entry):
        old = copy.deepcopy(self.data["board"]["silk"])
        self.data["board"].setdefault("silk", []).append(entry)
        self._log("add_silk", "board", {"entry": entry},
                  [{"op": "board", "value": {**self.data["board"], "silk": old}}])
        return entry

    def add_silk_text(self, text, x, y, size=1.5, layer="top", rot=0.0):
        """Text in silkscreen (F.SilkS/B.SilkS). In the Gerber : comment
        G04 + box englobante (the polices Gerber are lourdes) ; the text exact
        is in the SVG (render_svg) and the JSON."""
        return self._add_silk({"kind": "text", "text": str(text), "x": float(x), "y": float(y),
                               "size": float(size), "layer": layer, "rot": float(rot)})

    def add_silk_line(self, x0, y0, x1, y1, layer="top", width=0.15):
        return self._add_silk({"kind": "line", "x0": float(x0), "y0": float(y0),
                               "x1": float(x1), "y1": float(y1), "layer": layer, "width": float(width)})

    def add_logo(self, source, x, y, width_mm=None, layer="top", rot=0.0):
        """Logo SVG (under-set Inkscape) in silkscreen. `source` : path
        of file .svg or text XML. The logo is aplati in polygons and placed
        in (x, y) (origin bas-gauche), mis to the scale if width_mm is given.
        Returns (entry, warnings)."""
        from .logo import svg_to_polygons, place_logo
        polys, warnings = svg_to_polygons(source, width_mm=width_mm)
        placed = place_logo(polys, float(x), float(y), rot=rot)
        entry = self._add_silk({"kind": "logo", "x": float(x), "y": float(y),
                                "width_mm": width_mm, "layer": layer, "rot": float(rot),
                                "polys": placed, "warnings": warnings})
        return entry, warnings

    def add_silk_rect(self, x0, y0, x1, y1, layer="top", width=0.15):
        return self._add_silk({"kind": "rect", "x0": float(x0), "y0": float(y0),
                               "x1": float(x1), "y1": float(y1), "layer": layer, "width": float(width)})

    def _add_zone(self, list_name, zone):
        cl = self.data["constraints"].setdefault(list_name, [])
        cl.append(zone)
        self._log("add_" + list_name, "constraints", {"zone": zone},
                  [{"op": "clist_remove", "list": list_name, "index": len(cl) - 1}])
        return zone

    def add_mask_opening(self, x0, y0, x1, y1):
        """Zone of ouverture forced of masque (pad exposed, test point)."""
        return self._add_zone("mask_openings", {"x0": float(x0), "y0": float(y0),
                                                "x1": float(x1), "y1": float(y1)})

    def add_mask_keepout(self, x0, y0, x1, y1):
        """Zone WITHOUT masque (protected, ex. zone RF)."""
        return self._add_zone("mask_keep_out", {"x0": float(x0), "y0": float(y0),
                                                "x1": float(x1), "y1": float(y1)})

    def add_paste_keepout(self, x0, y0, x1, y1):
        """Zone of paste reduced/cancelled (ex. thermal pad QFN in window)."""
        return self._add_zone("paste_keep_out", {"x0": float(x0), "y0": float(y0),
                                                 "x1": float(x1), "y1": float(y1)})

    def add_keep_out(self, x0, y0, x1, y1, reason=None):
        zone = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
        if reason is not None:
            zone["reason"] = reason
        keep_out = self.data["constraints"]["keep_out"]
        keep_out.append(zone)
        self._log(
            "add_keep_out",
            "constraints",
            {"zone": zone},
            [{"op": "keep_out", "index": len(keep_out) - 1, "zone": zone}],
        )
        return zone

    def add_routing_keep_out(self, x0, y0, x1, y1, reason=None):
        """Zone interdite at ROUTING (components peuvent y place)."""
        zone = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
        if reason is not None:
            zone["reason"] = reason
        zones = self.data["constraints"]["routing_keep_out"]
        zones.append(zone)
        self._log(
            "add_routing_keep_out",
            "constraints",
            {"zone": zone},
            [{"op": "routing_keep_out", "index": len(zones) - 1}],
        )
        return zone

    def preplace(self, ref, x, y, rot=0, layer="top", footprint=None, on_edge=False):
        """Preplacement manuel : component placed AND locked.
        `on_edge=True` marque a connector of edge (exempted of DRC board_outline)."""
        if footprint is not None:
            self.place(ref, x, y, rot=rot, layer=layer, footprint=footprint, locked=True,
                       on_edge=on_edge)
        else:
            self.place(ref, x, y, rot=rot, layer=layer, locked=True, on_edge=on_edge)
        fixed = self.data["constraints"]["fixed_components"]
        old = copy.deepcopy(fixed.get(ref))
        fixed[ref] = {"x": x, "y": y, "rot": rot, "layer": layer}
        self._log(
            "preplace",
            "constraints",
            {"ref": ref},
            [{"op": "fixed", "ref": ref, "value": old}],
        )
        return self.data["placement"][ref]

    def lock(self, ref):
        entry = self.data["placement"][ref]
        old = copy.deepcopy(entry)
        entry["locked"] = True
        self._log("lock", "placement", {"ref": ref},
                  [{"op": "placement", "ref": ref, "value": old}])

    def unlock(self, ref):
        entry = self.data["placement"][ref]
        old = copy.deepcopy(entry)
        entry["locked"] = False
        self._log("unlock", "placement", {"ref": ref},
                  [{"op": "placement", "ref": ref, "value": old}])

    def fix_component(self, ref, x, y, rot=0, layer="top"):
        """Fige a component (connector...) to a position imposed."""
        fixed = self.data["constraints"]["fixed_components"]
        old = copy.deepcopy(fixed.get(ref))
        entry = {"x": x, "y": y, "rot": rot, "layer": layer}
        fixed[ref] = entry
        self.place(ref, x, y, rot=rot, layer=layer, locked=True)
        self._log(
            "fix_component",
            "constraints",
            {"ref": ref},
            [
                {"op": "placement", "ref": ref, "value": None},
                {"op": "fixed", "ref": ref, "value": old},
            ],
        )

    # ------------------------------------------------------------------
    # placement
    # ------------------------------------------------------------------

    def preplace_edge(self, ref, t=0.5, cutout=None, offset_mm=0.0, rot=None,
                      layer="top", footprint=None, near=None, snap_rot=True):
        """Connector in edge of board : placed on the outline to the fraction `t` of
        perimeter (0..1), oriented according to the normale sortante (except `rot` explicit),
        locked and marked `on_edge`. `cutout=i` cible the internal cutout n°i ;
        `offset_mm` shifts the center the long of the normale (positif = Overflow
        towards the external, negative = gap entered in the board).
        `near=(x, y)` : positionnement APPROXIMATIF + effet magnetic — the component
        is snapped on the point of outline the more close of (x, y) (generic : all
        shape of outline, rectangle/polygon/anneau).
        `snap_rot=True` (default) : rotation snapped at multiple of 90° (pads on the
        grid) ; `snap_rot=False` : rotation degré exacte conservée (pads hors grille,
        support rotation quelconque)."""
        from .geometry import outline_point_at, nearest_outline_point
        if near is not None:
            (x, y), normal = nearest_outline_point(self.data["board"], near[0], near[1],
                                                     cutout=cutout)
        else:
            (x, y), normal = outline_point_at(self.data["board"], t=t, cutout=cutout)
        if rot is None:
            rot = normal
        if snap_rot:
            # rotations in multiples of 90° only : pads remain aligned
            # on the grid common (not of rotation quelconque)
            rot = round(float(rot) / 90.0) * 90.0
        r = math.radians(normal)
        g = board_grid_mm(self.data["board"])
        px = x + offset_mm * math.cos(r)
        py = y + offset_mm * math.sin(r)
        px, py = round(px / g) * g, round(py / g) * g  # center on the grid, always
        return self.preplace(ref, px, py,
                             rot=rot, layer=layer, footprint=footprint, on_edge=True)

    def _invalidate_grid(self):
        """Invalide the grid of occupation mise in cache (Rust) : all changement
        of placement (place/move/rotate/unplace) doit re-pre-remplir the grid,
        otherwise pads of new component not are not of obstacles."""
        self.data["_grid_ver"] = int(self.data.get("_grid_ver", 0)) + 1
        self.data["_grid_uid"] = None
        self.data["_occupancy_grid"] = None

    def place(self, ref, x, y, rot=0, layer="top", footprint=None, locked=False,
              on_edge=False):
        placement = self.data["placement"]
        old = copy.deepcopy(placement.get(ref))
        from .geometry import board_grid_mm, snap_pad_offset_ceil
        g = board_grid_mm(self.data["board"])
        entry = {"x": round(float(x) / g) * g, "y": round(float(y) / g) * g,
                 "rot": rot, "layer": layer, "locked": locked}
        if on_edge:
            entry["on_edge"] = True
        if footprint is not None:
            if hasattr(footprint, "to_dict"):
                footprint = footprint.to_dict()
            footprint = copy.deepcopy(footprint)
            # golden rule : the reference colle to a point of grille (round) and the
            # offsets of pads are snapped at CEIL -> pads fall always on
            # the grid, same if the footprint not is not a multiple of the grid.
            # Exception : rotation en degrés (non multiple of 90°) — the offsets
            # sont conservés tels quels, the pads restent hors grille by design.
            if float(rot) % 90 == 0:
                for pad in footprint.get("pads", []):
                    for k in ("x", "y"):
                        if k in pad:
                            pad[k] = snap_pad_offset_ceil(float(pad[k]), g)
                    # size of pad = multiple IMPAIR 2N+1 of the grid (error of
                    # fabrication of footprint otherwise) : snap at ceil+impair, never
                    # under the size declared — only if the grid is placed
                    if self.data["board"].get("grid_operator") is not None:
                        from .geometry import snap_width_2n1
                        for k in ("size_mm", "w_mm", "h_mm"):
                            if k in pad:
                                pad[k] = snap_width_2n1(float(pad[k]), g, float(pad[k]))
            entry["footprint"] = footprint
        elif old is not None and "footprint" in old:
            entry["footprint"] = old["footprint"]
        placement[ref] = entry
        self._invalidate_grid()
        self._log(
            "place",
            "placement",
            {"ref": ref},
            [{"op": "placement", "ref": ref, "value": old}],
        )
        return entry

    def move(self, ref, x, y):
        """Moves a component (ex. for free a passage of traces)."""
        entry = self.data["placement"][ref]
        old = copy.deepcopy(entry)
        entry["x"], entry["y"] = x, y
        self._invalidate_grid()
        self._log(
            "move",
            "placement",
            {"ref": ref, "x": x, "y": y},
            [{"op": "placement", "ref": ref, "value": old}],
        )
        return entry

    def rotate(self, ref, rot, layer=None):
        """Tourne a component (ex. 90° for router on the deux layers)."""
        entry = self.data["placement"][ref]
        old = copy.deepcopy(entry)
        entry["rot"] = rot
        if layer is not None:
            entry["layer"] = layer
        self._invalidate_grid()
        self._log(
            "rotate",
            "placement",
            {"ref": ref, "rot": rot},
            [{"op": "placement", "ref": ref, "value": old}],
        )
        return entry

    def unplace(self, ref):
        placement = self.data["placement"]
        old = copy.deepcopy(placement.get(ref))
        if old is None:
            return None
        del placement[ref]
        self._invalidate_grid()
        self._log(
            "unplace",
            "placement",
            {"ref": ref},
            [{"op": "placement", "ref": ref, "value": old}],
        )
        return old

    # ------------------------------------------------------------------
    # routing
    # ------------------------------------------------------------------

    def route_net(self, name, segments=None, vias=None, width_mm=None):
        nets = self.data["routing"]["nets"]
        old = copy.deepcopy(nets.get(name))
        entry = {"segments": list(segments or []), "vias": list(vias or [])}
        if width_mm is not None:
            entry["width_mm"] = width_mm
        elif old is not None and "width_mm" in old:
            entry["width_mm"] = old["width_mm"]
        nets[name] = entry
        self._log(
            "route_net",
            "routing",
            {"net": name},
            [{"op": "net", "net": name, "value": old}],
        )
        return entry

    def remove_net(self, name):
        """Retire all routing of a net (for the refaire autrement)."""
        nets = self.data["routing"]["nets"]
        old = copy.deepcopy(nets.get(name))
        if old is None:
            return None
        del nets[name]
        self._log(
            "remove_net",
            "routing",
            {"net": name},
            [{"op": "net", "net": name, "value": old}],
        )
        return old

    def _halo_mark(self, net, segment, remove=False):
        """Marque/démarque the halo of a segment in the grille d'occupation Rust
        (refcount + masque of nets par pixel) : the rip-up is incremental, not of
        rebuild of the grille."""
        from .router_rust import HAS_RUST, pcbc_rust
        if not HAS_RUST:
            return
        board = self.data["board"]
        # meme grille que the buffer Rust actif (prefill/astar) : la grille board
        # peut être bien plus fine (nm) que la grille de routage -> anti-OOM
        occ = self.data.get("_occupancy_grid") or {}
        g = float(occ.get("grid_mm") or 0.05)
        if not occ:
            from .placement import occupancy_grid_mm
            g = occupancy_grid_mm(board)
        a, b = segment["from"], segment["to"]
        net_ids = self.data.setdefault("_net_ids", {})
        nid = net_ids.setdefault(net, len(net_ids) + 100)
        from .drc import layer_index, layer_order
        li = layer_index(self, segment.get("layer", "top"))
        pcbc_rust.halo_mark(json.dumps({
            "width": float(board["width_mm"]), "height": float(board["height_mm"]),
            "grid": g, "clearance": float(board.get("clearance_mm", 0.2)),
            "board_uid": self.data.get("_board_uid", ""),
            "grid_key": f'{self.data.get("_board_uid", "")}:{self.data.get("_grid_ver", 0)}',
            "remove": remove, "n_layers": len(layer_order(self)),
            "segs": [[a[0], a[1], b[0], b[1], float(segment.get("width_mm", 0.2)), li, nid]],
        }))

    def add_segment(self, net, segment, index=None):
        entry = self.data["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        if index is None:
            index = len(entry["segments"])
        entry["segments"].insert(index, segment)
        self._halo_mark(net, segment, remove=False)
        self._log(
            "add_segment",
            "routing",
            {"net": net, "index": index},
            [{"op": "segment_remove", "net": net, "index": index}],
        )
        return segment

    def remove_segment(self, net, index):
        """Retire a segment of a net (undoable, for the rerouter autrement)."""
        segments = self.data["routing"]["nets"][net]["segments"]
        segment = segments.pop(index)
        self._halo_mark(net, segment, remove=True)
        self._log(
            "remove_segment",
            "routing",
            {"net": net, "index": index},
            [{"op": "segment", "net": net, "index": index, "segment": segment}],
        )
        return segment

    def add_via(self, net, via, index=None):
        entry = self.data["routing"]["nets"].setdefault(net, {"segments": [], "vias": []})
        if index is None:
            index = len(entry["vias"])
        entry["vias"].insert(index, via)
        self._log(
            "add_via",
            "routing",
            {"net": net, "index": index},
            [{"op": "via_remove", "net": net, "index": index}],
        )
        return via

    def remove_via(self, net, index):
        vias = self.data["routing"]["nets"][net]["vias"]
        via = vias.pop(index)
        self._log(
            "remove_via",
            "routing",
            {"net": net, "index": index},
            [{"op": "via", "net": net, "index": index, "via": via}],
        )
        return via

    # ------------------------------------------------------------------
    # rules way KiCad/Allegro : classes of nets + rules custom
    # ------------------------------------------------------------------

    def add_net_class(self, name, clearance_mm=None, trace_width_mm=None,
                      via_drill_mm=None, via_pad_mm=None, same_net_clearance_mm=None):
        """Class of nets named (equivalent net class KiCad / constraint set Allegro)."""
        overrides = {}
        for key, value in (
            ("clearance_mm", clearance_mm),
            ("trace_width_mm", trace_width_mm),
            ("via_drill_mm", via_drill_mm),
            ("via_pad_mm", via_pad_mm),
            ("same_net_clearance_mm", same_net_clearance_mm),
        ):
            if value is not None:
                overrides[key] = float(value)
        classes = self.data["rules"]["net_classes"]
        old = copy.deepcopy(classes.get(name))
        merged = dict(old or {})
        merged.update(overrides)
        classes[name] = merged
        self._log(
            "add_net_class",
            "rules",
            {"name": name, **overrides},
            [{"op": "net_class", "name": name, "value": old}],
        )
        return merged

    def set_net_group(self, label, nets, opts):
        """Enregistre un groupe de nets (objet NetGroup côté langage) :
        consignes width/clearance/via... applicables à tous les nets du groupe.
        Fusionne par label si le groupe existe déjà."""
        groups = self.data["rules"].setdefault("net_groups", [])
        for g in groups:
            if g["label"] == label:
                g["nets"] = list(nets)
                g["opts"].update(opts)
                self._log("set_net_group", "rules",
                          {"label": label, "nets": list(nets), "opts": dict(opts)}, [])
                return g
        g = {"label": label, "nets": list(nets), "opts": dict(opts)}
        groups.append(g)
        self._log("set_net_group", "rules", g, [])
        return g

    def assign_net_class(self, net, class_name):
        mapping = self.data["rules"]["net_class_of"]
        old = mapping.get(net)
        mapping[net] = class_name
        self._log(
            "assign_net_class",
            "rules",
            {"net": net, "class": class_name},
            [{"op": "net_class_of", "net": net, "value": old}],
        )

    def net_options(self, net, width_mm=None, clearance_mm=None, impedance=None,
                    length_group=None, tolerance_mm=0.5, plane=None, layer="bottom",
                    region=None, current_a=None, voltage_v=None):
        """Options by net, in a call (logged, undoable) :

        - width_mm      : width of trace of net
        - clearance_mm  : clearance mini between this net and all the others
        - impedance     : impedance checked Z0 (ohm, ex. 90 for USB diff)
        - length_group  : nom of group of length matching (created if need)
        - plane         : nom of plan copper which sert this net (created if need)
        - current_a     : max current of net (A) -> DRC checks the width of trace
                          (ampacity IPC-2221, RULE `trace_ampacity`)
        - voltage_v     : voltage of net (V) -> DRC checks the isolation between nets
                          (RULE `voltage_clearance`)
        """
        old = copy.deepcopy(self.data["rules"]["net_options"].get(net))
        opts = {}
        if width_mm is not None:
            opts["width_mm"] = float(width_mm)
        if clearance_mm is not None:
            opts["clearance_mm"] = float(clearance_mm)
        if impedance is not None:
            opts["impedance"] = float(impedance)
            if width_mm is None:
                # width auto calculee for atteindre Z0 (microstrip, stackup of the board)
                from .impedance import stackup_of, width_for_impedance
                st = stackup_of(self)
                _w = float(width_for_impedance(float(impedance), st["h_mm"], st["er"], st["t_mm"]))
                opts["width_mm"] = _w  # width imposed by Z0 : NOT of snap grille (2N+1)
        if length_group is not None:
            opts["length_group"] = length_group
        if plane is not None:
            opts["plane"] = plane
        if current_a is not None:
            if float(current_a) <= 0:
                raise ValueError("net_options: current_a doit to be > 0")
            opts["current_a"] = float(current_a)
        if voltage_v is not None:
            opts["voltage_v"] = float(voltage_v)
        self.data["rules"]["net_options"][net] = opts
        undo_ops = [{"op": "net_options", "net": net, "value": old}]
        if clearance_mm is not None:
            self.add_custom_rule(f"clearance:{net}", "clearance", clearance_mm,
                                 net_a=net, net_b="*")
        if impedance is not None:
            self.add_impedance_rule(f"Z:{net}", impedance, net)
        if length_group is not None:
            groups = self.data["rules"]["length_groups"]
            group = next((g for g in groups if g["name"] == length_group), None)
            if group is None:
                group = self.add_length_group(length_group, [net], tolerance_mm)
            elif net not in group["nets"]:
                group["nets"].append(net)
        if plane is not None:
            self.add_plane(plane, net, layer=layer, region=region)
        self._log("net_options", "rules", {"net": net, **opts}, undo_ops)
        return opts

    def diff_pair(self, name, net_p, net_m, tolerance_mm=0.25, spacing_mm=None,
                  width_mm=None, impedance=None):
        """Declares a pair differential (ex. USB DP/DM), logged.

        - Creates a RULE custom kind="diff_pair" (checked by the DRC :
          skew intra-pair and width identique)
        - Creates a group of length matching "diff:<name>" on the deux nets
        - applies width_mm / impedance at deux nets if provided
        """
        rule = {"name": name, "kind": "diff_pair", "nets": [net_p, net_m],
                "tolerance_mm": float(tolerance_mm)}
        if spacing_mm is not None:
            rule["spacing_mm"] = float(spacing_mm)
        rules = self.data["rules"]["custom_rules"]
        rules.append(rule)
        self._log(
            "add_custom_rule",
            "rules",
            rule,
            [{"op": "custom_rule", "index": len(rules) - 1}],
        )
        self.add_length_group(f"diff:{name}", [net_p, net_m], tolerance_mm)
        if width_mm is not None:
            self.net_options(net_p, width_mm=width_mm)
            self.net_options(net_m, width_mm=width_mm)
        if impedance is not None:
            self.net_options(net_p, impedance=impedance)
            self.net_options(net_m, impedance=impedance)
        return rule

    def add_length_group(self, name, nets, tolerance_mm=0.5):
        """Group of signaux to length of trace equal (length matching).

        The DRC checks that the lengths routed nets of group remain
        in `tolerance_mm` (RULE `length_match`).
        """
        group = {"name": name, "nets": list(nets), "tolerance_mm": float(tolerance_mm)}
        groups = self.data["rules"]["length_groups"]
        groups.append(group)
        self._log(
            "add_length_group",
            "rules",
            group,
            [{"op": "length_group", "index": len(groups) - 1}],
        )
        return group

    def add_impedance_rule(self, name, z0_ohm, net_pattern, tolerance_pct=10.0):
        """Impedance checked : width of trace COMPUTED for Z0 (microstrip)."""
        rule = {"name": name, "kind": "impedance", "z0_ohm": float(z0_ohm),
                "tolerance_pct": float(tolerance_pct), "net_a": net_pattern}
        rules = self.data["rules"]["custom_rules"]
        rules.append(rule)
        self._log(
            "add_custom_rule",
            "rules",
            rule,
            [{"op": "custom_rule", "index": len(rules) - 1}],
        )
        return rule

    def add_near(self, ref_a, ref_b, max_mm):
        """RULE of placement `near` : ref_a and ref_b doivent to be to less of
        `max_mm` (distance center to center). The placeur auto the attire fortement
        (poids dedicated) and the DRC checks the rule (violation `max_component_distance`)."""
        rule = {"name": f"near {ref_a} {ref_b}", "kind": "near",
                "ref_a": str(ref_a), "ref_b": str(ref_b), "max_mm": float(max_mm)}
        rules = self.data["rules"]["custom_rules"]
        rules.append(rule)
        self._log(
            "add_near",
            "rules",
            {"ref_a": str(ref_a), "ref_b": str(ref_b), "max_mm": float(max_mm)},
            [{"op": "custom_rule", "index": len(rules) - 1}],
        )
        return rule

    def add_custom_rule(self, name, kind, min_mm, net_a=None, net_b=None):
        """RULE custom (style KiCad custom rules / Allegro constraint manager).

        kind="clearance" : clearance mini between nets correspondant at
        patterns net_a/net_b (fnmatch, ex. "HV*") ; kind="same_net_clearance" :
        espacement mini between objects of same net (pattern net_a).
        """
        rule = {"name": name, "kind": kind, "min_mm": float(min_mm)}
        if net_a is not None:
            rule["net_a"] = net_a
        if net_b is not None:
            rule["net_b"] = net_b
        rules = self.data["rules"]["custom_rules"]
        rules.append(rule)
        self._log(
            "add_custom_rule",
            "rules",
            rule,
            [{"op": "custom_rule", "index": len(rules) - 1}],
        )
        return rule

    # ------------------------------------------------------------------
    # plans (plans of ground / of power supply)
    # ------------------------------------------------------------------

    def add_plane(self, name, net, layer="bottom", region=None, clearance_mm=None):
        """Declares a plan copper (ex. ground plane of a partition isolated).

        `region` = {"x0","y0","x1","y1"} in mm, or None = board whole.
        Deux plans of nets different on the same layer not doivent not itself
        chevaucher (checked by the DRC, RULE `plane_overlap`).
        """
        # alias top/bottom -> L1/Ln for the boards >= 4 layers (layer_order = L1..Ln)
        n = int(self.data["board"].get("layers", 2))
        if n >= 4:
            if layer == "top":
                layer = "L1"
            elif layer == "bottom":
                layer = f"L{n}"
        plane = {"net": net, "layer": layer, "antipads": []}
        if region is not None:
            if "polygon" in region:
                plane["polygon"] = [(float(px), float(py)) for px, py in region["polygon"]]
                xs = [pt[0] for pt in plane["polygon"]]; ys = [pt[1] for pt in plane["polygon"]]
                plane["region"] = {"x0": min(xs), "y0": min(ys), "x1": max(xs), "y1": max(ys)}
            else:
                plane["region"] = {k: float(region[k]) for k in ("x0", "y0", "x1", "y1")}
        if clearance_mm is not None:
            plane["clearance_mm"] = float(clearance_mm)
        planes = self.data["planes"]
        old = copy.deepcopy(planes.get(name))
        planes[name] = plane
        self._log(
            "add_plane",
            "planes",
            {"name": name, "net": net, "layer": layer},
            [{"op": "plane", "name": name, "value": old}],
        )
        return plane

    # ------------------------------------------------------------------
    # DRC : results and waivers
    # ------------------------------------------------------------------

    def record_violations(self, violations):
        self.data["drc"]["violations"] = [
            v.to_dict() if hasattr(v, "to_dict") else dict(v) for v in violations
        ]

    def waive(self, rule, ref=None, net=None):
        waiver = {"rule": rule}
        if ref is not None:
            waiver["ref"] = ref
        if net is not None:
            waiver["net"] = net
        self.data["drc"]["waivers"].append(waiver)
        return waiver

    # ------------------------------------------------------------------
    # checkpoints
    # ------------------------------------------------------------------

    def checkpoint(self, name):
        self.data["snapshots"][name] = copy.deepcopy(
            {
                "placement": self.data["placement"],
                "routing": self.data["routing"],
                "drc": self.data["drc"],
            }
        )
        if name not in self.data["checkpoints"]:
            self.data["checkpoints"].append(name)
        return name

    def restore(self, name):
        snapshot = self.data["snapshots"].get(name)
        if snapshot is None:
            raise KeyError(f"BoardState: checkpoint inconnu: {name}")
        self.data["placement"] = copy.deepcopy(snapshot["placement"])
        self.data["routing"] = copy.deepcopy(snapshot["routing"])
        self.data["drc"] = copy.deepcopy(snapshot["drc"])
        return name
