// PNS (push-and-shove) — port Rust STRICT de l'implémentation KiCad (GPL).
// Même structure que vendor/kicad-pns/router : geom / item / line / node /
// line_placer / shove / walkaround / optimizer. Coordonnées entières nm (i64),
// bit-exact vs l'oracle C++ (R17, epsilon 0). Conversion mm<->nm uniquement
// à la frontière (oracle_api).

pub mod geom;
pub mod item;
pub mod line;
pub mod line_placer;
pub mod shove;
pub mod topology;
pub mod node;
pub mod walkaround;
pub mod direction45;
pub mod hull;
pub mod optimizer;
pub mod oracle_api;
pub mod mouse_trail_tracer;
pub mod selftest;
pub mod utils;
pub mod via;
pub mod hole;
pub mod sizes;

pub use geom::{Seg, V2};

use serde_json::{json, Value};
use oracle_api::{mm_to_nm, nm_to_mm};

fn layer_names(n: usize) -> Vec<String> {
    if n <= 2 {
        vec!["top".into(), "bottom".into()]
    } else {
        (1..=n).map(|i| format!("L{}", i)).collect()
    }
}

/// Entrée du moteur "pns" (R17) : port Rust du push-and-shove KiCad.
/// Même décomposition en jobs que le payload oracle (pads triés, p0 -> chaque
/// autre pad) pour rester bit-exact. Implémentation en cours : segment direct
/// tant qu'aucun obstacle ne bloque (le walkaround/shuve suivront).
pub fn route_net_pns(state: &Value, net: &str) -> Result<(Value, Value), String> {
    let board = &state["board"];
    let nl = board["layers"].as_u64().unwrap_or(2) as usize;
    let order = layer_names(nl);
    let dr = &board["design_rules"];
    let width_mm = state["routing"]["nets"][net]["width_mm"].as_f64()
        .unwrap_or(dr["trace_width_mm"].as_f64().unwrap_or(0.2));
    let clearance = mm_to_nm(dr["clearance_mm"].as_f64().unwrap_or(0.2));
    let width_nm = mm_to_nm(width_mm);

    // pads du net, triés (x, y) comme build_oracle_payload
    let mut pads: Vec<(f64, f64, String)> = Vec::new();
    if let Some(pl) = state["placement"].as_object() {
        for (_ref, e) in pl {
            let ex = e["x"].as_f64().unwrap_or(0.0);
            let ey = e["y"].as_f64().unwrap_or(0.0);
            let rot = e["rot"].as_f64().unwrap_or(0.0);
            let pl_layer = e["layer"].as_str().unwrap_or("top").to_string();
            if let Some(fp) = e["footprint"].as_object() {
                if let Some(ps) = fp["pads"].as_array() {
                    for p in ps {
                        if p["net"].as_str() != Some(net) {
                            continue;
                        }
                        let lx = p["x"].as_f64().unwrap_or(0.0);
                        let ly = p["y"].as_f64().unwrap_or(0.0);
                        let (dx, dy) = if rot == 0.0 {
                            (lx, ly)
                        } else {
                            let r = rot.to_radians();
                            (lx * r.cos() - ly * r.sin(), lx * r.sin() + ly * r.cos())
                        };
                        pads.push((ex + dx, ey + dy, pl_layer.clone()));
                    }
                }
            }
        }
    }
    pads.sort_by(|a, b| a.0.partial_cmp(&b.0).unwrap().then(a.1.partial_cmp(&b.1).unwrap()));
    if pads.len() < 2 {
        return Ok((json!([]), json!([])));
    }
    let p0 = pads[0].clone();

    // tailles de pad identiques à drc._pad_positions + pns_kicad.build_oracle_payload :
    // sans shape explicite (ou shape=="circle") -> carré de côté size_mm = max(w_mm,h_mm,1.0)
    let pad_wh = |p: &Value| -> (f64, f64) {
        let w_mm = p.get("w_mm").and_then(|v| v.as_f64()).unwrap_or(1.0);
        let h_mm = p.get("h_mm").and_then(|v| v.as_f64()).unwrap_or(1.0);
        let shape = p.get("shape").and_then(|v| v.as_str());
        if let Some(sh) = shape {
            if sh != "circle" {
                let w = p.get("w_mm").and_then(|v| v.as_f64())
                    .unwrap_or(p.get("size_mm").and_then(|v| v.as_f64()).unwrap_or(1.0));
                let h = p.get("h_mm").and_then(|v| v.as_f64())
                    .unwrap_or(p.get("w_mm").and_then(|v| v.as_f64())
                        .unwrap_or(p.get("size_mm").and_then(|v| v.as_f64()).unwrap_or(1.0)));
                return (w, h);
            }
        }
        let size = p.get("size_mm").and_then(|v| v.as_f64()).unwrap_or(w_mm.max(h_mm));
        (size, size)
    };
    let lidx = |ln: &str| -> usize { order.iter().position(|o| o == ln).unwrap_or(0) };

    // pads du net courant (pour findPadOrVia / smart pads) : (forme, layer)
    let mut net_pads: Vec<(geom::Obstacle, usize)> = Vec::new();
    if let Some(pl) = state["placement"].as_object() {
        for (_ref, e) in pl {
            let ex = e["x"].as_f64().unwrap_or(0.0);
            let ey = e["y"].as_f64().unwrap_or(0.0);
            let rot = e["rot"].as_f64().unwrap_or(0.0);
            let pl_layer = e["layer"].as_str().unwrap_or("top").to_string();
            if let Some(fp) = e["footprint"].as_object() {
                if let Some(ps) = fp["pads"].as_array() {
                    for p in ps {
                        if p["net"].as_str() != Some(net) {
                            continue;
                        }
                        let lx = p["x"].as_f64().unwrap_or(0.0);
                        let ly = p["y"].as_f64().unwrap_or(0.0);
                        let (dx, dy) = if rot == 0.0 {
                            (lx, ly)
                        } else {
                            let r = rot.to_radians();
                            (lx * r.cos() - ly * r.sin(), lx * r.sin() + ly * r.cos())
                        };
                        let pa = V2::new(mm_to_nm(ex + dx), mm_to_nm(ey + dy));
                        let _ = pad_wh(p);
                        net_pads.push((geom::Obstacle::Circle { c: pa, r: 500_000 }, usize::MAX));
                    }
                }
            }
        }
    }

    // ids de nets (comme net_id() de l'oracle) : ordre de première apparition
    let mut net_ids: std::collections::HashMap<String, u32> = std::collections::HashMap::new();
    let mut net_id = |name: &str, map: &mut std::collections::HashMap<String, u32>| -> u32 {
        let n = map.len() as u32 + 1;
        *map.entry(name.to_string()).or_insert(n)
    };
    let mut _nid = net_id("__BOARD__", &mut net_ids);
    // obstacles des autres nets, ORDRE PAYLOAD ORACLE : pads (SOLID), segments/vias
    // routés (SEGMENT/VIA), murs de bord (SEGMENT) en dernier.
    let mut obstacles: Vec<node::WorldObstacle> = Vec::new();
    if let Some(pl) = state["placement"].as_object() {
        for (_ref, e) in pl {
            let ex = e["x"].as_f64().unwrap_or(0.0);
            let ey = e["y"].as_f64().unwrap_or(0.0);
            let rot = e["rot"].as_f64().unwrap_or(0.0);
            let pl_layer = e["layer"].as_str().unwrap_or("top").to_string();
            if let Some(fp) = e["footprint"].as_object() {
                if let Some(ps) = fp["pads"].as_array() {
                    for p in ps {
                        let pnet = p["net"].as_str().unwrap_or("");
                        if pnet == net || pnet.is_empty() {
                            continue;
                        }
                        let nid = net_id(pnet, &mut net_ids);
                        let lx = p["x"].as_f64().unwrap_or(0.0);
                        let ly = p["y"].as_f64().unwrap_or(0.0);
                        let (dx, dy) = if rot == 0.0 {
                            (lx, ly)
                        } else {
                            let r = rot.to_radians();
                            (lx * r.cos() - ly * r.sin(), lx * r.sin() + ly * r.cos())
                        };
                        let pa = V2::new(mm_to_nm(ex + dx), mm_to_nm(ey + dy));
                        let (wf, hf) = pad_wh(p);
                        // rotation effective du pad = rot composant + rot propre du pad
                        // (comme l'oracle : OBB pivoté ; 90/270 -> w et h échangés)
                        let pr = (rot + p.get("rot").and_then(|v| v.as_f64()).unwrap_or(0.0)) % 360.0;
                        let (wf, hf) = if (pr - 90.0).abs() < 1e-9 || (pr - 270.0).abs() < 1e-9 { (hf, wf) } else { (wf, hf) };
                        let w = mm_to_nm(wf);
                        let h = mm_to_nm(hf);
                        let li = lidx(&pl_layer);
                        // rot du payload oracle (pns_kicad.py + drc._pad_positions) : seul un pad
                        // NON circulaire porte un rot (pad.rot sinon rot composant) ; un pad
                        // circulaire n'en porte jamais -> SHAPE_RECT, hull RÉEL. Un pad non
                        // circulaire tourné -> SHAPE_POLY_SET dont le hull est VIDE.
                        let shape = p.get("shape").and_then(|v| v.as_str());
                        let payload_rot = match shape {
                            Some(sh) if sh != "circle" => {
                                p.get("rot").and_then(|v| v.as_f64()).unwrap_or(rot) % 360.0
                            }
                            _ => 0.0,
                        };
                        let hull_empty = payload_rot != 0.0;
                        // pad PTH (drill) : l'oracle fait SetLayers(0, nLayers-1) -> full-stack
                        let pth = p.get("drill_mm").and_then(|v| v.as_f64()).unwrap_or(0.0) > 0.0;
                        let (l0, l1) = if pth { (0, nl - 1) } else { (li, li) };
                        // pad non circulaire tourné : l'oracle construit un SHAPE_POLY_SET
                        // (4 coins OBB, formule de pns_oracle_main.cpp avec casts (int) =
                        // troncature vers zéro comme en C++). On stocke le vrai polygone
                        // pour les collisions ; le hull reste VIDE (hull_empty).
                        let ob = if hull_empty {
                            let (w0, h0) = pad_wh(p);
                            let (w0, h0) = (mm_to_nm(w0), mm_to_nm(h0));
                            let r = payload_rot.to_radians();
                            let (c, sn) = (r.cos(), r.sin());
                            // C++ : (int)(-w/2*c + h/2*s) avec w/2 en division ENTIÈRE
                            let hw = w0 / 2;
                            let hh = h0 / 2;
                            let corner = |sx: i64, sy: i64| V2::new(
                                pa.x + ((sx * hw) as f64 * c + (sy * hh) as f64 * sn) as i64,
                                pa.y + ((sx * hw) as f64 * sn - (sy * hh) as f64 * c) as i64,
                            );
                            geom::Obstacle::Poly {
                                pts: [
                                    corner(-1, -1),
                                    corner(1, -1),
                                    corner(1, 1),
                                    corner(-1, 1),
                                ],
                                c: pa,
                            }
                        } else {
                            geom::Obstacle::Rect { c: pa, hx: w / 2, hy: h / 2 }
                        };
                        obstacles.push(node::WorldObstacle {
                            ob,
                            kind: 1, // SOLID_T
                            net: nid,
                            l0,
                            l1,
                            hull_empty,
                            hole_of: None,
                        });
                    }
                }
            }
        }
    }
    if let Some(nets) = state["routing"]["nets"].as_object() {
        for (name, e) in nets {
            if name == net {
                continue;
            }
            let nid = net_id(name, &mut net_ids);
            if std::env::var("PNS_DEBUG2").is_ok() {
                eprintln!("DBG acc net={} segs={:?}", name, e["segments"]);
            }
            if let Some(segs) = e["segments"].as_array() {
                for s in segs {
                    // les résultats pns internes sont des tableaux [x1,y1,x2,y2,layer,width]
                    if s.is_array() {
                        // résultats pns internes : tableaux [x1,y1,x2,y2,layer,width] en nm ENTIERS
                        let li = lidx(s[4].as_str().unwrap_or("top"));
                        obstacles.push(node::WorldObstacle {
                            ob: geom::Obstacle::Seg(geom::Seg {
                                a: V2::new(s[0].as_i64().unwrap_or(0), s[1].as_i64().unwrap_or(0)),
                                b: V2::new(s[2].as_i64().unwrap_or(0), s[3].as_i64().unwrap_or(0)),
                                width: s[5].as_i64().unwrap_or(200_000),
                            }),
                            kind: 8, // SEGMENT_T
                            net: nid,
                            l0: li,
                            l1: li,
                            hull_empty: false,
                            hole_of: None,
                        });
                    } else {
                        let li = lidx(s["layer"].as_str().unwrap_or("top"));
                        obstacles.push(node::WorldObstacle {
                            ob: geom::Obstacle::Seg(geom::Seg {
                                a: V2::new(mm_to_nm(s["from"][0].as_f64().unwrap_or(0.0)),
                                           mm_to_nm(s["from"][1].as_f64().unwrap_or(0.0))),
                                b: V2::new(mm_to_nm(s["to"][0].as_f64().unwrap_or(0.0)),
                                           mm_to_nm(s["to"][1].as_f64().unwrap_or(0.0))),
                                width: mm_to_nm(s["width_mm"].as_f64().unwrap_or(0.2)),
                            }),
                            kind: 8,
                            net: nid,
                            l0: li,
                            l1: li,
                            hull_empty: false,
                            hole_of: None,
                        });
                    }
                }
            }
            // vias des autres nets = VIA pleine couche (SHAPE_CIRCLE diam/2, comme l'oracle)
            if let Some(vias) = e["vias"].as_array() {
                for v in vias {
                    let (x, y, pad) = if v.is_array() {
                        // vias pns internes : [x,y,layer_from,layer_to] en nm, pad en nm (v[4]) ou mm
                        (v[0].as_i64().unwrap_or(0) as f64 / 1e6, v[1].as_i64().unwrap_or(0) as f64 / 1e6,
                         v.get(4).and_then(|q| q.as_i64()).map(|q| q as f64 / 1e6)
                            .unwrap_or(0.6))
                    } else {
                        (v["x"].as_f64().unwrap_or(0.0), v["y"].as_f64().unwrap_or(0.0),
                         v["pad_mm"].as_f64().unwrap_or(0.6))
                    };
                    let p = V2::new(mm_to_nm(x), mm_to_nm(y));
                    let w = mm_to_nm(pad);
                    obstacles.push(node::WorldObstacle {
                        ob: geom::Obstacle::Circle { c: p, r: w / 2 },
                        kind: 32, // VIA_T
                        net: nid,
                        l0: 0,
                        l1: nl - 1,
                        hull_empty: false,
                        hole_of: None,
                    });
                    let via_idx = obstacles.len() - 1;
                    // trou du via (VIA::SetHole -> HOLE indexé, kind=128, r = drill/2, full-stack)
                    let drill = if v.is_array() {
                        v.get(5).and_then(|q| q.as_i64()).unwrap_or(300_000)
                    } else {
                        mm_to_nm(v.get("drill_mm").and_then(|q| q.as_f64()).unwrap_or(0.3))
                    };
                    obstacles.push(node::WorldObstacle {
                        ob: geom::Obstacle::Circle { c: p, r: drill / 2 },
                        kind: 128, // HOLE_T
                        net: nid,
                        l0: 0,
                        l1: nl - 1,
                        hull_empty: false,
                        hole_of: Some(via_idx),
                    });
                }
            }
        }
    }
    // contour du board : murs sur toutes les couches (comme build_oracle_payload), en dernier
    let bw = mm_to_nm(board["width_mm"].as_f64().unwrap_or(100.0));
    let bh = mm_to_nm(board["height_mm"].as_f64().unwrap_or(100.0));
    let board_net = net_ids.get("__BOARD__").copied().unwrap_or(0);
    for li in 0..nl {
        for (pa, pb) in [
            (V2::new(0, 0), V2::new(bw, 0)),
            (V2::new(bw, 0), V2::new(bw, bh)),
            (V2::new(bw, bh), V2::new(0, bh)),
            (V2::new(0, bh), V2::new(0, 0)),
        ] {
            obstacles.push(node::WorldObstacle {
                ob: geom::Obstacle::Seg(geom::Seg { a: pa, b: pb, width: mm_to_nm(0.2) }),
                kind: 8,
                net: board_net,
                l0: li,
                l1: li,
                hull_empty: false,
                hole_of: None,
            });
        }
    }
    // enregistre le net courant (sinon cur_net_id=0 et l'exclusion same-net ne s'applique pas)
    let cur_net_id = net_id(net, &mut net_ids);
    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG route_net_pns net={} pads={:?} width_nm={} clearance={} obstacles={}", net, pads, width_nm, clearance, obstacles.len());
    }

    // hull d'un obstacle (cl = clearance + width/2, comme NearestObstacle)
    let hull_of = |ob: geom::Obstacle| -> geom::LineChain {
        let cl = clearance + width_nm / 2;
        match ob {
            geom::Obstacle::Seg(sg) => hull::segment_hull(sg, cl, 0),
            geom::Obstacle::Poly { .. } => geom::LineChain::new(),
            geom::Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy), cl, 0),
            geom::Obstacle::Circle { c, r } => hull::octagonal_hull(
                V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl,
                hull::circle_hull_chamfer(r, cl)),
        }
    };
    let hull_of_wo = |wo: &node::WorldObstacle| -> geom::LineChain {
        if wo.hull_empty { geom::LineChain::new() } else { hull_of(wo.ob) }
    };
    let path_blocked = |path: &geom::LineChain, layer: usize| -> bool {
        (0..path.segment_count()).any(|i| {
            let ps = geom::Seg { a: path.pts[i], b: path.pts[i + 1], width: width_nm };
            obstacles.iter().any(|wo| {
                if !wo.layer_contains(layer as i32) || (wo.net == cur_net_id && cur_net_id != 0) {
                    return false;
                }
                if !geom::obstacle_collide(ps, wo.ob, clearance) {
                    return false;
                }
                // règle HullIntersection : hull contenant le départ -> ignoré
                let h = hull_of_wo(wo);
                !(geom::point_inside_strict(&h, path.pts[0]) && !geom::point_on_edge_strict(&h, path.pts[0]))
            })
        })
    };
    let walk_layer = |a: V2, b: V2, layer: usize| -> geom::LineChain {
        let mut path = direction45::build_initial_trace(a, b, true, direction45::CornerMode::Mitered45);
        for _ in 0..8 {
            let mut collided = false;
            for i in 0..path.segment_count() {
                let ps = geom::Seg { a: path.pts[i], b: path.pts[i + 1], width: width_nm };
                for wo in &obstacles {
                    if !wo.layer_contains(layer as i32) {
                        continue;
                    }
                    let ob = wo.ob;
                    if geom::obstacle_collide(ps, ob, clearance) {
                        let hull = if wo.hull_empty {
                            geom::LineChain::new()
                        } else {
                            match ob {
                                geom::Obstacle::Seg(s) => hull::segment_hull(s, clearance, width_nm),
                                geom::Obstacle::Poly { .. } => geom::LineChain::new(),
                                geom::Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                                    V2::new(c.x - hx, c.y - hy), V2::new(2 * hx, 2 * hy),
                                    clearance + (width_nm + 1) / 2, 0), // BuildHullForPrimitiveShape SH_RECT
                                geom::Obstacle::Circle { c, r } => {
                                    let cl = clearance + (width_nm + 1) / 2;
                                    hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl,
                                                         hull::circle_hull_chamfer(r, cl))
                                }
                            }
                        };
                        if let Some(np) = walkaround::walkaround(&path, &hull, true) {
                            path = np;
                            collided = true;
                            break;
                        }
                    }
                }
                if collided { break; }
            }
            if !collided {
                break;
            }
        }
        let obs_l: Vec<geom::Obstacle> = obstacles.iter().filter(|wo| wo.layer_contains(layer as i32) && wo.net != cur_net_id).map(|wo| wo.ob).collect();
        optimizer::merge_full(&mut path, width_nm, &obs_l, clearance);
        path
    };

    let mut segments = Vec::new();
    let mut vias = Vec::new();
    for p in &pads[1..] {
        let a = V2::new(mm_to_nm(p0.0), mm_to_nm(p0.1));
        let b = V2::new(mm_to_nm(p.0), mm_to_nm(p.1));
        // Routage via le LINE_PLACER porté (structure KiCad) ; repli walk_layer si échec
        let mut path = {
            let mut node = node::Node::new(clearance);
            for wo in &obstacles {
                node.add_world_obstacle_full(wo.clone());
            }
            for (ob, ol) in &net_pads {
                node.add_pad(*ob, *ol, cur_net_id);
            }
            let mut lp = line_placer::LinePlacer::new(&mut node, a, b, width_nm, 0, cur_net_id);
            // comme LINE_PLACER::Move : on prend Trace() (tail+head) même si route() != aP
            let _ok = lp.route(b);
            let tr = lp.trace();
            if std::env::var("PNS_DEBUG").is_ok() {
                eprintln!("DBG lp trace segs={} pts={}", tr.segment_count(), tr.point_count());
            }
            let reached = (0..tr.segment_count()).any(|i| tr.pts[i] != tr.pts[i + 1]);
            let mut r = if reached { tr } else { geom::LineChain::new() };
            if std::env::var("PNS_DEBUG").is_ok() {
                eprintln!("DBG final path segs={} pts={:?} blocked0={}", r.segment_count(), r.pts, path_blocked(&r, 0));
            }
            r
        };
        let mut used_layer = 0usize;
        // comme le retry par couche du driver oracle (route_kicad) : on ne réessaie une
        // autre couche que si la tentative couche 0 n'a produit AUCUN segment
        // (`if not res.get("segments")` côté oracle)
        if path.segment_count() == 0 && nl > 1 {
            for li in 1..nl {
                // comme le retry via_layer du driver oracle : LINE_PLACER complet sur la couche li
                // (placer.SetLayer(vl) pose le via au départ, puis Move(goal) sur cette couche)
                let mut node2 = node::Node::new(clearance);
                for wo in &obstacles {
                    node2.add_world_obstacle_full(wo.clone());
                }
                for (ob, ol) in &net_pads {
                    node2.add_pad(*ob, *ol, cur_net_id);
                }
                let mut lp2 = line_placer::LinePlacer::new(&mut node2, a, b, width_nm, li as i32, cur_net_id);
                let _ok2 = lp2.route(b);
                let cand = lp2.trace();
                if cand.segment_count() > 0 && !path_blocked(&cand, li) {
                    path = cand;
                    used_layer = li;
                    // via unique au pad de départ (comme le retry via_layer du driver oracle) ;
                    // coordonnées en mm comme les segments (nm_to_mm)
                    vias.push(json!([nm_to_mm(a.x), nm_to_mm(a.y), order[0], order[li]]));
                    break;
                }
            }
            if used_layer == 0 && path.segment_count() == 0 {
                path = walk_layer(a, b, 0);
            }
        }
        let seg_layer = &order[used_layer];
        for i in 0..path.segment_count() {
            if path.pts[i] == path.pts[i + 1] {
                continue;
            }
            segments.push(json!([
                nm_to_mm(path.pts[i].x), nm_to_mm(path.pts[i].y),
                nm_to_mm(path.pts[i + 1].x), nm_to_mm(path.pts[i + 1].y),
                seg_layer, width_mm
            ]));
        }
    }
    Ok((json!(segments), json!(vias)))
}
