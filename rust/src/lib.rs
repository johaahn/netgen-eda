use pyo3::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::BinaryHeap;

// Buffers de recherche A* réutilisés d'un appel à l'autre (thread_local) : aucune
// allocation à l'exécution une fois la taille max atteinte (on ne fait que reset
// la plage utilisée). Le routeur est appelé depuis le thread principal Python.
#[derive(Default)]
struct Reuse {
    owner: Vec<u32>, // 0 = libre, 1 = obstacle statique, >=2 = net routé (id)
    pen: Vec<f64>,
    gscore: Vec<f64>,
    came: Vec<i64>,
    heap: BinaryHeap<Node>,
    s_own: Vec<u32>, s_pen: Vec<u32>, s_g: Vec<u32>, s_came: Vec<u32>, // tampons de génération PAR tableau
    gen: u32,
}
// base statique (contour + cutouts) : calculée UNE FOIS, réutilisée par tous les
// appels A* (le contour de carte ne change pas en cours de routage)
static BASE: std::sync::Mutex<Option<(String, usize, Vec<u32>)>> = std::sync::Mutex::new(None);
// pistes/vias déjà routés (tous nets) : marquage CUMULATIF, persistant entre appels
// d'une même carte (uid) ; remis à zéro si la carte change
static ROUTED: std::sync::Mutex<Option<(String, Vec<u32>)>> = std::sync::Mutex::new(None);

static REUSE: std::sync::Mutex<Reuse> = std::sync::Mutex::new(Reuse {
    owner: Vec::new(), pen: Vec::new(),
    gscore: Vec::new(), came: Vec::new(), heap: BinaryHeap::new(),
    s_own: Vec::new(), s_pen: Vec::new(), s_g: Vec::new(), s_came: Vec::new(), gen: 0,
});

#[derive(Deserialize, Clone)]
struct Payload {
    width: f64, height: f64, grid: f64, clearance: f64,
    boxes: Vec<(f64, f64, f64, f64)>,          // composants + keepout (2 couches)
    layer_boxes: Vec<(f64, f64, f64, f64, u8)>, // plans (couche propre)
    segs: Vec<(f64, f64, f64, f64, u8, f64)>,    // x1,y1,x2,y2,layer(0/1),width
    #[serde(default)] segs_own: Vec<(f64, f64, f64, f64, u8, f64, u32)>, // idem + owner=net_id (segments déjà routés DANS ce batch)
    #[serde(default)] start: (f64, f64), #[serde(default)] goal: (f64, f64),
    #[serde(default)] start_layer: u8,
    #[serde(default)] goal_layer: Option<u8>, // couche d'arrivée (défaut = start_layer)
    pad_pts: Vec<(f64, f64, f64, u8)>,         // x,y,pad_radius,layer (à débloquer)
    #[serde(default)] vias: Vec<(f64, f64, f64, u32)>, // x,y,rayon pad,masque couches (delta, écrits dans ROUTED)
    soft_segs: Vec<(f64, f64, f64, f64, u8, f64, f64)>, // x1,y1,x2,y2,layer,width,penalty (PathFinder)
    history: Vec<(f64, f64, u8, f64)>,          // x,y,layer,cost supp. (congestion accumulee)
    #[serde(default = "default_via")] via_cost: f64, #[serde(default = "default_true")] allow_via: bool,
    #[serde(default = "default_nl")] n_layers: usize,
    #[serde(default)] layer_names: Vec<String>,
    #[serde(default)] net_id: u32, // id numérique du net routé (0 = aucun) : owner==net_id est déblocable
    #[serde(default)] net_widths: Vec<(u32, f64)>, // net_id -> largeur propre : couloir des segs_own = w/2 + w_self/2 + clearance
    #[serde(default = "default_w")] heuristic_weight: f64, // w : f = g + w*h (w>1 = recherche plus gloutonne)
    #[serde(default)] board_uid: String, // carte courante : invalide BASE/ROUTED si changé
    #[serde(default)] grid_key: String, // board_uid + version de grille : invalide BASE/GRID si le placement a changé
    #[serde(default)] unblock_boxes: Vec<(f64, f64, f64, f64)>, // bboxes des composants du net courant (débloquées)
    #[serde(default)] comp_boxes: Vec<(f64, f64, f64, f64, u8)>, // bboxes composants (x0,y0,x1,y1,couche) : ne bloquent QUE leur couche
    #[serde(default)] pad_layers: Vec<(f64, f64, f64, f64, u32, u32)>, // pads (x,y,w,h,nid,mask) : blocage RECTANGULAIRE exact (comme le DRC), SMD = sa couche, PTH = toutes
    #[serde(default = "default_budget_ms")] time_budget_ms: f64, // VRAI deadline : vérifié dans la boucle A*
    #[serde(default = "default_max_expansions")] max_expansions: usize, // plafond dur d'expansions
}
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

struct Node { f: f64, g: f64, x: i64, y: i64, l: u8 }
impl PartialEq for Node { fn eq(&self, o: &Self) -> bool { self.f.to_bits() == o.f.to_bits() } }
impl Eq for Node {}
impl PartialOrd for Node { fn partial_cmp(&self, o: &Self) -> Option<std::cmp::Ordering> { Some(self.cmp(o)) } }
impl Ord for Node { fn cmp(&self, o: &Self) -> std::cmp::Ordering { o.f.to_bits().cmp(&self.f.to_bits()) } }

#[pyfunction]
fn astar_route(payload: &str) -> PyResult<String> {
    let p: Payload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    match astar_core(p) {
        Err("timeout") => Ok(r#"{"timeout":true,"segments":[],"vias":[],"expansions":0}"#.to_string()),
        Err(_) => Ok("null".to_string()),
        Ok(out) => Ok(serde_json::to_string(&out).unwrap()),
    }
}

fn astar_core(p: Payload) -> Result<Out, &'static str> {
    // PAS de fenêtre de recherche : l'A* couvre la grille complète width×height,
    // en coordonnées absolues (offx = offy = 0)
    let (offx, offy) = (0.0, 0.0);
    let nx = (p.width / p.grid).round() as i64 + 1;
    let ny = (p.height / p.grid).round() as i64 + 1;
    let nl = p.n_layers.max(1);
    // buffers plats pour TOUTES les couches, RÉUTILISÉS entre appels : aucune
    // allocation une fois la taille max atteinte. Le RESET ne fait aucun fill :
    // on bump la génération `gen`, et une case n'est valide que si stamp[i]==gen.
    let cells = (nx * ny) as usize * nl;
    let mut r = REUSE.lock().unwrap();
    r.owner.resize(cells, 0);
    r.pen.resize(cells, 0.0);
    r.gscore.resize(cells, 0.0);
    r.came.resize(cells, 0);
    r.s_own.resize(cells, 0);
    r.s_pen.resize(cells, 0);
    r.s_g.resize(cells, 0);
    r.s_came.resize(cells, 0);
    r.gen = r.gen.wrapping_add(1);
    let gen = r.gen;
    r.heap.clear();
    let Reuse { owner, pen, gscore, came, heap, s_own, s_pen, s_g, s_came, gen: _gen } = &mut *r;
    macro_rules! rd { ($st:expr, $a:expr, $i:expr, $d:expr) => { if $st[$i] == gen { $a[$i] } else { $d } } }
    macro_rules! wr { ($st:expr, $a:expr, $i:expr, $v:expr) => { $a[$i] = $v; $st[$i] = gen; } }
    let idx = |x: i64, y: i64, l: usize| ((x * ny + y) as usize) * nl + l;
    // base contour/cutouts : calculée une fois pour toutes (static BASE), key = cells
    let clr_cells = (p.clearance / p.grid).ceil().max(0.0) as i64;
    let gkey = if p.grid_key.is_empty() { p.board_uid.clone() } else { p.grid_key.clone() };
    // base statique = grille prefill (GRID) : contour, cutouts, NPTH, keep-out (owner==1)
    // et composants (owner>=2, décalés de 1_000_000). Calculée UNE FOIS par carte (uid).
    {
        let mut b = BASE.lock().unwrap();
        if b.as_ref().map(|(u, c, _)| (u.as_str(), *c)) != Some((gkey.as_str(), cells)) {
            let mut base = vec![0u32; cells];
            let bidx = |x: i64, y: i64, l: usize| ((x * ny + y) as usize) * nl + l;
            let g = GRID.lock().unwrap();
            if let Some((uid, gnx, gny, gowner, _)) = g.as_ref().filter(|(u, gnx, gny, _, _)| *u == gkey && *gnx == nx as usize && *gny == ny as usize) {
                for x in 0..nx {
                    for y in 0..ny {
                        let o = gowner[x as usize * gny + y as usize];
                        if o == 1 {
                            for l in 0..nl { base[bidx(x, y, l)] = 1; }
                        }
                        // pads (o >= 1M) : PAS copiés depuis le GRID 2D, ils sont
                        // écrits par pad_layers avec leur masque de couches propre
                        // composants (o>=2) : PAS dans la base, marquage dynamique (boxes)
                    }
                }
            }
            drop(g);
            // pads avec masque de couches : SMD -> sa couche, PTH -> toutes les couches
            for &(px, py, pw, ph, nid, mask) in &p.pad_layers {
                // blocage rectangulaire (pas un cercle) : le DRC mesure le pad
                // comme un rectangle, un cercle sous-bloquerait les coins du pad
                let rx = ((pw / 2.0 + p.clearance) / p.grid).ceil().max(1.0) as i64;
                let ry = ((ph / 2.0 + p.clearance) / p.grid).ceil().max(1.0) as i64;
                let ccx = (px / p.grid).round() as i64;
                let ccy = (py / p.grid).round() as i64;
                for x in (ccx - rx).max(0)..=(ccx + rx).min(nx as i64 - 1) {
                    for y in (ccy - ry).max(0)..=(ccy + ry).min(ny as i64 - 1) {
                        for l in 0..nl {
                            if mask & (1 << l) != 0 { base[bidx(x, y, l)] = 1_000_000 + nid; }
                        }
                    }
                }
            }
            // plans (layer_boxes) : statiques -> dans la base
            for &(x0, y0, x1, y1, l) in &p.layer_boxes {
                let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells).max(0);
                let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells).min(nx - 1);
                let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells).max(0);
                let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
                for x in ix0..=ix1 { for y in iy0..=iy1 { base[bidx(x, y, l as usize)] = 1; } }
            }
            *b = Some((gkey.clone(), cells, base));
        }
    }
    let base_guard = BASE.lock().unwrap();
    let base: &Vec<u32> = &base_guard.as_ref().unwrap().2;
    let mut routed_guard = ROUTED.lock().unwrap();
    if routed_guard.as_ref().map(|(u, _)| u.as_str()) != Some(p.board_uid.as_str()) {
        *routed_guard = Some((p.board_uid.clone(), vec![0u32; cells]));
    }
    let routed: &mut Vec<u32> = &mut routed_guard.as_mut().unwrap().1;
    macro_rules! rd_own { ($i:expr) => {
        if s_own[$i] == gen { owner[$i] } else if routed[$i] != 0 { routed[$i] } else { base[$i] } } }
    macro_rules! wr_routed { ($i:expr) => { if routed[$i] == 0 { routed[$i] = 1; } } }
    // (ancien bloc scanline supprimé ci-dessous)
    let _ = (clr_cells,);
    // boîtes (keepout hors prefill) : élargies du clearance, en cellules ENTIÈRES, toutes couches
    for &(x0, y0, x1, y1) in &p.boxes {
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            for l in 0..nl { wr!(s_own, owner, idx(x, y, l), 1); }
        }}
    }
    // boîtiers des composants : ne bloquent QUE leur propre couche (un composant
    // SMD n'existe physiquement que sur top ou bottom ; sinon un mur de boîtiers
    // bloque toutes les couches internes et aucun chemin n'existe)
    for &(x0, y0, x1, y1, bl) in &p.comp_boxes {
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        let bl = (bl as usize).min(nl - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            wr!(s_own, owner, idx(x, y, bl), 1);
        }}
    }
    // COULOIR en nombre ENTIER de cellules de grille : r_cells = ceil((w/2+clearance)/grid)
    for &(x1, y1, x2, y2, l, w) in &p.segs {
        // couloir = ceil((demi-largeur + clearance) / grille), en cellules entières
        let r_cells = (((w / 2.0 + p.clearance) / p.grid).ceil() as i64).max(1);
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
    // segments routés dans ce batch (avec leur net) : owner = net_id -> passable pour ce net
    for &(x1, y1, x2, y2, l, w, owner) in &p.segs_own {
        // couloir bord-à-bord : + demi-largeur du net EN COURS (p.net_id)
        let w_self = p.net_widths.iter().find(|(n, _)| *n == p.net_id).map(|(_, w)| *w).unwrap_or(0.2);
        let r_cells = (((w / 2.0 + w_self / 2.0 + p.clearance) / p.grid).ceil() as i64).max(1);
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
                    if dx * dx + dy * dy <= r_cells * r_cells {
                        let k = idx(x, y, l as usize);
                        if routed[k] == 0 { routed[k] = owner; }
                    }
                }
            }
        }
    }
    // vias des autres nets (delta) : écrits directement dans la grille ROUTED
    for &(cx, cy, r, mask) in &p.vias {
        let r_cells = (((r / p.grid).ceil() as i64).max(1)) + clr_cells; // pad via + marge, en cellules
        let ccx = (cx / p.grid).round() as i64;
        let ccy = (cy / p.grid).round() as i64;
        let ix0 = (ccx - r_cells).max(0);
        let ix1 = (ccx + r_cells).min(nx - 1);
        let iy0 = (ccy - r_cells).max(0);
        let iy1 = (ccy + r_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            let dx = x - ccx; let dy = y - ccy;
            if dx * dx + dy * dy <= r_cells * r_cells {
                for l in 0..nl { if mask & (1u32 << l) != 0 { wr_routed!(idx(x, y, l)); } }
            }
        }}
    }
    // segments "souples" (PathFinder) : pénalité au lieu de blocage dur
    for &(x1, y1, x2, y2, l, w, pen0) in &p.soft_segs {
        let r_cells = (((w / 2.0 + p.clearance) / p.grid).ceil() as i64).max(1);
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
                    let k = idx(x, y, l as usize);
                    let p0 = rd!(s_pen, pen, k, 0.0);
                    wr!(s_pen, pen, k, p0 + pen0);
                }
            }}
        }
    }
    // historique de congestion : coût supplémentaire par cellule
    for &(hx, hy, l, c) in &p.history {
        let (cx, cy) = (((hx / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
                        ((hy / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64);
        let k = idx(cx, cy, l as usize);
        let p0 = rd!(s_pen, pen, k, 0.0);
        wr!(s_pen, pen, k, p0 + c);
    }
    let cell = |x: f64, y: f64| -> (i64, i64) {
        (((x / p.grid).round()).clamp(0.0, (nx - 1) as f64) as i64,
         ((y / p.grid).round()).clamp(0.0, (ny - 1) as f64) as i64)
    };
    let (sx, sy) = cell(p.start.0, p.start.1);
    let (gx, gy) = cell(p.goal.0, p.goal.1);
    for l in 0..nl { wr!(s_own, owner, idx(sx, sy, l), 0); wr!(s_own, owner, idx(gx, gy, l), 0); }
    // composants du net courant : on débloque leur bbox (ils sont dans la base)
    for &(x0, y0, x1, y1) in &p.unblock_boxes {
        // même marge que les boxes (clr_cells) : on défait le blocage complet,
        // SAUF les pads des autres nets (même composant) qui restent des interdits
        let ix0 = ((x0 / p.grid).floor() as i64 - clr_cells).max(0);
        let ix1 = ((x1 / p.grid).ceil() as i64 + clr_cells).min(nx - 1);
        let iy0 = ((y0 / p.grid).floor() as i64 - clr_cells).max(0);
        let iy1 = ((y1 / p.grid).ceil() as i64 + clr_cells).min(ny - 1);
        for x in ix0..=ix1 { for y in iy0..=iy1 {
            for l in 0..nl {
                let k = idx(x, y, l);
                let bo = base[k];
                // obstacles statiques (contour/découpe/NPTH, base==1) et pads des
                // autres nets restent des interdits, même dans le bbox du composant courant
                if bo == 1 || (bo >= 1_000_000 && bo - 1_000_000 != p.net_id) { continue; }
                wr!(s_own, owner, k, 0);
            }
        }}
    }
    for &(px, py, pr, pl) in &p.pad_pts {
        let (cx, cy) = cell(px, py);
        let r_cells = (pr / p.grid).ceil().max(1.0) as i64; // rayon du pad en cellules entières
        for x in (cx - r_cells).max(0)..=(cx + r_cells).min(nx - 1) {
            for y in (cy - r_cells).max(0)..=(cy + r_cells).min(ny - 1) {
                let dx = x - cx; let dy = y - cy;
                if dx * dx + dy * dy <= r_cells * r_cells {
                    // ne débloque pas la géométrie d'un autre net (segments/vias)
                    let k = idx(x, y, pl as usize);
                    let o = rd_own!(k);
                    if o == 0 || o == p.net_id || (o >= 1_000_000 && o - 1_000_000 == p.net_id) {
                        wr!(s_own, owner, k, 0);
                    }
                }
            }
        }
    }
    let h = |x: i64, y: i64| ((gx - x) as f64 * p.grid).hypot((gy - y) as f64 * p.grid);
    let sidx = idx(sx, sy, p.start_layer as usize);
    wr!(s_g, gscore, sidx, 0.0);
    heap.push(Node { f: p.heuristic_weight * h(sx, sy), g: 0.0, x: sx, y: sy, l: p.start_layer });
    // 8 directions : les diagonales (coût √2) évitent l'escalier d'un segment
    // par cellule de grille ; un diagonal est interdit si une des deux cases
    // orthogonales adjacentes est bloquée (pas de coupe de coin, clearance OK)
    let dirs: [(i64, i64, f64); 8] = [
        (1,0,1.0),(-1,0,1.0),(0,1,1.0),(0,-1,1.0),
        (1,1,std::f64::consts::SQRT_2),(-1,1,std::f64::consts::SQRT_2),
        (1,-1,std::f64::consts::SQRT_2),(-1,-1,std::f64::consts::SQRT_2),
    ];
    let mut expansions = 0usize;
    let t0 = std::time::Instant::now(); // deadline réel : time_budget_ms est un VRAI timeout
    let goal_node = loop {
        match heap.pop() {
            None => return Err("nopath"),
            Some(n) => {
                if (n.x, n.y) == (gx, gy) && n.l == p.goal_layer.unwrap_or(p.start_layer) { break (n.x, n.y, n.l); }
                let key = idx(n.x, n.y, n.l as usize);
                if n.g > rd!(s_g, gscore, key, f64::INFINITY) { continue; }
                expansions += 1;
                if expansions >= p.max_expansions { return Err("timeout"); }
                if expansions % 1024 == 0
                    && t0.elapsed().as_secs_f64() * 1000.0 > p.time_budget_ms { return Err("timeout"); }
                for &(dx, dy, cost) in &dirs {
                    let (jx, jy) = (n.x + dx, n.y + dy);
                    if jx < 0 || jy < 0 || jx >= nx || jy >= ny { continue; }
                    let blocked = |x: i64, y: i64| {
                        let o = rd_own!(idx(x, y, n.l as usize));
                        o != 0 && o != p.net_id && !(o >= 1_000_000 && o - 1_000_000 == p.net_id)
                    };
                    if blocked(jx, jy) { continue; } // case pleine d'un autre net (pad d'un autre net inclus)
                    if dx != 0 && dy != 0 && (blocked(n.x + dx, n.y) || blocked(n.x, n.y + dy)) { continue; } // pas de coupe de coin

                    let k2 = idx(jx, jy, n.l as usize);
                    let ng = n.g + cost * p.grid * (1.0 + rd!(s_pen, pen, k2, 0.0));
                    if ng < rd!(s_g, gscore, k2, f64::INFINITY) {
                        wr!(s_g, gscore, k2, ng);
                        wr!(s_came, came, k2, key as i64);
                        heap.push(Node { f: ng + p.heuristic_weight * h(jx, jy), g: ng, x: jx, y: jy, l: n.l });
                    }
                }
                if p.allow_via {
                    for ol in 0..nl as u8 {
                        if ol == n.l { continue; }
                        let ov = rd_own!(idx(n.x, n.y, ol as usize));
                        if ov != 0 && ov != p.net_id && !(ov >= 1_000_000 && ov - 1_000_000 == p.net_id) { continue; }
                        let span = (ol as i64 - n.l as i64).abs() as f64;
                        let ng = n.g + p.via_cost * span;
                        let k2 = idx(n.x, n.y, ol as usize);
                        if ng < rd!(s_g, gscore, k2, f64::INFINITY) {
                            wr!(s_g, gscore, k2, ng);
                            wr!(s_came, came, k2, key as i64);
                            heap.push(Node { f: ng + p.heuristic_weight * h(n.x, n.y), g: ng, x: n.x, y: n.y, l: ol });
                        }
                    }
                }
            }
        }
    };
    // reconstruction (came aplati : on remonte les indices de cellules, valides
    // seulement si stamp == gen)
    let decode = |c: i64| { let l = (c as usize % nl) as u8; let cell = c as usize / nl; ((cell as i64 / ny), (cell as i64 % ny), l) };
    let mut path: Vec<(i64, i64, u8)> = vec![goal_node];
    let mut cur = idx(goal_node.0, goal_node.1, goal_node.2 as usize) as i64;
    while rd!(s_came, came, cur as usize, -1) >= 0 { let prev = rd!(s_came, came, cur as usize, -1); path.push(decode(prev)); cur = prev; }
    path.reverse();
    let mut segments = Vec::new();
    let mut vias = Vec::new();
    let mut i = 0usize;
    while i + 1 < path.len() {
        let mut j = i;
        while j + 1 < path.len() && path[j + 1].2 == path[i].2 { j += 1; }
        let layer = lname(&p, path[i].2);
        // simplifie colinéaire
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


// ---------- Routage batch : la boucle des nets tourne en Rust ----------
#[derive(Deserialize)]
struct NetJob {
    name: String,
    net_id: u32,
    #[serde(default)] width: Option<f64>,
    // paires (sx, sy, gx, gy, start_layer) à router pour ce net
    pairs: Vec<(f64, f64, f64, f64, u8)>,
}
#[derive(Deserialize)]
struct AllPayload {
    #[serde(flatten)]
    base: Payload,
    nets: Vec<NetJob>,
}

#[pyfunction]
fn route_all(payload: &str, progress: PyObject) -> PyResult<String> {
    let mut ap: AllPayload = serde_json::from_str(payload)
        .map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let total = ap.nets.len();
    let mut results: Vec<serde_json::Value> = Vec::new();
    let mut last_cb = std::time::Instant::now();
    let mut last_pct = -1i64;
    // segments déjà routés pendant ce batch : re-marqués dans ROUTED via p.segs
    let mut acc_segs: Vec<(f64, f64, f64, f64, u8, f64, u32)> = Vec::new();
    // largeur propre par net : couloir des segments déjà routés = w/2 + w_self/2 + clearance
    let net_widths: std::collections::HashMap<u32, f64> = ap.nets.iter()
        .map(|j| (j.net_id, j.width.unwrap_or(0.2))).collect();
    ap.base.net_widths = net_widths.iter().map(|(k, v)| (*k, *v)).collect();
    for (i, job) in ap.nets.iter().enumerate() {
        let t0 = std::time::Instant::now();
        let w_job = job.width.unwrap_or(0.2);
        let mut segments = Vec::new();
        let mut vias = Vec::new();
        let mut expansions = 0usize;
        let mut ok = true;
        for &(sx, sy, gx, gy, sl) in &job.pairs {
            let mut p = ap.base.clone();
            p.start = (sx, sy);
            p.goal = (gx, gy);
            p.start_layer = sl;
            p.net_id = job.net_id;
            p.segs_own = acc_segs.clone(); // routé dans ce batch, owner=net_id
            match astar_core(p) {
                Err(_) => { ok = false; }
                Ok(out) => {
                    expansions += out.expansions;
                    for mut seg in out.segments {
                        seg.width_mm = w_job; // largeur réelle du net (pas le défaut 0.2)
                        let l = ap.base.layer_names.iter().position(|n| *n == seg.layer).unwrap_or(0) as u8;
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
        // callback de progression : toutes les ~1 s OU à chaque % entier changeant,
        // avec l'état du net (ok) — garantit un appel à l'état final même en échec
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

// ---------- Grille d'occupation pré-remplie par le placement ----------
// owner par cellule à la grille commune (board.grid_mm) : 0 = libre, 1 = obstacle
// statique (hors contour / découpe / keep-out), i+2 = composant i. Tamponnée en Rust
// (une seule fois après placement), buffer statique réutilisé : aucune allocation ensuite.
#[derive(Deserialize)]
struct GridPayload {
    width: f64, height: f64, grid: f64,
    #[serde(default)] outline: Vec<(f64, f64)>,
    #[serde(default)] cutouts: Vec<Vec<(f64, f64)>>,
    #[serde(default)] keep_out: Vec<(f64, f64, f64, f64)>,
    #[serde(default)] refs: Vec<String>,
    #[serde(default)] boxes: Vec<(f64, f64, f64, f64)>, // x0,y0,x1,y1 par composant, même ordre que refs
    #[serde(default)] npth_circles: Vec<(f64, f64, f64)>, // x,y,rayon : écrits dans la grille (owner=1)
    #[serde(default)] pad_circles: Vec<(f64, f64, f64, u32)>, // pads (x,y,r,nid) : owner = 1M + nid (interdit sauf pour ce net)
    #[serde(default)] pad_rects: Vec<(f64, f64, f64, f64, u32)>, // pads rect (x,y,w,h,nid) : blocage exact, pas un cercle
    #[serde(default)] board_uid: String,
    #[serde(default)] grid_key: String, // board_uid + version : clé du cache statique GRID
    #[serde(default)] clearance: f64, // marge de clearance autour contour/découpe/NPTH
}
static GRID: std::sync::Mutex<Option<(String, usize, usize, Vec<u32>, Vec<String>)>> = std::sync::Mutex::new(None);

#[pyfunction]
fn prefill_grid(payload: &str) -> PyResult<String> {
    let p: GridPayload = serde_json::from_str(payload).map_err(|e| pyo3::exceptions::PyValueError::new_err(e.to_string()))?;
    let nx = (p.width / p.grid).round() as usize + 1;
    let ny = (p.height / p.grid).round() as usize + 1;
    // garde-fou anti-OOM : la grille d'occupation est plafonnée côté Python
    // (occupancy_grid_mm) ; ici on refuse proprement au-delà de 256 M cellules
    // (100x55 mm à 0.001 mm = 5.5 G cellules x 4 o = 22 Go -> crash avant fix).
    if nx.saturating_mul(ny) > 256_000_000 {
        return Err(pyo3::exceptions::PyValueError::new_err(format!(
            "prefill_grid: grille trop fine ({}x{} cellules) ; appeler occupancy_grid_mm", nx, ny)));
    }
    let mut owner = vec![0u32; nx * ny];
    // obstacles d'abord (pré-filtre permissif) : hors contour / découpe / keep-out
    // marge en NOMBRE ENTIER de cellules : clr_cells = ceil(clearance / grid)
    let clr_cells = (p.clearance / p.grid).ceil().max(0.0) as i64;
    let clr_mm = clr_cells as f64 * p.grid;
    for x in 0..nx {
        for y in 0..ny {
            let (px, py) = (x as f64 * p.grid, y as f64 * p.grid);
            let mut blocked = false;
            if !p.outline.is_empty() {
                if !point_in_poly(px, py, &p.outline) || dist_point_poly(px, py, &p.outline) < clr_mm {
                    blocked = true;
                }
            }
            for c in &p.cutouts {
                if point_in_poly(px, py, c) || dist_point_poly(px, py, c) < clr_mm {
                    blocked = true;
                }
            }
            if blocked {
                owner[x * ny + y] = 1;
            }
        }
    }
    for &(cx, cy, r) in &p.npth_circles {
        let r_cells = (r / p.grid).ceil().max(1.0) as i64; // r inclut déjà la marge, arrondi en cellules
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
        // blocage rectangulaire exact + marge clearance (en cellules, arrondi SUP)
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
                    // pad : owner = 1M + net_id -> interdit pour les autres nets, débloquable pour le sien.
                    // une cellule déjà bloquée (contour/découpe/NPTH, owner=1) RESTE bloquée :
                    // même le pad de ce net ne doit pas pouvoir router dans la marge de découpe.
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
    // composants ensuite, seulement sur cellules libres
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
    *GRID.lock().unwrap() = Some((gkey, nx, ny, owner, p.refs));
    Ok(format!("{{\"nx\": {}, \"ny\": {}}}", nx, ny))
}

// Candidats DRC depuis la grille : composants hors contour (cellule à 1 dans leur bbox)
// et paires de composants adjacents. Le jugement final reste géométrique exact (Python).
#[pyfunction]
fn grid_candidates() -> PyResult<String> {
    let g = GRID.lock().unwrap();
    let Some((_uid, nx, ny, owner, refs)) = g.as_ref() else { return Ok("[]".to_string()); };
    let (nx, ny) = (*nx, *ny);
    let mut out: Vec<serde_json::Value> = Vec::new();
    // paires adjacentes d'owners distincts >= 2
    let mut seen = std::collections::HashSet::new();
    for x in 0..nx {
        for y in 0..ny {
            let a = owner[x * ny + y];
            if a < 2 || a >= 1_000_000 { continue; } // pads (>= 1M) exclus : pas des composants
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

#[pymodule]
fn pcbc_rust(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(drc::drc_check, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_connectivity, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_planes, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_routing, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_extensions, m)?)?;
    m.add_function(wrap_pyfunction!(drc::drc_placement, m)?)?;
    m.add_function(wrap_pyfunction!(astar_route, m)?)?;
    m.add_function(wrap_pyfunction!(route_all, m)?)?;
    m.add_function(wrap_pyfunction!(auto_place, m)?)?;
    m.add_function(wrap_pyfunction!(prefill_grid, m)?)?;
    m.add_function(wrap_pyfunction!(grid_candidates, m)?)?;
    Ok(())
}

#[derive(Deserialize)]
struct PlacePayload {
    width: f64, height: f64, grid: f64, clearance: f64,
    refs: Vec<String>,
    fixed: Vec<String>,
    sizes: Vec<(f64, f64)>,                 // w,h par ref (même ordre que refs)
    neighbors: Vec<Vec<usize>>,             // indices de refs voisins (signaux)
    #[serde(default)] power_neighbors: Vec<Vec<usize>>, // voisins de même rail d'alim (attraction renforcée)
    #[serde(default)] near_neighbors: Vec<Vec<usize>>,  // paires `near` (attraction forte, poids 0.5)
    init: Vec<(f64, f64)>,                 // position initiale par ref
    #[serde(default)] rots: Vec<f64>,      // rotation initiale (degrés) par ref
    #[serde(default)] outline: Vec<(f64, f64)>,   // contour aplati ; vide = rectangle width×height
    #[serde(default)] cutouts: Vec<Vec<(f64, f64)>>, // découpes internes (polygones absolus)
    #[serde(default)] npth_circles: Vec<(f64, f64, f64)>, // trous NPTH (x,y,rayon+clearance) : interdits au placement
    iterations: usize,
}

#[derive(Serialize)]
struct PlaceOut { pos: Vec<(f64, f64)>, rots: Vec<f64> }

fn poly_centroid(poly: &[(f64, f64)]) -> (f64, f64) {
    // Centroïde surfacique (formule du shoelace) ; repli sur la moyenne des sommets si aire nulle.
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

// Recouvrement OBB-OBB par SAT : Some(mtv) si collision, mtv = vecteur minimal de séparation.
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

    // Centre de référence : centroïde du contour si fourni, sinon centre de la boîte englobante.
    let center = if !p.outline.is_empty() {
        poly_centroid(&p.outline)
    } else {
        (p.width / 2.0, p.height / 2.0)
    };

    // AABB de la boîte tournée (cohérente avec le DRC _bbox) : bw = w|cos|+h|sin|, etc.
    let aabb_half = |i: usize, rot: f64| {
        let (w, h) = p.sizes[i];
        let r = rot.to_radians();
        let (c, s) = (r.cos().abs(), r.sin().abs());
        ((w * c + h * s) / 2.0, (w * s + h * c) / 2.0)
    };
    let rect_contains = |i: usize, x: f64, y: f64, rot: f64| {
        let (hw, hh) = aabb_half(i, rot);
        if p.outline.is_empty() {
            // marge de clearance au bord (cohérent avec le DRC board_outline grille)
            return x >= hw + p.clearance && x <= p.width - hw - p.clearance
                && y >= hh + p.clearance && y <= p.height - hh - p.clearance;
        }
        // les 8 points remarquables de la AABB (4 coins + 4 milieux d'arêtes) doivent
        // être dans le contour, et hors des découpes avec au moins `clearance` de marge
        // (cohérent avec le DRC cutout_clearance ; les milieux couvrent le cas d'une
        // découpe circulaire où le point le plus proche est au milieu d'une arête)
        [(x - hw, y - hh), (x + hw, y - hh), (x + hw, y + hh), (x - hw, y + hh),
         (x, y - hh), (x + hw, y), (x, y + hh), (x - hw, y)]
            .iter().all(|&(cx, cy)| {
                point_in_poly(cx, cy, &p.outline)
                    && p.cutouts.iter().all(|cut| {
                        !point_in_poly(cx, cy, cut) && dist_point_poly(cx, cy, cut) >= p.clearance
                    })
                    && p.npth_circles.iter().all(|&(nx, ny, nr)| {
                        ((cx - nx).powi(2) + (cy - ny).powi(2)).sqrt() >= nr
                    })
            })
    };
    // Point valide le plus proche du centre (anneaux croissants) ; None si aucun.
    // Point valide le plus proche de (x, y) (anneaux croissants autour du centre,
    // puis choix du candidat le plus proche de la requête à chaque rayon) ; None si aucun.
    // Ne pas favoriser l'angle 0 : sur un anneau, rescaper systématiquement vers l'est
    // collapsait tout le placement dans un seul secteur.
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
            r = (r * 1.4).max(r + p.grid); // pas géométrique : ~15 anneaux au lieu de ~450
        }
        None
    };
    // Ramène (x, y) dans le contour valide par bissection vers un point valide (déterministe).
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

    // Hash spatial uniforme : cell -> indices. Toute paire en interaction (recouvrement
    // ou répulsion courte portée) est à moins de `cell` du centre de l'autre, donc dans
    // les 9 cellules voisines : on passe de O(n²) à O(n·k) par itération.
    let max_dim = p.sizes.iter().map(|(w, h)| w.hypot(*h)).fold(0.0, f64::max);
    let build_hash = |pos: &Vec<(f64, f64)>, cell: f64| -> std::collections::HashMap<(i64, i64), Vec<usize>> {
        let mut h = std::collections::HashMap::with_capacity(n * 2);
        for (i, &(x, y)) in pos.iter().enumerate() {
            h.entry(((x / cell).floor() as i64, (y / cell).floor() as i64))
                .or_insert_with(Vec::new).push(i);
        }
        h
    };

    // Phase 2 : séparation exacte OBB (SAT), paires voisines seulement (hash spatial).
    // Boîtes inflées du clearance : un "overlap" SAT > 0 signifie gap < clearance.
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
                // sur la grille, toujours (règle d'or : pads alignés)
                pos[i] = ((nx / p.grid).round() * p.grid, (ny / p.grid).round() * p.grid);
            }
        }
    };

    // Phase 1 : force-directed (positions), avec séparation intercalée pour
    // désenchetrer les amas formés par l'attraction. Les forces de chaque composant
    // sont calculées en parallèle (std::thread::scope, sans dépendance externe) à
    // partir d'un snapshot des positions (Jacobi), puis appliquées séquentiellement.
    let every = (p.iterations / 10).max(1);
    let nthreads = std::thread::available_parallelism().map(|v| v.get()).unwrap_or(1).min(8);
    let r_rep = 20.0;
    let cell_rep = (r_rep + max_dim + 2.0 * p.clearance).max(8.0);
    let chunk = (n + nthreads - 1) / nthreads;
    for it in 0..p.iterations {
        // callback de progression : tous les ~10% d'itérations (et à 100%)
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
                        // composants partageant un rail d'alim : regroupés pour se servir du plan
                        let pn = p.power_neighbors.get(i).map(|v| v.as_slice()).unwrap_or(&[]);
                        if !pn.is_empty() {
                            let nx = pn.iter().map(|&j| pos_snap[j].0).sum::<f64>() / pn.len() as f64;
                            let ny = pn.iter().map(|&j| pos_snap[j].1).sum::<f64>() / pn.len() as f64;
                            fx += (nx - x) * 0.30;
                            fy += (ny - y) * 0.30;
                        }
                        // paires `near` (règles utilisateur) : attraction forte, mais jamais au
                        // point de provoquer un recouvrement avec le partenaire (sinon un composant
                        // fixé sur le bord, ex. connecteur, se fait attirer dans le composant `near`)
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
                        // paires voisines uniquement (hash spatial 3x3)
                        let (wa, ha) = p.sizes[i];
                        let (cx, cy) = ((x / cell_rep).floor() as i64, (y / cell_rep).floor() as i64);
                        for ddx in -1..=1i64 {
                            for ddy in -1..=1i64 {
                                if let Some(v) = hash.get(&(cx + ddx, cy + ddy)) {
                                    for &j in v {
                                        if j == i { continue; }
                                        let (ox, oy) = pos_snap[j];
                                        let (wb, hb) = p.sizes[j];
                                        // répulsion par recouvrement OBB réel (boîtes inflées du clearance)
                                        if let Some((mx, my)) = obb_mtv(x, y, wa + 2.0 * p.clearance, ha + 2.0 * p.clearance, rots_snap[i],
                                                                        ox, oy, wb + 2.0 * p.clearance, hb + 2.0 * p.clearance, rots_snap[j]) {
                                            let l = (mx * mx + my * my).sqrt();
                                            let (ux, uy) = if l < 1e-9 { (1.0, 0.0) } else { (mx / l, my / l) };
                                            let push = l * 1.5;
                                            fx -= ux * push;
                                            fy -= uy * push;
                                        }
                                        // répulsion courte portée entre toutes les paires : sans elle, le nuage
                                        // se contracte en un seul amas (l'attraction de chaîne ne le répartit pas,
                                        // surtout sur une forme en anneau où il faut occuper tout le pourtour).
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

    // Phase 2b : réparation déterministe des recouvrements résiduels (ex. composant
    // `near` attiré du mauvais côté d'un connecteur fixé en bord de carte) : on déplace
    // chaque composant mobile en conflit vers le point valide le plus proche (anneaux
    // autour de sa position courante) qui respecte contour, découpes ET clearance.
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
            r = (r * 1.4).max(r + p.grid); // pas géométrique : ~15 anneaux au lieu de ~450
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
                        // sur la grille, toujours (règle d'or : pads alignés)
                        pos[i] = ((fx / p.grid).round() * p.grid, (fy / p.grid).round() * p.grid);
                        any = true;
                    }
                }
            }
            if !any { break; }
        }
    };
    repair_overlaps(&mut pos, &rots);

    // Phase 3 : affinage de la rotation (multiples de 90° seulement, pour garder les pads sur la grille), 2 passes.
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
                a += 90.0; // rotations en multiples de 90° uniquement : les pads restent alignés sur la grille
            }
            rots[i] = best_rot;
        }
        separation(&mut pos, &rots);
    }
    separation(&mut pos, &rots);
    repair_overlaps(&mut pos, &rots);

    Ok(serde_json::to_string(&PlaceOut { pos, rots }).unwrap())
}
