// PNS (push-and-shove) — port Rust STRICT de l'implémentation KiCad (GPL).
// Même structure que vendor/kicad-pns/router : geom / item / line / node /
// line_placer / shove / walkaround / optimizer. Coordonnées entières nm (i64),
// bit-exact vs l'oracle C++ (R17, epsilon 0). Conversion mm<->nm uniquement
// à la frontière (oracle_api).

pub mod geom;
pub mod item;
pub mod line;
pub mod node;
pub mod walkaround;
pub mod direction45;
pub mod hull;
pub mod oracle_api;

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
    let lname = order[0].clone();
    let clearance = mm_to_nm(dr["clearance_mm"].as_f64().unwrap_or(0.2));
    let width_nm = mm_to_nm(width_mm);

    // obstacles des autres nets (segments), comme build_oracle_payload
    let mut obstacles: Vec<geom::Seg> = Vec::new();
    if let Some(nets) = state["routing"]["nets"].as_object() {
        for (name, e) in nets {
            if name == net {
                continue;
            }
            let nw = mm_to_nm(e["width_mm"].as_f64().unwrap_or(0.2));
            if let Some(segs) = e["segments"].as_array() {
                for s in segs {
                    obstacles.push(geom::Seg {
                        a: V2::new(mm_to_nm(s["from"][0].as_f64().unwrap_or(0.0)),
                                   mm_to_nm(s["from"][1].as_f64().unwrap_or(0.0))),
                        b: V2::new(mm_to_nm(s["to"][0].as_f64().unwrap_or(0.0)),
                                   mm_to_nm(s["to"][1].as_f64().unwrap_or(0.0))),
                        width: mm_to_nm(s["width_mm"].as_f64().unwrap_or(0.2)),
                    });
                    let _ = nw;
                }
            }
        }
    }

    let mut segments = Vec::new();
    for p in &pads[1..] {
        let a = V2::new(mm_to_nm(p0.0), mm_to_nm(p0.1));
        let b = V2::new(mm_to_nm(p.0), mm_to_nm(p.1));
        let direct = geom::Seg { a, b, width: width_nm };
        // chemin initial en nm entiers : trace 45° mitrée (comme buildInitialLine)
        let mut path = direction45::build_initial_trace(a, b, true, direction45::CornerMode::Mitered45);
        // walkaround simple : tant que collision, détour autour du hull de l'obstacle
        for _ in 0..8 {
            let mut hit: Option<geom::Seg> = None;
            for ob in &obstacles {
                if geom::seg_seg_collide(direct, *ob, clearance) {
                    hit = Some(*ob);
                    break;
                }
            }
            // vérifie chaque segment du chemin courant
            let mut collided = false;
            for i in 0..path.segment_count() {
                let ps = geom::Seg { a: path.pts[i], b: path.pts[i + 1], width: width_nm };
                for ob in &obstacles {
                    if geom::seg_seg_collide(ps, *ob, clearance) {
                        let hull = hull::segment_hull(*ob, clearance, width_nm);
                        if let Some(np) = walkaround::walkaround(&path, &hull, true) {
                            path = np;
                            collided = true;
                            break;
                        }
                    }
                }
                if collided { break; }
            }
            let _ = hit;
            if !collided {
                break;
            }
        }
        for i in 0..path.segment_count() {
            segments.push(json!([
                nm_to_mm(path.pts[i].x), nm_to_mm(path.pts[i].y),
                nm_to_mm(path.pts[i + 1].x), nm_to_mm(path.pts[i + 1].y),
                lname, width_mm
            ]));
        }
    }
    Ok((json!(segments), json!([])))
}
