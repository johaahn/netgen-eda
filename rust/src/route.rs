//! Routeur complet côté Rust : route_nets / remove_nets.
//! Toute la logique de routage est ici (payload depuis le state JSON, chaînage
//! des pads, A*, vérification exacte + retry). Le Python ne fait que charger /
//! sauver le state et appeler ces fonctions.

use pyo3::prelude::*;
use serde_json::{json, Value};
use std::collections::{HashMap, HashSet};

use crate::{astar_core, point_seg_dist_pub, seg_seg_dist_pub, Payload, Out};

fn layer_names(n: usize) -> Vec<String> {
    if n >= 4 {
        (1..=n).map(|i| format!("L{}", i)).collect()
    } else {
        vec!["top".into(), "bottom".into()]
    }
}

fn lindex(order: &[String], name: &str) -> u8 {
    order
        .iter()
        .position(|l| l == name)
        .unwrap_or(if name == "top" { 0 } else { order.len() - 1 }) as u8
}

fn poly_points(poly: &Value) -> Vec<(f64, f64)> {
    poly.as_array()
        .map(|a| {
            a.iter()
                .map(|p| (p[0].as_f64().unwrap_or(0.0), p[1].as_f64().unwrap_or(0.0)))
                .collect()
        })
        .unwrap_or_default()
}

struct Ctx {
    state: Value,
    order: Vec<String>,
    nl: usize,
    clearance: f64,
    trace_w: f64,
    via_pad: f64,
    net_ids: HashMap<String, u32>,
    // (x, y, w, h, rot_deg, net, is_pth, layer)
    pads: Vec<(f64, f64, f64, f64, f64, String, bool, String)>,
    plane_nets: HashSet<String>,
    uid: String,
}

impl Ctx {
    fn net_id(&mut self, n: &str) -> u32 {
        if let Some(v) = self.net_ids.get(n) {
            return *v;
        }
        let v = self.net_ids.len() as u32 + 100; // >=100 : 1=outline, 2=plan, 1M+=pads
        self.net_ids.insert(n.to_string(), v);
        v
    }
}

fn build_ctx(state: &Value) -> Ctx {
    let board = &state["board"];
    let nl = board["layers"].as_u64().unwrap_or(2) as usize;
    let order = layer_names(nl);
    let dr = &board["design_rules"];
    let clearance = dr["clearance_mm"]
        .as_f64()
        .or_else(|| board["clearance_mm"].as_f64())
        .unwrap_or(0.2);
    let trace_w = dr["trace_width_mm"].as_f64().unwrap_or(0.2);
    let via_pad = dr["via_pad_mm"].as_f64().unwrap_or(0.6);
    let mut pads = Vec::new();
    if let Some(pl) = state["placement"].as_object() {
        for (_r, e) in pl {
            let cx = e["x"].as_f64().unwrap_or(0.0);
            let cy = e["y"].as_f64().unwrap_or(0.0);
            let rot_deg = e["rot"].as_f64().unwrap_or(0.0);
            let rot = rot_deg.to_radians();
            let layer = e["layer"].as_str().unwrap_or("top").to_string();
            let (ca, sa) = (rot.cos(), rot.sin());
            if let Some(fp) = e["footprint"]["pads"].as_array() {
                for p in fp {
                    let lx = p["x"].as_f64().unwrap_or(0.0);
                    let ly = p["y"].as_f64().unwrap_or(0.0);
                    let net = p["net"].as_str().unwrap_or("").to_string();
                    let w = p["w_mm"].as_f64().unwrap_or(1.0);
                    let h = p["h_mm"].as_f64().unwrap_or(w);
                    let pth = p["drill_mm"].as_f64().map(|d| d > 0.0).unwrap_or(false);
                    pads.push((
                        cx + lx * ca - ly * sa,
                        cy + lx * sa + ly * ca,
                        w,
                        h,
                        rot_deg,
                        net,
                        pth,
                        layer.clone(),
                    ));
                }
            }
        }
    }
    let mut plane_nets = HashSet::new();
    if let Some(planes) = state["planes"].as_object() {
        for (_k, p) in planes {
            plane_nets.insert(p["net"].as_str().unwrap_or("").to_string());
        }
    }
    let uid = state["_board_uid"].as_str().unwrap_or("default").to_string();
    Ctx {
        state: state.clone(),
        order,
        nl,
        clearance,
        trace_w,
        via_pad,
        net_ids: HashMap::new(),
        pads,
        plane_nets,
        uid,
    }
}

// Dernier uid dont la grille ROUTED a été resendée complète dans ce processus :
// si l'uid change (nouveau processus / nouveau state), on resend TOUT.
static LAST_UID: std::sync::Mutex<Option<String>> = std::sync::Mutex::new(None);

fn build_payload(ctx: &mut Ctx, net: &str, grid: f64, budget_ms: f64, max_exp: usize,
                 allow_plane: bool, plane_mult: f64, via_cost: f64) -> Payload {
    let board = &ctx.state["board"];
    let w = board["width_mm"].as_f64().unwrap_or(100.0);
    let h = board["height_mm"].as_f64().unwrap_or(100.0);
    let nid = ctx.net_id(net);
    let own_w = ctx.state["routing"]["nets"][net]["width_mm"]
        .as_f64()
        .unwrap_or(ctx.trace_w);
    let mut p = Payload {
        width: w,
        height: h,
        grid,
        clearance: ctx.clearance,
        boxes: vec![],
        layer_boxes: vec![],
        segs: vec![],
        segs_own: vec![],
        start: (0.0, 0.0),
        goal: (0.0, 0.0),
        start_layer: 0,
        goal_layer: None,
        pad_pts: vec![],
        vias: vec![],
        soft_segs: vec![],
        history: vec![],
        via_cost,
        allow_via: true,
        n_layers: ctx.nl,
        layer_names: ctx.order.clone(),
        net_id: nid,
        halo_block: false,
        net_widths: vec![(nid, own_w)],
        own_w,
        heuristic_weight: 2.0,
        board_uid: ctx.uid.clone(),
        grid_key: format!("{}:0", ctx.uid),
        unblock_boxes: vec![],
        comp_boxes: vec![],
        pad_layers: vec![],
        time_budget_ms: budget_ms,
        max_expansions: max_exp,
        allow_plane_passage: allow_plane,
        plane_mult,
        goal_r: 0.0,
    };
    let pads_snap: Vec<(f64, f64, f64, f64, f64, String, bool, String)> = ctx.pads.clone();
    for (px, py, pw, ph, prot, pn, pth, layer) in &pads_snap {
        let pl = lindex(&ctx.order, layer);
        let pnid = ctx.net_id(pn);
        let mask = if *pth { (1u32 << ctx.nl) - 1 } else { 1u32 << pl };
        if pn == net {
            p.pad_pts
                .push((*px, *py, pw.max(*ph) / 2.0 + ctx.clearance + 2.0 * grid, pl));
        } else {
            p.pad_layers.push((*px, *py, *pw, *ph, *prot, pnid, mask));
        }
    }
    // plans -> layer_boxes (bbox du polygone)
    if let Some(planes) = ctx.state["planes"].as_object() {
        for (_k, pl) in planes {
            let pn = pl["net"].as_str().unwrap_or("").to_string();
            if pn == net {
                continue;
            }
            let pts = poly_points(&pl["polygon"]);
            if pts.is_empty() {
                continue;
            }
            let xs: Vec<f64> = pts.iter().map(|q| q.0).collect();
            let ys: Vec<f64> = pts.iter().map(|q| q.1).collect();
            let l = lindex(&ctx.order, pl["layer"].as_str().unwrap_or("bottom"));
            p.layer_boxes.push((
                xs.iter().cloned().fold(f64::INFINITY, f64::min),
                ys.iter().cloned().fold(f64::INFINITY, f64::min),
                xs.iter().cloned().fold(f64::NEG_INFINITY, f64::max),
                ys.iter().cloned().fold(f64::NEG_INFINITY, f64::max),
                l,
            ));
        }
    }
    // segments/vias des autres nets : resend COMPLET à chaque appel (idempotent :
    // wr_routed ne marque que les cellules encore libres) — corrige et rapide en Rust
    let full = {
        let mut g = LAST_UID.lock().unwrap();
        *g = Some(ctx.uid.clone());
        true
    };
    let sent = if full {
        0
    } else {
        ctx.state["_routed_sent"]["segs"].as_u64().unwrap_or(0) as usize
    };
    let sent_v = if full {
        0
    } else {
        ctx.state["_routed_sent"]["vias"].as_u64().unwrap_or(0) as usize
    };
    let mut total = 0usize;
    let mut total_v = 0usize;
    if let Some(nets) = ctx.state["routing"]["nets"].as_object() {
        for (n2, e) in nets {
            if n2 == net {
                continue;
            }
            let nw = e["width_mm"].as_f64().unwrap_or(ctx.trace_w);
            if let Some(segs) = e["segments"].as_array() {
                for s in segs {
                    total += 1;
                    if total > sent {
                        let l = lindex(&ctx.order, s["layer"].as_str().unwrap_or("L1"));
                        let wseg = s["width_mm"].as_f64().unwrap_or(nw);
                        p.segs.push((
                            s["from"][0].as_f64().unwrap_or(0.0),
                            s["from"][1].as_f64().unwrap_or(0.0),
                            s["to"][0].as_f64().unwrap_or(0.0),
                            s["to"][1].as_f64().unwrap_or(0.0),
                            l,
                            wseg + 2.0 * ctx.clearance,
                        ));
                    }
                }
            }
            if let Some(vias) = e["vias"].as_array() {
                for v in vias {
                    total_v += 1;
                    if total_v > sent_v {
                        p.vias.push((
                            v["x"].as_f64().unwrap_or(0.0),
                            v["y"].as_f64().unwrap_or(0.0),
                            v["pad_mm"].as_f64().unwrap_or(ctx.via_pad) / 2.0
                                + ctx.clearance
                                + own_w / 2.0,
                            (1u32 << ctx.nl) - 1,
                        ));
                    }
                }
            }
        }
    }
    p
}

/// Vérification exacte d'un chemin contre les obstacles du payload.
fn verify(p: &Payload, segments: &[(f64, f64, f64, f64, u8, f64)]) -> Vec<(String, usize, f64)> {
    let mut out = Vec::new();
    for &(x1, y1, x2, y2, l, w) in segments {
        let l = (l as usize).min(p.n_layers - 1);
        for (i, &(px, py, pw, ph, prot, nid, mask)) in p.pad_layers.iter().enumerate() {
            if nid == p.net_id || mask & (1u32 << l) == 0 {
                continue;
            }
            let len = (x2 - x1).hypot(y2 - y1).max(1e-9);
            let steps = ((len / 0.05).ceil() as i64).max(2);
            let mut dmin = f64::INFINITY;
            for k in 0..=steps {
                let t = k as f64 / steps as f64;
                let d = crate::drc::point_obb_dist(
                    x1 + t * (x2 - x1),
                    y1 + t * (y2 - y1),
                    px,
                    py,
                    pw,
                    ph,
                    prot,
                );
                if d < dmin {
                    dmin = d;
                }
            }
            let miss = w / 2.0 + p.clearance - dmin;
            if miss > 1e-9 {
                out.push(("pad".into(), i, miss));
            }
        }
        for (i, &(ax, ay, bx, by, l2, w2)) in p.segs.iter().enumerate() {
            if (l2 as usize) != l {
                continue;
            }
            let d = seg_seg_dist_pub(x1, y1, x2, y2, ax, ay, bx, by);
            let miss = w / 2.0 + w2 / 2.0 + p.clearance - d;
            if miss > 1e-9 {
                out.push(("seg".into(), i, miss));
            }
        }
        for (i, &(vx, vy, vr, _m)) in p.vias.iter().enumerate() {
            let d = point_seg_dist_pub(vx, vy, x1, y1, x2, y2);
            let miss = w / 2.0 + vr + p.clearance - d;
            if miss > 1e-9 {
                out.push(("via".into(), i, miss));
            }
        }
    }
    out
}

fn o_to_segs(o: &Out, order: &[String], w: f64) -> Vec<(f64, f64, f64, f64, u8, f64)> {
    o.segments
        .iter()
        .map(|s| {
            (
                s.from[0],
                s.from[1],
                s.to[0],
                s.to[1],
                order.iter().position(|l| *l == s.layer).unwrap_or(0) as u8,
                w,
            )
        })
        .collect()
}

fn find(parent: &mut Vec<usize>, i: usize) -> usize {
    let mut r = i;
    while parent[r] != r {
        r = parent[r];
    }
    let mut c = i;
    while parent[c] != r {
        let n = parent[c];
        parent[c] = r;
        c = n;
    }
    r
}

fn route_one_net(ctx: &mut Ctx, net: &str, grid: f64, budget_ms: f64, max_exp: usize,
                 allow_plane: bool, plane_mult: f64, via_cost: f64)
    -> (bool, Vec<(f64, f64, f64, f64, u8, f64)>, Vec<(f64, f64, u8, u8)>) {
    let nid = ctx.net_id(net);
    let own_pads: Vec<(f64, f64, u8)> = ctx
        .pads
        .iter()
        .filter(|p| p.5 == net)
        .map(|p| (p.0, p.1, lindex(&ctx.order, &p.7)))
        .collect();
    if own_pads.len() < 2 {
        return (true, vec![], vec![]);
    }
    let mut parent: Vec<usize> = (0..own_pads.len()).collect();
    // les segments déjà posés du net relient les pads proches de leurs extrémités
    if let Some(e) = ctx.state["routing"]["nets"][net]["segments"].as_array() {
        for s in e {
            let (x1, y1) = (s["from"][0].as_f64().unwrap_or(0.0), s["from"][1].as_f64().unwrap_or(0.0));
            let (x2, y2) = (s["to"][0].as_f64().unwrap_or(0.0), s["to"][1].as_f64().unwrap_or(0.0));
            for i in 0..own_pads.len() {
                for j in 0..own_pads.len() {
                    if i != j
                        && point_seg_dist_pub(own_pads[i].0, own_pads[i].1, x1, y1, x2, y2) < 0.3
                        && point_seg_dist_pub(own_pads[j].0, own_pads[j].1, x1, y1, x2, y2) < 0.3
                    {
                        let (ri, rj) = (find(&mut parent, i), find(&mut parent, j));
                        if ri != rj {
                            parent[ri] = rj;
                        }
                    }
                }
            }
        }
    }
    let own_w = ctx.state["routing"]["nets"][net]["width_mm"]
        .as_f64()
        .unwrap_or(ctx.trace_w);
    let mut all_segs: Vec<(f64, f64, f64, f64, u8, f64)> = Vec::new();
    let mut all_vias: Vec<(f64, f64, u8, u8)> = Vec::new();
    for _attempt in 0..50 {
        let mut uniq: Vec<usize> = Vec::new();
        for i in 0..own_pads.len() {
            let r = find(&mut parent, i);
            if !uniq.contains(&r) {
                uniq.push(r);
            }
        }
        if uniq.len() <= 1 {
            break;
        }
        let mut counts: HashMap<usize, usize> = HashMap::new();
        for i in 0..own_pads.len() {
            *counts.entry(find(&mut parent, i)).or_default() += 1;
        }
        let main = *counts.iter().max_by_key(|(_, c)| *c).map(|(k, _)| k).unwrap_or(&uniq[0]);
        let a_idx = (0..own_pads.len())
            .find(|&i| find(&mut parent, i) == main)
            .unwrap();
        let (ax, ay, al) = own_pads[a_idx];
        let mut targets: Vec<(f64, usize)> = (0..own_pads.len())
            .filter(|&i| find(&mut parent, i) != main)
            .map(|i| ((own_pads[i].0 - ax).hypot(own_pads[i].1 - ay), i))
            .collect();
        targets.sort_by(|x, y| x.0.partial_cmp(&y.0).unwrap());
        let mut leg_ok = false;
        for (_d, bi) in &targets {
            let (bx, by, bl) = own_pads[*bi];
            let mut p = build_payload(ctx, net, grid, budget_ms, max_exp, allow_plane, plane_mult, via_cost);
            p.start = (ax, ay);
            p.goal = (bx, by);
            p.start_layer = al;
            p.goal_layer = Some(bl);
            p.goal_r = ctx
                .pads
                .iter()
                .filter(|q| q.5 == net && (q.0 - bx).hypot(q.1 - by) < 1.5)
                .map(|q| q.2.min(q.3) / 2.0 * 0.9)
                .fold(0.0, f64::max);
            p.segs_own = all_segs
                .iter()
                .map(|s| (s.0, s.1, s.2, s.3, s.4, s.5, nid))
                .collect();
            let out = match astar_core(p.clone()) {
                Ok(o) => o,
                Err(_) => continue,
            };
            let mut cur_p = p.clone();
            let mut cur_segs = o_to_segs(&out, &ctx.order, own_w);
            let mut ok = false;
            for _ in 0..2 {
                let bad = verify(&cur_p, &cur_segs);
                if bad.is_empty() {
                    ok = true;
                    break;
                }
                for (kind, idx, miss) in bad {
                    let extra = miss + 0.02;
                    match kind.as_str() {
                        "pad" => {
                            let q = &mut cur_p.pad_layers[idx];
                            q.2 += extra;
                            q.3 += extra;
                        }
                        "seg" => {
                            let q = &mut cur_p.segs[idx];
                            q.5 += 2.0 * extra;
                        }
                        "via" => {
                            let q = &mut cur_p.vias[idx];
                            q.2 += extra;
                        }
                        _ => {}
                    }
                }
                cur_p.start = (ax, ay);
                cur_p.goal = (bx, by);
                cur_p.start_layer = al;
                cur_p.goal_layer = Some(bl);
                cur_p.segs_own = all_segs
                    .iter()
                    .map(|s| (s.0, s.1, s.2, s.3, s.4, s.5, nid))
                    .collect();
                match astar_core(cur_p.clone()) {
                    Ok(o2) => cur_segs = o_to_segs(&o2, &ctx.order, own_w),
                    Err(_) => break,
                }
            }
            if !ok {
                continue;
            }
            crate::mark_own_routed(
                &cur_p.board_uid, cur_p.width, cur_p.height, cur_p.grid, cur_p.clearance,
                cur_p.own_w, cur_p.n_layers, nid, &cur_segs,
            );
            for s in &cur_segs {
                all_segs.push(*s);
            }
            for v in &out.vias {
                let fl = lindex(&ctx.order, &v.from_layer);
                let tl = lindex(&ctx.order, &v.to_layer);
                all_vias.push((v.x, v.y, fl, tl));
            }
            let (ra, rb) = (find(&mut parent, a_idx), find(&mut parent, *bi));
            if ra != rb {
                parent[ra] = rb;
            }
            leg_ok = true;
            break;
        }
        if !leg_ok {
            return (false, all_segs, all_vias);
        }
    }
    let mut uniq: Vec<usize> = Vec::new();
    for i in 0..own_pads.len() {
        let r = find(&mut parent, i);
        if !uniq.contains(&r) {
            uniq.push(r);
        }
    }
    (uniq.len() <= 1, all_segs, all_vias)
}

/// Route des nets ENTIEREMENT en Rust, appelé par route() (seule entrée).
pub(crate) fn route_from_state(state: &Value, only: Option<&[String]>, remove: &[String], grid0: f64, engine: &str) -> PyResult<String> {
    let mut v = json!({"state": state});
    if let Some(n) = only { v["nets"] = json!(n); }
    let state = v["state"].clone();
    let grid = if grid0 > 0.0 { grid0 } else { v["grid"].as_f64().unwrap_or(0.05) };
    let budget = v["time_budget_ms"].as_f64().unwrap_or(15000.0);
    let max_exp = v["max_expansions"].as_u64().unwrap_or(20_000_000) as usize;
    let allow_plane = v["allow_plane_passage"].as_bool().unwrap_or(true);
    let plane_mult = v["plane_mult"].as_f64().unwrap_or(50.0);
    let via_cost = v["via_cost"].as_f64().unwrap_or(5.0);
    let mut state = state.clone();
    if !remove.is_empty() {
        let uid = state["_board_uid"].as_str().unwrap_or("default").to_string();
        if let Some(rn) = state["routing"]["nets"].as_object_mut() {
            for n in remove {
                if let Some(e) = rn.get_mut(n) {
                    if let Some(o) = e.as_object_mut() {
                        o.insert("segments".into(), json!([]));
                        o.insert("vias".into(), json!([]));
                    }
                }
            }
        }
        *LAST_UID.lock().unwrap() = None;
        crate::routed_reset_uid(&uid);
    }
    let mut ctx = build_ctx(&state);
    let nets: Vec<String> = match v["nets"].as_array() {
        Some(a) => a
            .iter()
            .filter_map(|n| n.as_str().map(|s| s.to_string()))
            .collect(),
        None => {
            let mut cnt: HashMap<String, usize> = HashMap::new();
            for p in &ctx.pads {
                if !p.5.is_empty() {
                    *cnt.entry(p.5.clone()).or_default() += 1;
                }
            }
            let mut out: Vec<String> = cnt
                .into_iter()
                .filter(|(n, c)| *c >= 2 && n != "NC" && !ctx.plane_nets.contains(n))
                .map(|(n, _)| n)
                .collect();
            out.sort();
            out
        }
    };
    let mut results = serde_json::Map::new();
    // état mutable : chaque net routé dans le batch devient obstacle pour les suivants
    let mut dyn_state = state.clone();
    for net in nets {
        if engine == "pns" {
            // Moteur PNS Rust (port push-and-shove, entiers nm, bit-exact vs oracle kicad, R17)
            match crate::pns::route_net_pns(&dyn_state, &net) {
                Ok((segs, vias)) => {
                    // réinjecte le net routé dans l'état -> obstacle pour le net suivant.
                    // Les segments sont en mm (flottants) dans `segs` : on stocke une copie
                    // en nm ENTIERS pour que l'accumulation soit bit-exact (évite l'aller-retour f64).
                    let segs_nm: Vec<Value> = segs.as_array().map(|a| {
                        a.iter().map(|s| {
                            let arr = s.as_array().cloned().unwrap_or_default();
                            json!([
                                (arr[0].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                (arr[1].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                (arr[2].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                (arr[3].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                arr[4].clone(),
                                (arr[5].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                            ])
                        }).collect()
                    }).unwrap_or_default();
                    let vias_nm: Vec<Value> = vias.as_array().map(|a| {
                        a.iter().map(|v| {
                            let arr = v.as_array().cloned().unwrap_or_default();
                            json!([
                                (arr[0].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                (arr[1].as_f64().unwrap_or(0.0) * 1e6).round() as i64,
                                arr[2].clone(),
                                arr[3].clone(),
                            ])
                        }).collect()
                    }).unwrap_or_default();
                    if let Some(nets) = dyn_state["routing"]["nets"].as_object_mut() {
                        let e = nets.entry(net.clone()).or_insert(json!({}));
                        if let Some(o) = e.as_object_mut() {
                            o.insert("segments".into(), json!(segs_nm));
                            o.insert("vias".into(), json!(vias_nm));
                        }
                    }
                    results.insert(net.clone(), json!({
                        "ok": true,
                        "segments": segs,
                        "vias": vias,
                    }));
                }
                Err(e) => {
                    results.insert(net.clone(), json!({
                        "ok": false, "error": e, "segments": [], "vias": [],
                    }));
                }
            }
            continue;
        }
        let (ok, segs, vias) = route_one_net(&mut ctx, &net, grid, budget, max_exp, allow_plane, plane_mult, via_cost);
        results.insert(
            net.clone(),
            json!({
                "ok": ok,
                "segments": segs.iter().map(|s| json!([s.0, s.1, s.2, s.3, ctx.order.get(s.4 as usize).cloned().unwrap_or_default(), s.5])).collect::<Vec<_>>(),
                "vias": vias.iter().map(|vv| json!([vv.0, vv.1, ctx.order.get(vv.2 as usize).cloned().unwrap_or_default(), ctx.order.get(vv.3 as usize).cloned().unwrap_or_default()])).collect::<Vec<_>>(),
            }),
        );
    }
    let mut out = json!({ "results": results });
    out["state"] = state;
    Ok(out.to_string())
}

/// Rip-up : vide le routage des nets demandés dans le state et reset ROUTED
/// (le prochain route_nets resend la grille complète sans ces nets).
#[pyfunction]
pub fn unroute(arg: &str) -> PyResult<String> {
    let mut v: Value = serde_json::from_str(arg)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nets: Vec<String> = v["nets"]
        .as_array()
        .map(|a| a.iter().filter_map(|n| n.as_str().map(|s| s.to_string())).collect())
        .unwrap_or_default();
    let uid = v["state"]["_board_uid"].as_str().unwrap_or("default").to_string();
    if let Some(rn) = v["state"]["routing"]["nets"].as_object_mut() {
        for n in &nets {
            if let Some(e) = rn.get_mut(n) {
                if let Some(o) = e.as_object_mut() {
                    o.insert("segments".into(), json!([]));
                    o.insert("vias".into(), json!([]));
                }
            }
        }
    }
    *LAST_UID.lock().unwrap() = None;
    crate::routed_reset_uid(&uid);
    Ok(v["state"].to_string())
}
