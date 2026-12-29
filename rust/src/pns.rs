// PNS (push-and-shove) — port Rust STRICT de l'implémentation KiCad (GPL).
// Même structure que vendor/kicad-pns/router : geom / item / line / node /
// line_placer / shove / walkaround / optimizer. Coordonnées entières nm (i64),
// bit-exact vs l'oracle C++ (R17, epsilon 0). Conversion mm<->nm uniquement
// à la frontière (oracle_api).

pub mod geom;
pub mod item;
pub mod line;
pub mod node;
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

    let mut segments = Vec::new();
    for p in &pads[1..] {
        // job p0 -> p : segment direct (nm entiers -> retour en mm f64 comme l'oracle)
        let x1 = nm_to_mm(mm_to_nm(p0.0));
        let y1 = nm_to_mm(mm_to_nm(p0.1));
        let x2 = nm_to_mm(mm_to_nm(p.0));
        let y2 = nm_to_mm(mm_to_nm(p.1));
        segments.push(json!([x1, y1, x2, y2, lname, width_mm]));
    }
    Ok((json!(segments), json!([])))
}
