// DRC géométrique en Rust : net_clearance / voltage_clearance avec index spatial
// (hash de grille), identique sémantiquement à la version Python de drc.py.
// Les tables de tension (IPC-2221) restent en Python : passées dans le payload.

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
    // tables tension (limit_v, mm) inspirées d'IPC-2221, calculées côté Python
    voltage_table_air: Vec<(f64, f64)>,
    voltage_table_internal: Vec<(f64, f64)>,
    // règles custom clearance : (pattern_a|"*", pattern_b|"*", value)
    custom_clearances: Vec<(String, String, f64)>,
}

/// glob minimal façon fnmatch : '*' = toute suite, '?' = un caractère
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

    // ---- net_clearance / voltage_clearance avec index spatial ----
    let maxw = p.segs.iter().map(|s| s.w).fold(0.2f64, f64::max);
    let cell = (p.base_clearance + maxw).max(0.5);
    // bucket: (layer, cx, cy) -> indices de segments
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
        // on balaie toutes les cellules couvertes par le bbox du segment (pas
        // seulement son premier point) + 1 cellule de marge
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
                            out.push(Viol {
                                rule: rule.to_string(),
                                net: b.net.clone(),
                                x: mx,
                                y: my,
                                message: format!(
                                    "clearance entre {} ({} V) et {} ({} V) : {:.3} mm < {:.3} mm requis",
                                    a.net, na.voltage.map(|v| v.to_string()).unwrap_or("None".into()),
                                    b.net, nb.voltage.map(|v| v.to_string()).unwrap_or("None".into()),
                                    gap, seg_clearance),
                            });
                        }
                    }
                }
            }
        }
    }

    Ok(serde_json::to_string(&out).unwrap())
}

// ---------------- connectivité (union-find) + net_routed ----------------

#[derive(Deserialize)]
struct PadIn {
    ref_: String,
    net: String,
    x: f64,
    y: f64,
    size: f64,
    layer: u8,
    drill: Option<f64>,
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
    region: Option<[f64; 4]>, // x0,y0,x1,y1 (None = carte entière)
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
    let mut inside = false;
    let n = poly.len();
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

    // pads par net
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
        // plans du net connectent les pads (même couche, dans la région)
        for pl in &p.planes {
            if pl.net != *name {
                continue;
            }
            let pnode = format!("plane:{}", pl.name);
            for &k in &pads {
                let pad = &p.pads[k];
                if pad.layer == pl.layer && plane_contains(pl, p.board_w, p.board_h, pad.x, pad.y) {
                    uf.union(&format!("p{k}"), &pnode);
                }
            }
        }
        let segs = segs_by_net.get(name.as_str()).cloned().unwrap_or_default();
        // endpoints des segments
        let mut endpoints: Vec<(String, f64, f64, u8, f64)> = Vec::new();
        for (i, s) in segs.iter().enumerate() {
            let w = s.w;
            endpoints.push((format!("s{i}a"), s.x1, s.y1, s.layer, w / 2.0));
            endpoints.push((format!("s{i}b"), s.x2, s.y2, s.layer, w / 2.0));
            uf.union(&format!("s{i}a"), &format!("s{i}b"));
        }
        // segments qui se touchent (même couche)
        for i in 0..endpoints.len() {
            for j in i + 1..endpoints.len() {
                let (na, ax, ay, la, ha) = &endpoints[i];
                let (nb, bx, by, lb, hb) = &endpoints[j];
                if la != lb {
                    continue;
                }
                if ((ax - bx).hypot(ay - by)) <= ha + hb + eps {
                    uf.union(na, nb);
                }
            }
        }
        // vias du net
        for (j, v) in p.vias.iter().enumerate() {
            if v.net != *name {
                continue;
            }
            let r = v.pad / 2.0;
            for (node, ex, ey, _l, hw) in &endpoints {
                if ((ex - v.x).hypot(ey - v.y)) <= r + hw + eps {
                    uf.union(&format!("v{j}"), node);
                }
            }
            for &k in &pads {
                let pad = &p.pads[k];
                if ((pad.x - v.x).hypot(pad.y - v.y)) <= pad.size / 2.0 + r + eps {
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
        // pads connectés aux segments de leur couche
        for &k in &pads {
            let pad = &p.pads[k];
            for (node, ex, ey, l, hw) in &endpoints {
                if *l != pad.layer {
                    continue;
                }
                if ((ex - pad.x).hypot(ey - pad.y)) <= pad.size / 2.0 + hw + eps {
                    uf.union(&format!("p{k}"), node);
                }
            }
        }
        let root0 = uf.find(&format!("p{}", pads[0]));
        if pads.iter().any(|&k| uf.find(&format!("p{k}")) != root0) {
            let orphan = pads.iter().find(|&&k| uf.find(&format!("p{k}")) != root0).unwrap();
            let pad = &p.pads[*orphan];
            out.push(Viol {
                rule: "net_connectivity".to_string(),
                net: name.clone(),
                x: pad.x,
                y: pad.y,
                message: format!("net {} : le pad de {} n'est pas relié au reste du net", name, pad.ref_),
            });
        }
    }

    // net_routed : nets attendus non servis par un plan et sans segments
    let plane_nets: std::collections::HashSet<&str> = p.plane_nets.iter().map(|s| s.as_str()).collect();
    let has_segs: std::collections::HashSet<&str> = p.segs.iter().map(|s| s.net.as_str()).collect();
    for name in &p.expected_nets {
        if plane_nets.contains(name.as_str()) {
            continue;
        }
        if !has_segs.contains(name.as_str()) {
            out.push(Viol {
                rule: "net_routed".to_string(),
                net: name.clone(),
                x: 0.0,
                y: 0.0,
                message: format!("net {} attendu par la netlist mais non routé", name),
            });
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

    // plane_outline : les coins de la région explicite doivent être dans le contour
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
        if pl.region.is_some() || pl.polygon.is_some() {
            let corners = [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])];
            if !corners.iter().all(|&(cx, cy)| inside_outline(p.board_w, p.board_h, &p.outline, cx, cy)) {
                out.push(Viol {
                    rule: "plane_outline".to_string(),
                    net: pl.net.clone(),
                    x: 0.0, y: 0.0,
                    message: format!("plan {} hors du contour de carte", pl.name),
                });
            }
        }
        boxes.insert(pl.name.clone(), b);
    }

    // plane_overlap : même couche, nets différents, distance < clearance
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
                out.push(Viol {
                    rule: "plane_overlap".to_string(),
                    net: pb.net.clone(),
                    x: 0.0, y: 0.0,
                    message: format!("plans {} ({}) et {} ({}) se chevauchent sur la couche {} : {:.3} mm < {:.3} mm",
                                      pa.name, pa.net, pb.name, pb.net, pa.layer, dist, c),
                });
            }
        }
    }

    // plane_via_clearance : via d'un autre net dans un plan -> anti-pad suffisant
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
                out.push(Viol {
                    rule: "plane_via_clearance".to_string(),
                    net: v.net.clone(),
                    x: v.x, y: v.y,
                    message: format!("via de {} dans le plan {} ({}) sans anti-pad suffisant", v.net, pl.name, pl.net),
                });
            }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}
