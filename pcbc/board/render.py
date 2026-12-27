import html
import math

_LAYER_COLORS = {
    "top": "#d42a2a",
    "bottom": "#2a6fd4",
    "outline": "#222222",
    "keepout": "#ffcccc",
    "component": "#2a2a2a",
    "component_fill": "#eeeeee",
    "via": "#7a3fd4",
}


def render_svg(state, path=None, scale=5.0, show_keep_out=True):
    """Rendu SVG of the board (outline, zones interdites, components, traces, vias).

    Pur stdlib : utile for the inspection visuelle and for nourrir a model
    vision (analyse of image of the board after conversion SVG -> PNG).
    """
    from .geometry import cutout_polygons, outline_polygon, npth_absolute_points
    board = state.data["board"]
    w, h = float(board["width_mm"]), float(board["height_mm"])
    W, H = w * scale, h * scale
    poly = outline_polygon(board)
    d = "M" + " L".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in poly) + " Z"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.0f}" height="{H:.0f}" '
        f'viewBox="0 0 {W:.1f} {H:.1f}">',
        f'<rect x="0" y="0" width="{W:.1f}" height="{H:.1f}" fill="#ffffff"/>',
        f'<path d="{d}" fill="none" stroke="{_LAYER_COLORS["outline"]}" '
        f'stroke-width="{scale * 0.3:.1f}"/>',
    ]
    for cut in cutout_polygons(board):
        cd = "M" + " L".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in cut) + " Z"
        parts.append(
            f'<path d="{cd}" fill="#ffffff" stroke="{_LAYER_COLORS["outline"]}" '
            f'stroke-width="{scale * 0.3:.1f}"/>'
        )
    for hole in board.get("npth") or []:
        hx, hy = float(hole["x"]) * scale, float(hole["y"]) * scale
        shape = hole.get("shape", {})
        stype = shape.get("type", "circle")
        if stype == "circle":
            r = float(shape["diameter_mm"]) * scale / 2.0
            parts.append(
                f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="{r:.1f}" fill="#ffffff" '
                f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}"/>'
            )
        elif stype == "slot":
            sw = float(shape["width_mm"]) * scale
            sl = float(shape["length_mm"]) * scale
            ang = float(shape.get("angle", 0.0))
            parts.append(
                f'<rect x="{hx - sl / 2:.1f}" y="{hy - sw / 2:.1f}" width="{sl:.1f}" '
                f'height="{sw:.1f}" rx="{sw / 2:.1f}" fill="#ffffff" '
                f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}" '
                f'transform="rotate({ang:.1f} {hx:.1f} {hy:.1f})"/>'
            )
        else:
            pts = npth_absolute_points(hole) or []
            if pts:
                pstr = " ".join(f"{px * scale:.1f},{py * scale:.1f}" for px, py in pts)
                parts.append(
                    f'<polygon points="{pstr}" fill="#ffffff" '
                    f'stroke="{_LAYER_COLORS["outline"]}" stroke-width="{scale * 0.2:.1f}"/>'
                )
    if show_keep_out:
        for zone in state.data["constraints"]["keep_out"]:
            parts.append(
                f'<rect x="{zone["x0"] * scale:.1f}" y="{zone["y0"] * scale:.1f}" '
                f'width="{(zone["x1"] - zone["x0"]) * scale:.1f}" '
                f'height="{(zone["y1"] - zone["y0"]) * scale:.1f}" '
                f'fill="{_LAYER_COLORS["keepout"]}" fill-opacity="0.6"/>'
            )
    for pname, plane in sorted(state.data.get("planes", {}).items()):
        from .planes import plane_region_polygon
        poly = plane_region_polygon(plane, board)
        color = _LAYER_COLORS.get(plane.get("layer", "bottom"), "#888888")
        d = "M" + " L".join(f"{px * scale:.1f} {py * scale:.1f}" for px, py in poly) + " Z"
        cx = sum(p[0] for p in poly) / len(poly) * scale
        cy = sum(p[1] for p in poly) / len(poly) * scale
        parts.append(
            f'<path d="{d}" fill="{color}" fill-opacity="0.15" stroke="{color}" stroke-width="0.5">'
            f'<title>plan {html.escape(pname)} ({html.escape(plane["net"])}, {plane.get("layer", "bottom")})</title></path>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{cy:.1f}" '
            f'font-size="{scale:.1f}" text-anchor="middle" fill="{color}" fill-opacity="0.7">'
            f'{html.escape(pname)}</text>'
        )
    for layer in ("bottom", "top"):
        for name, entry in state.data["routing"]["nets"].items():
            for seg in entry.get("segments", []):
                if seg.get("layer", "top") != layer:
                    continue
                (x1, y1), (x2, y2) = seg["from"], seg["to"]
                width = float(seg.get("width_mm", entry.get("width_mm", 0.2)))
                parts.append(
                    f'<line x1="{x1 * scale:.1f}" y1="{y1 * scale:.1f}" '
                    f'x2="{x2 * scale:.1f}" y2="{y2 * scale:.1f}" '
                    f'stroke="{_LAYER_COLORS[layer]}" stroke-width="{width * scale:.1f}" '
                    f'stroke-linecap="round"><title>{html.escape(name)}</title></line>'
                )
    for name, entry in state.data["routing"]["nets"].items():
        for via in entry.get("vias", []):
            pad = float(via.get("pad_mm", 0.6))
            parts.append(
                f'<circle cx="{via["x"] * scale:.1f}" cy="{via["y"] * scale:.1f}" '
                f'r="{pad * scale / 2:.1f}" fill="{_LAYER_COLORS["via"]}">'
                f'<title>via {html.escape(name)}</title></circle>'
            )
    for ref, entry in state.data["placement"].items():
        fp = entry.get("footprint") or {}
        fw, fh = float(fp.get("w_mm", 2.0)), float(fp.get("h_mm", 2.0))
        rot = float(entry.get("rot", 0)) % 360
        if rot % 90 == 0:
            if rot % 180 != 0:
                fw, fh = fh, fw
        elif rot != 0:
            r = math.radians(rot)
            c, s = abs(math.cos(r)), abs(math.sin(r))
            fw, fh = fw * c + fh * s, fw * s + fh * c
        x, y = float(entry["x"]) * scale - fw * scale / 2, float(entry["y"]) * scale - fh * scale / 2
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{fw * scale:.1f}" height="{fh * scale:.1f}" '
            f'fill="{_LAYER_COLORS["component_fill"]}" stroke="{_LAYER_COLORS["component"]}" '
            f'stroke-width="{scale * 0.2:.1f}" rx="{scale * 0.2:.1f}">'
            f'<title>{html.escape(ref)}</title></rect>'
        )
        parts.append(
            f'<text x="{float(entry["x"]) * scale:.1f}" y="{float(entry["y"]) * scale:.1f}" '
            f'font-size="{scale * 0.8:.1f}" text-anchor="middle" dominant-baseline="middle">'
            f'{html.escape(ref)}</text>'
        )
    parts.append("</svg>")
    svg = "\n".join(parts)
    if path is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(svg)
    return svg
