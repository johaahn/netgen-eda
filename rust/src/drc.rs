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
