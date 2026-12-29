// PNS (push-and-shove) — port Rust STRICT de l'implémentation KiCad (GPL).
// Même structure que vendor/kicad-pns/router : geom / item / node / line /
// line_placer / shove / walkaround / optimizer. Coordonnées entières nm (i64),
// bit-exact vs l'oracle C++ (R17, epsilon 0). Conversion mm<->nm uniquement
// à la frontière.

pub mod geom;
pub mod item;
pub mod line;
pub mod node;
pub mod oracle_api;

pub use geom::{Seg, V2};

/// Entrée du moteur "pns" (R17) : port Rust du push-and-shove KiCad en entiers nm.
/// En cours de portage — retourne une erreur explicite par net tant que
/// line_placer n'est pas porté.
pub fn route_net_pns(_state: &serde_json::Value, net: &str) -> Result<(serde_json::Value, serde_json::Value), String> {
    Err(format!("pns engine: port Rust en cours (rust/src/pns/), net {} non routé", net))
}
