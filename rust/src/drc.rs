// DRC geometric in Rust : net_clearance / voltage_clearance with index spatial
// (hash of grille), identique semantically to the version Python of drc.py.
// The tables of voltage (IPC-2221) remain in Python : passed in the payload.

use pyo3::prelude::*;
use serde::Deserialize;
use std::collections::HashMap;

#[derive(Deserialize, Clone)]
struct Seg {
    net: String,
    layer: u8,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    w: f64,
}

#[derive(Deserialize)]
struct NetInfo {
    clearance: f64,
    voltage: Option<f64>,
}

#[derive(Deserialize)]
struct DrcPayload {
    base_clearance: f64,
    pressure_hpa: f64,
    n_layers: usize,
    nets: HashMap<String, NetInfo>,
    segs: Vec<Seg>,
    // tables voltage (limit_v, mm) inspired of IPC-2221, computed Side Python
    voltage_table_air: Vec<(f64, f64)>,
    voltage_table_internal: Vec<(f64, f64)>,
    // rules custom clearance : (pattern_a|"*", pattern_b|"*", value)
    custom_clearances: Vec<(String, String, f64)>,
    #[serde(default)] pads: Vec<PadIn>,
}

/// glob minimal way fnmatch : '*' = all suite, '?' = a character
fn glob_match(pattern: &str, text: &str) -> bool {
    let p: Vec<char> = pattern.chars().collect();
    let t: Vec<char> = text.chars().collect();
    fn rec(p: &[char], t: &[char]) -> bool {
        if p.is_empty() {
            return t.is_empty();
        }
        match p[0] {
            '*' => (0..=t.len()).any(|k| rec(&p[1..], &t[k..])),
            '?' => !t.is_empty() && rec(&p[1..], &t[1..]),
            c => !t.is_empty() && t[0] == c && rec(&p[1..], &t[1..]),
        }
    }
    rec(&p, &t)
}

#[derive(serde::Serialize)]
struct Viol {
    rule: String,
    net: String,
    x: f64,
    y: f64,
    message: String,
    #[serde(default, rename = "ref", skip_serializing_if = "Option::is_none")]
    ref_: Option<String>,
    #[serde(default, rename = "type", skip_serializing_if = "Option::is_none")]
    type_: Option<String>,
    #[serde(default)]
    severity: String,
}

impl Viol {
    fn new(rule: &str, net: String, x: f64, y: f64, message: String) -> Self {
        Viol { rule: rule.to_string(), net, x, y, message, ref_: None, type_: None, severity: "error".into() }
    }
}

fn clearance_for_voltage(v: f64, pressure_hpa: f64, internal: bool,
                       air: &[(f64, f64)], inner: &[(f64, f64)]) -> f64 {
    let v = v.abs();
    let base = if internal {
        let mut b = inner.last().map(|t| t.1).unwrap_or(0.0);
        for &(limit, mm) in inner {
            if v <= limit {
                b = mm;
                break;
            }
        }
        if v > inner.last().map(|t| t.0).unwrap_or(f64::MAX) {
            b = 0.00125 * v;
        }
        b
    } else {
        let mut b = air.last().map(|t| t.1).unwrap_or(0.0);
        for &(limit, mm) in air {
            if v <= limit {
                b = mm;
                break;
            }
        }
        if v > air.last().map(|t| t.0).unwrap_or(f64::MAX) {
            b = 0.0025 * v;
        }
        let p = pressure_hpa.max(1.0);
        b * (1013.25 / p).powf(0.8)
    };
    base
}

fn seg_seg_dist(ax1: f64, ay1: f64, ax2: f64, ay2: f64,
                bx1: f64, by1: f64, bx2: f64, by2: f64) -> f64 {
    fn pt_seg(px: f64, py: f64, x1: f64, y1: f64, x2: f64, y2: f64) -> f64 {
        let dx = x2 - x1;
        let dy = y2 - y1;
        let l2 = dx * dx + dy * dy;
        let t = if l2 > 0.0 { ((px - x1) * dx + (py - y1) * dy) / l2 } else { 0.0 };
        let t = t.clamp(0.0, 1.0);
        ((px - (x1 + t * dx)).hypot(py - (y1 + t * dy)))
    }
    if segs_intersect(ax1, ay1, ax2, ay2, bx1, by1, bx2, by2) {
        return 0.0;
    }
    let d1 = pt_seg(ax1, ay1, bx1, by1, bx2, by2);
    let d2 = pt_seg(ax2, ay2, bx1, by1, bx2, by2);
    let d3 = pt_seg(bx1, by1, ax1, ay1, ax2, ay2);
    let d4 = pt_seg(bx2, by2, ax1, ay1, ax2, ay2);
    d1.min(d2).min(d3).min(d4)
}

#[pyfunction]
pub fn drc_check(payload: &str) -> PyResult<String> {
    let p: DrcPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out: Vec<Viol> = Vec::new();

    // ---- net_clearance / voltage_clearance with index spatial ----
    let maxw = p.segs.iter().map(|s| s.w).fold(0.2f64, f64::max);
    let cell = (p.base_clearance + maxw).max(0.5);
    // bucket: (layer, cx, cy) -> indices of segments
    let mut buckets: HashMap<(u8, i64, i64), Vec<usize>> = HashMap::new();
    for (i, s) in p.segs.iter().enumerate() {
        let (x0, x1) = if s.x1 < s.x2 { (s.x1, s.x2) } else { (s.x2, s.x1) };
        let (y0, y1) = if s.y1 < s.y2 { (s.y1, s.y2) } else { (s.y2, s.y1) };
        let m = maxw + p.base_clearance;
        let cx0 = ((x0 - m) / cell).floor() as i64;
        let cx1 = ((x1 + m) / cell).ceil() as i64;
        let cy0 = ((y0 - m) / cell).floor() as i64;
        let cy1 = ((y1 + m) / cell).ceil() as i64;
        for cx in cx0..=cx1 {
            for cy in cy0..=cy1 {
                buckets.entry((s.layer, cx, cy)).or_default().push(i);
            }
        }
    }
    let mut done: std::collections::HashSet<(usize, usize)> = std::collections::HashSet::new();
    for (i, a) in p.segs.iter().enumerate() {
        // on balaie all the cellules couvertes by the bbox of segment (not
        // seulement its premier point) + 1 cellule of marge
        let (ax0, ax1) = if a.x1 < a.x2 { (a.x1, a.x2) } else { (a.x2, a.x1) };
        let (ay0, ay1) = if a.y1 < a.y2 { (a.y1, a.y2) } else { (a.y2, a.y1) };
        let m = maxw + p.base_clearance;
        let cx0 = ((ax0 - m) / cell).floor() as i64 - 1;
        let cx1 = ((ax1 + m) / cell).ceil() as i64 + 1;
        let cy0 = ((ay0 - m) / cell).floor() as i64 - 1;
        let cy1 = ((ay1 + m) / cell).ceil() as i64 + 1;
        for cx in cx0..=cx1 {
            for cy in cy0..=cy1 {
                if let Some(lst) = buckets.get(&(a.layer, cx, cy)) {
                    for &j in lst {
                        if j <= i {
                            continue;
                        }
                        let b = &p.segs[j];
                        if b.net == a.net {
                            continue;
                        }
                        if !done.insert((i, j)) {
                            continue;
                        }
                        let na = &p.nets[&a.net];
                        let nb = &p.nets[&b.net];
                        let mut pair_clearance = na.clearance.max(nb.clearance);
                        for (pa, pb, val) in &p.custom_clearances {
                            if (glob_match(pa, &a.net) && glob_match(pb, &b.net))
                                || (glob_match(pa, &b.net) && glob_match(pb, &a.net)) {
                                pair_clearance = pair_clearance.max(*val);
                            }
                        }
                        let mut seg_clearance = pair_clearance;
                        let mut rule = "net_clearance";
                        if let (Some(va), Some(vb)) = (na.voltage, nb.voltage) {
                            let internal = a.layer != 0 && (a.layer as usize) != p.n_layers - 1;
                            let cv = clearance_for_voltage((va - vb).abs(), p.pressure_hpa, internal,
                                                            &p.voltage_table_air, &p.voltage_table_internal);
                            if cv > pair_clearance {
                                seg_clearance = cv;
                                rule = "voltage_clearance";
                            }
                        }
                        let dist = seg_seg_dist(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1, b.x2, b.y2);
                        let gap = dist - (a.w + b.w) / 2.0;
                        if gap < seg_clearance - 1e-4 {
                            let mx = (a.x1 + a.x2 + b.x1 + b.x2) / 4.0;
                            let my = (a.y1 + a.y2 + b.y1 + b.y2) / 4.0;
                            out.push(Viol::new(rule, b.net.clone(), mx, my, format!(
                                    "clearance between {} ({} V) and {} ({} V) : {:.3} mm < {:.3} mm required",
                                    a.net, na.voltage.map(|v| v.to_string()).unwrap_or("None".into()),
                                    b.net, nb.voltage.map(|v| v.to_string()).unwrap_or("None".into()),
                                    gap, seg_clearance)));
                        }
                    }
                }
            }
        }
    }

    Ok(serde_json::to_string(&out).unwrap())
}

// ---------------- connectivity (union-find) + net_routed ----------------

#[derive(Deserialize)]
struct PadIn {
    ref_: String,
    net: String,
    x: f64,
    y: f64,
    size: f64,
    layer: u8,
    drill: Option<f64>,
    w: Option<f64>,
    h: Option<f64>,
    #[serde(default)]
    rot: f64, // rotation du composant (pads rect tournés = OBB)
    #[serde(default)]
    oval: bool, // pad ovale KiCad = capsule (stade), pas un rect
    #[serde(default)]
    shape: Option<String>, // roundrect/custom -> capsule (coins arrondis), rect -> OBB
}

/// Vrai si le pad est une capsule (ovale / coins arrondis) plutot qu'un OBB.
fn is_capsule(p: &PadSimple) -> bool {
    p.oval || matches!(p.shape.as_deref(), Some("roundrect") | Some("custom") | Some("trapezoid"))
}

fn orient(px: f64, py: f64, qx: f64, qy: f64, rx: f64, ry: f64) -> f64 {
    (qy - py) * (rx - qx) - (qx - px) * (ry - qy)
}

fn on_seg(px: f64, py: f64, qx: f64, qy: f64, rx: f64, ry: f64) -> bool {
    qx >= px.min(rx) - 1e-12 && qx <= px.max(rx) + 1e-12
        && qy >= py.min(ry) - 1e-12 && qy <= py.max(ry) + 1e-12
}

/// intersection segment/segment, case collinear compris
fn segs_intersect(ax1: f64, ay1: f64, ax2: f64, ay2: f64,
                  bx1: f64, by1: f64, bx2: f64, by2: f64) -> bool {
    let o1 = orient(ax1, ay1, ax2, ay2, bx1, by1);
    let o2 = orient(ax1, ay1, ax2, ay2, bx2, by2);
    let o3 = orient(bx1, by1, bx2, by2, ax1, ay1);
    let o4 = orient(bx1, by1, bx2, by2, ax2, ay2);
    if (o1 > 0.0) != (o2 > 0.0) && (o3 > 0.0) != (o4 > 0.0) {
        return true;
    }
    if o1.abs() < 1e-12 && on_seg(ax1, ay1, bx1, by1, ax2, ay2) { return true; }
    if o2.abs() < 1e-12 && on_seg(ax1, ay1, bx2, by2, ax2, ay2) { return true; }
    if o3.abs() < 1e-12 && on_seg(bx1, by1, ax1, ay1, bx2, by2) { return true; }
    if o4.abs() < 1e-12 && on_seg(bx1, by1, ax2, ay2, bx2, by2) { return true; }
    false
}

/// squelette d'une capsule (pad ovale) : segment central le long du grand axe
fn capsule_spine(cx: f64, cy: f64, w: f64, h: f64, rot: f64) -> ((f64, f64), (f64, f64)) {
    let r = w.min(h) / 2.0;
    let l = (w.max(h) - 2.0 * r).max(0.0);
    let ang = if w >= h { rot } else { rot + 90.0 };
    let a = ang.to_radians();
    let (c, s) = (a.cos(), a.sin());
    ((cx - l / 2.0 * c, cy - l / 2.0 * s), (cx + l / 2.0 * c, cy + l / 2.0 * s))
}

/// distance segment -> capsule (pad ovale) = distance au squelette - rayon
fn seg_capsule_dist(x1: f64, y1: f64, x2: f64, y2: f64,
                    cx: f64, cy: f64, w: f64, h: f64, rot: f64) -> f64 {
    let (a, b) = capsule_spine(cx, cy, w, h, rot);
    seg_seg_dist(x1, y1, x2, y2, a.0, a.1, b.0, b.1) - w.min(h) / 2.0
}

/// distance segment -> OBB : segment ramené dans le repère du pad (AABB), puis seg_rect_dist
/// (obb_corners / obb_overlap sont définis plus bas dans ce fichier)
fn seg_obb_dist(x1: f64, y1: f64, x2: f64, y2: f64,
                cx: f64, cy: f64, w: f64, h: f64, rot: f64) -> f64 {
    let r = (-rot).to_radians();
    let (c, s) = (r.cos(), r.sin());
    let tr = |x: f64, y: f64| (cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c);
    let (ax, ay) = tr(x1, y1);
    let (bx, by) = tr(x2, y2);
    seg_rect_dist(ax, ay, bx, by, cx, cy, w / 2.0, h / 2.0)
}

/// distance point -> OBB
pub(crate) fn point_obb_dist(px: f64, py: f64, cx: f64, cy: f64, w: f64, h: f64, rot: f64) -> f64 {
    let r = (-rot).to_radians();
    let (c, s) = (r.cos(), r.sin());
    let qx = cx + (px - cx) * c - (py - cy) * s;
    let qy = cy + (px - cx) * s + (py - cy) * c;
    let dx = (qx - cx).abs() - w / 2.0;
    let dy = (qy - cy).abs() - h / 2.0;
    if dx <= 0.0 && dy <= 0.0 { 0.0 } else { dx.max(0.0).hypot(dy.max(0.0)) }
}

/// distance OBB -> OBB ; -1.0 si chevauchement (coût : arêtes sommet-arc, exact pour polygones convexes disjoints)
fn obb_obb_dist(ax: f64, ay: f64, wa: f64, ha: f64, ra: f64,
                bx: f64, by: f64, wb: f64, hb: f64, rb: f64) -> f64 {
    if obb_overlap(ax, ay, wa, ha, ra, bx, by, wb, hb, rb) {
        return -1.0;
    }
    let ca = obb_corners(ax, ay, wa, ha, ra);
    let cb = obb_corners(bx, by, wb, hb, rb);
    let mut d = f64::INFINITY;
    for i in 0..4 {
        let e = ca[i];
        let f = ca[(i + 1) % 4];
        d = d.min(seg_obb_dist(e.0, e.1, f.0, f.1, bx, by, wb, hb, rb));
        let e = cb[i];
        let f = cb[(i + 1) % 4];
        d = d.min(seg_obb_dist(e.0, e.1, f.0, f.1, ax, ay, wa, ha, ra));
    }
    d
}

/// distance segment -> rectangle (demi-extents hw, hh) ; 0 if intersection
fn seg_rect_dist(x1: f64, y1: f64, x2: f64, y2: f64, cx: f64, cy: f64, hw: f64, hh: f64) -> f64 {
    let point_rect = |px: f64, py: f64| {
        let dx = (px - cx).abs() - hw;
        let dy = (py - cy).abs() - hh;
        if dx <= 0.0 && dy <= 0.0 { 0.0 } else { dx.max(0.0).hypot(dy.max(0.0)) }
    };
    if point_rect(x1, y1) == 0.0 || point_rect(x2, y2) == 0.0 {
        return 0.0;
    }
    // the segment traverse a of edges of rectangle
    let corners = [(cx - hw, cy - hh), (cx + hw, cy - hh), (cx + hw, cy + hh), (cx - hw, cy + hh)];
    for i in 0..4 {
        let (ex1, ey1) = corners[i];
        let (ex2, ey2) = corners[(i + 1) % 4];
        if segs_intersect(x1, y1, x2, y2, ex1, ey1, ex2, ey2) {
            return 0.0;
        }
    }
    // otherwise : more petite distance segment -> edges of rectangle
    let mut best = f64::MAX;
    for i in 0..4 {
        let (ex1, ey1) = corners[i];
        let (ex2, ey2) = corners[(i + 1) % 4];
        best = best.min(seg_seg_dist(x1, y1, x2, y2, ex1, ey1, ex2, ey2));
    }
    best
}

#[derive(Deserialize)]
struct ViaIn {
    net: String,
    x: f64,
    y: f64,
    pad: f64,
    lo: u8,
    hi: u8,
}

#[derive(Deserialize)]
struct PlaneIn {
    name: String,
    net: String,
    layer: u8,
    polygon: Option<Vec<(f64, f64)>>,
    region: Option<[f64; 4]>, // x0,y0,x1,y1 (None = board whole)
}

#[derive(Deserialize)]
struct ConnPayload {
    pads: Vec<PadIn>,
    segs: Vec<Seg>,
    vias: Vec<ViaIn>,
    planes: Vec<PlaneIn>,
    expected_nets: Vec<String>,
    plane_nets: Vec<String>,
    board_w: f64,
    board_h: f64,
}

struct UF {
    parent: HashMap<String, String>,
}
impl UF {
    fn new() -> Self {
        UF { parent: HashMap::new() }
    }
    fn find(&mut self, x: &str) -> String {
        let mut x = x.to_string();
        loop {
            let p = self.parent.get(&x).cloned().unwrap_or_else(|| x.clone());
            if p == x {
                return x;
            }
            x = p;
        }
    }
    fn union(&mut self, a: &str, b: &str) {
        let ra = self.find(a);
        let rb = self.find(b);
        if ra != rb {
            self.parent.insert(ra, rb);
        }
    }
}

fn point_in_poly(x: f64, y: f64, poly: &[(f64, f64)]) -> bool {
    // a point on the edge is considered dedans
    let n = poly.len();
    for i in 0..n {
        let (ax, ay) = poly[i];
        let (bx, by) = poly[(i + 1) % n];
        if seg_seg_dist(x, y, x, y, ax, ay, bx, by) < 1e-9 {
            return true;
        }
    }
    let mut inside = false;
    let mut j = n - 1;
    for i in 0..n {
        let (xi, yi) = poly[i];
        let (xj, yj) = poly[j];
        if (yi > y) != (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi {
            inside = !inside;
        }
        j = i;
    }
    inside
}

/// the pad (rectangle or circle) touche the region of plan : center, corners,
/// edges of pad croisant the polygon, or vertex of polygon in the pad
fn pad_plane_connected(pad: &PadIn, pl: &PlaneIn, bw: f64, bh: f64) -> bool {
    if plane_contains(pl, bw, bh, pad.x, pad.y) {
        return true;
    }
    let Some(poly) = &pl.polygon else { return false };
    match (pad.w, pad.h) {
        (Some(w), Some(h)) => {
            // pad rectangulaire éventuellement tourné (rotation degré) : coins OBB
            let corners = obb_corners(pad.x, pad.y, w, h, pad.rot);
            for &(cx, cy) in &corners {
                if point_in_poly(cx, cy, poly) {
                    return true;
                }
            }
            for k in 0..poly.len() {
                let (px, py) = poly[k];
                let (qx, qy) = poly[(k + 1) % poly.len()];
                if point_in_poly(px, py, &corners) {
                    return true;
                }
                for i in 0..4 {
                    let (ex1, ey1) = corners[i];
                    let (ex2, ey2) = corners[(i + 1) % 4];
                    if segs_intersect(ex1, ey1, ex2, ey2, px, py, qx, qy) {
                        return true;
                    }
                }
            }
            false
        }
        _ => {
            let r = pad.size / 2.0;
            for k in 0..poly.len() {
                let (px, py) = poly[k];
                if (px - pad.x).hypot(py - pad.y) <= r {
                    return true;
                }
                let (qx, qy) = poly[(k + 1) % poly.len()];
                if seg_seg_dist(pad.x, pad.y, pad.x, pad.y, px, py, qx, qy) <= r {
                    return true;
                }
            }
            false
        }
    }
}

fn plane_contains(pl: &PlaneIn, bw: f64, bh: f64, x: f64, y: f64) -> bool {
    if let Some(poly) = &pl.polygon {
        return point_in_poly(x, y, poly);
    }
    match &pl.region {
        Some([x0, y0, x1, y1]) => *x0 <= x && x <= *x1 && *y0 <= y && y <= *y1,
        None => x >= 0.0 && x <= bw && y >= 0.0 && y <= bh,
    }
}

#[pyfunction]
pub fn drc_connectivity(payload: &str) -> PyResult<String> {
    let p: ConnPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out: Vec<Viol> = Vec::new();
    let eps = 1e-9;

    // pads by net
    let mut pads_by_net: HashMap<String, Vec<usize>> = HashMap::new();
    for (i, pad) in p.pads.iter().enumerate() {
        if !pad.net.is_empty() {
            pads_by_net.entry(pad.net.clone()).or_default().push(i);
        }
    }
    let segs_by_net: HashMap<&str, Vec<&Seg>> =
        p.segs.iter().fold(HashMap::new(), |mut m, s| {
            m.entry(s.net.as_str()).or_default().push(s);
            m
        });
    let mut all_nets: Vec<String> = pads_by_net.keys().cloned().collect();
    for s in &p.segs {
        if !all_nets.contains(&s.net) {
            all_nets.push(s.net.clone());
        }
    }
    all_nets.sort();

    for name in &all_nets {
        let pads: Vec<usize> = pads_by_net.get(name).cloned().unwrap_or_default();
        if pads.is_empty() {
            continue;
        }
        let mut uf = UF::new();
        // pads of same net in the same footprint are implicitement connected
        for i in 0..pads.len() {
            for j in i + 1..pads.len() {
                if p.pads[pads[i]].ref_ == p.pads[pads[j]].ref_ {
                    uf.union(&format!("p{}", pads[i]), &format!("p{}", pads[j]));
                }
            }
        }
        // plans of same net on the same layer = a seul conducteur
        // (KiCad fusionne the zones of same net when of remplissage)
        for i in 0..p.planes.len() {
            for j in i + 1..p.planes.len() {
                let (a, b) = (&p.planes[i], &p.planes[j]);
                if a.net == *name && a.net == b.net && a.layer == b.layer {
                    uf.union(&format!("plane:{}", a.name), &format!("plane:{}", b.name));
                }
            }
        }
        // plans of net connectent pads (same layer, in the region)
        for pl in &p.planes {
            if pl.net != *name {
                continue;
            }
            let pnode = format!("plane:{}", pl.name);
            for &k in &pads {
                let pad = &p.pads[k];
                if (pad.layer == pl.layer || pad.drill.is_some())
                    && pad_plane_connected(pad, pl, p.board_w, p.board_h) {
                    uf.union(&format!("p{k}"), &pnode);
                }
            }
        }
        let segs = segs_by_net.get(name.as_str()).cloned().unwrap_or_default();
        // endpoints of segments
        let mut endpoints: Vec<(String, f64, f64, u8, f64)> = Vec::new();
        for (i, s) in segs.iter().enumerate() {
            let w = s.w;
            endpoints.push((format!("s{i}a"), s.x1, s.y1, s.layer, w / 2.0));
            endpoints.push((format!("s{i}b"), s.x2, s.y2, s.layer, w / 2.0));
            uf.union(&format!("s{i}a"), &format!("s{i}b"));
        }
        // segments which itself touchent (same layer) : distance seg-seg complete
        // (jonctions in T in the middle of a trace incluses)
        for i in 0..segs.len() {
            for j in i + 1..segs.len() {
                let a = &segs[i];
                let b = &segs[j];
                if a.layer != b.layer {
                    continue;
                }
                if seg_seg_dist(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1, b.x2, b.y2)
                    <= (a.w + b.w) / 2.0 + eps {
                    uf.union(&format!("s{i}a"), &format!("s{j}a"));
                }
            }
        }
        // segments which traversent a plan of same net (sampling the long of segment)
        for pl in &p.planes {
            if pl.net != *name {
                continue;
            }
            let pnode = format!("plane:{}", pl.name);
            for (i, s) in segs.iter().enumerate() {
                if s.layer != pl.layer {
                    continue;
                }
                let len = ((s.x2 - s.x1).hypot(s.y2 - s.y1)).max(eps);
                let step = (s.w / 2.0).max(0.01);
                let n = ((len / step).ceil() as usize).max(1);
                let mut inside = plane_contains(pl, p.board_w, p.board_h, s.x1, s.y1);
                for k in 1..=n {
                    let t = k as f64 / n as f64;
                    if plane_contains(pl, p.board_w, p.board_h, s.x1 + (s.x2 - s.x1) * t, s.y1 + (s.y2 - s.y1) * t) {
                        inside = true;
                        break;
                    }
                }
                if inside {
                    uf.union(&format!("s{i}a"), &pnode);
                }
            }
        }
        // vias of net
        for (j, v) in p.vias.iter().enumerate() {
            if v.net != *name {
                continue;
            }
            let r = v.pad / 2.0;
            // distance complete via -> segment (jonction in T in the middle of a trace)
            for (i, s) in segs.iter().enumerate() {
                if !(v.lo <= s.layer && s.layer <= v.hi) {
                    continue;
                }
                if seg_seg_dist(v.x, v.y, v.x, v.y, s.x1, s.y1, s.x2, s.y2) <= r + s.w / 2.0 + eps {
                    uf.union(&format!("v{j}"), &format!("s{i}a"));
                }
            }
            for &k in &pads {
                let pad = &p.pads[k];
                let d = match pad.w {
                    Some(w) if pad.oval => {
                        let (s1, s2) = capsule_spine(pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot);
                        seg_seg_dist(v.x, v.y, v.x, v.y, s1.0, s1.1, s2.0, s2.1)
                            - w.min(pad.h.unwrap_or(pad.size)) / 2.0
                    }
                    Some(w) => point_obb_dist(v.x, v.y, pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot),
                    None => (pad.x - v.x).hypot(pad.y - v.y) - pad.size / 2.0,
                };
                if d <= r + eps {
                    uf.union(&format!("p{k}"), &format!("v{j}"));
                }
            }
            for pl in &p.planes {
                if pl.net != *name {
                    continue;
                }
                if !(v.lo <= pl.layer && pl.layer <= v.hi) {
                    continue;
                }
                if plane_contains(pl, p.board_w, p.board_h, v.x, v.y) {
                    uf.union(&format!("v{j}"), &format!("plane:{}", pl.name));
                }
            }
        }
        // pads connected at segments : distance point-to-segment complete
        // (pad crossing = all the layers)
        for &k in &pads {
            let pad = &p.pads[k];
            for (i, sg) in segs.iter().enumerate() {
                if sg.layer != pad.layer && pad.drill.is_none() {
                    continue;
                }
                let (d, thresh) = match pad.w {
                    Some(w) if pad.oval => (seg_capsule_dist(sg.x1, sg.y1, sg.x2, sg.y2, pad.x, pad.y,
                                                            w, pad.h.unwrap_or(pad.size), pad.rot), sg.w / 2.0),
                    Some(w) => (seg_obb_dist(sg.x1, sg.y1, sg.x2, sg.y2, pad.x, pad.y,
                                             w, pad.h.unwrap_or(pad.size), pad.rot), sg.w / 2.0),
                    None => (seg_seg_dist(pad.x, pad.y, pad.x, pad.y, sg.x1, sg.y1, sg.x2, sg.y2),
                             pad.size / 2.0 + sg.w / 2.0),
                };
                if d <= thresh + eps {
                    uf.union(&format!("p{k}"), &format!("s{i}a"));
                }
            }
        }
        let root0 = uf.find(&format!("p{}", pads[0]));
        if pads.iter().any(|&k| uf.find(&format!("p{k}")) != root0) {
            let orphan = pads.iter().find(|&&k| uf.find(&format!("p{k}")) != root0).unwrap();
            let pad = &p.pads[*orphan];
            out.push(Viol::new("net_connectivity", (*name).clone(), pad.x, pad.y, format!("net {} : the pad of {} not is not connected at remains of net", name, pad.ref_)));
        }
    }

    // net_routed : nets attendus no servis by a plan and without segments
    // (un net a un seul pad n'a rien a router)
    let plane_nets: std::collections::HashSet<&str> = p.plane_nets.iter().map(|s| s.as_str()).collect();
    let has_segs: std::collections::HashSet<&str> = p.segs.iter().map(|s| s.net.as_str()).collect();
    let mut pad_count: std::collections::HashMap<&str, usize> = std::collections::HashMap::new();
    for pad in &p.pads {
        if !pad.net.is_empty() {
            *pad_count.entry(pad.net.as_str()).or_default() += 1;
        }
    }
    for name in &p.expected_nets {
        if plane_nets.contains(name.as_str()) {
            continue;
        }
        if pad_count.get(name.as_str()).copied().unwrap_or(0) == 1 {
            continue;  // net a un seul pad : rien a router
        }
        if !has_segs.contains(name.as_str()) {
            out.push(Viol::new("net_routed", (*name).clone(), 0.0, 0.0, format!("net {} attendu by the netlist goal unrouted", name)));
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

// ---------------- plans : plane_outline / plane_overlap / plane_via_clearance ----------------

#[derive(Deserialize)]
struct PlaneFull {
    name: String,
    net: String,
    layer: u8,
    polygon: Option<Vec<(f64, f64)>>,
    region: Option<[f64; 4]>,
    clearance_mm: Option<f64>,
    antipads: Vec<(f64, f64, f64)>,
}

#[derive(Deserialize)]
struct PlanesPayload {
    planes: Vec<PlaneFull>,
    vias: Vec<ViaIn>,
    board_w: f64,
    board_h: f64,
    outline: Option<Vec<(f64, f64)>>,
    base_clearance: f64,
}

fn box_distance(a: [f64; 4], b: [f64; 4]) -> f64 {
    let dx = (a[0] - b[2]).max(b[0] - a[2]).max(0.0);
    let dy = (a[1] - b[3]).max(b[1] - a[3]).max(0.0);
    dx.hypot(dy)
}

fn poly_distance(pa: &[(f64, f64)], pb: &[(f64, f64)]) -> f64 {
    let ea: Vec<((f64, f64), (f64, f64))> =
        pa.iter().enumerate().map(|(i, &p)| (p, pa[(i + 1) % pa.len()])).collect();
    let eb: Vec<((f64, f64), (f64, f64))> =
        pb.iter().enumerate().map(|(i, &p)| (p, pb[(i + 1) % pb.len()])).collect();
    let mut best = f64::MAX;
    for (a1, a2) in &ea {
        for (b1, b2) in &eb {
            let d = seg_seg_dist(a1.0, a1.1, a2.0, a2.1, b1.0, b1.1, b2.0, b2.1);
            if d < best {
                best = d;
            }
        }
    }
    if best == f64::MAX { 0.0 } else { best }
}

fn inside_outline(w: f64, h: f64, outline: &Option<Vec<(f64, f64)>>, x: f64, y: f64) -> bool {
    match outline {
        Some(poly) if poly.len() >= 3 => point_in_poly(x, y, poly),
        _ => x >= 0.0 && x <= w && y >= 0.0 && y <= h,
    }
}

#[pyfunction]
pub fn drc_planes(payload: &str) -> PyResult<String> {
    let p: PlanesPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out: Vec<Viol> = Vec::new();
    let eps = 1e-9;

    // plane_outline : the corners of the region explicit doivent to be in the outline
    let mut boxes: HashMap<String, [f64; 4]> = HashMap::new();
    for pl in &p.planes {
        let b = match (&pl.polygon, &pl.region) {
            (Some(poly), _) => {
                let xs: Vec<f64> = poly.iter().map(|q| q.0).collect();
                let ys: Vec<f64> = poly.iter().map(|q| q.1).collect();
                [xs.iter().cloned().fold(f64::MAX, f64::min), ys.iter().cloned().fold(f64::MAX, f64::min),
                 xs.iter().cloned().fold(f64::MIN, f64::max), ys.iter().cloned().fold(f64::MIN, f64::max)]
            }
            (None, Some(r)) => *r,
            (None, None) => [0.0, 0.0, p.board_w, p.board_h],
        };
        if let Some(poly) = &pl.polygon {
            // polygone : ce sont ses SOMMETS qui doivent etre dans l'outline
            // (les coins de la bbox seraient faux pour un secteur annulaire)
            if !poly.iter().all(|&(cx, cy)| inside_outline(p.board_w, p.board_h, &p.outline, cx, cy)) {
                out.push(Viol::new("plane_outline", pl.net.clone(), 0.0, 0.0, format!("plan {} out of outline of board", pl.name)));
            }
        } else if pl.region.is_some() {
            let corners = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])];
            if !corners.iter().all(|&(cx, cy)| inside_outline(p.board_w, p.board_h, &p.outline, cx, cy)) {
                out.push(Viol::new("plane_outline", pl.net.clone(), 0.0, 0.0, format!("plan {} out of outline of board", pl.name)));
            }
        }
        boxes.insert(pl.name.clone(), b);
    }

    // plane_overlap : same layer, nets different, distance < clearance
    let names: Vec<String> = p.planes.iter().map(|pl| pl.name.clone()).collect();
    for i in 0..names.len() {
        for j in i + 1..names.len() {
            let (pa, pb) = (&p.planes[i], &p.planes[j]);
            if pa.layer != pb.layer || pa.net == pb.net {
                continue;
            }
            let ba = boxes[&names[i]];
            let bb = boxes[&names[j]];
            let c = pa.clearance_mm.unwrap_or(p.base_clearance)
                .max(pb.clearance_mm.unwrap_or(p.base_clearance));
            let bd = box_distance(ba, bb);
            let dist = match (&pa.polygon, &pb.polygon) {
                (Some(x), Some(y)) if bd < c => poly_distance(x, y),
                _ => bd,
            };
            if dist < c - eps {
                out.push(Viol::new("plane_overlap", pb.net.clone(), 0.0, 0.0, format!("plans {} ({}) and {} ({}) itself chevauchent on the layer {} : {:.3} mm < {:.3} mm",
                                      pa.name, pa.net, pb.name, pb.net, pa.layer, dist, c)));
            }
        }
    }

    // plane_via_clearance : via of a other net in a plan -> anti-pad suffisant
    for pl in &p.planes {
        for v in &p.vias {
            if v.net == pl.net {
                continue;
            }
            if !(v.lo <= pl.layer && pl.layer <= v.hi) {
                continue;
            }
            let inside = match &pl.polygon {
                Some(poly) => point_in_poly(v.x, v.y, poly),
                None => match &pl.region {
                    Some([x0, y0, x1, y1]) => *x0 <= v.x && v.x <= *x1 && *y0 <= v.y && v.y <= *y1,
                    None => v.x >= 0.0 && v.x <= p.board_w && v.y >= 0.0 && v.y <= p.board_h,
                },
            };
            if !inside {
                continue;
            }
            let r_via = v.pad / 2.0;
            let covered = pl.antipads.iter().any(|&(ax, ay, ar)| {
                ((v.x - ax).hypot(v.y - ay)) + r_via <= ar + eps
            });
            if !covered {
                out.push(Viol::new("plane_via_clearance", v.net.clone(), v.x, v.y, format!("via of {} in the plan {} ({}) without anti-pad suffisant", v.net, pl.name, pl.net)));
            }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

// ---------------- rules of routing by segment/via + outline + keep-out ----------------

#[derive(Deserialize)]
struct BoardIn {
    w: f64,
    h: f64,
    grid: f64,
    #[serde(default)]
    grid_explicit: Option<f64>,
    thickness: f64,
    outline: Option<Vec<(f64, f64)>>,
    n_layers: usize,
    stackup_h: Option<f64>,
    #[serde(default = "default_t")]
    thickness_t: f64,
}

fn default_t() -> f64 {
    0.035
}

#[derive(Deserialize)]
struct RoutingNet {
    trace_width_mm: f64,
    clearance_mm: f64,
    same_net_clearance_mm: f64,
    via_drill_mm: f64,
    via_pad_mm: f64,
    min_annular_ring_mm: f64,
    max_aspect_ratio: f64,
    amp_w_ext: Option<f64>,
    amp_w_int: Option<f64>,
    current_a: Option<f64>,
    entry_width_mm: Option<f64>,
}

#[derive(Deserialize)]
struct SegIn {
    net: String,
    layer: u8,
    internal: bool,
    x1: f64,
    y1: f64,
    x2: f64,
    y2: f64,
    w: f64,
}

#[derive(Deserialize)]
struct ViaFull {
    net: String,
    x: f64,
    y: f64,
    drill: f64,
    pad: f64,
    #[serde(rename = "type")]
    vtype: String,
    lo: u8,
    hi: u8,
}

#[derive(Deserialize)]
struct PadSimple {
    #[serde(rename = "ref")]
    ref_: String,
    net: String,
    x: f64,
    y: f64,
    size: f64,
    layer: u8,
    w: Option<f64>,
    h: Option<f64>,
    drill: Option<f64>,
    #[serde(default)]
    rot: f64, // rotation of the composant : non multiple of 90° = pads hors grille volontaires
    #[serde(default)]
    oval: bool, // pad ovale = capsule
    #[serde(default)]
    shape: Option<String>, // roundrect/custom -> capsule, rect -> OBB
}

#[derive(Deserialize)]
struct RoutingPayload {
    board: BoardIn,
    clearance: f64,
    nets: HashMap<String, RoutingNet>,
    segs: Vec<SegIn>,
    vias: Vec<ViaFull>,
    pads: Vec<PadSimple>,
    cutouts: Vec<Vec<(f64, f64)>>,
    keep_out: Vec<(f64, f64, f64, f64)>,
    routing_keep_out: Vec<(f64, f64, f64, f64)>,
    npth: Vec<serde_json::Value>,
    voltages: HashMap<String, f64>,
    placement_boxes: Vec<(String, f64, f64, f64, f64)>,
}

fn names_ordered(nets: &HashMap<String, RoutingNet>) -> Vec<String> {
    let mut v: Vec<String> = nets.keys().cloned().collect();
    v.sort();
    v
}

fn dist_point_poly(px: f64, py: f64, poly: &[(f64, f64)]) -> f64 {
    // distance signed at polygon : negative inside
    if point_in_poly(px, py, poly) {
        // distance min at edge (negative)
        let mut best = f64::MAX;
        let n = poly.len();
        for i in 0..n {
            let (x1, y1) = poly[i];
            let (x2, y2) = poly[(i + 1) % n];
            let d = seg_seg_dist(px, py, px, py, x1, y1, x2, y2);
            if d < best {
                best = d;
            }
        }
        -best
    } else {
        let mut best = f64::MAX;
        let n = poly.len();
        for i in 0..n {
            let (x1, y1) = poly[i];
            let (x2, y2) = poly[(i + 1) % n];
            let d = seg_seg_dist(px, py, px, py, x1, y1, x2, y2);
            if d < best {
                best = d;
            }
        }
        best
    }
}

#[pyfunction]
pub fn drc_routing(payload: &str) -> PyResult<String> {
    let p: RoutingPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out: Vec<Viol> = Vec::new();
    let eps = 1e-9;
    let b = &p.board;
    let _ = 0.0;
    let clearance = p.clearance;

    // trace_width_grid : width declared of net = 2N+1 x grille (like the Python :
    // on not teste that the width of input of net, not each segment)
    if b.grid > 0.0 {
        let mut seen = std::collections::HashSet::new();
        for name in &names_ordered(&p.nets) {
            if let Some(w) = p.nets[name].entry_width_mm {
                if !seen.insert(name) {
                    continue;
                }
                let wc = w / b.grid;
                if (wc - wc.round()).abs() > 1e-6 || (wc.round() as i64) % 2 == 0 {
                    out.push(Viol::new("trace_width_grid", name.clone(), 0.0, 0.0, format!("width of trace {:.3} mm doit to be 2N+1 x grille ({:.4} mm)", w, b.grid)));
                    break;
                }
            }
        }
    }
    // pad_grid_alignment
    if b.grid > 0.0 {
        for pad in &p.pads {
            if pad.rot % 90.0 != 0.0 { continue; } // rotation en degrés : pads hors grille volontaires
            for coord in [pad.x, pad.y] {
                if (coord / b.grid - (coord / b.grid).round()).abs() > 1e-6 {
                    { let mut v = Viol::new("pad_grid_alignment", pad.net.clone(), pad.x, pad.y, format!("pad of {} off grid {:.4} mm (coord {:.4} mm)", pad.ref_, b.grid, coord)); v.ref_ = Some(pad.ref_.clone()); out.push(v); }
                    break;
                }
            }
        }
    }
    // PROPOSITION soumise to relecture — pad_size_grid : size of pad = multiple IMPAIR 2N+1 x grille (halo exact)
    // not applies that if the grid a been explicitly placed (grid_explicit)
    let grid_x = b.grid_explicit.unwrap_or(0.0);
    if grid_x > 0.0 {
        for pad in &p.pads {
            if pad.rot % 90.0 != 0.0 { continue; } // rotation en degrés : tailles de pads libres
            let dims: Vec<f64> = match (pad.w, pad.h) {
                (Some(w), Some(h)) => vec![w, h],
                _ => vec![pad.size],
            };
            for d in dims {
                let dc = d / grid_x;
                if (dc - dc.round()).abs() > 1e-6 || (dc.round() as i64) % 2 == 0 {
                    let mut v = Viol::new("pad_size_grid", pad.net.clone(), pad.x, pad.y,
                        format!("pad of {} : size {:.4} mm doit to be 2N+1 x grille ({:.4} mm)", pad.ref_, d, grid_x));
                    v.ref_ = Some(pad.ref_.clone());
                    // no-go : size of pad = 2N+1 x grille (the pad peint floor->ceil is 2N+1 by construction)
                    out.push(v);
                    break;
                }
            }
        }
    }
    // by net : width mini, ampacity, outline, keep-out
    let mut segs_by_net: HashMap<&str, Vec<&SegIn>> = HashMap::new();
    for s in &p.segs {
        segs_by_net.entry(s.net.as_str()).or_default().push(s);
    }
    let mut names: Vec<&String> = p.nets.keys().collect();
    names.sort();
    for name in &names {
        let nr = &p.nets[*name];
        let segs = segs_by_net.get(name.as_str()).cloned().unwrap_or_default();
        for s in &segs {
            // min_trace_width
            if s.w < nr.trace_width_mm - eps {
                out.push(Viol::new("min_trace_width", (*name).clone(), (s.x1 + s.x2) / 2.0, (s.y1 + s.y2) / 2.0, format!("trace of {} : {:.3} mm < {:.3} mm (net class)", name, s.w, nr.trace_width_mm)));
            }
            // trace_ampacity
            let w_req = if s.internal { nr.amp_w_int } else { nr.amp_w_ext };
            if let Some(wr) = w_req {
                if s.w < wr - eps {
                    out.push(Viol::new("trace_ampacity", (*name).clone(), (s.x1 + s.x2) / 2.0, (s.y1 + s.y2) / 2.0, format!("trace of {} : {:.3} mm < {:.3} mm required for {:.3} A (IPC-2221)", name, s.w, wr, nr.current_a.unwrap_or(0.0))));
                }
            }
            // board_outline : the segment doit to be in the outline
            for &(px, py) in &[(s.x1, s.y1), (s.x2, s.y2)] {
                if !inside_outline(b.w, b.h, &b.outline, px, py) {
                    out.push(Viol::new("board_outline", (*name).clone(), px, py, format!("trace of {} out of outline of board in ({:.3},{:.3})", name, px, py)));
                }
            }
            // keep-out of routing
            for &(x0, y0, x1, y1) in &p.routing_keep_out {
                let mx = (s.x1 + s.x2) / 2.0;
                let my = (s.y1 + s.y2) / 2.0;
                if x0 <= mx && mx <= x1 && y0 <= my && my <= y1 {
                    out.push(Viol::new("routing_keep_out", (*name).clone(), mx, my, format!("trace of {} in a zone interdite at routing", name)));
                }
            }
        }
        // same-net spacing
        if nr.same_net_clearance_mm > 0.0 {
            let sc = nr.same_net_clearance_mm;
            for i in 0..segs.len() {
                for j in i + 1..segs.len() {
                    let (a, b) = (segs[i], segs[j]);
                    if a.layer != b.layer {
                        continue;
                    }
                    if (a.x1, a.y1) == (b.x1, b.y1) || (a.x1, a.y1) == (b.x2, b.y2)
                        || (a.x2, a.y2) == (b.x1, b.y1) || (a.x2, a.y2) == (b.x2, b.y2) {
                        continue;
                    }
                    let d = seg_seg_dist(a.x1, a.y1, a.x2, a.y2, b.x1, b.y1, b.x2, b.y2);
                    if d - (a.w + b.w) / 2.0 < sc - eps {
                        out.push(Viol::new("same_net_clearance", (*name).clone(), 0.0, 0.0, format!("same-net spacing on {} : {:.3} mm < {:.3} mm", name, d - (a.w + b.w) / 2.0, sc)));
                    }
                }
            }
        }
    }
    // vias : type, drill, pad, annular ring, aspect ratio, ampacity
    let mut via_cap: HashMap<&str, f64> = HashMap::new();
    for v in &p.vias {
        let nr = &p.nets[&v.net];
        match v.vtype.as_str() {
            "through" | "blind" | "buried" | "micro" => {}
            other => {
                out.push(Viol::new("via_type", v.net.clone(), v.x, v.y, format!("via of {} : type inconnu {}", v.net, other)));
                continue;
            }
        }
        if (v.vtype == "blind" || v.vtype == "buried") && v.lo == 0 && v.hi == (b.n_layers - 1) as u8 {
            out.push(Viol::new("via_type", v.net.clone(), v.x, v.y, format!("via {} of {} couvre all the board (devrait to be through)", v.vtype, v.net)));
        }
        if v.vtype == "micro" && (v.hi - v.lo) > 1 {
            out.push(Viol::new("via_type", v.net.clone(), v.x, v.y, format!("microvia of {} : range > 1 layer", v.net)));
        }
        let ar = (v.pad - v.drill) / 2.0;
        if ar < nr.min_annular_ring_mm - eps {
            out.push(Viol::new("annular_ring", v.net.clone(), v.x, v.y, format!("via of {} : annular ring {:.3} mm < {:.3} mm (IPC-6012)", v.net, ar, nr.min_annular_ring_mm)));
        }
        if v.drill > 0.0 {
            let ratio = b.thickness / v.drill;
            if ratio > nr.max_aspect_ratio + eps {
                out.push(Viol::new("aspect_ratio", v.net.clone(), v.x, v.y, format!("via of {} : aspect ratio {:.1} > {:.1} (thickness {:.3} / drill {:.3})", v.net, ratio, nr.max_aspect_ratio, b.thickness, v.drill)));
            }
        }
        if v.drill < nr.via_drill_mm - eps {
            out.push(Viol::new("min_via_drill", v.net.clone(), v.x, v.y, format!("via of {} : drill {:.3} mm < {:.3} mm", v.net, v.drill, nr.via_drill_mm)));
        }
        if v.pad < nr.via_pad_mm - eps {
            out.push(Viol::new("min_via_pad", v.net.clone(), v.x, v.y, format!("via of {} : pad {:.3} mm < {:.3} mm", v.net, v.pad, nr.via_pad_mm)));
        }
        if let Some(ca) = nr.current_a {
            // capacitance of a via ~ IPC-2221 : on reuses the formule Python passed in table
            *via_cap.entry(v.net.as_str()).or_insert(0.0) += via_current_capacity(v.drill, b.thickness_t, 10.0);
            let _ = ca;
        }
        // board_outline for the vias
        if !inside_outline(b.w, b.h, &b.outline, v.x, v.y) {
            out.push(Viol::new("board_outline", v.net.clone(), v.x, v.y, format!("via of {} out of outline of board", v.net)));
        }
    }
    // via_ampacity (only if the net a at less a via, like the fallback Python :
    // a net without via is couvert by trace_ampacity)
    for name in &names {
        let nr = &p.nets[*name];
        if let Some(ca) = nr.current_a {
            let cap = via_cap.get(name.as_str()).copied().unwrap_or(0.0);
            if cap > 0.0 && cap < ca - eps {
                out.push(Viol::new("via_ampacity", (*name).clone(), 0.0, 0.0, format!("vias of {} : capacitance totale {:.2} A < {:.2} A required", name, cap, ca)));
            }
        }
    }
    // npth_clearance + cutout_clearance
    for (hi, hole) in p.npth.iter().enumerate() {
        let hx = hole.get("x").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let hy = hole.get("y").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let _ = (hx, hy);
        for s in &p.segs {
            let d = npth_signed_dist(hole, (s.x1 + s.x2) / 2.0, (s.y1 + s.y2) / 2.0)
                .min(npth_signed_dist(hole, s.x1, s.y1)).min(npth_signed_dist(hole, s.x2, s.y2));
            let gap = d - s.w / 2.0;
            if gap < clearance - eps {
                out.push(Viol::new("npth_clearance", s.net.clone(), hx, hy, format!("trace of {} to {:.3} mm of hole NPTH #{} < {:.3} mm", s.net, gap, hi + 1, clearance)));
            }
        }
        for (ref_, bx0, by0, bx1, by1) in &p.placement_boxes {
            for &(cx, cy) in &[(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)] {
                let gap = npth_signed_dist(hole, *cx, *cy);
                if gap < clearance - eps {
                    let mut v = Viol::new("npth_clearance", String::new(), *cx, *cy,
                        format!("component {} to {:.3} mm of hole NPTH #{} < {:.3} mm", ref_, gap, hi + 1, clearance));
                    v.ref_ = Some(ref_.clone());
                    out.push(v);
                }
            }
        }
        for v in &p.vias {
            let gap = npth_signed_dist(hole, v.x, v.y) - v.pad / 2.0;
            if gap < clearance - eps {
                out.push(Viol::new("npth_clearance", v.net.clone(), v.x, v.y, format!("via of {} to {:.3} mm of hole NPTH #{} < {:.3} mm", v.net, gap, hi + 1, clearance)));
            }
        }
    }
    for cpoly in &p.cutouts {
        for (ref_, bx0, by0, bx1, by1) in &p.placement_boxes {
            // a seule violation by component and Cutout (pire corner)
            let mut worst: Option<((f64, f64), f64)> = None;
            for (cx, cy) in [(*bx0, *by0), (*bx1, *by0), (*bx1, *by1), (*bx0, *by1)] {
                let gap = dist_point_poly(cx, cy, cpoly);
                if gap < clearance - eps && worst.map(|(_, g)| gap < g).unwrap_or(true) {
                    worst = Some(((cx, cy), gap));
                }
            }
            if let Some(((cx, cy), gap)) = worst {
                let mut v = Viol::new("cutout_clearance", String::new(), cx, cy,
                    format!("component {} to {:.3} mm of the Cutout < {:.3} mm", ref_, gap, clearance));
                v.ref_ = Some(ref_.clone());
                out.push(v);
            }
        }
        for pad in &p.pads {
            let gap = dist_point_poly(pad.x, pad.y, cpoly) - pad.size / 2.0;
            if gap < clearance - eps {
                { let mut v = Viol::new("cutout_clearance", pad.net.clone(), pad.x, pad.y, format!("pad {} to {:.3} mm of the Cutout < {:.3} mm", pad.ref_, gap, clearance)); v.ref_ = Some(pad.ref_.clone()); out.push(v); }
            }
        }
        for s in &p.segs {
            let mx = (s.x1 + s.x2) / 2.0;
            let my = (s.y1 + s.y2) / 2.0;
            let gap = dist_point_poly(mx, my, cpoly) - s.w / 2.0;
            if gap < clearance - eps {
                out.push(Viol::new("cutout_clearance", s.net.clone(), mx, my, format!("trace of {} to {:.3} mm of the Cutout < {:.3} mm", s.net, gap, clearance)));
            }
        }
    }
    // dielectric_withstand between layers (stackup declared)
    if let Some(h) = b.stackup_h {
        let mut net_layers: HashMap<&str, Vec<u8>> = HashMap::new();
        for s in &p.segs {
            net_layers.entry(s.net.as_str()).or_default().push(s.layer);
        }
        let names_v: Vec<&&String> = names.iter().filter(|n| p.voltages.contains_key(n.as_str())).collect();
        for i in 0..names_v.len() {
            for j in i + 1..names_v.len() {
                let (na, nb) = (names_v[i], names_v[j]);
                let la = &net_layers[na.as_str()];
                let lb = &net_layers[nb.as_str()];
                if la.iter().any(|l| lb.contains(l)) {
                    continue;
                }
                let dv = (p.voltages[na.as_str()] - p.voltages[nb.as_str()]).abs();
                let h_req = (dv / 1000.0) / (20.0 / 2.0); // FR4 20 kV/mm, marge x2
                if h < h_req - eps {
                    out.push(Viol::new("dielectric_withstand", (*nb).clone(), 0.0, 0.0, format!("between {} and {} on layers different : prepreg {:.3} mm < {:.3} mm required for {:.0} V", na, nb, h, h_req, dv)));
                }
            }
        }
    }
    // pad (nets different) vs segments : clearance pad-rect <-> trace
    {
        let cell = (p.clearance + 0.5).max(0.5);
        let mut buckets: HashMap<(u8, i64, i64), Vec<usize>> = HashMap::new();
        for (i, sg) in p.segs.iter().enumerate() {
            let (x0, x1) = if sg.x1 < sg.x2 { (sg.x1, sg.x2) } else { (sg.x2, sg.x1) };
            let (y0, y1) = if sg.y1 < sg.y2 { (sg.y1, sg.y2) } else { (sg.y2, sg.y1) };
            let m = sg.w / 2.0 + p.clearance;
            for cx in ((x0 - m) / cell).floor() as i64..=((x1 + m) / cell).ceil() as i64 {
                for cy in ((y0 - m) / cell).floor() as i64..=((y1 + m) / cell).ceil() as i64 {
                    buckets.entry((sg.layer, cx, cy)).or_default().push(i);
                }
            }
        }
        // pad (nets different) vs pad : clearance pad-to-pad (meme layer, or PTH traversant)
        fn pad_pad_gap(a: &PadSimple, b: &PadSimple) -> f64 {
            // pads rect/capsule éventuellement tournés (rotation degré) : OBB / capsule exacts
            match (a.w, b.w) {
                (Some(wa), Some(wb)) => {
                    if is_capsule(a) && is_capsule(b) {
                        // capsule-capsule = distance entre squelettes - rayons
                        let (a1, a2) = capsule_spine(a.x, a.y, wa, a.h.unwrap_or(a.size), a.rot);
                        let (b1, b2) = capsule_spine(b.x, b.y, wb, b.h.unwrap_or(b.size), b.rot);
                        seg_seg_dist(a1.0, a1.1, a2.0, a2.1, b1.0, b1.1, b2.0, b2.1)
                            - wa.min(a.h.unwrap_or(a.size)) / 2.0
                            - wb.min(b.h.unwrap_or(b.size)) / 2.0
                    } else {
                        // capsule vs rect / OBB vs OBB : distance OBB (exact pour rect,
                        // conservateur pour capsule)
                        obb_obb_dist(a.x, a.y, wa, a.h.unwrap_or(a.size), a.rot,
                                     b.x, b.y, wb, b.h.unwrap_or(b.size), b.rot)
                    }
                }
                (Some(wa), None) => {
                    if is_capsule(a) {
                        let (s1, s2) = capsule_spine(a.x, a.y, wa, a.h.unwrap_or(a.size), a.rot);
                        seg_seg_dist(b.x, b.y, b.x, b.y, s1.0, s1.1, s2.0, s2.1)
                            - wa.min(a.h.unwrap_or(a.size)) / 2.0 - b.size / 2.0
                    } else {
                        point_obb_dist(b.x, b.y, a.x, a.y, wa, a.h.unwrap_or(a.size), a.rot)
                            - b.size / 2.0
                    }
                }
                (None, Some(wb)) => pad_pad_gap(b, a),
                (None, None) => (a.x - b.x).hypot(a.y - b.y) - a.size / 2.0 - b.size / 2.0,
            }
        }
        let mut pp_done: std::collections::HashSet<(usize, usize)> = std::collections::HashSet::new();
        for (pi, a) in p.pads.iter().enumerate() {
            if a.net.is_empty() { continue; }
            for (pj, b) in p.pads.iter().enumerate() {
                if pj <= pi || a.net == b.net || a.ref_ == b.ref_ || !pp_done.insert((pi, pj)) { continue; }
                // meme layer, ou l'un des deux est un pad traversant (PTH) ;
                // pads d'un meme composant (ref_) exclus : pas checkés intra-footprint
                if a.layer != b.layer && a.drill.is_none() && b.drill.is_none() { continue; }
                let gap = pad_pad_gap(a, b);
                if gap < p.clearance - 1e-4 {
                    out.push(Viol::new("net_clearance", b.net.clone(), b.x, b.y, format!(
                        "clearance pad-to-pad between {} ({}) and {} ({}) : {:.3} mm < {:.3} mm required",
                        a.ref_, a.net, b.ref_, b.net, gap, p.clearance)));
                }
            }
        }
        let mut pad_done: std::collections::HashSet<(usize, usize)> = std::collections::HashSet::new();
        for (pi, pad) in p.pads.iter().enumerate() {
            if pad.net.is_empty() {
                continue;
            }
            let r = ((p.clearance + pad.size) / cell).ceil() as i64 + 1;
            let cx = (pad.x / cell).floor() as i64;
            let cy = (pad.y / cell).floor() as i64;
            for gx in (cx - r)..=(cx + r) {
                for gy in (cy - r)..=(cy + r) {
                    if let Some(lst) = buckets.get(&(pad.layer, gx, gy)) {
                        for &j in lst {
                            let b = &p.segs[j];
                            if b.net == pad.net || !pad_done.insert((pi, j)) {
                                continue;
                            }
                            let d = match pad.w {
                                Some(w) if is_capsule(pad) => seg_capsule_dist(b.x1, b.y1, b.x2, b.y2,
                                                                        pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot),
                                Some(w) => seg_obb_dist(b.x1, b.y1, b.x2, b.y2,
                                                        pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot),
                                // pad circulaire : distance point-segment - rayon (pas un carré !)
                                None => seg_seg_dist(pad.x, pad.y, pad.x, pad.y, b.x1, b.y1, b.x2, b.y2) - pad.size / 2.0,
                            };
                            let gap = d - b.w / 2.0;
                            if gap < p.clearance - 1e-4 {
                                out.push(Viol::new("net_clearance", pad.net.clone(), pad.x, pad.y, format!(
                                    "clearance between pad of {} and trace of {} : {:.3} mm < {:.3} mm required",
                                    pad.ref_, b.net, gap, p.clearance)));
                            }
                        }
                    }
                }
            }
        }
    }
    // clearance via <-> cuivre de nets différents (le pad du via couvre chaque layer de [lo, hi])
    for (i, v) in p.vias.iter().enumerate() {
        let r = v.pad / 2.0;
        for s in &p.segs {
            if s.net == v.net || !(v.lo <= s.layer && s.layer <= v.hi) {
                continue;
            }
            let gap = seg_seg_dist(v.x, v.y, v.x, v.y, s.x1, s.y1, s.x2, s.y2) - r - s.w / 2.0;
            if gap < p.clearance - 1e-4 {
                out.push(Viol::new("net_clearance", v.net.clone(), v.x, v.y, format!(
                    "clearance between via of {} and trace of {} : {:.3} mm < {:.3} mm required",
                    v.net, s.net, gap, p.clearance)));
            }
        }
        for pad in &p.pads {
            if pad.net.is_empty() || pad.net == v.net {
                continue;
            }
            if !(v.lo <= pad.layer && pad.layer <= v.hi) && pad.drill.is_none() {
                continue;
            }
            let d = match pad.w {
                Some(w) if is_capsule(pad) => {
                    let (s1, s2) = capsule_spine(pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot);
                    seg_seg_dist(v.x, v.y, v.x, v.y, s1.0, s1.1, s2.0, s2.1)
                        - w.min(pad.h.unwrap_or(pad.size)) / 2.0
                }
                Some(w) => point_obb_dist(v.x, v.y, pad.x, pad.y, w, pad.h.unwrap_or(pad.size), pad.rot),
                None => (pad.x - v.x).hypot(pad.y - v.y) - pad.size / 2.0,
            };
            let gap = d - r;
            if gap < p.clearance - 1e-4 {
                out.push(Viol::new("net_clearance", v.net.clone(), v.x, v.y, format!(
                    "clearance between via of {} and pad of {} ({}) : {:.3} mm < {:.3} mm required",
                    v.net, pad.ref_, pad.net, gap, p.clearance)));
            }
            if let Some(hd) = pad.drill {
                let gap_h = (pad.x - v.x).hypot(pad.y - v.y) - v.drill / 2.0 - hd / 2.0;
                if gap_h < p.clearance - 1e-4 {
                    out.push(Viol::new("hole_clearance", v.net.clone(), v.x, v.y, format!(
                        "hole-to-hole clearance between via of {} and pad of {} ({}) : {:.3} mm < {:.3} mm required",
                        v.net, pad.ref_, pad.net, gap_h, p.clearance)));
                }
            }
        }
        for (j, w) in p.vias.iter().enumerate() {
            if j <= i || w.net == v.net || !(v.lo <= w.hi && w.lo <= v.hi) {
                continue;
            }
            let gap = (v.x - w.x).hypot(v.y - w.y) - r - w.pad / 2.0;
            if gap < p.clearance - 1e-4 {
                out.push(Viol::new("net_clearance", v.net.clone(), v.x, v.y, format!(
                    "clearance between via of {} and via of {} : {:.3} mm < {:.3} mm required",
                    v.net, w.net, gap, p.clearance)));
            }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

// capacitance of a via (A) — identique to via_current_capacity_a Python :
// was cylindrique A = pi * drill * t (mil^2), IPC-2221 I = k * dT^0.44 * A^0.725
fn via_current_capacity(drill_mm: f64, t_mm: f64, delta_t_c: f64) -> f64 {
    let d = drill_mm;
    let t = t_mm;
    if d <= 0.0 || t <= 0.0 {
        return 0.0;
    }
    let area_mil2 = std::f64::consts::PI * (d / 0.0254) * (t / 0.0254);
    0.048 * delta_t_c.powf(0.44) * area_mil2.powf(0.725)
}

// ---------------- extensions : npth shapes, component_current, silk_on_pad ----------------

fn npth_signed_dist(hole: &serde_json::Value, px: f64, py: f64) -> f64 {
    let hx = hole.get("x").and_then(|v| v.as_f64()).unwrap_or(0.0);
    let hy = hole.get("y").and_then(|v| v.as_f64()).unwrap_or(0.0);
    let shape = hole.get("shape").cloned().unwrap_or(serde_json::json!({"type":"circle","diameter_mm":0.0}));
    let t = shape.get("type").and_then(|v| v.as_str()).unwrap_or("circle");
    match t {
        "circle" => {
            let r = shape.get("diameter_mm").and_then(|v| v.as_f64()).unwrap_or(0.0) / 2.0;
            ((px - hx).hypot(py - hy)) - r
        }
        "slot" => {
            let w = shape.get("width_mm").and_then(|v| v.as_f64()).unwrap_or(0.0);
            let l = shape.get("length_mm").and_then(|v| v.as_f64()).unwrap_or(0.0);
            let a = shape.get("angle").and_then(|v| v.as_f64()).unwrap_or(0.0).to_radians();
            let dx = a.cos();
            let dy = a.sin();
            let half = ((l - w) / 2.0).max(0.0);
            let d = seg_seg_dist(px, py, px, py, hx - dx * half, hy - dy * half, hx + dx * half, hy + dy * half);
            d - w / 2.0
        }
        _ => {
            // polygon : points relatifs to (x, y)
            if let Some(pts) = shape.get("points").and_then(|v| v.as_array()) {
                let poly: Vec<(f64, f64)> = pts.iter().filter_map(|p| {
                    let a = p.as_array()?;
                    Some((hx + a[0].as_f64()?, hy + a[1].as_f64()?))
                }).collect();
                if poly.len() >= 3 {
                    return dist_point_poly(px, py, &poly);
                }
            }
            f64::MAX
        }
    }
}

fn poly_hits_rect(poly: &[(f64, f64)], rx0: f64, ry0: f64, rx1: f64, ry1: f64) -> bool {
    // intersection polygon/rect : point of poly in the rect, corner of rect in the
    // poly, or edge of poly coupant the rect
    if poly.iter().any(|&(x, y)| x >= rx0 && x <= rx1 && y >= ry0 && y <= ry1) {
        return true;
    }
    let corners = [(rx0, ry0), (rx1, ry0), (rx1, ry1), (rx0, ry1)];
    if corners.iter().any(|&(x, y)| point_in_poly(x, y, poly)) {
        return true;
    }
    let n = poly.len();
    for i in 0..n {
        let (x1, y1) = poly[i];
        let (x2, y2) = poly[(i + 1) % n];
        for &(cx, cy) in &corners {
            if seg_seg_dist(x1, y1, x2, y2, cx, cy, cx, cy) < 1e-12 {
                return true;
            }
        }
        // edge vs edges of rect
        for &(ax, ay, bx, by) in &[(rx0, ry0, rx1, ry0), (rx1, ry0, rx1, ry1), (rx1, ry1, rx0, ry1), (rx0, ry1, rx0, ry0)] {
            if seg_seg_dist(x1, y1, x2, y2, ax, ay, bx, by) < 1e-9 {
                return true;
            }
        }
    }
    false
}

#[derive(Deserialize)]
struct ExtPayload {
    npth: Vec<serde_json::Value>,
    component_current: Vec<(String, f64)>,
    net_current: HashMap<String, f64>,
    silk: Vec<serde_json::Value>,
    pads: Vec<PadExt>,
    placement_pos: HashMap<String, (f64, f64)>,
    clearance: f64,
}

#[derive(Deserialize)]
struct PadExt {
    #[serde(rename = "ref")]
    ref_: String,
    net: String,
    x: f64,
    y: f64,
    size: f64,
    w_mm: Option<f64>,
    h_mm: Option<f64>,
    mask: Option<bool>,
}

#[pyfunction]
pub fn drc_extensions(payload: &str) -> PyResult<String> {
    let p: ExtPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut out: Vec<Viol> = Vec::new();
    let eps = 1e-9;

    // npth_clearance : copper (pads already in pads, traces/vias managed in drc_routing)
    for (hi, hole) in p.npth.iter().enumerate() {
        let hx = hole.get("x").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let hy = hole.get("y").and_then(|v| v.as_f64()).unwrap_or(0.0);
        for pad in &p.pads {
            let gap = npth_signed_dist(hole, pad.x, pad.y) - pad.size / 2.0;
            if gap < p.clearance - eps {
                out.push(Viol::new("npth_clearance", pad.net.clone(), pad.x, pad.y, format!("pad {} to {:.3} mm of hole NPTH #{} in ({:.3}, {:.3}) < {:.3} mm", pad.ref_, gap, hi + 1, hx, hy, p.clearance)));
            }
        }
    }
    // component_current
    for (ref_, limit) in &p.component_current {
        let mut total = 0.0;
        for pad in &p.pads {
            if pad.ref_ == *ref_ {
                total += p.net_current.get(&pad.net).copied().unwrap_or(0.0);
            }
        }
        if total > *limit + eps {
            let (x, y) = p.placement_pos.get(ref_).copied().unwrap_or((0.0, 0.0));
            let mut v = Viol::new("component_current", String::new(), x, y,
                format!("{} : sum of currents {:.3} A > max {:.3} A", ref_, total, limit));
            v.ref_ = Some(ref_.clone());
            out.push(v);
        }
    }
    // silk_on_pad (warning)
    let mut silk_boxes: Vec<(f64, f64, f64, f64, Option<Vec<(f64, f64)>>)> = Vec::new();
    for s in &p.silk {
        let kind = s.get("kind").and_then(|v| v.as_str()).unwrap_or("");
        match kind {
            "text" => {
                let size = s.get("size").and_then(|v| v.as_f64()).unwrap_or(1.0);
                let txt = s.get("text").and_then(|v| v.as_str()).unwrap_or("");
                let x = s.get("x").and_then(|v| v.as_f64()).unwrap_or(0.0);
                let y = s.get("y").and_then(|v| v.as_f64()).unwrap_or(0.0);
                silk_boxes.push((x, y, x + (txt.len().max(1) as f64) * size * 0.6, y + size, None));
            }
            "rect" => {
                silk_boxes.push((
                    s.get("x0").and_then(|v| v.as_f64()).unwrap_or(0.0),
                    s.get("y0").and_then(|v| v.as_f64()).unwrap_or(0.0),
                    s.get("x1").and_then(|v| v.as_f64()).unwrap_or(0.0),
                    s.get("y1").and_then(|v| v.as_f64()).unwrap_or(0.0), None));
            }
            "line" => {
                let w = s.get("width").and_then(|v| v.as_f64()).unwrap_or(0.15) / 2.0;
                let (x0, y0) = (s.get("x0").and_then(|v| v.as_f64()).unwrap_or(0.0), s.get("y0").and_then(|v| v.as_f64()).unwrap_or(0.0));
                let (x1, y1) = (s.get("x1").and_then(|v| v.as_f64()).unwrap_or(0.0), s.get("y1").and_then(|v| v.as_f64()).unwrap_or(0.0));
                silk_boxes.push((x0.min(x1) - w, y0.min(y1) - w, x0.max(x1) + w, y0.max(y1) + w, None));
            }
            "logo" => {
                if let Some(polys) = s.get("polys").and_then(|v| v.as_array()) {
                    for poly in polys {
                        if let Some(pts) = poly.as_array() {
                            let pp: Vec<(f64, f64)> = pts.iter().filter_map(|q| {
                                let a = q.as_array()?;
                                Some((a[0].as_f64()?, a[1].as_f64()?))
                            }).collect();
                            if pp.len() >= 3 {
                                let xs: Vec<f64> = pp.iter().map(|q| q.0).collect();
                                let ys: Vec<f64> = pp.iter().map(|q| q.1).collect();
                                silk_boxes.push((xs.iter().cloned().fold(f64::MAX, f64::min),
                                                 ys.iter().cloned().fold(f64::MAX, f64::min),
                                                 xs.iter().cloned().fold(f64::MIN, f64::max),
                                                 ys.iter().cloned().fold(f64::MIN, f64::max), Some(pp)));
                            }
                        }
                    }
                }
            }
            _ => {}
        }
    }
    for pad in &p.pads {
        if pad.mask == Some(false) {
            continue;
        }
        let hw = pad.w_mm.unwrap_or(pad.size) / 2.0;
        let hh = pad.h_mm.unwrap_or(pad.size) / 2.0;
        for b in &silk_boxes {
            let (bx0, by0, bx1, by1, poly) = (b.0, b.1, b.2, b.3, &b.4);
            if !(bx0 < pad.x + hw && bx1 > pad.x - hw && by0 < pad.y + hh && by1 > pad.y - hh) {
                continue;
            }
            if let Some(pl) = poly {
                if !poly_hits_rect(pl, pad.x - hw, pad.y - hh, pad.x + hw, pad.y + hh) {
                    continue;
                }
            }
            { let mut v = Viol::new("silk_on_pad", pad.net.clone(), pad.x, pad.y, format!("silkscreen recouvre the pad of {}", pad.ref_)); v.severity = "warning".into(); v.ref_ = Some(pad.ref_.clone()); out.push(v); }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

// ---------------- placement & rules various (board_outline components, keep_out,
// annular ring of pads traversants, near, component_clearance, length_match,
// diff_pair, impedance) ----------------

#[derive(Deserialize)]
struct PlacePad {
    #[serde(rename = "ref")]
    ref_: String,
    net: String,
    x: f64,
    y: f64,
    size: f64,
    drill: Option<f64>,
    number: Option<serde_json::Value>,
    #[serde(rename = "type")]
    ptype: Option<String>,
}

#[derive(Deserialize)]
struct LengthGroup {
    name: String,
    tol: f64,
    lengths: Vec<(String, f64)>,
}

#[derive(Deserialize)]
struct DiffPairIn {
    name: String,
    p: String,
    m: String,
    tol: f64,
    lp: f64,
    lm: f64,
    wp: Option<f64>,
    wm: Option<f64>,
}

#[derive(Deserialize)]
struct ImpedanceIn {
    net: String,
    w_required: f64,
    tol_pct: f64,
    w_actual: f64,
}

#[derive(Deserialize)]
struct PlacePayload {
    w: f64,
    h: f64,
    boxes: Vec<(String, f64, f64, f64, f64)>, // ref, x0, y0, x1, y1
    pos: Vec<(String, f64, f64)>,
    outline_ok: Vec<(String, bool)>,
    rots: Vec<(String, f64)>,
    dims: Vec<(String, f64, f64)>, // ref, w, h footprint
    pads: Vec<PlacePad>,
    keep_out: Vec<(f64, f64, f64, f64)>,
    comp_clearance: f64,
    min_ar: f64,
    near: Vec<(String, String, f64)>,
    length_groups: Vec<LengthGroup>,
    diff_pairs: Vec<DiffPairIn>,
    impedance: Vec<ImpedanceIn>,
}

fn obb_corners(x: f64, y: f64, w: f64, h: f64, rot_deg: f64) -> [(f64, f64); 4] {
    let r = (rot_deg % 360.0).to_radians();
    let (c, s) = (r.cos(), r.sin());
    let hw = w / 2.0;
    let hh = h / 2.0;
    [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        .map(|(lx, ly)| (x + lx * c - ly * s, y + lx * s + ly * c))
}

fn obb_overlap(ax: f64, ay: f64, wa: f64, ha: f64, ra: f64,
               bx: f64, by: f64, wb: f64, hb: f64, rb: f64) -> bool {
    let ca = obb_corners(ax, ay, wa, ha, ra);
    let cb = obb_corners(bx, by, wb, hb, rb);
    for base in [ra, rb] {
        let r = (base % 360.0).to_radians();
        for (ux, uy) in [(r.cos(), r.sin()), (-r.sin(), r.cos())] {
            let pa: Vec<f64> = ca.iter().map(|(px, py)| px * ux + py * uy).collect();
            let pb: Vec<f64> = cb.iter().map(|(px, py)| px * ux + py * uy).collect();
            let (amin, amax) = pa.iter().fold((f64::MAX, f64::MIN), |(lo, hi), v| (lo.min(*v), hi.max(*v)));
            let (bmin, bmax) = pb.iter().fold((f64::MAX, f64::MIN), |(lo, hi), v| (lo.min(*v), hi.max(*v)));
            if amax.min(bmax) - amin.max(bmin) <= 0.0 {
                return false;
            }
        }
    }
    true
}

#[pyfunction]
pub fn drc_placement(payload: &str) -> PyResult<String> {
    let p: PlacePayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(format!("payload: {}", e)))?;
    let eps = 1e-9;
    let mut out: Vec<Viol> = Vec::new();
    let pos: HashMap<&str, (f64, f64)> = p.pos.iter().map(|(r, x, y)| (r.as_str(), (*x, *y))).collect();
    let ok: HashMap<&str, bool> = p.outline_ok.iter().map(|(r, b)| (r.as_str(), *b)).collect();
    let rots: HashMap<&str, f64> = p.rots.iter().map(|(r, v)| (r.as_str(), *v)).collect();
    let dims: HashMap<&str, (f64, f64)> = p.dims.iter().map(|(r, w, h)| (r.as_str(), (*w, *h))).collect();

    // outline of board for components (except on_edge / all pads dedans)
    for (ref_, x0, y0, x1, y1) in &p.boxes {
        if !ok.get(ref_.as_str()).copied().unwrap_or(true) {
            let (px, py) = pos.get(ref_.as_str()).copied().unwrap_or((*x0, *y0));
            let mut v = Viol::new("board_outline", String::new(), px, py,
                format!("{} out of outline of board ({:.1}x{:.1} mm)", ref_, p.w, p.h));
            v.type_ = Some("bounds".into());
            v.ref_ = Some(ref_.clone());
            out.push(v);
        }
        // zones interdites (components)
        for &(zx0, zy0, zx1, zy1) in &p.keep_out {
            if box_distance([*x0, *y0, *x1, *y1], [zx0, zy0, zx1, zy1]) == 0.0 {
                let mut v = Viol::new("keep_out", String::new(), *x0, *y0,
                    format!("{} recouvre a zone interdite [{:.3},{:.3} .. {:.3},{:.3}]", ref_, zx0, zy0, zx1, zy1));
                v.ref_ = Some(ref_.clone());
                out.push(v);
            }
        }
    }

    // annular ring of pads traversants (IPC-6012) — les NPTH n'ont pas de cuivre
    for pad in &p.pads {
        if pad.ptype.as_deref() == Some("np_thru_hole") {
            continue;
        }
        if let Some(drill) = pad.drill {
            let ar = (pad.size - drill) / 2.0;
            if ar < p.min_ar - eps {
                let num = pad.number.as_ref().map(|n| n.to_string()).unwrap_or_default();
                let mut v = Viol::new("annular_ring", String::new(), pad.x, pad.y,
                    format!("pad {} of {} : annular ring {:.3} mm < {:.3} mm (IPC-6012)", num, pad.ref_, ar, p.min_ar));
                v.ref_ = Some(pad.ref_.clone());
                out.push(v);
            }
        }
    }

    // rules `near` : distance max between deux components
    for (ra, rb, max_mm) in &p.near {
        if let (Some(&(xa, ya)), Some(&(xb, yb))) = (pos.get(ra.as_str()), pos.get(rb.as_str())) {
            let d = (xa - xb).hypot(ya - yb);
            if d > *max_mm + eps {
                let mut v = Viol::new("max_component_distance", String::new(), xb, yb,
                    format!("near: {} and {} to {:.3} mm > {:.3} mm max", ra, rb, d, max_mm));
                v.type_ = Some("distance".into());
                v.ref_ = Some(rb.clone());
                out.push(v);
            }
        }
    }

    // clearance between components (distance exacte AABB if rotations multiples of 90°,
    // otherwise SAT on OBB like the fallback Python : overlap -> 0, gap < clearance -> clearance/2)
    let boxes = &p.boxes;
    for i in 0..boxes.len() {
        for j in (i + 1)..boxes.len() {
            let (ra, ax0, ay0, ax1, ay1) = &boxes[i];
            let (rb, bx0, by0, bx1, by1) = &boxes[j];
            let dist = {
                let na = rots.get(ra.as_str()).copied().unwrap_or(0.0) % 90.0;
                let nb = rots.get(rb.as_str()).copied().unwrap_or(0.0) % 90.0;
                if na == 0.0 && nb == 0.0 {
                    box_distance([*ax0, *ay0, *ax1, *ay1], [*bx0, *by0, *bx1, *by1])
                } else {
                    let (wa, ha) = dims.get(ra.as_str()).copied().unwrap_or((2.0, 2.0));
                    let (wb, hb) = dims.get(rb.as_str()).copied().unwrap_or((2.0, 2.0));
                    let (xa, ya) = pos.get(ra.as_str()).copied().unwrap_or((*ax0, *ay0));
                    let (xb, yb) = pos.get(rb.as_str()).copied().unwrap_or((*bx0, *by0));
                    let rota = rots.get(ra.as_str()).copied().unwrap_or(0.0);
                    let rotb = rots.get(rb.as_str()).copied().unwrap_or(0.0);
                    if obb_overlap(xa, ya, wa, ha, rota, xb, yb, wb, hb, rotb) {
                        0.0
                    } else if obb_overlap(xa, ya, wa + 2.0 * p.comp_clearance, ha + 2.0 * p.comp_clearance, rota,
                                          xb, yb, wb + 2.0 * p.comp_clearance, hb + 2.0 * p.comp_clearance, rotb) {
                        p.comp_clearance / 2.0
                    } else {
                        p.comp_clearance
                    }
                }
            };
            if dist < p.comp_clearance - eps {
                let (xb, yb) = pos.get(rb.as_str()).copied().unwrap_or((*bx0, *by0));
                let msg = if dist == 0.0 {
                    format!("overlap of {} and {}", ra, rb)
                } else {
                    format!("clearance {:.3} mm < {:.3} mm between {} and {}", dist, p.comp_clearance, ra, rb)
                };
                let mut v = Viol::new("component_clearance", String::new(), xb, yb, msg);
                v.type_ = Some(if dist == 0.0 { "overlap".into() } else { "clearance".into() });
                v.ref_ = Some(rb.clone());
                out.push(v);
            }
        }
    }

    // length matching
    for g in &p.length_groups {
        let lengths: Vec<&(String, f64)> = g.lengths.iter().filter(|(_, l)| *l > 0.0).collect();
        if lengths.len() >= 2 {
            let lo = lengths.iter().map(|(_, l)| *l).fold(f64::MAX, f64::min);
            let hi = lengths.iter().map(|(_, l)| *l).fold(f64::MIN, f64::max);
            if hi - lo > g.tol + eps {
                let shortest = lengths.iter().min_by(|a, b| a.1.partial_cmp(&b.1).unwrap()).unwrap();
                out.push(Viol::new("length_match", shortest.0.clone(), 0.0, 0.0,
                    format!("group {} : gap {:.3} mm > {:.3} mm between {} ({:.3} mm) and the longest ({:.3} mm)",
                            g.name, hi - lo, g.tol, shortest.0, lo, hi)));
            }
        }
    }

    // differential pairs
    for dp in &p.diff_pairs {
        if dp.lp > 0.0 && dp.lm > 0.0 && (dp.lp - dp.lm).abs() > dp.tol + eps {
            out.push(Viol::new("diff_pair_skew", dp.p.clone(), 0.0, 0.0,
                format!("pair {} : skew {:.3} mm > {:.3} mm between {} ({:.3}) and {} ({:.3})",
                        dp.name, (dp.lp - dp.lm).abs(), dp.tol, dp.p, dp.lp, dp.m, dp.lm)));
        }
        if let (Some(wp), Some(wm)) = (dp.wp, dp.wm) {
            if (wp - wm).abs() > eps {
                out.push(Viol::new("diff_pair_width", dp.p.clone(), 0.0, 0.0,
                    format!("pair {} : widths different {}={:.3} mm, {}={:.3} mm", dp.name, dp.p, wp, dp.m, wm)));
            }
        }
    }

    // impedance checked
    for im in &p.impedance {
        if (im.w_actual - im.w_required).abs() / im.w_required * 100.0 > im.tol_pct + eps {
            out.push(Viol::new("impedance_mismatch", im.net.clone(), 0.0, 0.0,
                format!("{} : width {:.3} mm out cible {:.3} mm (> {:.3} %)", im.net, im.w_actual, im.w_required, im.tol_pct)));
        }
    }

    Ok(serde_json::to_string(&out).unwrap())
}
