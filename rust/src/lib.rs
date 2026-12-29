use pyo3::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::BinaryHeap;

// Cellule of recherche A* packée en AoS (20 o) : un seul tableau = un seul
// cache miss par accès, au lieu de 8 tableaux parallèles (~44 o/cellule).
// g est quantifié en unités de q mm (bit 31 = flag closed), pen en virgule
// fixe x65536, came = indice plat du prédécesseur (u32::MAX = aucun).
#[derive(Default, Clone, Copy)]
struct Cell {
    own: u32,  // 0 = libre, 1 = obstacle statique, 2 = plan, >=1M = pad (1M+nid), sinon net routé
    pen: u32,  // pénalité de congestion, virgule fixe x65536
    g: u32,    // bit31 = closed, bits 0..30 = g quantifié
    came: u32, // indice plat du prédécesseur
    gen: u32,  // validité : la cellule n'est lue que si gen == gen courante
}
const G_CLOSED: u32 = 0x8000_0000;
const G_VALID: u32 = 0x4000_0000;
const G_MASK: u32 = 0x3FFF_FFFF;
const CAME_NONE: u32 = u32::MAX;
const PEN_SCALE: f64 = 65536.0;

// Tampons of recherche A* reused d'un call à l'autre : aucun allocation à
// l'exécution une fois la taille max atteinte (on ne reset pas, on bump la
// génération). Le routeur tourne sur le thread principal Python.
struct Reuse {
    cells: Vec<Cell>,
    heap: BinaryHeap<std::cmp::Reverse<u64>>, // clé = (f_q << 32) | indice cellule
    gen: u32,
}
static REUSE: std::sync::Mutex<Reuse> = std::sync::Mutex::new(Reuse {
    cells: Vec::new(), heap: BinaryHeap::new(), gen: 0,
});
// base statique (outline + cutouts) : COMPUTED ONCE, reused by all the
// calls A* (the outline of board not change not during routing)
static BASE: std::sync::Mutex<Option<(String, usize, Vec<u32>)>> = std::sync::Mutex::new(None);
// traces/vias already routed (all nets) : marquage CUMULATIF, persistant between calls
// of a same board (uid) ; remis to zero if the board change
static ROUTED: std::sync::Mutex<Option<(String, Vec<u32>)>> = std::sync::Mutex::new(None);
// Halo dynamique des pistes posees (refcount par pixel) : cnt>0 = couvert, nets =
// masque u64 des net_id < 64, big_cnt = pistes de net_id >= 64. Permet d'effacer
// une piste (remove) sans rebuilder la grille : on decremente le corridor.
static HALO: std::sync::Mutex<Option<(String, usize, usize, Vec<u16>, Vec<u64>, Vec<u16>)>> = std::sync::Mutex::new(None);

#[derive(Deserialize, Clone)]
struct Payload {
    width: f64, height: f64, grid: f64, clearance: f64,
    boxes: Vec<(f64, f64, f64, f64)>,          // components + keepout (2 layers)
    layer_boxes: Vec<(f64, f64, f64, f64, u8)>, // plans (layer propre)
    segs: Vec<(f64, f64, f64, f64, u8, f64)>,    // x1,y1,x2,y2,layer(0/1),width
    #[serde(default)] segs_own: Vec<(f64, f64, f64, f64, u8, f64, u32)>, // idem + owner=net_id (segments already routed IN this batch)
    #[serde(default)] start: (f64, f64), #[serde(default)] goal: (f64, f64),
    #[serde(default)] start_layer: u8,
    #[serde(default)] goal_layer: Option<u8>, // layer of arrival (default = start_layer)
    #[serde(default)] goal_r: f64, // rayon de la poche du pad but : atteindre N'IMPORTE quelle cellule dans ce rayon = succès (le centre du pad peut être occupé par un via d'un autre net)
    pad_pts: Vec<(f64, f64, f64, u8)>,         // x,y,pad_radius,layer (to unblock)
    #[serde(default)] vias: Vec<(f64, f64, f64, u32)>, // x,y,radius pad,masque layers (delta, written in ROUTED)
    soft_segs: Vec<(f64, f64, f64, f64, u8, f64, f64)>, // x1,y1,x2,y2,layer,width,penalty (PathFinder)
    history: Vec<(f64, f64, u8, f64)>,          // x,y,layer,cost supp. (congestion accumulee)
    #[serde(default = "default_via")] via_cost: f64, #[serde(default = "default_true")] allow_via: bool,
    #[serde(default = "default_nl")] n_layers: usize,
    #[serde(default)] layer_names: Vec<String>,
    #[serde(default)] net_id: u32, // id digital of net routed (0 = no) : owner==net_id is unblockable
    #[serde(default)] halo_block: bool, // bloque sur le halo dynamique des pistes (opt-in)
    #[serde(default)] net_widths: Vec<(u32, f64)>, // net_id -> width propre : corridor of segs_own = w/2 + w_self/2 + clearance
    #[serde(default)] own_w: f64, // half-width of the trace in progress adds to the halo of pads
    #[serde(default = "default_w")] heuristic_weight: f64, // w : f = g + w*h (w>1 = search more gloutonne)
    #[serde(default)] board_uid: String, // board courante : invalide BASE/ROUTED if changed
    #[serde(default)] grid_key: String, // board_uid + version of grille : invalide BASE/GRID if placement a changed
    #[serde(default)] unblock_boxes: Vec<(f64, f64, f64, f64)>, // bboxes components of net current (unblocked)
    #[serde(default)] comp_boxes: Vec<(f64, f64, f64, f64, u8)>, // bboxes components (x0,y0,x1,y1,layer) : not bloquent THAT their layer
    #[serde(default)] pad_layers: Vec<(f64, f64, f64, f64, f64, u32, u32)>, // pads (x,y,w,h,rot,nid,mask) : blocage OBB exact par cellule (like the DRC), SMD = its layer, PTH = all
    #[serde(default = "default_budget_ms")] time_budget_ms: f64, // TRUE deadline : checked in the boucle A*
    #[serde(default = "default_max_expansions")] max_expansions: usize, // cap dur of expansions
    #[serde(default)] allow_plane_passage: bool, // cellules plan (base==2) passables en piste avec pénalité
    #[serde(default = "default_plane_mult")] plane_mult: f64, // multiplicateur de coût sur couche plan
}
fn default_plane_mult() -> f64 { 10.0 }
fn default_budget_ms() -> f64 { 2000.0 }
fn default_max_expansions() -> usize { 200000 }
fn default_nl() -> usize { 2 }
fn default_w() -> f64 { 2.0 }
fn default_via() -> f64 { 5.0 }
fn default_true() -> bool { true }

#[derive(Serialize)]
struct Out { segments: Vec<Seg>, vias: Vec<Via>, expansions: usize }
fn lname(p: &Payload, l: u8) -> String {
    p.layer_names.get(l as usize).cloned().unwrap_or(if l == 0 { "top".into() } else { "bottom".into() })
}
#[derive(Serialize, Clone)]
struct Seg { from: [f64; 2], to: [f64; 2], layer: String, width_mm: f64 }
#[derive(Serialize)]
struct Via { x: f64, y: f64, from_layer: String, to_layer: String }

#[pyfunction]
fn astar_route(payload: &str) -> PyResult<String> {
    let p: Payload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nexp = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let nexp2 = nexp.clone();
    match astar_core_dbg(p, &nexp2) {
        Err("timeout") => Ok(r#"{"timeout":true,"segments":[],"vias":[],"expansions":0}"#.to_string()),
        Err(e) => Ok(format!(r#"{{"error":"{}","expansions":{}}}"#, e, nexp.load(std::sync::atomic::Ordering::SeqCst))),
        Ok(out) => Ok(serde_json::to_string(&out).unwrap()),
    }
}

fn astar_core(p: Payload) -> Result<Out, &'static str> { astar_core_dbg(p, &std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0))) }
fn astar_core_dbg(p: Payload, nexp: &std::sync::Arc<std::sync::atomic::AtomicUsize>) -> Result<Out, &'static str> {
    // NOT of window of search : the A* couvre the grid complete width×height,
    // in coordinates absolues (offx = offy = 0)
    let (offx, offy) = (0.0, 0.0);
    let nx = (p.width / p.grid).round() as i64 + 1;
    let ny = (p.height / p.grid).round() as i64 + 1;
    let nl = p.n_layers.max(1);
    // buffers plats for ALL the layers, REUSED between calls : no
    // allocation once the size max atteinte. The RESET not done no fill :
    // on bump the generation `gen`, and a case not is valide that if stamp[i]==gen.
    let ncells = (nx * ny) as usize * nl;
    let mut r = REUSE.lock().unwrap();
    r.cells.resize(ncells, Cell::default());
    r.gen = r.gen.wrapping_add(1);
    let gen = r.gen;
    r.heap.clear();
    let Reuse { cells, heap, gen: _gen } = &mut *r;
    // quantification : tout le A* tourne en entiers u32, q = grid/64 mm
    let q = p.grid / 64.0;
    let wq = p.heuristic_weight / q;
    macro_rules! rd_pen_fx { ($i:expr) => { if cells[$i].gen == gen { cells[$i].pen } else { 0u32 } } }
    // prefill : on invalide aussi g (bit G_VALID) pour que la cellule ne soit
    // pas prise pour une cellule déjà visitée de l'appel courant
    macro_rules! wr_pen_fx { ($i:expr, $v:expr) => { cells[$i].pen = $v; cells[$i].g = 0; cells[$i].gen = gen; } }
    macro_rules! wr_own { ($i:expr, $v:expr) => { cells[$i].own = $v; cells[$i].g = 0; cells[$i].gen = gen; } }
    let idx = |x: i64, y: i64, l: usize| ((x * ny + y) as usize) * nl + l;
    // base outline/cutouts : COMPUTED once for all (static BASE), key = cells
    let clr_cells = (p.clearance / p.grid).ceil().max(0.0) as i64;
    // marge de demi-diagonale de cellule : tout point d'un segment entre deux
    // centres de cellules libres (8-connexe) est à moins de hd_mm d'une extrémité,
    // donc bloquer les cellules dont le centre est à moins de (seuil + hd_mm)
    // de l'obstacle garantit qu'aucun segment tracé ne viole le DRC.
    // Marge de rastérisation : la vérification exacte post-A* (Python) attrape
    // les fuites de coin et re-route avec obstacle élargi, donc on garde une
    // marge minimale ici (sinon les couloirs serrés type S1 seraient scellés).
    let hd_mm = 1e-9;
    let hd_cells = 1i64; // ceil(hd_mm / p.grid)
    let gkey = if p.grid_key.is_empty() { p.board_uid.clone() } else { p.grid_key.clone() };
    // base statique = grille prefill (GRID) : outline, cutouts, NPTH, keep-out (owner==1)
    // and components (owner>=2, offset of 1_000_000). COMPUTED ONCE by board (uid).
    {
        let mut b = BASE.lock().unwrap();
        if b.as_ref().map(|(u, c, _)| (u.as_str(), *c)) != Some((gkey.as_str(), ncells)) {
            let mut base = vec![0u32; ncells];
            let bidx = |x: i64, y: i64, l: usize| ((x * ny + y) as usize) * nl + l;
            let g = GRID.lock().unwrap();
            if let Some((uid, gnx, gny, gowner, _)) = g.as_ref().filter(|(u, gnx, gny, _, _)| *u == gkey && *gnx == nx as usize && *gny == ny as usize) {
                for x in 0..nx {
                    for y in 0..ny {
                        let o = gowner[x as usize * gny + y as usize];
                        if o == 1 {
                            for l in 0..nl { base[bidx(x, y, l)] = 1; }
                        }
                        // pads (o >= 1M) : NOT copied from the GRID 2D, they are
                        // written by pad_layers with their masque of layers propre
                        // components (o>=2) : NOT in the base, marquage dynamique (boxes)
                    }
                }
            }
            drop(g);
            // pads with masque of layers : SMD -> its layer, PTH -> all the layers
            // plans (layer_boxes) : statiques -> in the base
            for &(x0, y0, x1, y1, l) in &p.layer_boxes {
                let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
                let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells + hd_cells).min(nx - 1);
                let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
                let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
                for x in ix0..=ix1 { for y in iy0..=iy1 { base[bidx(x, y, l as usize)] = 2; } }  // 2 = plan : interdit aux pistes, traversable en via (anti-pad)
            }
            *b = Some((gkey.clone(), ncells, base));
        }
    }
    let base_guard = BASE.lock().unwrap();
    let base: &Vec<u32> = &base_guard.as_ref().unwrap().2;
    let mut routed_guard = ROUTED.lock().unwrap();
    if routed_guard.as_ref().map(|(u, _)| u.as_str()) != Some(p.board_uid.as_str()) {
        *routed_guard = Some((p.board_uid.clone(), vec![0u32; ncells]));
    }
    let routed: &mut Vec<u32> = &mut routed_guard.as_mut().unwrap().1;
    // halo dynamique des pistes (refcount) : bloque si couvert par un AUTRE net
    let halo_guard = HALO.lock().unwrap();
    let hzero: Vec<u16> = vec![0; ncells];
    let hzero64: Vec<u64> = vec![0; ncells];
    let (hcnt, hmask, hbig) = match halo_guard.as_ref() {
        Some((k, hx, hy, c, m, b)) if k == &gkey && *hx * *hy * nl == ncells => {
            (c.as_slice(), m.as_slice(), b.as_slice())
        }
        _ => (hzero.as_slice(), hzero64.as_slice(), hzero.as_slice()),
    };
    macro_rules! rd_own { ($i:expr) => {{
        let c = cells[$i];
        if c.gen == gen { c.own }
        else if routed[$i] != 0 { routed[$i] }
        else if p.halo_block && p.net_id != 0 && hcnt[$i] > 0 {
            // passable seulement si the halo couvre UNIQUEMENT this net
            let nid = p.net_id;
            let only_mine = if nid < 64 {
                hmask[$i] == (1u64 << nid) && hbig[$i] == 0
            } else {
                hbig[$i] == 1 && hmask[$i] == 0
            };
            if only_mine { base[$i] } else { 1 }  // halo ne débloque jamais la base (cutout/outline)
        }
        else { base[$i] } } } }
    macro_rules! wr_routed { ($i:expr) => { if routed[$i] == 0 { routed[$i] = 1; } } }
    // (ancien block scanline deleted IC-dessous)
    let _ = (clr_cells,);
    // boxes (keepout out prefill) : widened of clearance, in cellules WHOLE, all layers
    for &(x0, y0, x1, y1) in &p.boxes {
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells + hd_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            for l in 0..nl { wr_own!(idx(x, y, l), 1); }
        }}
    }
    // packages components : not bloquent THAT their propre layer (a component
    // SMD not existe physiquement that on top or bottom ; otherwise a mur of packages
    // bloque all the layers internes and no path not existe)
    for &(x0, y0, x1, y1, bl) in &p.comp_boxes {
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells + hd_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        let bl = (bl as usize).min(nl - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            wr_own!(idx(x, y, bl), 1);
        }}
    }
    // pads of ALL nets : blocage RECTANGULAIRE par call (owner), avec le w/2 of the
    // trace in progress ajoute au halo : clearance cuivre-a-cuivre comptée UNE fois
    let w_self = if p.own_w > 0.0 { p.own_w } else {
        p.net_widths.iter().find(|(n, _)| *n == p.net_id).map(|(_, w)| *w).unwrap_or(0.2)
    };
    for &(px, py, pw, ph, prot, nid, mask) in &p.pad_layers {
        if nid == p.net_id { continue; }  // pads du net courant : débloqués par pad_pts
        // blocage OBB exact (rotation comprise) : une cellule est bloquée si son
        // centre est à moins de clearance + w/2 du pad — le DRC mesure la même
        // distance, donc l'A* ne peut plus passer dans un coin de pad tourné
        let need = p.clearance + w_self / 2.0 + hd_mm;
        let rr = prot.to_radians();
        let (ca, sa) = (rr.cos().abs(), rr.sin().abs());
        let ex = (pw * ca + ph * sa) / 2.0 + need;
        let ey = (pw * sa + ph * ca) / 2.0 + need;
        let ix0 = ((px - ex) / p.grid).floor().max(0.0) as i64;
        let ix1 = ((px + ex) / p.grid).ceil().min((nx - 1) as f64) as i64;
        let iy0 = ((py - ey) / p.grid).floor().max(0.0) as i64;
        let iy1 = ((py + ey) / p.grid).ceil().min((ny - 1) as f64) as i64;
        for x in ix0..=ix1 {
            for y in iy0..=iy1 {
                let cxp = x as f64 * p.grid;
                let cyp = y as f64 * p.grid;
                if crate::drc::point_obb_dist(cxp, cyp, px, py, pw, ph, prot) < need {
                    for l in 0..nl {
                        if mask & (1 << l) != 0 {
                            wr_own!(idx(x, y, l), 1_000_000 + nid);
                        }
                    }
                }
            }
        }
    }
    // CORRIDOR in number INTEGER of cellules of grille : r_cells = ceil((w/2+clearance)/grid)
    for &(x1, y1, x2, y2, l, w) in &p.segs {
        // corridor edge-to-edge comme segs_own : + demi-largeur du net en cours,
        // sinon la trace posée frôle à w_self/2 près la trace étrangère (DRC < clearance)
        let r_cells = (((w / 2.0 + w_self / 2.0 + p.clearance + hd_mm) / p.grid).ceil() as i64).max(1);
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        for s in 0..=steps {
            let t = s as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ccx = (cx / p.grid).round() as i64;
            let ccy = (cy / p.grid).round() as i64;
            let ix0 = (ccx - r_cells).max(0);
            let ix1 = (ccx + r_cells).min(nx - 1);
            let iy0 = (ccy - r_cells).max(0);
            let iy1 = (ccy + r_cells).min(ny - 1);
            for x in ix0..=ix1 { for y in iy0..=iy1 {
                let dx = x - ccx; let dy = y - ccy;
                if dx * dx + dy * dy <= r_cells * r_cells {
                    wr_routed!(idx(x, y, l as usize));
                }
            }}
        }
    }
    // segments routed in this batch (with their net) : owner = net_id -> passable for this net
    for &(x1, y1, x2, y2, l, w, owner) in &p.segs_own {
        // corridor edge-to-edge : + half-width of net IN PROGRESS (p.net_id)
        let w_self = p.net_widths.iter().find(|(n, _)| *n == p.net_id).map(|(_, w)| *w).unwrap_or(0.2);
        let rf = ((w / 2.0 + w_self / 2.0 + p.clearance + hd_mm) / p.grid).max(0.5);
        let r_cells = rf.ceil() as i64;
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        for st in 0..=steps {
            let t = st as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ccx = (cx / p.grid).round() as i64;
            let ccy = (cy / p.grid).round() as i64;
            for x in (ccx - r_cells).max(0)..=(ccx + r_cells).min(nx - 1) {
                for y in (ccy - r_cells).max(0)..=(ccy + r_cells).min(ny - 1) {
                    let dx = x - ccx; let dy = y - ccy;
                    if (dx * dx + dy * dy) as f64 <= rf * rf {
                        let k = idx(x, y, l as usize);
                        if routed[k] == 0 { routed[k] = owner; }
                    }
                }
            }
        }
    }
    // vias of others nets (delta) : written directement in the grid ROUTED
    for &(cx, cy, r, mask) in &p.vias {
        // r vient du payload avec pad/2 + clearance + own_w/2 : ne PAS rajouter
        // clr_cells (sinon clearance comptée deux fois -> cercle de via trop grand).
        // rayon en flottant (pas de ceil) : le ceil ajoutait jusqu'à 1 cellule de blocage en trop
        let rf = ((r + hd_mm) / p.grid).max(0.5);
        let r_cells = rf.ceil() as i64;
        let ccx = (cx / p.grid).round() as i64;
        let ccy = (cy / p.grid).round() as i64;
        let ix0 = (ccx - r_cells).max(0);
        let ix1 = (ccx + r_cells).min(nx - 1);
        let iy0 = (ccy - r_cells).max(0);
        let iy1 = (ccy + r_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            let dx = x - ccx; let dy = y - ccy;
            if (dx * dx + dy * dy) as f64 <= rf * rf {
                for l in 0..nl { if mask & (1u32 << l) != 0 { wr_routed!(idx(x, y, l)); } }
            }
        }}
    }
    // segments "souples" (PathFinder) : penalty at place of blocage dur
    for &(x1, y1, x2, y2, l, w, pen0) in &p.soft_segs {
        let rf = ((w / 2.0 + p.clearance + hd_mm) / p.grid).max(0.5);
        let r_cells = rf.ceil() as i64;
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        for s in 0..=steps {
            let t = s as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ccx = (cx / p.grid).round() as i64;
            let ccy = (cy / p.grid).round() as i64;
            let ix0 = (ccx - r_cells).max(0);
            let ix1 = (ccx + r_cells).min(nx - 1);
            let iy0 = (ccy - r_cells).max(0);
            let iy1 = (ccy + r_cells).min(ny - 1);
            for x in ix0..=ix1 { for y in iy0..=iy1 {
                let dx = x - ccx; let dy = y - ccy;
                if (dx * dx + dy * dy) as f64 <= rf * rf {
                    let k = idx(x, y, l as usize);
                    let p0 = rd_pen_fx!(k);
                    wr_pen_fx!(k, p0.saturating_add((pen0 * PEN_SCALE).round() as u32));
                }
            }}
        }
    }
    // historique of congestion : cost additional by cellule
    for &(hx, hy, l, c) in &p.history {
        let (cx, cy) = (((hx / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
                        ((hy / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64);
        let k = idx(cx, cy, l as usize);
        let p0 = rd_pen_fx!(k);
        wr_pen_fx!(k, p0.saturating_add((c * PEN_SCALE).round() as u32));
    }
    let cell = |x: f64, y: f64| -> (i64, i64) {
        (((x / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
         ((y / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64)
    };
    let (sx, sy) = cell(p.start.0, p.start.1);
    let (gx, gy) = cell(p.goal.0, p.goal.1);
    for l in 0..nl { wr_own!(idx(sx, sy, l), 0); wr_own!(idx(gx, gy, l), 0); }
    // components of net current : on unblocks their bbox (they are in the base)
    for &(x0, y0, x1, y1) in &p.unblock_boxes {
        // same marge that the boxes (clr_cells) : on undone the blocage complet,
        // EXCEPT pads of others nets (same component) which remain of interdits
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells + hd_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells - hd_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            for l in 0..nl {
                let k = idx(x, y, l);
                // obstacles (statiques base==1, pads d'autres nets, segments/vias
                // d'autres nets) restent interdits, même dans la bbox du composant
                let o = rd_own!(k);
                if o != 0 && o != p.net_id && !(o >= 1_000_000 && o - 1_000_000 == p.net_id) { continue; }
                wr_own!(k, 0);
            }
        }}
    }
    for &(px, py, pr, pl) in &p.pad_pts {
        let (cx, cy) = cell(px, py);
        let rf = ((pr + hd_mm) / p.grid).max(0.5);
        let r_cells = rf.ceil() as i64; // radius of pad in cellules whole
        for x in (cx - r_cells).max(0)..=(cx + r_cells).min(nx - 1) {
            for y in (cy - r_cells).max(0)..=(cy + r_cells).min(ny - 1) {
                let dx = x - cx; let dy = y - cy;
                if (dx * dx + dy * dy) as f64 <= rf * rf {
                    // not unblocks not the geometry of a other net (segments/vias)
                    let k = idx(x, y, pl as usize);
                    let o = rd_own!(k);
                    if o == 0 || o == p.net_id || (o >= 1_000_000 && o - 1_000_000 == p.net_id) {
                        wr_own!(k, 0);
                    }
                }
            }
        }
    }
    let h = |x: i64, y: i64| ((gx - x) as f64 * p.grid).hypot((gy - y) as f64 * p.grid);
    let sidx = idx(sx, sy, p.start_layer as usize);
    cells[sidx].g = G_VALID; cells[sidx].came = CAME_NONE; cells[sidx].gen = gen;
    {
        let f0 = (p.heuristic_weight * h(sx, sy) / q).round() as u32;
        heap.push(std::cmp::Reverse(((f0 as u64) << 32) | sidx as u64));
    }
    // 8 directions : les diagonales (coût √2) évitent l'escalier d'un segment
    // cellule par cellule ; une diagonale est interdite si l'une des deux
    // cases orthogonales adjacentes est bloquée (pas de coupe de coin).
    let dirs: [(i64, i64, f64); 8] = [
        (1,0,1.0),(-1,0,1.0),(0,1,1.0),(0,-1,1.0),
        (1,1,std::f64::consts::SQRT_2),(-1,1,std::f64::consts::SQRT_2),
        (1,-1,std::f64::consts::SQRT_2),(-1,-1,std::f64::consts::SQRT_2),
    ];
    let goal_l = p.goal_layer.unwrap_or(p.start_layer);
    macro_rules! blocked_at { ($l:expr, $x:expr, $y:expr) => {{
        let o = rd_own!(idx($x, $y, $l as usize));
        (o != 0 && o != p.net_id && !(o >= 1_000_000 && o - 1_000_000 == p.net_id)
         && !(o == 2 && p.allow_plane_passage))
    }} }
    let mut expansions = 0usize;
    let t0 = std::time::Instant::now(); // deadline réelle : time_budget_ms est un VRAI timeout
    let goal_node = loop {
        match heap.pop() {
            None => return Err("nopath"),
            Some(std::cmp::Reverse(key)) => {
                let ci = (key & 0xFFFF_FFFF) as usize;
                let cx = (ci / nl) as i64 / ny;
                let cy = (ci / nl) as i64 % ny;
                let cl = (ci % nl) as u8;
                if cl == goal_l { let gr = (p.goal_r / p.grid).ceil() as i64;
                    if (cx - gx) * (cx - gx) + (cy - gy) * (cy - gy) <= gr * gr { break (cx, cy, cl); } }
                let cc = cells[ci];
                if cc.gen != gen { continue; }
                if cc.g & G_CLOSED != 0 { continue; }
                cells[ci].g = cc.g | G_CLOSED;
                let g_cur = cc.g & G_MASK;
                expansions += 1;
                nexp.store(expansions, std::sync::atomic::Ordering::SeqCst);
                if expansions >= p.max_expansions { return Err("timeout"); }
                if expansions % 64 == 0
                    && t0.elapsed().as_secs_f64() * 1000.0 > p.time_budget_ms { return Err("timeout"); }
                let key_cur = ci as u32;
                for &(dx, dy, cost) in &dirs {
                    let (jx, jy) = (cx + dx, cy + dy);
                    if jx < 0 || jy < 0 || jx >= nx || jy >= ny { continue; }
                    if blocked_at!(cl, jx, jy) { continue; } // case pleine d'un autre net (pad d'un autre net inclus)
                    if dx != 0 && dy != 0 && (blocked_at!(cl, cx + dx, cy) || blocked_at!(cl, cx, cy + dy)) { continue; } // pas de coupe de coin

                    let k2 = idx(jx, jy, cl as usize);
                    let pen_fx = if cells[k2].gen == gen { cells[k2].pen } else { 0 };
                    let plane_fx = if p.allow_plane_passage && rd_own!(k2) == 2 { p.plane_mult } else { 1.0 };
                    let step_q = (cost * p.grid * plane_fx * (1.0 + pen_fx as f64 / PEN_SCALE) / q).round() as u32;
                    let ng_q = g_cur + step_q;
                    let old = if cells[k2].gen == gen && cells[k2].g & G_VALID != 0 { cells[k2].g & G_MASK } else { u32::MAX };
                    if ng_q < old {
                        let keep = if cells[k2].gen == gen { cells[k2].g & G_CLOSED } else { 0 };
                        cells[k2].g = keep | G_VALID | ng_q;
                        cells[k2].came = key_cur;
                        cells[k2].gen = gen;
                        let f_q = ng_q + (h(jx, jy) * wq).round() as u32;
                        heap.push(std::cmp::Reverse(((f_q as u64) << 32) | k2 as u64));
                    }
                }
                if p.allow_via {
                    for ol in 0..nl as u8 {
                        if ol == cl { continue; }
                        // le pad du via existe sur TOUTES les couches qu'il traverse :
                        // il faut qu'il soit libre sur chacune, pas seulement sur la cible
                        let (la, lb) = if cl < ol { (cl, ol) } else { (ol, cl) };
                        let mut via_ok = true;
                        for cll in la..=lb {
                            let ov = rd_own!(idx(cx, cy, cll as usize));
                            if ov == 2 { continue; } // plan d'un autre net : traversable en via (anti-pad)
                            if ov != 0 && ov != p.net_id && !(ov >= 1_000_000 && ov - 1_000_000 == p.net_id) {
                                via_ok = false;
                                break;
                            }
                        }
                        if !via_ok { continue; }
                        let span = (ol as i64 - cl as i64).abs() as f64;
                        let ng_q = g_cur + (p.via_cost * span / q).round() as u32;
                        let k2 = idx(cx, cy, ol as usize);
                        let old = if cells[k2].gen == gen && cells[k2].g & G_VALID != 0 { cells[k2].g & G_MASK } else { u32::MAX };
                        if ng_q < old {
                            let keep = if cells[k2].gen == gen { cells[k2].g & G_CLOSED } else { 0 };
                            cells[k2].g = keep | G_VALID | ng_q;
                            cells[k2].came = key_cur;
                            cells[k2].gen = gen;
                            let f_q = ng_q + (h(cx, cy) * wq).round() as u32;
                            heap.push(std::cmp::Reverse(((f_q as u64) << 32) | k2 as u64));
                        }
                    }
                }
            }
        }
    };
    // reconstruction (came aplati : on remonte les indices de cellules, valides
    // seulement si gen == gen courante)
    let decode = |c: usize| { let l = (c % nl) as u8; let cell = c / nl; ((cell as i64 / ny), (cell as i64 % ny), l) };
    let mut path: Vec<(i64, i64, u8)> = vec![goal_node];
    let mut cur = idx(goal_node.0, goal_node.1, goal_node.2 as usize);
    loop {
        let c = cells[cur];
        if c.gen != gen || c.g & G_VALID == 0 || c.came == CAME_NONE { break; }
        let prev = c.came as usize;
        path.push(decode(prev));
        cur = prev;
    }
    path.reverse();
    let mut segments = Vec::new();
    let mut vias = Vec::new();
    let mut i = 0usize;
    while i + 1 < path.len() {
        let mut j = i;
        while j + 1 < path.len() && path[j + 1].2 == path[i].2 { j += 1; }
        let layer = lname(&p, path[i].2);
        // simplifie collinear
        let pts: Vec<(f64, f64)> = (i..=j).map(|k| (offx + path[k].0 as f64 * p.grid, offy + path[k].1 as f64 * p.grid)).collect();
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
            vias.push(Via { x: offx + path[j].0 as f64 * p.grid, y: offy + path[j].1 as f64 * p.grid,
                           from_layer: lname(&p, path[j].2), to_layer: lname(&p, path[j + 1].2) });
        }
        i = if j + 1 < path.len() && path[j + 1].2 != path[i].2 { j + 1 } else { j };
        if i <= j { i = j + 1; }
    }
    Ok(Out { segments, vias, expansions })
}


// ---------- Routing batch : the boucle nets tourne in Rust ----------
#[derive(Deserialize)]
struct NetJob {
    name: String,
    net_id: u32,
    #[serde(default)] width: Option<f64>,
    // pairs (sx, sy, gx, gy, start_layer) to router for this net
    pairs: Vec<(f64, f64, f64, f64, u8)>,
}
#[derive(Deserialize)]
struct AllPayload {
    #[serde(flatten)]
    base: serde_json::Value,
    #[serde(default)] nets: Vec<NetJob>,
    #[serde(default)] budget_ms: f64, // budget total of la batch (0 = illimité)
    // mode "state" : route() recoit le state brut + nets à router (vide = tous
    // les routables) + remove = nets à enlever avant (rip-up)
    #[serde(default)] state: Option<serde_json::Value>,
    #[serde(default)] route_nets: Option<Vec<String>>,
    #[serde(default)] remove: Vec<String>,
    #[serde(default)] grid: f64,
    #[serde(default = "default_engine")] engine: String, // "astar" | "pns"
}
fn default_engine() -> String { "astar".into() }

#[pyfunction]
fn route(payload: &str, progress: PyObject) -> PyResult<String> {
    let mut ap: AllPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    // mode state brut : tout le routage (plusieurs nets / un seul) se fait ici,
    // via le même A* interne — aucune logique de routage côté Python
    if let Some(st) = ap.state.take() {
        return router::route_from_state(&st, ap.route_nets.as_deref(), &ap.remove, ap.grid, &ap.engine);
    }
    let base_payload: Payload = serde_json::from_value(ap.base.clone())
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut ap_base = base_payload;
    let total = ap.nets.len();
    let mut results: Vec<serde_json::Value> = Vec::new();
    let t_batch = std::time::Instant::now();
    let mut last_cb = std::time::Instant::now();
    let mut last_pct = -1i64;
    // segments already routed during this batch : re-marked in ROUTED via p.segs
    let mut acc_segs: Vec<(f64, f64, f64, f64, u8, f64, u32)> = Vec::new();
    // width propre by net : corridor of segments already routed = w/2 + w_self/2 + clearance
    let net_widths: std::collections::HashMap<u32, f64> = ap.nets.iter()
        .map(|j| (j.net_id, j.width.unwrap_or(0.2))).collect();
    ap_base.net_widths = net_widths.iter().map(|(k, v)| (*k, *v)).collect();
    for (i, job) in ap.nets.iter().enumerate() {
        let t0 = std::time::Instant::now();
        // budget total épuisé : the nets restants sont marqués en échec sans A*
        if ap.budget_ms > 0.0 && t_batch.elapsed().as_secs_f64() * 1000.0 >= ap.budget_ms {
            results.push(serde_json::json!({
                "name": job.name, "ok": false, "segments": [], "vias": [],
                "expansions": 0usize, "ms": 0.0,
            }));
            continue;
        }
        let w_job = job.width.unwrap_or(0.2);
        let mut segments = Vec::new();
        let mut vias = Vec::new();
        let mut expansions = 0usize;
        let mut ok = true;
        for &(sx, sy, gx, gy, sl) in &job.pairs {
            // budget total aussi entre les paires d'un même net (un rail a des
            // dizaines of pads : ne not bloque pas sur la première paire lente)
            if ap.budget_ms > 0.0 && t_batch.elapsed().as_secs_f64() * 1000.0 >= ap.budget_ms {
                ok = false;
                break;
            }
            let mut p = ap_base.clone();
            p.start = (sx, sy);
            p.goal = (gx, gy);
            p.start_layer = sl;
            p.net_id = job.net_id;
            p.segs_own = acc_segs.clone(); // routed in this batch, owner=net_id
            match astar_core(p) {
                Err(_) => { ok = false; }
                Ok(out) => {
                    expansions += out.expansions;
                    for mut seg in out.segments {
                        seg.width_mm = w_job; // width real of net (not the default 0.2)
                        let l = ap_base.layer_names.iter().position(|n| *n == seg.layer).unwrap_or(0) as u8;
                        acc_segs.push((seg.from[0], seg.from[1], seg.to[0], seg.to[1], l, seg.width_mm, job.net_id));
                        segments.push(seg);
                    }
                    vias.extend(out.vias);
                }
            }
        }
        results.push(serde_json::json!({
            "name": job.name, "ok": ok,
            "segments": segments, "vias": vias,
            "expansions": expansions,
            "ms": t0.elapsed().as_secs_f64() * 1000.0,
        }));
        // callback of progression : all the ~1 s OR to each % integer changeant,
        // with the state of net (ok) — garantit a call to the state final same in FAILURE
        let pct = ((i + 1) as f64 * 100.0 / total.max(1) as f64) as i64;
        if last_cb.elapsed().as_secs_f64() >= 1.0 || pct != last_pct {
            last_cb = std::time::Instant::now();
            last_pct = pct;
            Python::with_gil(|py| {
                let _ = progress.call1(py, (i + 1, total, job.name.as_str(), ok));
            });
        }
    }
    Ok(serde_json::to_string(&results).unwrap())
}

// ---------- Grille of occupation pre-remplie by placement ----------
// owner by cellule to the grid common (board.grid_mm) : 0 = libre, 1 = obstacle
// statique (out outline / Cutout / keep-out), i+2 = component i. Buffered in Rust
// (a seule times after placement), buffer statique reused : no allocation then.
#[derive(Deserialize)]
struct GridPayload {
    width: f64, height: f64, grid: f64,
    #[serde(default)] outline: Vec<(f64, f64)>,
    #[serde(default)] cutouts: Vec<Vec<(f64, f64)>>,
    #[serde(default)] keep_out: Vec<(f64, f64, f64, f64)>,
    #[serde(default)] refs: Vec<String>,
    #[serde(default)] boxes: Vec<(f64, f64, f64, f64)>, // x0,y0,x1,y1 by component, same ordre that refs
    #[serde(default)] npth_circles: Vec<(f64, f64, f64)>, // x,y,radius : written in the grid (owner=1)
    #[serde(default)] pad_circles: Vec<(f64, f64, f64, u32)>, // pads (x,y,r,nid) : owner = 1M + nid (interdit except for this net)
    #[serde(default)] pad_rects: Vec<(f64, f64, f64, f64, u32)>, // pads rect (x,y,w,h,nid) : blocage exact, not a circle
    #[serde(default)] board_uid: String,
    #[serde(default)] grid_key: String, // board_uid + version : key of cache statique GRID
    #[serde(default)] clearance: f64, // marge of clearance around outline/Cutout/NPTH
    #[serde(default)] n_layers: usize,
}
static GRID: std::sync::Mutex<Option<(String, usize, usize, Vec<u32>, Vec<String>)>> = std::sync::Mutex::new(None);

#[pyfunction]
fn prefill_grid(payload: &str) -> PyResult<String> {
    let p: GridPayload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nx = (p.width / p.grid).round() as usize + 1;
    let ny = (p.height / p.grid).round() as usize + 1;
    // garde-fou anti-OOM : the grid of occupation is capped Side Python
    // (occupancy_grid_mm) ; here on refuse proprement at-beyond of 256 M cellules
    // (100x55 mm to 0.001 mm = 5.5 G cellules x 4 o = 22 Go -> crash before fix).
    if nx.saturating_mul(ny) > 256_000_000 {
        return Err(pyo3::exceptions::PyValueError::new_err(format!(
            "prefill_grid: grille too fine ({}x{} cellules) ; call occupancy_grid_mm", nx, ny)));
    }
    let mut owner = vec![0u32; nx * ny];
    // obstacles of abord (pre-filter permissif) : out outline / Cutout / keep-out
    // Remplissage par SCANLINE (O(pixels + sommets*lignes)) au lieu de point_in_poly
    // par cellule (O(pixels*sommets)) ; la marge of clearance est une dilatation 1D
    // (distance de Chebyshev, conservative) : the jugement final reste géométrique
    // exact en Python (DRC).
    let clr_cells = (p.clearance / p.grid).ceil().max(0.0) as i64;
    let clr_mm = clr_cells as f64 * p.grid;
    // Marge exacte (dist_point_poly) mais seulement pour les pixels de la bbox
    // élargie de la marge -> O(bbox*sommets) au lieu de O(grille*sommets).
    let mut mark_poly = |poly: &[(f64, f64)], invert: bool| {
        let (mut x0, mut y0, mut x1, mut y1) = (f64::MAX, f64::MAX, f64::MIN, f64::MIN);
        for &(px, py) in poly {
            x0 = x0.min(px); y0 = y0.min(py); x1 = x1.max(px); y1 = y1.max(py);
        }
        let ix0 = ((x0 - clr_mm) / p.grid).floor().max(0.0) as usize;
        let ix1 = ((x1 + clr_mm) / p.grid).ceil().min((nx - 1) as f64) as usize;
        let iy0 = ((y0 - clr_mm) / p.grid).floor().max(0.0) as usize;
        let iy1 = ((y1 + clr_mm) / p.grid).ceil().min((ny - 1) as f64) as usize;
        for x in ix0..=ix1 {
            for y in iy0..=iy1 {
                let (px, py) = (x as f64 * p.grid, y as f64 * p.grid);
                let inside = point_in_poly(px, py, poly);
                let d = dist_point_poly(px, py, poly);
                // outline (invert=true) : bloque si hors ou a moins de clr du bord ;
                // cutout (invert=false) : bloque si dedans ou a moins de clr du bord
                let blocked = if invert { !inside || d < clr_mm } else { inside || d < clr_mm };
                if blocked { owner[x * ny + y] = 1; }
            }
        }
    };
    if !p.outline.is_empty() {
        mark_poly(&p.outline, true);
    }
    for c in &p.cutouts {
        mark_poly(c, false);
    }
    for &(cx, cy, r) in &p.npth_circles {
        let r_cells = (r / p.grid).ceil().max(1.0) as i64; // r inclut already the marge, arrondi in cellules
        let ccx = (cx / p.grid).round() as i64;
        let ccy = (cy / p.grid).round() as i64;
        for x in (ccx - r_cells).max(0)..=(ccx + r_cells).min(nx as i64 - 1) {
            for y in (ccy - r_cells).max(0)..=(ccy + r_cells).min(ny as i64 - 1) {
                let dx = x - ccx; let dy = y - ccy;
                if dx * dx + dy * dy <= r_cells * r_cells {
                    owner[x as usize * ny + y as usize] = 1;
                }
            }
        }
    }
    for &(cx, cy, w, h, nid) in &p.pad_rects {
        // blocage rectangulaire exact + marge clearance (in cellules, arrondi SUP)
        let hw = (w / 2.0 + p.clearance) / p.grid;
        let hh = (h / 2.0 + p.clearance) / p.grid;
        let ccx = (cx / p.grid).round() as i64;
        let ccy = (cy / p.grid).round() as i64;
        let rx = hw.ceil().max(1.0) as i64;
        let ry = hh.ceil().max(1.0) as i64;
        for x in (ccx - rx).max(0)..=(ccx + rx).min(nx as i64 - 1) {
            for y in (ccy - ry).max(0)..=(ccy + ry).min(ny as i64 - 1) {
                if owner[x as usize * ny + y as usize] == 0 {
                    owner[x as usize * ny + y as usize] = 1_000_000 + nid;
                }
            }
        }
    }
    for &(cx, cy, r, nid) in &p.pad_circles {
        let r_cells = ((r + p.clearance) / p.grid).ceil().max(1.0) as i64;
        let ccx = (cx / p.grid).round() as i64;
        let ccy = (cy / p.grid).round() as i64;
        for x in (ccx - r_cells).max(0)..=(ccx + r_cells).min(nx as i64 - 1) {
            for y in (ccy - r_cells).max(0)..=(ccy + r_cells).min(ny as i64 - 1) {
                let dx = x - ccx; let dy = y - ccy;
                if dx * dx + dy * dy <= r_cells * r_cells {
                    // pad : owner = 1M + net_id -> interdit for the others nets, unblockable for the sien.
                    // a cellule already blocked (outline/Cutout/NPTH, owner=1) REMAINS blocked :
                    // same the pad of this net not doit not CAN router in the marge of Cutout.
                    if owner[x as usize * ny + y as usize] == 0 {
                        owner[x as usize * ny + y as usize] = 1_000_000 + nid;
                    }
                }
            }
        }
    }
    for &(x0, y0, x1, y1) in &p.keep_out {
        let ix0 = (x0 / p.grid).floor().max(0.0) as usize;
        let ix1 = ((x1 / p.grid).ceil() as usize).min(nx - 1);
        let iy0 = (y0 / p.grid).floor().max(0.0) as usize;
        let iy1 = ((y1 / p.grid).ceil() as usize).min(ny - 1);
        for x in ix0..=ix1 {
            for y in iy0..=iy1 {
                owner[x * ny + y] = 1;
            }
        }
    }
    // components then, seulement on cellules libres
    for (i, &(x0, y0, x1, y1)) in p.boxes.iter().enumerate() {
        let cid = (i + 2) as u32;
        let ix0 = (x0 / p.grid).floor().max(0.0) as usize;
        let ix1 = ((x1 / p.grid).ceil() as usize).min(nx - 1);
        let iy0 = (y0 / p.grid).floor().max(0.0) as usize;
        let iy1 = ((y1 / p.grid).ceil() as usize).min(ny - 1);
        for x in ix0..=ix1 {
            for y in iy0..=iy1 {
                if owner[x * ny + y] == 0 {
                    owner[x * ny + y] = cid;
                }
            }
        }
    }
    let gkey = if p.grid_key.is_empty() { p.board_uid.clone() } else { p.grid_key.clone() };
    *GRID.lock().unwrap() = Some((gkey.clone(), nx, ny, owner, p.refs));
    Ok(format!("{{\"nx\": {}, \"ny\": {}}}", nx, ny))
}

// Candidats DRC from the grid : components out outline (cellule to 1 in their bbox)
// and pairs of components adjacents. The jugement final remains geometric exact (Python).
#[derive(Deserialize)]
struct HaloPayload {
    width: f64, height: f64, grid: f64, clearance: f64,
    #[serde(default)] board_uid: String,
    #[serde(default)] grid_key: String,
    #[serde(default)] remove: bool,
    #[serde(default)] n_layers: usize,
    segs: Vec<(f64, f64, f64, f64, f64, u8, u32)>, // x1,y1,x2,y2,w,layer,nid
}

#[pyfunction]
fn halo_mark(payload: &str) -> PyResult<String> {
    let p: HaloPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nx = (p.width / p.grid).round() as usize + 1; // meme formule que astar_core
    let ny = (p.height / p.grid).round() as usize + 1;
    let nl = p.n_layers.max(1);
    let cells = nx.saturating_mul(ny).saturating_mul(nl);
    // garde-fou anti-OOM (meme cap que prefill_grid) : la grille de halo suit
    // la grille de routage ; une grille board en nm serait fatale ici
    if cells > 256_000_000 {
        return Err(pyo3::exceptions::PyValueError::new_err(format!(
            "halo_mark: grille too fine ({}x{}x{} cellules)", nx, ny, nl)));
    }
    let key = if p.grid_key.is_empty() { p.board_uid.clone() } else { p.grid_key.clone() };
    let mut h = HALO.lock().unwrap();
    if h.as_ref().map(|(k, _, _, _, _, _)| k.as_str()) != Some(key.as_str())
        || h.as_ref().map(|(_, x, y, _, _, _)| (*x, *y)) != Some((nx, ny))
    {
        *h = Some((key.clone(), nx, ny, vec![0u16; cells], vec![0u64; cells], vec![0u16; cells]));
    }
    let (_, _, _, cnt, mask, big) = h.as_mut().unwrap();
    let idx = |x: i64, y: i64, l: usize| ((x * ny as i64 + y) as usize) * nl + l;
    let clr = p.clearance;
    for &(x1, y1, x2, y2, w, l, nid) in &p.segs {
        // corridor bord-a-bord : w/2 (segment) + clearance + w/2 (piste a venir)
        let rf = ((w + clr + p.grid * std::f64::consts::FRAC_1_SQRT_2) / p.grid).max(0.5);
        let r_cells = rf.ceil() as i64;
        let len = ((x2 - x1).hypot(y2 - y1)).max(p.grid);
        let steps = (len / (p.grid / 2.0)).ceil() as i64;
        let l = (l as usize).min(nl - 1);
        for s in 0..=steps {
            let t = s as f64 / steps as f64;
            let (cx, cy) = (x1 + t * (x2 - x1), y1 + t * (y2 - y1));
            let ccx = (cx / p.grid).round() as i64;
            let ccy = (cy / p.grid).round() as i64;
            for x in (ccx - r_cells).max(0)..=(ccx + r_cells).min(nx as i64 - 1) {
                for y in (ccy - r_cells).max(0)..=(ccy + r_cells).min(ny as i64 - 1) {
                    let dx = x - ccx;
                    let dy = y - ccy;
                    if (dx * dx + dy * dy) as f64 > rf * rf { continue; }
                    let i = idx(x, y, l);
                    if p.remove {
                        if cnt[i] > 0 { cnt[i] -= 1; }
                        if nid < 64 { mask[i] &= !(1u64 << nid); }
                        else if big[i] > 0 { big[i] -= 1; }
                    } else {
                        cnt[i] += 1;
                        if nid < 64 { mask[i] |= 1u64 << nid; } else { big[i] += 1; }
                    }
                }
            }
        }
    }
    let total: u64 = cnt.iter().map(|&c| c as u64).sum();
    Ok(format!("{{\"halo_cells\": {}}}", total))
}

#[pyfunction]
fn halo_clear() -> PyResult<String> {
    *HALO.lock().unwrap() = None;
    Ok("{}".to_string())
}

/// Vide la grille ROUTED si elle correspond au board_uid donné : le prochain
/// appel astar recrée une grille vierge pour ce uid et le payload Python
/// renvoie alors TOUS les segments courants (resend complet, voir
/// router_rust._rust_routed_uid). Utilisé après un rip-up.
/// Vérification EXACTE (géométrie continue) d'un chemin contre les obstacles
/// du payload (pads OBB, segments, vias) — appelé post-A* pour garantir
/// qu'aucun segment rendu ne viole la clearance. Retourne la liste des
/// obstacles en violation [{kind, idx, miss}].
#[pyfunction]
fn verify_path(payload: &str) -> PyResult<String> {
    #[derive(Deserialize)]
    struct V { #[serde(default)] segments: Vec<(f64, f64, f64, f64, u8, f64)> } // x1,y1,x2,y2,layer,w
    #[derive(Deserialize)]
    struct P {
        #[serde(default)] n_layers: usize,
        #[serde(default)] clearance: f64,
        pad_layers: Vec<(f64, f64, f64, f64, f64, u32, u32)>,
        #[serde(default)] segs: Vec<(f64, f64, f64, f64, u8, f64)>,
        #[serde(default)] vias: Vec<(f64, f64, f64, u32)>,
        #[serde(default)] net_id: u32,
        #[serde(default)] own_w: f64,
        segments: Vec<(f64, f64, f64, f64, u8, f64)>,
    }
    #[derive(Serialize)]
    struct Bad { kind: String, idx: usize, miss: f64 }
    let mut p: P = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let clr = p.clearance;
    let nl = p.n_layers.max(1);
    let mut out: Vec<Bad> = Vec::new();
    for (x1, y1, x2, y2, l, w) in &p.segments {
        let l = (*l as usize).min(nl - 1);
        let w = *w;
        // pads
        for (i, &(px, py, pw, ph, prot, nid, mask)) in p.pad_layers.iter().enumerate() {
            if nid == p.net_id || mask & (1u32 << l) == 0 { continue; }
            // distance segment-OBB par échantillonnage dense
            let len = (*x2 - *x1).hypot(*y2 - *y1).max(1e-9);
            let steps = ((len / 0.05).ceil() as i64).max(2);
            let mut dmin = f64::INFINITY;
            for k in 0..=steps {
                let t = k as f64 / steps as f64;
                let cx = *x1 + t * (*x2 - *x1);
                let cy = *y1 + t * (*y2 - *y1);
                let d = crate::drc::point_obb_dist(cx, cy, px, py, pw, ph, prot);
                if d < dmin { dmin = d; }
            }
            let miss = w / 2.0 + clr - dmin;
            if miss > 1e-9 { out.push(Bad { kind: "pad".into(), idx: i, miss }); }
        }
        // segments
        for (i, &(ax, ay, bx, by, l2, w2)) in p.segs.iter().enumerate() {
            if (l2 as usize) != l { continue; }
            let d = seg_seg_dist(*x1, *y1, *x2, *y2, ax, ay, bx, by);
            let miss = w / 2.0 + w2 / 2.0 + clr - d;
            if miss > 1e-9 { out.push(Bad { kind: "seg".into(), idx: i, miss }); }
        }
        // vias
        for (i, &(vx, vy, vr, _mask)) in p.vias.iter().enumerate() {
            let d = point_seg_dist(vx, vy, *x1, *y1, *x2, *y2);
            let miss = w / 2.0 + vr + clr - d;
            if miss > 1e-9 { out.push(Bad { kind: "via".into(), idx: i, miss }); }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

fn seg_seg_dist(x1: f64, y1: f64, x2: f64, y2: f64, x3: f64, y3: f64, x4: f64, y4: f64) -> f64 {
    let d = |px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64| point_seg_dist(px, py, ax, ay, bx, by);
    d(x1, y1, x3, y3, x4, y4)
        .min(d(x2, y2, x3, y3, x4, y4))
        .min(d(x3, y3, x1, y1, x2, y2))
        .min(d(x4, y4, x1, y1, x2, y2))
        .min(if segs_intersect(x1, y1, x2, y2, x3, y3, x4, y4) { 0.0 } else { f64::INFINITY })
}

fn point_seg_dist(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let dx = bx - ax; let dy = by - ay;
    let l2 = dx * dx + dy * dy;
    let t = if l2 <= 0.0 { 0.0 } else { (((px - ax) * dx + (py - ay) * dy) / l2).clamp(0.0, 1.0) };
    (px - (ax + t * dx)).hypot(py - (ay + t * dy))
}

fn segs_intersect(x1: f64, y1: f64, x2: f64, y2: f64, x3: f64, y3: f64, x4: f64, y4: f64) -> bool {
    let o = |ax: f64, ay: f64, bx: f64, by: f64, cx: f64, cy: f64| (by - ay) * (cx - bx) - (bx - ax) * (cy - by);
    let d1 = o(x3, y3, x4, y4, x1, y1);
    let d2 = o(x3, y3, x4, y4, x2, y2);
    let d3 = o(x1, y1, x2, y2, x3, y3);
    let d4 = o(x1, y1, x2, y2, x4, y4);
    ((d1 > 0.0) != (d2 > 0.0)) && ((d3 > 0.0) != (d4 > 0.0))
}

#[pyfunction]
fn routed_debug() -> PyResult<String> {
    let r = ROUTED.lock().unwrap();
    match r.as_ref() {
        Some((u, v)) => Ok(format!("{{\"uid\":\"{}\",\"cells\":{}}}", u, v.iter().filter(|&&x| x != 0).count())),
        None => Ok("{\"uid\":null}".to_string()),
    }
}

#[pyfunction]
fn routed_reset(payload: &str) -> PyResult<String> {
    #[derive(Deserialize)]
    struct P { #[serde(default)] board_uid: String }
    let p: P = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let mut r = ROUTED.lock().unwrap();
    if r.as_ref().map(|(u, _)| u.as_str()) == Some(p.board_uid.as_str()) {
        *r = None;
    }
    Ok("{}".to_string())
}

#[pyfunction]
fn halo_info() -> PyResult<String> {
    let h = HALO.lock().unwrap();
    match h.as_ref() {
        Some((k, nx, ny, c, _, _)) => Ok(format!(
            "{{\"key\": \"{}\", \"nx\": {}, \"ny\": {}, \"cells\": {}, \"sum\": {}}}",
            k, nx, ny, c.len(), c.iter().map(|&x| x as u64).sum::<u64>())),
        None => Ok("{\"key\": null, \"nx\": 0, \"ny\": 0, \"cells\": 0, \"sum\": 0}".to_string()),
    }
}

#[pyfunction]
fn grid_candidates() -> PyResult<String> {
    let g = GRID.lock().unwrap();
    let Some((_uid, nx, ny, owner, refs)) = g.as_ref() else { return Ok("[]".to_string()); };
    let (nx, ny) = (*nx, *ny);
    let mut out: Vec<serde_json::Value> = Vec::new();
    // pairs adjacentes of owners distincts >= 2
    let mut seen = std::collections::HashSet::new();
    for x in 0..nx {
        for y in 0..ny {
            let a = owner[x * ny + y];
            if a < 2 || a >= 1_000_000 { continue; } // pads (>= 1M) exclus : not components
            for (dx, dy) in [(1usize, 0usize), (0, 1)] {
                let (x2, y2) = (x + dx, y + dy);
                if x2 >= nx || y2 >= ny { continue; }
                let b = owner[x2 * ny + y2];
                if b >= 2 && b < 1_000_000 && b != a {
                    let pair = if a < b { (a, b) } else { (b, a) };
                    if seen.insert(pair) {
                        out.push(serde_json::json!([refs[(pair.0 - 2) as usize], refs[(pair.1 - 2) as usize]]));
                    }
                }
            }
        }
    }
    Ok(serde_json::to_string(&out).unwrap())
}

pub mod drc;
pub mod pns;
#[path = "route.rs"]
pub mod router;

pub fn point_seg_dist_pub(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let dx = bx - ax; let dy = by - ay;
    let l2 = dx * dx + dy * dy;
    let t = if l2 <= 0.0 { 0.0 } else { (((px - ax) * dx + (py - ay) * dy) / l2).clamp(0.0, 1.0) };
    (px - (ax + t * dx)).hypot(py - (ay + t * dy))
}

pub fn seg_seg_dist_pub(x1: f64, y1: f64, x2: f64, y2: f64, x3: f64, y3: f64, x4: f64, y4: f64) -> f64 {
    let d = |px: f64, py: f64| point_seg_dist_pub(px, py, x3, y3, x4, y4);
    let mut best = d(x1, y1).min(d(x2, y2));
    best = best.min(point_seg_dist_pub(x3, y3, x1, y1, x2, y2)).min(point_seg_dist_pub(x4, y4, x1, y1, x2, y2));
    if best <= 0.0 { return 0.0; }
    // intersection ?
    let o = |ax: f64, ay: f64, bx: f64, by: f64, cx: f64, cy: f64| (by - ay) * (cx - bx) - (bx - ax) * (cy - by);
    let (d1, d2, d3, d4) = (o(x3,y3,x4,y4,x1,y1), o(x3,y3,x4,y4,x2,y2), o(x1,y1,x2,y2,x3,y3), o(x1,y1,x2,y2,x4,y4));
    if ((d1 > 0.0) != (d2 > 0.0)) && ((d3 > 0.0) != (d4 > 0.0)) { return 0.0; }
    best
}

/// Marque des segments dans ROUTED avec owner=nid (passables pour ce net).
pub fn mark_own_routed(board_uid: &str, width: f64, height: f64, grid: f64, clearance: f64,
                        own_w: f64, n_layers: usize, nid: u32, segs: &[(f64, f64, f64, f64, u8, f64)]) {
    let nx = (width / grid).round() as i64 + 1;
    let ny = (height / grid).round() as i64 + 1;
    let nl = n_layers.max(1);
    let mut g = ROUTED.lock().unwrap();
    if g.as_ref().map(|(u, _)| u.as_str()) != Some(board_uid) {
        *g = Some((board_uid.to_string(), vec![0u32; (nx * ny) as usize * nl]));
    }
    let routed = &mut g.as_mut().unwrap().1;
    let idx = |x: i64, y: i64, l: usize| ((x * ny + y) as usize) * nl + l;
    let w_self = if own_w > 0.0 { own_w } else { 0.2 };
    for &(x1, y1, x2, y2, l, w) in segs {
        let rf = ((w / 2.0 + w_self / 2.0 + clearance) / grid).max(0.5);
        let r_cells = rf.ceil() as i64;
        let len = ((x2 - x1).hypot(y2 - y1)).max(grid);
        let steps = (len / (grid / 2.0)).ceil() as i64;
        for st in 0..=steps {
            let t = st as f64 / steps as f64;
            let ccx = ((x1 + t * (x2 - x1)) / grid).round() as i64;
            let ccy = ((y1 + t * (y2 - y1)) / grid).round() as i64;
            for x in (ccx - r_cells).max(0)..=(ccx + r_cells).min(nx - 1) {
                for y in (ccy - r_cells).max(0)..=(ccy + r_cells).min(ny - 1) {
                    let dx = x - ccx; let dy = y - ccy;
                    if (dx * dx + dy * dy) as f64 <= rf * rf {
                        let k = idx(x, y, l as usize);
                        if routed[k] == 0 { routed[k] = nid; }
                    }
                }
            }
        }
    }
}

/// Vide ROUTED si uid correspond (rip-up) — le prochain route_nets resend tout.
pub fn routed_reset_uid(uid: &str) {
    let mut r = ROUTED.lock().unwrap();
    if r.as_ref().map(|(u, _)| u.as_str()) == Some(uid) { *r = None; }
}

#[pymodule]
fn pcbc_rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(drc::drc_check, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_connectivity, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_planes, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_routing, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_extensions, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_placement, m)?)?;
    m.add_function(wrap_pyfunction!(astar_route, m)?)?;
    m.add_function(wrap_pyfunction!(route, m)?)?;
    m.add_function(wrap_pyfunction!(auto_place, m)?)?;
    m.add_function(wrap_pyfunction!(prefill_grid, m)?)?;
    m.add_function(wrap_pyfunction!(halo_mark, m)?)?;
    m.add_function(wrap_pyfunction!(halo_info, m)?)?;
    m.add_function(wrap_pyfunction!(halo_clear, m)?)?;
    m.add_function(wrap_pyfunction!(routed_reset, m)?)?;
    m.add_function(wrap_pyfunction!(routed_debug, m)?)?;
    m.add_function(wrap_pyfunction!(verify_path, m)?)?;
    m.add_function(wrap_pyfunction!(router::unroute, m)?)?;
    m.add_function(wrap_pyfunction!(grid_candidates, m)?)?;
    Ok(())
}

#[derive(Deserialize)]
struct PlacePayload {
    width: f64, height: f64, grid: f64, clearance: f64,
    refs: Vec<String>,
    fixed: Vec<String>,
    sizes: Vec<(f64, f64)>,                 // w,h by ref (same ordre that refs)
    neighbors: Vec<Vec<usize>>,             // indices of refs voisins (signaux)
    #[serde(default)] power_neighbors: Vec<Vec<usize>>, // voisins of same rail of alim (attraction strengthened)
    #[serde(default)] near_neighbors: Vec<Vec<usize>>,  // pairs `near` (attraction forte, poids 0.5)
    init: Vec<(f64, f64)>,                 // position initiale by ref
    #[serde(default)] chain_pins: Vec<usize>, // indices of membres of a chaîne seedés sur the contour : rappel élastique vers init
    #[serde(default)] rots: Vec<f64>,      // rotation initiale (degrees) by ref
    #[serde(default)] outline: Vec<(f64, f64)>,   // outline aplati ; vide = rectangle width×height
    #[serde(default)] cutouts: Vec<Vec<(f64, f64)>>, // Cutouts internes (polygons absolus)
    #[serde(default)] npth_circles: Vec<(f64, f64, f64)>, // holes NPTH (x,y,radius+clearance) : interdits at placement
    iterations: usize,
}

#[derive(Serialize)]
struct PlaceOut { pos: Vec<(f64, f64)>, rots: Vec<f64> }

fn poly_centroid(poly: &[(f64, f64)]) -> (f64, f64) {
    // Centroid surfacique (formule of shoelace) ; repli on the moyenne of vertices if area nulle.
    let n = poly.len();
    if n == 0 { return (0.0, 0.0); }
    let (mut a, mut cx, mut cy) = (0.0, 0.0, 0.0);
    for i in 0..n {
        let (x0, y0) = poly[i];
        let (x1, y1) = poly[(i + 1) % n];
        let cross = x0 * y1 - x1 * y0;
        a += cross;
        cx += (x0 + x1) * cross;
        cy += (y0 + y1) * cross;
    }
    a *= 0.5;
    if a.abs() < 1e-12 {
        let sx: f64 = poly.iter().map(|p| p.0).sum();
        let sy: f64 = poly.iter().map(|p| p.1).sum();
        return (sx / n as f64, sy / n as f64);
    }
    (cx / (6.0 * a), cy / (6.0 * a))
}

fn dist_point_seg(px: f64, py: f64, ax: f64, ay: f64, bx: f64, by: f64) -> f64 {
    let dx = bx - ax;
    let dy = by - ay;
    let l2 = dx * dx + dy * dy;
    if l2 < 1e-18 { return (px - ax).hypot(py - ay); }
    let t = (((px - ax) * dx + (py - ay) * dy) / l2).clamp(0.0, 1.0);
    (px - (ax + t * dx)).hypot(py - (ay + t * dy))
}

fn dist_point_poly(px: f64, py: f64, poly: &[(f64, f64)]) -> f64 {
    let n = poly.len();
    (0..n).map(|i| {
        let (ax, ay) = poly[i];
        let (bx, by) = poly[(i + 1) % n];
        dist_point_seg(px, py, ax, ay, bx, by)
    }).fold(f64::INFINITY, f64::min)
}

fn point_in_poly(x: f64, y: f64, poly: &[(f64, f64)]) -> bool {
    let n = poly.len();
    if n < 3 { return false; }
    let mut inside = false;
    let mut j = n - 1;
    for i in 0..n {
        let (xi, yi) = poly[i];
        let (xj, yj) = poly[j];
        if (yi > y) != (yj > y) {
            let xint = (xj - xi) * (y - yi) / (yj - yi) + xi;
            if x < xint { inside = !inside; }
        }
        j = i;
    }
    inside
}

fn obb_corners(x: f64, y: f64, w: f64, h: f64, rot_deg: f64) -> [(f64, f64); 4] {
    let r = rot_deg.to_radians();
    let (c, s) = (r.cos(), r.sin());
    let (hw, hh) = (w / 2.0, h / 2.0);
    [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        .map(|(lx, ly)| (x + lx * c - ly * s, y + lx * s + ly * c))
}

// Overlap OBB-OBB by SAT : Some(mtv) if collision, mtv = vecteur minimal of split.
fn obb_mtv(ax: f64, ay: f64, wa: f64, ha: f64, ra: f64,
           bx: f64, by: f64, wb: f64, hb: f64, rb: f64) -> Option<(f64, f64)> {
    let ra = ra.to_radians();
    let rb = rb.to_radians();
    let ca = obb_corners(ax, ay, wa, ha, ra.to_degrees());
    let cb = obb_corners(bx, by, wb, hb, rb.to_degrees());
    let axes = [
        (ra.cos(), ra.sin()), (-ra.sin(), ra.cos()),
        (rb.cos(), rb.sin()), (-rb.sin(), rb.cos()),
    ];
    let proj = |pts: &[(f64, f64); 4], ux: f64, uy: f64| {
        let mut lo = f64::INFINITY;
        let mut hi = f64::NEG_INFINITY;
        for &(px, py) in pts.iter() {
            let d = px * ux + py * uy;
            lo = lo.min(d);
            hi = hi.max(d);
        }
        (lo, hi)
    };
    let mut best: Option<(f64, f64, f64)> = None; // (overlap, ux, uy)
    for &(ux, uy) in axes.iter() {
        let (alo, ahi) = proj(&ca, ux, uy);
        let (blo, bhi) = proj(&cb, ux, uy);
        let overlap = ahi.min(bhi) - alo.max(blo);
        if overlap <= 0.0 { return None; }
        let better = match best { None => true, Some((o, _, _)) => overlap < o };
        if better { best = Some((overlap, ux, uy)); }
    }
    let (overlap, ux, uy) = best?;
    let d = (bx - ax) * ux + (by - ay) * uy;
    let sign = if d >= 0.0 { 1.0 } else { -1.0 };
    Some((ux * overlap * sign, uy * overlap * sign))
}

#[pyfunction]
fn auto_place(payload: &str, progress: PyObject) -> PyResult<String> {
    let p: PlacePayload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let n = p.refs.len();
    let fixed: std::collections::HashSet<usize> = p.refs.iter().enumerate()
        .filter(|(_, r)| p.fixed.contains(r)).map(|(i, _)| i).collect();
    let mut pos: Vec<(f64, f64)> = p.init.clone();
    let mut rots: Vec<f64> = (0..n).map(|i| p.rots.get(i).copied().unwrap_or(0.0)).collect();
    for r in rots.iter_mut() { *r = ((*r % 360.0) + 360.0) % 360.0; }

    // Center of reference : centroid of outline if provided, otherwise center of the box englobante.
    let center = if !p.outline.is_empty() {
        poly_centroid(&p.outline)
    } else {
        (p.width / 2.0, p.height / 2.0)
    };

    // AABB of the box turn (consistent with the DRC _bbox) : bw = w|cos|+h|sin|, etc.
    let aabb_half = |i: usize, rot: f64| {
        let (w, h) = p.sizes[i];
        let r = rot.to_radians();
        let (c, s) = (r.cos().abs(), r.sin().abs());
        ((w * c + h * s) / 2.0, (w * s + h * c) / 2.0)
    };
    let rect_contains = |i: usize, x: f64, y: f64, rot: f64| {
        let (hw, hh) = aabb_half(i, rot);
        if p.outline.is_empty() {
            // marge of clearance at edge (consistent with the DRC board_outline grille)
            return x >= hw + p.clearance && x <= p.width - hw - p.clearance
                && y >= hh + p.clearance && y <= p.height - hh - p.clearance;
        }
        // the 8 points remarquables of the AABB (4 corners + 4 milieux of edges) doivent
        // to be in the outline, and out of Cutouts with at less `clearance` of marge
        // (consistent with the DRC cutout_clearance ; the milieux couvrent the case of a
        // Cutout circulaire where the point the more close is in the middle of a edge)
        [(x - hw, y - hh), (x + hw, y - hh), (x + hw, y + hh), (x - hw, y + hh),
         (x, y - hh), (x + hw, y), (x, y + hh), (x - hw, y)]
            .iter().all(|&(cx, cy)| {
                point_in_poly(cx, cy, &p.outline)
                    && dist_point_poly(cx, cy, &p.outline) >= p.clearance
                    && p.cutouts.iter().all(|cut| {
                        !point_in_poly(cx, cy, cut) && dist_point_poly(cx, cy, cut) >= p.clearance
                    })
                    && p.npth_circles.iter().all(|&(nx, ny, nr)| {
                        ((cx - nx).powi(2) + (cy - ny).powi(2)).sqrt() >= nr
                    })
            })
    };
    // Point valide the more close of center (anneaux croissants) ; None if no.
    // Point valide the more close of (x, y) (anneaux croissants around of center,
    // then choice of candidat the more close of the request to each radius) ; None if no.
    // Not not favoriser the angle 0 : on a anneau, rescaper systematically towards the is
    // collapsait all placement in a seul secteur.
    let find_valid_near = |i: usize, x: f64, y: f64, rot: f64| -> Option<(f64, f64)> {
        if rect_contains(i, x, y, rot) { return Some((x, y)); }
        let max_r = p.width.hypot(p.height);
        let mut r = p.grid;
        while r < max_r {
            let mut best: Option<(f64, f64, f64)> = None;
            for k in 0..16 {
                let a = k as f64 * std::f64::consts::TAU / 16.0;
                let (cx, cy) = (center.0 + r * a.cos(), center.1 + r * a.sin());
                if rect_contains(i, cx, cy, rot) {
                    let d2 = (cx - x) * (cx - x) + (cy - y) * (cy - y);
                    if best.map_or(true, |(bd, _, _)| d2 < bd) { best = Some((d2, cx, cy)); }
                }
            }
            if let Some((_, bx, by)) = best { return Some((bx, by)); }
            r = (r * 1.4).max(r + p.grid); // not geometric : ~15 anneaux at place of ~450
        }
        None
    };
    // Brings (x, y) in the outline valide by bissection towards a point valide (Deterministic).
    let keep_inside = |i: usize, x: f64, y: f64, rot: f64| {
        if rect_contains(i, x, y, rot) { return (x, y); }
        match find_valid_near(i, x, y, rot) {
            Some((tx, ty)) => {
                let (mut lo, mut hi) = (0.0, 1.0); // lo invalide, hi valide
                for _ in 0..24 {
                    let mid = (lo + hi) / 2.0;
                    let (mx, my) = (x + (tx - x) * mid, y + (ty - y) * mid);
                    if rect_contains(i, mx, my, rot) { hi = mid; } else { lo = mid; }
                }
                (x + (tx - x) * hi, y + (ty - y) * hi)
            }
            None => (x, y),
        }
    };

    // Hash spatial uniforme : cell -> indices. All pair in interaction (overlap
    // or repulsion courte range) is to less of `cell` of center of the other, so in
    // the 9 cellules voisines : on passe of O(n²) to O(n·k) by iteration.
    let max_dim = p.sizes.iter().map(|(w, h)| w.hypot(*h)).fold(0.0, f64::max);
    let build_hash = |pos: &Vec<(f64, f64)>, cell: f64| -> std::collections::HashMap<(i64, i64), Vec<usize>> {
        let mut h = std::collections::HashMap::with_capacity(n * 2);
        for (i, &(x, y)) in pos.iter().enumerate() {
            h.entry(((x / cell).floor() as i64, (y / cell).floor() as i64))
                .or_insert_with(Vec::new).push(i);
        }
        h
    };

    // Phase 2 : split exacte OBB (SAT), pairs voisines seulement (hash spatial).
    // Boxes inflated of clearance : a "overlap" SAT > 0 signifie gap < clearance.
    let cell_sep = (max_dim + 2.0 * p.clearance + p.grid).max(4.0);
    let mut separation = |pos: &mut Vec<(f64, f64)>, rots: &Vec<f64>| {
        for _ in 0..1000 {
            let hash = build_hash(pos, cell_sep);
            let mut delta = vec![(0.0, 0.0); n];
            let mut conflicts = 0usize;
            for i in 0..n {
                let (x, y) = pos[i];
                let (cx, cy) = ((x / cell_sep).floor() as i64, (y / cell_sep).floor() as i64);
                for ddx in -1..=1i64 {
                    for ddy in -1..=1i64 {
                        if let Some(v) = hash.get(&(cx + ddx, cy + ddy)) {
                            for &j in v {
                                if j <= i { continue; }
                                if fixed.contains(&i) && fixed.contains(&j) { continue; }
                                let (wa, ha) = p.sizes[i];
                                let (wb, hb) = p.sizes[j];
                                if let Some((mx, my)) = obb_mtv(pos[i].0, pos[i].1, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, rots[i],
                                                               pos[j].0, pos[j].1, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots[j]) {
                                    conflicts += 1;
                                    let push = p.clearance * 0.5 + p.grid * 0.5;
                                    let l = (mx * mx + my * my).sqrt();
                                    let (ux, uy) = if l < 1e-9 { (1.0, 0.0) } else { (mx / l, my / l) };
                                    let m = (l + push) / 2.0;
                                    if !fixed.contains(&i) { delta[i].0 -= ux * m; delta[i].1 -= uy * m; }
                                    if !fixed.contains(&j) { delta[j].0 += ux * m; delta[j].1 += uy * m; }
                                }
                            }
                        }
                    }
                }
            }
            if conflicts == 0 { break; }
            for i in 0..n {
                if fixed.contains(&i) { continue; }
                let (nx, ny) = keep_inside(i, pos[i].0 + delta[i].0, pos[i].1 + delta[i].1, rots[i]);
                // on the grid, always (golden rule : pads aligned)
                pos[i] = ((nx / p.grid).round() * p.grid, (ny / p.grid).round() * p.grid);
            }
        }
    };

    // Phase 1 : strength-directed (positions), with split interleaved for
    // untangle the amas trained by the attraction. The strengths of each component
    // are computed in parallel (std::thread::scope, without dependency externe) to
    // leave of a snapshot of positions (Jacobi), then applied sequentially.
    let every = (p.iterations / 10).max(1);
    let nthreads = std::thread::available_parallelism().map(|v| v.get()).unwrap_or(1).min(8);
    let r_rep = 20.0;
    let cell_rep = (r_rep + max_dim + 2.0 * p.clearance).max(8.0);
    let chunk = (n + nthreads - 1) / nthreads;
    for it in 0..p.iterations {
        // callback of progression : all the ~10% of iterations (and to 100%)
        let pct = ((it + 1) as f64 * 100.0 / p.iterations.max(1) as f64) as i64;
        if it % every == 0 || pct == 100 {
            Python::with_gil(|py| {
                let _ = progress.call1(py, (it + 1, p.iterations, pct));
            });
        }
        let temp = (1.0 - it as f64 / p.iterations as f64).max(0.05);
        let pos_snap = pos.clone();
        let rots_snap = rots.clone();
        let hash = build_hash(&pos_snap, cell_rep);
        let deltas: Vec<(f64, f64)> = std::thread::scope(|s| {
            let handles: Vec<_> = (0..nthreads).map(|t| {
                let lo = (t * chunk).min(n);
                let hi = ((t + 1) * chunk).min(n);
                let fixed_ref = &fixed;
                let p_ref = &p;
                let pos_ref = &pos_snap;
                let rots_ref = &rots_snap;
                let hash_ref = &hash;
                s.spawn(move || {
                    let fixed = fixed_ref;
                    let p = p_ref;
                    let pos_snap = pos_ref;
                    let rots_snap = rots_ref;
                    let hash = hash_ref;
                    let mut out = vec![(0.0f64, 0.0f64); hi - lo];
                    for i in lo..hi {
                        if fixed.contains(&i) { continue; }
                        let (x, y) = pos_snap[i];
                        let (mut fx, mut fy) = (0.0, 0.0);
                        let nb = &p.neighbors[i];
                        if !nb.is_empty() {
                            let nx = nb.iter().map(|&j| pos_snap[j].0).sum::<f64>() / nb.len() as f64;
                            let ny = nb.iter().map(|&j| pos_snap[j].1).sum::<f64>() / nb.len() as f64;
                            fx += (nx - x) * 0.15;
                            fy += (ny - y) * 0.15;
                        }
                        // membres of a chaîne seedés on the contour (anneau) : rappel
                        // élastique vers leur position init, pour that the chaîne suive
                        // the contour in order au lieu of s'effondrer vers the centre.
                        if p.chain_pins.contains(&i) {
                            fx += (p.init[i].0 - x) * 0.8;
                            fy += (p.init[i].1 - y) * 0.8;
                        }
                        // components partageant a rail of alim : grouped for itself servir of plan
                        let pn = p.power_neighbors.get(i).map(|v| v.as_slice()).unwrap_or(&[]);
                        if !pn.is_empty() {
                            let nx = pn.iter().map(|&j| pos_snap[j].0).sum::<f64>() / pn.len() as f64;
                            let ny = pn.iter().map(|&j| pos_snap[j].1).sum::<f64>() / pn.len() as f64;
                            fx += (nx - x) * 0.30;
                            fy += (ny - y) * 0.30;
                        }
                        // pairs `near` (rules user) : attraction forte, goal never at
                        // point of provoquer a overlap with the partenaire (otherwise a component
                        // fixed on the edge, ex. connector, itself done attirer in the component `near`)
                        let nn = p.near_neighbors.get(i).map(|v| v.as_slice()).unwrap_or(&[]);
                        if !nn.is_empty() {
                            let (wa, ha) = p.sizes[i];
                            let free: Vec<usize> = nn.iter().copied().filter(|&j| {
                                let (wb, hb) = p.sizes[j];
                                obb_mtv(x, y, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, rots_snap[i],
                                        pos_snap[j].0, pos_snap[j].1, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots_snap[j]).is_none()
                            }).collect();
                            if !free.is_empty() {
                                let nx = free.iter().map(|&j| pos_snap[j].0).sum::<f64>() / free.len() as f64;
                                let ny = free.iter().map(|&j| pos_snap[j].1).sum::<f64>() / free.len() as f64;
                                fx += (nx - x) * 1.5;
                                fy += (ny - y) * 1.5;
                            }
                        }
                        // pairs voisines only (hash spatial 3x3)
                        let (wa, ha) = p.sizes[i];
                        let (cx, cy) = ((x / cell_rep).floor() as i64, (y / cell_rep).floor() as i64);
                        for ddx in -1..=1i64 {
                            for ddy in -1..=1i64 {
                                if let Some(v) = hash.get(&(cx + ddx, cy + ddy)) {
                                    for &j in v {
                                        if j == i { continue; }
                                        let (ox, oy) = pos_snap[j];
                                        let (wb, hb) = p.sizes[j];
                                        // repulsion by overlap OBB real (boxes inflated of clearance)
                                        if let Some((mx, my)) = obb_mtv(x, y, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, rots_snap[i],
                                                                        ox, oy, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots_snap[j]) {
                                            let l = (mx * mx + my * my).sqrt();
                                            let (ux, uy) = if l < 1e-9 { (1.0, 0.0) } else { (mx / l, my / l) };
                                            let push = l * 1.5;
                                            fx -= ux * push;
                                            fy -= uy * push;
                                        }
                                        // repulsion courte range between all the pairs : without she, the nuage
                                        // itself contracte in a seul amas (the attraction of Chain not the distributes not,
                                        // surtout on a shape in anneau where he faut occuper all the pourtour).
                                        let dx = x - ox;
                                        let dy = y - oy;
                                        let d2 = dx * dx + dy * dy;
                                        if d2 < r_rep * r_rep && d2 > 1e-9 {
                                            let d = d2.sqrt();
                                            let f = 6.0 * (r_rep - d) / r_rep;
                                            fx += dx / d * f;
                                            fy += dy / d * f;
                                        }
                                    }
                                }
                            }
                        }
                        out[i - lo] = (fx, fy);
                    }
                    out
                })
            }).collect();
            let mut d = vec![(0.0f64, 0.0f64); n];
            for (t, h) in handles.into_iter().enumerate() {
                let out = h.join().unwrap();
                let lo = (t * chunk).min(n);
                let hi = ((t + 1) * chunk).min(n);
                d[lo..hi].copy_from_slice(&out);
            }
            d
        });
        let old_pos = pos.clone();
        let new_pos: Vec<(f64, f64)> = std::thread::scope(|s2| {
            let handles: Vec<_> = (0..nthreads).map(|t| {
                let lo = (t * chunk).min(n);
                let hi = ((t + 1) * chunk).min(n);
                let deltas_ref = &deltas;
                let old_ref = &old_pos;
                let fixed_ref = &fixed;
                let rots_ref = &rots_snap;
                s2.spawn(move || {
                    let rots = rots_ref;
                    let mut out = vec![(0.0f64, 0.0f64); hi - lo];
                    for i in lo..hi {
                        if fixed_ref.contains(&i) { out[i - lo] = old_ref[i]; continue; }
                        let (fx, fy) = deltas_ref[i];
                        let (x, y) = old_ref[i];
                        let (nx, ny) = keep_inside(i, x + fx * temp * p.grid * 2.0, y + fy * temp * p.grid * 2.0, rots[i]);
                        let nx = (nx / p.grid).round() * p.grid;
                        let ny = (ny / p.grid).round() * p.grid;
                        let (nx, ny) = keep_inside(i, nx, ny, rots[i]);
                        out[i - lo] = (nx, ny);
                    }
                    out
                })
            }).collect();
            let mut d = vec![(0.0f64, 0.0f64); n];
            for (t, h) in handles.into_iter().enumerate() {
                let out = h.join().unwrap();
                let lo = (t * chunk).min(n);
                let hi = ((t + 1) * chunk).min(n);
                d[lo..hi].copy_from_slice(&out);
            }
            d
        });
        let moved = new_pos.iter().zip(old_pos.iter()).any(|(a, b)| a != b);
        pos = new_pos;
        if it % every == every - 1 {
            separation(&mut pos, &rots);
        }
        if !moved && it > p.iterations / 2 { break; }
    }

    // Phase 2b : repair Deterministic of overlaps residual (ex. component
    // `near` attracted of bad Side of a connector fixed in edge of board) : on Moves
    // each component mobile in conflit towards the point valide the more close (anneaux
    // around its position courante) which respecte outline, Cutouts AND clearance.
    let overlaps_any = |pos: &Vec<(f64, f64)>, rots: &Vec<f64>, i: usize| -> bool {
        let (wa, ha) = p.sizes[i];
        (0..n).any(|j| {
            if j == i { return false; }
            let (wb, hb) = p.sizes[j];
            obb_mtv(pos[i].0, pos[i].1, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, rots[i],
                    pos[j].0, pos[j].1, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots[j]).is_some()
        })
    };
    let find_free_spot = |i: usize, x: f64, y: f64, rot: f64, pos: &Vec<(f64, f64)>, rots: &Vec<f64>| -> Option<(f64, f64)> {
        if rect_contains(i, x, y, rot) && !overlaps_any(pos, rots, i) { return Some((x, y)); }
        let max_r = p.width.hypot(p.height);
        let mut r = p.grid;
        while r < max_r {
            let mut best: Option<(f64, f64, f64)> = None;
            for k in 0..16 {
                let a = k as f64 * std::f64::consts::TAU / 16.0;
                let (cx, cy) = (x + r * a.cos(), y + r * a.sin());
                if rect_contains(i, cx, cy, rot) {
                    let mut free = true;
                    for j in 0..n {
                        if j == i { continue; }
                        let (wb, hb) = p.sizes[j];
                        if obb_mtv(cx, cy, p.sizes[i].0 + 2.0 * p.clearance, p.sizes[i].1 + 2.0 * p.clearance, rot,
                                  pos[j].0, pos[j].1, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots[j]).is_some() {
                            free = false;
                            break;
                        }
                    }
                    if free {
                        let d2 = (cx - x) * (cx - x) + (cy - y) * (cy - y);
                        if best.map_or(true, |(bd, _, _)| d2 < bd) { best = Some((d2, cx, cy)); }
                    }
                }
            }
            if let Some((_, bx, by)) = best { return Some((bx, by)); }
            r = (r * 1.4).max(r + p.grid); // not geometric : ~15 anneaux at place of ~450
        }
        None
    };
    let mut repair_overlaps = |pos: &mut Vec<(f64, f64)>, rots: &Vec<f64>| {
        for _ in 0..10 {
            let mut any = false;
            for i in 0..n {
                if fixed.contains(&i) { continue; }
                if overlaps_any(pos, rots, i) {
                    if let Some((fx, fy)) = find_free_spot(i, pos[i].0, pos[i].1, rots[i], pos, rots) {
                        // on the grid, always (golden rule : pads aligned)
                        pos[i] = ((fx / p.grid).round() * p.grid, (fy / p.grid).round() * p.grid);
                        any = true;
                    }
                }
            }
            if !any { break; }
        }
    };
    repair_overlaps(&mut pos, &rots);

    // Phase 3 : affinage of the rotation (multiples of 90° seulement, for keep pads on the grid), 2 passes.
    for _ in 0..2 {
        for i in 0..n {
            if fixed.contains(&i) { continue; }
            let (wa, ha) = p.sizes[i];
            let init_rot = p.rots.get(i).copied().unwrap_or(0.0);
            let mut best_rot = rots[i];
            let mut best_cost = f64::INFINITY;
            let mut a = 0.0f64;
            while a < 360.0 {
                let mut cost = 0.0;
                for j in 0..n {
                    if j == i { continue; }
                    let (wb, hb) = p.sizes[j];
                    if let Some((mx, my)) = obb_mtv(pos[i].0, pos[i].1, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, a,
                                                   pos[j].0, pos[j].1, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots[j]) {
                        cost += (mx * mx + my * my).sqrt();
                    }
                }
                let da = (a - init_rot).abs() % 360.0;
                let da = da.min(360.0 - da);
                cost += 0.01 * da;
                if cost < best_cost { best_cost = cost; best_rot = a; }
                a += 90.0; // rotations in multiples of 90° only : pads remain aligned on the grid
            }
            rots[i] = best_rot;
        }
        separation(&mut pos, &rots);
    }
    separation(&mut pos, &rots);
    repair_overlaps(&mut pos, &rots);

    // Phase 4 : application stricte de l'outline (la phase 3 de rotation et la
    // separation peuvent avoir pousse un composant hors outline / dans un cutout).
    for _ in 0..3 {
        for i in 0..n {
            if fixed.contains(&i) { continue; }
            let (x, y) = keep_inside(i, pos[i].0, pos[i].1, rots[i]);
            pos[i] = ((x / p.grid).round() * p.grid, (y / p.grid).round() * p.grid);
            let (x, y) = keep_inside(i, pos[i].0, pos[i].1, rots[i]);
            pos[i] = (x, y);
        }
        separation(&mut pos, &rots);
        for i in 0..n {
            if fixed.contains(&i) { continue; }
            let (x, y) = keep_inside(i, pos[i].0, pos[i].1, rots[i]);
            pos[i] = (x, y);
        }
        repair_overlaps(&mut pos, &rots);
    }

    Ok(serde_json::to_string(&PlaceOut { pos, rots }).unwrap())
}
