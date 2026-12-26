use pyo3::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::BinaryHeap;

#[derive(Deserialize)]
struct Payload {
    width: f64, height: f64, grid: f64, clearance: f64,
    boxes: Vec<(f64, f64, f64, f64)>,          // composants + keepout (2 couches)
    layer_boxes: Vec<(f64, f64, f64, f64, u8)>, // plans (couche propre)
    segs: Vec<(f64, f64, f64, f64, u8, f64)>,    // x1,y1,x2,y2,layer(0/1),width
    start: (f64, f64), goal: (f64, f64), start_layer: u8,
    pad_pts: Vec<(f64, f64, f64, u8)>,         // x,y,pad_radius,layer (à débloquer)
    circles: Vec<(f64, f64, f64, u32)>,          // x,y,rayon,masque de couches (vias autres nets)
    soft_segs: Vec<(f64, f64, f64, f64, u8, f64, f64)>, // x1,y1,x2,y2,layer,width,penalty (PathFinder)
    history: Vec<(f64, f64, u8, f64)>,          // x,y,layer,cost supp. (congestion accumulee)
    via_cost: f64, allow_via: bool, max_expansions: usize,
    #[serde(default = "default_nl")] n_layers: usize,
    #[serde(default)] layer_names: Vec<String>,
    #[serde(default = "default_budget")] time_budget_ms: u64,
}
fn default_budget() -> u64 { 2000 }
fn default_nl() -> usize { 2 }

#[derive(Serialize)]
struct Out { segments: Vec<Seg>, vias: Vec<Via> }
fn lname(p: &Payload, l: u8) -> String {
    p.layer_names.get(l as usize).cloned().unwrap_or(if l == 0 { "top".into() } else { "bottom".into() })
}
#[derive(Serialize, Clone)]
struct Seg { from: [f64; 2], to: [f64; 2], layer: String, width_mm: f64 }
#[derive(Serialize)]
struct Via { x: f64, y: f64, from_layer: String, to_layer: String }

struct Node { f: f64, g: f64, x: i64, y: i64, l: u8 }
impl PartialEq for Node { fn eq(&self, o: &Self) -> bool { self.f.to_bits() == o.f.to_bits() } }
impl Eq for Node {}
impl PartialOrd for Node { fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> { Some(self.cmp(o)) } }
impl Ord for Node { fn cmp(&self, o: &Self) -> std::cmp::Ordering { o.f.to_bits().cmp(&self.f.to_bits()) } }

#[pyfunction]
fn astar_route(payload: &str) -> PyResult<String> {
    let p: Payload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nx = (p.width / p.grid).round() as i64 + 1;
    let ny = (p.height / p.grid).round() as i64 + 1;
    let nl = p.n_layers.max(1);
    let mut blocked = vec![vec![false; nl]; (nx * ny) as usize];
    let mut pen = vec![vec![0.0f64; nl]; (nx * ny) as usize]; // penalites douces (congestion)
    let idx = |x: i64, y: i64| (x * ny + y) as usize;
    // boîtes (composants/keepout) : élargie du clearance
    for &(x0, y0, x1, y1) in &p.boxes {
        let ix0 = ((x0 - p.clearance) / p.grid).floor().max(0.0) as i64;
        let ix1 = ((x1 + p.clearance) / p.grid).ceil().min((nx - 1) as f64) as i64;
        let iy0 = ((y0 - p.clearance) / p.grid).floor().max(0.0) as i64;
        let iy1 = ((y1 + p.clearance) / p.grid).ceil().min((ny - 1) as f64) as i64;
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            for l in 0..nl { blocked[idx(x, y)][l] = true; }
        }}
    }
    for &(x0, y0, x1, y1, l) in &p.layer_boxes {
        let ix0 = ((x0 - p.clearance) / p.grid).floor().max(0.0) as i64;
        let ix1 = ((x1 + p.clearance) / p.grid).ceil().min((nx - 1) as f64) as i64;
        let iy0 = ((y0 - p.clearance) / p.grid).floor().max(0.0) as i64;
        let iy1 = ((y1 + p.clearance) / p.grid).ceil().min((ny - 1) as f64) as i64;
        for x in ix0..=ix1 { for y in iy0..=iy1 { blocked[idx(x, y)][l as usize] = true; } }
    }
    // segments des autres nets : marquage le long du tracé
    for &(x1, y1, x2, y2, l, w) in &p.segs {
        let r = w / 2.0 + p.clearance;
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        for s in 0..=steps {
            let t = s as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ix0 = ((cx - r) / p.grid).floor().max(0.0) as i64;
            let ix1 = ((cx + r) / p.grid).ceil().min((nx - 1) as f64) as i64;
            let iy0 = ((cy - r) / p.grid).floor().max(0.0) as i64;
            let iy1 = ((cy + r) / p.grid).ceil().min((ny - 1) as f64) as i64;
            for x in ix0..=ix1 { for y in iy0..=iy1 {
                let px = x as f64 * p.grid; let py = y as f64 * p.grid;
                if (px - cx).hypot(py - cy) <= r + p.grid / 2.0 {
                    blocked[idx(x, y)][l as usize] = true;
                }
            }}
        }
    }
    for &(cx, cy, r, mask) in &p.circles {
        let ix0 = ((cx - r) / p.grid).floor().max(0.0) as i64;
        let ix1 = ((cx + r) / p.grid).ceil().min((nx - 1) as f64) as i64;
        let iy0 = ((cy - r) / p.grid).floor().max(0.0) as i64;
        let iy1 = ((cy + r) / p.grid).ceil().min((ny - 1) as f64) as i64;
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            let px = x as f64 * p.grid; let py = y as f64 * p.grid;
            if (px - cx).hypot(py - cy) <= r + p.grid / 2.0 {
                for l in 0..nl { if mask & (1u32 << l) != 0 { blocked[idx(x, y)][l] = true; } }
            }
        }}
    }
    // segments "souples" (PathFinder) : pénalité au lieu de blocage dur
    for &(x1, y1, x2, y2, l, w, pen0) in &p.soft_segs {
        let r = w / 2.0 + p.clearance;
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        for s in 0..=steps {
            let t = s as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ix0 = ((cx - r) / p.grid).floor().max(0.0) as i64;
            let ix1 = ((cx + r) / p.grid).ceil().min((nx - 1) as f64) as i64;
            let iy0 = ((cy - r) / p.grid).floor().max(0.0) as i64;
            let iy1 = ((cy + r) / p.grid).ceil().min((ny - 1) as f64) as i64;
            for x in ix0..=ix1 { for y in iy0..=iy1 {
                let px = x as f64 * p.grid; let py = y as f64 * p.grid;
                if (px - cx).hypot(py - cy) <= r + p.grid / 2.0 {
                    pen[idx(x, y)][l as usize] += pen0;
                }
            }}
        }
    }
    // historique de congestion : coût supplémentaire par cellule
    for &(hx, hy, l, c) in &p.history {
        let (cx, cy) = (((hx / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
                        ((hy / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64);
        pen[idx(cx, cy)][l as usize] += c;
    }
    let cell = |x: f64, y: f64| -> (i64, i64) {
        (((x / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
         ((y / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64)
    };
    let (sx, sy) = cell(p.start.0, p.start.1);
    let (gx, gy) = cell(p.goal.0, p.goal.1);
    for l in 0..nl { blocked[idx(sx, sy)][l] = false; blocked[idx(gx, gy)][l] = false; }
    for &(px, py, pr, pl) in &p.pad_pts {
        let (cx, cy) = cell(px, py);
        let r_cells = (pr / p.grid).ceil() as i64 + 1;
        for x in (cx - r_cells).max(0)..=(cx + r_cells).min(nx - 1) {
            for y in (cy - r_cells).max(0)..=(cy + r_cells).min(ny - 1) {
                if ((x as f64 * p.grid - px).hypot(y as f64 * p.grid - py)) <= pr {
                    blocked[idx(x, y)][pl as usize] = false;
                }
            }
        }
    }
    let h = |x: i64, y: i64| ((gx - x) as f64 * p.grid).hypot((gy - y) as f64 * p.grid);
    let mut gscore = std::collections::HashMap::<(i64, i64, u8), f64>::new();
    let mut came: std::collections::HashMap<(i64, i64, u8), (i64, i64, u8)> = std::collections::HashMap::new();
    let mut heap = BinaryHeap::new();
    let s = (sx, sy, p.start_layer);
    gscore.insert(s, 0.0);
    heap.push(Node { f: h(sx, sy), g: 0.0, x: sx, y: sy, l: p.start_layer });
    let dirs: [(i64, i64, f64); 8] = [(1,0,1.0),(-1,0,1.0),(0,1,1.0),(0,-1,1.0),
        (1,1,std::f64::consts::SQRT_2),(-1,1,std::f64::consts::SQRT_2),(1,-1,std::f64::consts::SQRT_2),(-1,-1,std::f64::consts::SQRT_2)];
    let mut expansions = 0usize;
    let t0 = std::time::Instant::now();
    let goal_node = loop {
        match heap.pop() {
            None => return Ok("null".to_string()),
            Some(n) => {
                if (n.x, n.y) == (gx, gy) { break (n.x, n.y, n.l); }
                let key = (n.x, n.y, n.l);
                if n.g > *gscore.get(&key).unwrap_or(&f64::INFINITY) { continue; }
                expansions += 1;
                if expansions > p.max_expansions { return Ok("null".to_string()); }
                if expansions % 4096 == 0 && t0.elapsed().as_millis() as u64 > p.time_budget_ms {
                    return Ok("null".to_string()); // timeout : abandon propre
                }
                for &(dx, dy, cost) in &dirs {
                    let (jx, jy) = (n.x + dx, n.y + dy);
                    if jx < 0 || jy < 0 || jx >= nx || jy >= ny { continue; }
                    if blocked[idx(jx, jy)][n.l as usize] { continue; }
                    if dx != 0 && dy != 0 && (blocked[idx(n.x + dx, n.y)][n.l as usize] || blocked[idx(n.x, n.y + dy)][n.l as usize]) { continue; }
                    let ng = n.g + cost * p.grid * (1.0 + pen[idx(jx, jy)][n.l as usize]);
                    let k2 = (jx, jy, n.l);
                    if ng < *gscore.get(&k2).unwrap_or(&f64::INFINITY) {
                        gscore.insert(k2, ng);
                        came.insert(k2, key);
                        heap.push(Node { f: ng + h(jx, jy), g: ng, x: jx, y: jy, l: n.l });
                    }
                }
                if p.allow_via {
                    for ol in 0..nl as u8 {
                        if ol == n.l { continue; }
                        if blocked[idx(n.x, n.y)][ol as usize] { continue; }
                        let span = (ol as i64 - n.l as i64).abs() as f64;
                        let ng = n.g + p.via_cost * span;
                        let k2 = (n.x, n.y, ol);
                        if ng < *gscore.get(&k2).unwrap_or(&f64::INFINITY) {
                            gscore.insert(k2, ng);
                            came.insert(k2, key);
                            heap.push(Node { f: ng + h(n.x, n.y), g: ng, x: n.x, y: n.y, l: ol });
                        }
                    }
                }
            }
        }
    };
    // reconstruction
    let mut path: Vec<(i64, i64, u8)> = vec![goal_node];
    let mut cur = goal_node;
    while let Some(&prev) = came.get(&cur) { path.push(prev); cur = prev; }
    path.reverse();
    let mut segments = Vec::new();
    let mut vias = Vec::new();
    let mut i = 0usize;
    while i + 1 < path.len() {
        let mut j = i;
        while j + 1 < path.len() && path[j + 1].2 == path[i].2 { j += 1; }
        let layer = lname(&p, path[i].2);
        // simplifie colinéaire
        let pts: Vec<(f64, f64)> = (i..=j).map(|k| (path[k].0 as f64 * p.grid, path[k].1 as f64 * p.grid)).collect();
        let mut simp = vec![pts[0]];
        for k in 1..pts.len() - 1 {
            let (ax, ay) = *simp.last().unwrap();
            let (bx, by) = pts[k];
            let (cx, cy) = pts[k + 1];
            if ((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)).abs() > 1e-9 { simp.push(pts[k]); }
        }
        simp.push(*pts.last().unwrap());
        for k in 0..simp.len() - 1 {
            segments.push(Seg { from: [simp[k].0, simp[k].1], to: [simp[k + 1].0, simp[k + 1].1], layer: layer.clone(), width_mm: 0.2 });
        }
        if j + 1 < path.len() && path[j + 1].2 != path[i].2 {
            vias.push(Via { x: path[j].0 as f64 * p.grid, y: path[j].1 as f64 * p.grid,
                           from_layer: lname(&p, path[j].2), to_layer: lname(&p, path[j + 1].2) });
        }
        i = if j + 1 < path.len() && path[j + 1].2 != path[i].2 { j + 1 } else { j };
        if i <= j { i = j + 1; }
    }
    Ok(serde_json::to_string(&Out { segments, vias }).unwrap())
}

#[pymodule]
fn netgen_rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(astar_route, m)?)?;
    m.add_function(wrap_pyfunction!(auto_place, m)?)?;
    Ok(())
}

#[derive(Deserialize)]
struct PlacePayload {
    width: f64, height: f64, grid: f64, clearance: f64,
    refs: Vec<String>,
    fixed: Vec<String>,
    sizes: Vec<(f64, f64)>,                 // w,h par ref (même ordre que refs)
    neighbors: Vec<Vec<usize>>,             // indices de refs voisins
    init: Vec<(f64, f64)>,                 // position initiale par ref
    iterations: usize,
}

#[derive(Serialize)]
struct PlaceOut { pos: Vec<(f64, f64)> }

#[pyfunction]
fn auto_place(payload: &str) -> PyResult<String> {
    let p: PlacePayload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let n = p.refs.len();
    let fixed: std::collections::HashSet<usize> = p.refs.iter().enumerate()
        .filter(|(_, r)| p.fixed.contains(r)).map(|(i, _)| i).collect();
    let mut pos: Vec<(f64, f64)> = p.init.clone();
    let clamp = |i: usize, x: f64, y: f64| {
        let (w, h) = p.sizes[i];
        (x.clamp(w / 2.0, p.width - w / 2.0), y.clamp(h / 2.0, p.height - h / 2.0))
    };
    // force-directed
    for it in 0..p.iterations {
        let temp = (1.0 - it as f64 / p.iterations as f64).max(0.05);
        let mut moved = false;
        for i in 0..n {
            if fixed.contains(&i) { continue; }
            let (x, y) = pos[i];
            let (mut fx, mut fy) = (0.0, 0.0);
            let nb = &p.neighbors[i];
            if !nb.is_empty() {
                let nx = nb.iter().map(|&j| pos[j].0).sum::<f64>() / nb.len() as f64;
                let ny = nb.iter().map(|&j| pos[j].1).sum::<f64>() / nb.len() as f64;
                fx += (nx - x) * 0.15;
                fy += (ny - y) * 0.15;
            }
            for j in 0..n {
                if j == i { continue; }
                let (ox, oy) = pos[j];
                let dx = x - ox; let dy = y - oy;
                let dist = dx.hypot(dy);
                let (wa, ha) = p.sizes[i];
                let (wb, hb) = p.sizes[j];
                let min_dist = (wa.hypot(ha) + wb.hypot(hb)) / 2.0 + p.clearance;
                if dist < min_dist {
                    let (dx, dy, dist) = if dist < 1e-9 { (p.grid, 0.0, p.grid) } else { (dx, dy, dist) };
                    let push = (min_dist - dist) * 1.5;
                    fx += dx / dist * push;
                    fy += dy / dist * push;
                }
            }
            let (nx, ny) = clamp(i, x + fx * temp * p.grid * 2.0, y + fy * temp * p.grid * 2.0);
            let nx = (nx / p.grid).round() * p.grid;
            let ny = (ny / p.grid).round() * p.grid;
            if (nx, ny) != pos[i] { pos[i] = (nx, ny); moved = true; }
        }
        if !moved && it > p.iterations / 2 { break; }
    }
    // séparation déterministe (toutes paires par itération)
    for _ in 0..300 {
        let mut delta = vec![(0.0, 0.0); n];
        let mut conflicts = 0usize;
        for i in 0..n {
            for j in (i + 1)..n {
                if fixed.contains(&i) && fixed.contains(&j) { continue; }
                let (xa, ya) = pos[i];
                let (xb, yb) = pos[j];
                let (wa, ha) = p.sizes[i];
                let (wb, hb) = p.sizes[j];
                let dx = (xa - wa / 2.0 - (xb + wb / 2.0)).max(xb - wb / 2.0 - (xa + wa / 2.0)).max(0.0);
                let dy = (ya - ha / 2.0 - (yb + hb / 2.0)).max(yb - hb / 2.0 - (ya + ha / 2.0)).max(0.0);
                let gap = dx.hypot(dy) - p.clearance;
                if gap >= 0.0 { continue; }
                conflicts += 1;
                let d = (xb - xa).hypot(yb - ya);
                let (ux, uy) = if d < 1e-9 { (1.0, 0.0) } else { ((xb - xa) / d, (yb - ya) / d) };
                let push = (p.clearance - dx.hypot(dy)) / 2.0 + p.grid / 2.0;
                if !fixed.contains(&i) { delta[i].0 -= ux * push; delta[i].1 -= uy * push; }
                if !fixed.contains(&j) { delta[j].0 += ux * push; delta[j].1 += uy * push; }
            }
        }
        if conflicts == 0 { break; }
        for i in 0..n {
            if fixed.contains(&i) { continue; }
            pos[i] = clamp(i, pos[i].0 + delta[i].0, pos[i].1 + delta[i].1);
        }
    }
    Ok(serde_json::to_string(&PlaceOut { pos }).unwrap())
}
