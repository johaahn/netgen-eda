// Port fidèle de LINE::Walkaround (pns_line.cpp) + HullIntersection (pns_utils.cpp).
// Entiers nm, bit-exact vs oracle. Pas d'arcs (restoreUntouchedArcs omis).

use super::geom::{point_on_seg, seg_intersect_point, LineChain, Seg, V2};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum VertexType {
    Inside,
    Outside,
    OnEdge,
}

#[derive(Clone, Debug)]
struct Vertex {
    vtype: VertexType,
    is_hull: bool,
    pos: V2,
    neighbours: Vec<usize>,
    indexp: i64,
    indexh: i64,
    visited: bool,
}

fn are_neighbours(x: i64, y: i64, max: i64) -> bool {
    // pns_line.cpp:233 — traduction 1:1 (pas de borne sur y, x=-1 autorisé)
    if x > 0 && x - 1 == y {
        return true;
    }
    if x < max - 1 && x + 1 == y {
        return true;
    }
    false
}

/// côté du point p par rapport au segment s (>0 = gauche), comme SEG::Side.
fn side(s: Seg, p: V2) -> i128 {
    let abx = (s.b.x - s.a.x) as i128;
    let aby = (s.b.y - s.a.y) as i128;
    abx * (p.y as i128 - s.a.y as i128) - aby * (p.x as i128 - s.a.x as i128)
}

#[derive(Clone, Copy, Debug)]
struct Intersection {
    p: V2,
    is_corner_our: bool,
    is_corner_their: bool,
    index_our: i64,
    index_their: i64,
    valid: bool,
}

/// Intersect(hull, line) : toutes les intersections segment-segment avec flags de coin.
fn intersect(hull: &LineChain, line: &LineChain) -> Vec<Intersection> {
    let mut raw = Vec::new();
    for i in 0..hull.segment_count() {
        let hs = hull.segment(i);
        for j in 0..line.segment_count() {
            let ls = line.segment(j);
            if let Some(_) = super::geom::seg_seg_intersect_exact(hs, ls) {
                if let Some(p) = seg_intersect_point(hs, ls) {
                    let is_corner_our = p == hull.point(i) || p == hull.point(i + 1);
                    let is_corner_their = p == line.point(j) || p == line.point(j + 1);
                    raw.push(Intersection {
                        p,
                        is_corner_our,
                        is_corner_their,
                        index_our: i as i64,
                        index_their: j as i64,
                        valid: false,
                    });
                }
            }
        }
    }
    raw
}

/// Port fidèle de HullIntersection (pns_utils.cpp).
fn hull_intersection(hull: &LineChain, line: &LineChain) -> Vec<Intersection> {
    let mut ips = Vec::new();
    if line.point_count() < 2 {
        return ips;
    }
    for mut p in intersect(hull, line) {
        if !p.is_corner_our && !p.is_corner_their {
            p.valid = true;
            ips.push(p);
            continue;
        }
        let mut index_our = p.index_our;
        if index_our >= hull.segment_count() as i64 {
            index_our -= hull.segment_count() as i64;
        }
        let mut d1: Vec<Seg> = Vec::new();
        if p.is_corner_our {
            d1.push(hull.segment(index_our as usize));
            if index_our > 0 {
                d1.push(hull.segment((index_our - 1) as usize));
            } else {
                d1.push(hull.segment(hull.segment_count() - 1));
            }
        } else {
            d1.push(hull.segment(index_our as usize));
        }
        let mut d2: Vec<V2> = Vec::new();
        if p.is_corner_their {
            if p.index_their > 0 {
                d2.push(line.segment((p.index_their - 1) as usize).a);
            }
            if p.index_their < (line.point_count() - 1) as i64 {
                d2.push(line.segment(p.index_their as usize).b);
            }
        } else {
            d2.push(line.segment(p.index_their as usize).a);
            d2.push(line.segment(p.index_their as usize).b);
        }
        for ds in &d1 {
            for dp in &d2 {
                if side(*ds, *dp) > 0 {
                    p.valid = true;
                }
            }
        }
        if p.valid {
            ips.push(p);
        }
    }
    ips
}

/// Port fidèle de LINE::Walkaround( aObstacle, aPath, aCw ) — traduction 1:1
/// de pns_line.cpp, en s'appuyant sur les primitives kimath strictes de geom.
pub fn walkaround(line: &LineChain, obstacle: &LineChain, cw: bool) -> Option<LineChain> {
    use super::geom::{
        find_strict, intersect_strict, point_inside_strict, point_on_edge_strict,
        seg_collinear, seg_contains, simplify2_strict, split_strict, IntersectionX, Seg, V2,
    };
    if line.segment_count() < 1 {
        return None;
    }
    let p_first = line.pts[0];
    let in_first = point_inside_strict(obstacle, p_first) && !point_on_edge_strict(obstacle, p_first);
    if in_first {
        return None;
    }

    // HullIntersection(aObstacle, line, ips) — pns_utils.cpp
    let raw = intersect_strict(obstacle, line, false);
    let mut ips: Vec<IntersectionX> = Vec::new();
    for mut p in raw {
        if !p.is_corner_our && !p.is_corner_their {
            ips.push(p);
            continue;
        }
        if p.index_our >= obstacle.segment_count() as i64 {
            p.index_our -= obstacle.segment_count() as i64;
        }
        let mut d1: Vec<Seg> = Vec::new();
        if p.is_corner_our {
            d1.push(obstacle.segment(p.index_our as usize));
            let prev = if p.index_our > 0 { p.index_our - 1 } else { obstacle.segment_count() as i64 - 1 };
            d1.push(obstacle.segment(prev as usize));
        } else {
            d1.push(obstacle.segment(p.index_our as usize));
        }
        let mut d2: Vec<V2> = Vec::new();
        if p.is_corner_their {
            if p.index_their > 0 {
                d2.push(line.segment((p.index_their - 1) as usize).a);
            }
            if p.index_their < (line.point_count() - 1) as i64 {
                d2.push(line.segment(p.index_their as usize).b);
            }
        } else {
            d2.push(line.segment(p.index_their as usize).a);
            d2.push(line.segment(p.index_their as usize).b);
        }
        let mut valid = false;
        for ds in &d1 {
            for dp in &d2 {
                // SEG::Side(dp) > 0
                let side = ((ds.b.x - ds.a.x) as i128) * ((dp.y - ds.a.y) as i128)
                    - ((ds.b.y - ds.a.y) as i128) * ((dp.x - ds.a.x) as i128);
                if side > 0 {
                    valid = true;
                }
            }
        }
        if valid {
            ips.push(p);
        }
    }

    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG wa-ips={:?}", ips.iter().map(|p| (p.p.x, p.p.y, p.index_our, p.index_their, p.is_corner_our, p.is_corner_their)).collect::<Vec<_>>());
    }
    let mut pnew = line.clone();
    let mut hnew = obstacle.clone();

    if let Some(isect) = pnew.self_intersecting() {
        if isect.p != *pnew.pts.last().unwrap() {
            split_strict(&mut pnew, isect.p);
        }
    }
    for ip in &ips {
        if find_strict(&pnew, ip.p, 1) < 0 {
            split_strict(&mut pnew, ip.p);
        }
        if find_strict(&hnew, ip.p, 1) < 0 {
            split_strict(&mut hnew, ip.p);
        }
    }
    for i in 0..pnew.point_count() {
        let p = pnew.point(i);
        if point_on_edge_strict(&hnew, p) && find_strict(&hnew, p, 0) < 0 {
            split_strict(&mut hnew, p);
        }
    }

    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG wa-pnew={:?}", pnew.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
        eprintln!("DBG wa-hnew={:?}", hnew.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
    }
    let hnew = if !cw { hnew.reverse() } else { hnew };

    let mut vts: Vec<Vertex> = Vec::new();
    let find_vertex = |vts: &Vec<Vertex>, pos: V2| -> Option<usize> {
        vts.iter().position(|v| v.pos == pos)
    };

    for i in 0..pnew.point_count() {
        let p = pnew.point(i);
        let on_edge = point_on_edge_strict(&hnew, p);
        let inside = point_inside_strict(&hnew, p);
        vts.push(Vertex {
            vtype: if inside && !on_edge {
                VertexType::Inside
            } else if on_edge {
                VertexType::OnEdge
            } else {
                VertexType::Outside
            },
            is_hull: false,
            pos: p,
            neighbours: Vec::new(),
            indexp: i as i64,
            indexh: -1,
            visited: false,
        });
    }
    for i in 0..pnew.point_count().saturating_sub(1) {
        vts[i].neighbours.push(i + 1);
    }
    for i in 1..pnew.point_count() {
        vts[i].neighbours.push(i - 1);
    }
    // (les liens hull sont ajoutés après, comme dans le vendor)
    for i in 0..hnew.point_count() {
        let hp = hnew.point(i);
        if let Some(vi) = find_vertex(&vts, hp) {
            vts[vi].is_hull = true;
            vts[vi].indexh = i as i64;
        } else {
            vts.push(Vertex {
                vtype: VertexType::OnEdge,
                is_hull: true,
                pos: hp,
                neighbours: Vec::new(),
                indexp: -1,
                indexh: i as i64,
                visited: false,
            });
        }
    }
    for i in 0..hnew.point_count() {
        if let (Some(a), Some(b)) = (find_vertex(&vts, hnew.point(i)), find_vertex(&vts, hnew.point(i + 1))) {
            vts[a].neighbours.push(b);
        }
    }

    let in_last = point_inside_strict(obstacle, line.last()) && !point_on_edge_strict(obstacle, line.last());
    let mut append_v = true;
    let mut last_dst: i128 = i64::MAX as i128;

    let mut vi = 0usize;
    let mut v_prev: Option<usize> = None;
    let mut out = LineChain::new();
    let mut iter_limit = 1000i32;
    let hn = hnew.point_count();

    while vts[vi].indexp != (pnew.point_count() - 1) as i64 {
        iter_limit -= 1;
        if iter_limit == 0 {
            return None;
        }
        if vts[vi].visited {
            break;
        }
        out.append(vts[vi].pos);
        if std::env::var("PNS_DEBUG2").is_ok() {
            eprintln!("DBG wa-visit ip={} ih={} type={:?} pos=({},{})", vts[vi].indexp, vts[vi].indexh, vts[vi].vtype, vts[vi].pos.x, vts[vi].pos.y);
        }
        let mut v_next: Option<usize> = None;

        match vts[vi].vtype {
            VertexType::Outside => {
                out.append(vts[vi].pos);
                let mut fallback: Option<usize> = None;
                for &vn in vts[vi].neighbours.clone().iter() {
                    if are_neighbours(vts[vn].indexp, vts[vi].indexp, pnew.point_count() as i64)
                        && vts[vn].vtype != VertexType::Inside
                    {
                        if !vts[vn].visited {
                            v_next = Some(vn);
                            break;
                        } else if Some(vn) != v_prev {
                            fallback = Some(vn);
                        }
                    }
                }
                if v_next.is_none() {
                    v_next = fallback;
                }
                if v_next.is_none() {
                    return None;
                }
            }
            VertexType::OnEdge => {
                for &vn in vts[vi].neighbours.clone().iter() {
                    if vts[vn].vtype == VertexType::Outside && !vts[vn].visited {
                        v_next = Some(vn);
                        break;
                    }
                }
                if v_next.is_none() {
                    for &vn in vts[vi].neighbours.clone().iter() {
                        if vts[vn].vtype == VertexType::OnEdge
                            && !vts[vn].is_hull
                            && are_neighbours(vts[vn].indexp, vts[vi].indexp, pnew.point_count() as i64)
                            && vts[vn].indexh == (vts[vi].indexh + 1).rem_euclid(hn as i64)
                        {
                            v_next = Some(vn);
                            break;
                        }
                    }
                }
                if v_next.is_none() {
                    for &vn in vts[vi].neighbours.clone().iter() {
                        if vts[vn].vtype == VertexType::OnEdge
                            && vts[vn].indexh == (vts[vi].indexh + 1).rem_euclid(hn as i64)
                        {
                            v_next = Some(vn);
                            break;
                        }
                    }
                    if v_next.is_some() {
                        for vt in vts.iter_mut() {
                            if vt.is_hull {
                                vt.visited = false;
                            }
                        }
                    }
                    if in_last {
                        if let Some(nxt) = v_next {
                            let d = vts[nxt].pos.squared_distance(line.last());
                            if d < last_dst {
                                last_dst = d;
                            } else {
                                let seg = Seg { a: vts[vi].pos, b: vts[nxt].pos, width: 0 };
                                let proj = nearest_point_on_seg(line.last(), seg);
                                if std::env::var("PNS_DEBUG").is_ok() {
                                    eprintln!("DBG inlast-proj hull={:?} last=({},{}) proj=({},{})", hnew.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>(), line.last().x, line.last().y, proj.x, proj.y);
                                }
                                out.append(proj);
                                append_v = false;
                                break;
                            }
                        }
                    }
                }
            }
            VertexType::Inside => {}
        }

        vts[vi].visited = true;
        v_prev = Some(vi);
        if std::env::var("PNS_DEBUG2").is_ok() {
            if let Some(nv) = v_next { eprintln!("DBG wa-next ({},{})", vts[nv].pos.x, vts[nv].pos.y); }
        }
        vi = v_next?;
    }

    if append_v {
        out.append(vts[vi].pos);
    }
    simplify2_strict(&mut out, false);
    if std::env::var("PNS_DEBUG").is_ok() {
        eprintln!("DBG wa-out cw={} {:?}", cw, out.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
    }
    Some(out)
}

fn nearest_point_on_seg(p: V2, s: Seg) -> V2 {
    // SEG::NearestPoint — rescale arrondi (comme line_placer::nearest_point)
    use super::geom::rescale;
    let dx = (s.b.x - s.a.x) as i128;
    let dy = (s.b.y - s.a.y) as i128;
    let len_sq = dx * dx + dy * dy;
    if len_sq == 0 {
        return s.a;
    }
    let t = (p.x - s.a.x) as i128 * dx + (p.y - s.a.y) as i128 * dy;
    if t < 0 {
        return s.a;
    } else if t > len_sq {
        return s.b;
    }
    // vendor: rescale<int64> = (t*d + len_sq/2)/len_sq en __int128, arrondi half-away
    let xp = super::geom::rescale128(t, dx, len_sq);
    let yp = super::geom::rescale128(t, dy, len_sq);
    V2::new(s.a.x + xp as i64, s.a.y + yp as i64)
}

#[cfg(test)]
mod wa_tests {
    use super::*;
    use crate::pns::geom::{segment_hull, LineChain, Seg, V2};

    #[test]
    fn wall_detour() {
        let wall = Seg {
            a: V2::new(20_000_000, 2_000_000),
            b: V2::new(20_000_000, 18_000_000),
            width: 200_000,
        };
        let hull = segment_hull(wall, 200_000, 200_000);
        let path = LineChain::from_pts(vec![V2::new(4_000_000, 10_000_000), V2::new(34_000_000, 10_000_000)]);
        let out = walkaround(&path, &hull, true);
        assert!(out.is_some(), "walkaround a retourné None");
        let out = out.unwrap();
        assert!(out.point_count() >= 3);
    }
}

// ---------------------------------------------------------------------------
// Port fidèle de la classe WALKAROUND (pns_walkaround.h/cpp) :
// politiques CW/CCW, singleStep (nearestObstacle + cluster + Walkaround),
// Route (boucle d'itérations avec limite de longueur).
// ---------------------------------------------------------------------------

use super::geom::Obstacle;
use super::hull;
use super::node::Node;

pub const WP_CW: usize = 0;
pub const WP_CCW: usize = 1;
pub const MAX_WALK_POLICIES: usize = 2;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum WalkStatus {
    Stuck,
    InProgress,
    AlmostDone,
    Done,
}

pub struct WalkResult {
    pub status: [WalkStatus; MAX_WALK_POLICIES],
    pub lines: [LineChain; MAX_WALK_POLICIES],
}

/// PNS::WALKAROUND
pub struct Walkaround<'a> {
    pub world: &'a Node,
    pub width: i64,
    pub clearance: i64,
    pub layer: i32,
    pub net: u32,
    pub iteration_limit: i32,
    pub goal: V2,
    pub length_expansion_factor: f64,
    pub enabled: [bool; MAX_WALK_POLICIES],
    pub initial_length: i64,
    pub current: WalkResult,
    pub iteration: i32,
    pub dbg_route: bool,
}

impl<'a> Walkaround<'a> {
    pub fn new(world: &'a Node, initial: &LineChain, width: i64, layer: i32, net: u32, goal: V2) -> Self {
        Self {
            world,
            width,
            clearance: world.clearance,
            layer,
            net,
            iteration_limit: 40,
            length_expansion_factor: 10.0,
            enabled: [true, true],
            initial_length: initial.length(),
            current: WalkResult {
                status: [WalkStatus::InProgress; MAX_WALK_POLICIES],
                lines: [initial.clone(), initial.clone()],
            },
            iteration: 0,
            goal,
            dbg_route: false,
        }
    }

    fn hull_of(&self, ob: Obstacle) -> LineChain {
        match ob {
            Obstacle::Seg(s) => hull::segment_hull(s, self.clearance, self.width),
            Obstacle::Poly { .. } => LineChain::new(),
            Obstacle::Rect { c, hx, hy } => hull::octagonal_hull(
                V2::new(c.x - hx, c.y - hy),
                V2::new(2 * hx, 2 * hy),
                self.clearance + (self.width + 1) / 2,
                0,
            ),
            Obstacle::Circle { c, r } => {
                let cl = self.clearance + (self.width + 1) / 2;
                hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl,
                                     hull::circle_hull_chamfer(r, cl))
            }
        }
    }

    /// un pas pour une policy : nearestObstacle -> cluster -> walkaround chaque item du cluster
    fn single_step_policy(&mut self, pol: usize, cw: bool) {
        if self.current.status[pol] != WalkStatus::InProgress {
            return;
        }
        let line = self.current.lines[pol].clone();
        // HULL_ROUNDING_TOLERANCE_IU = 5 (pns_walkaround.h) : marge d'arrondi du hull
        let near = self.world.nearest_obstacle(&line, self.width, self.net, self.layer);
        if std::env::var("PNS_DEBUG").is_ok() {
            if let Some((idx, d)) = &near {
                let ob = self.world.obstacles[*idx].ob;
                eprintln!("DBG step pol={} line={:?} obs={:?} d={} net={} head_net={} n_obs={}", pol, line.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>(), match ob { super::geom::Obstacle::Seg(s)=>(s.a.x,s.a.y,s.b.x,s.b.y), super::geom::Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy), super::geom::Obstacle::Circle{c,r}=>(c.x,c.y,r,r), super::geom::Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y) }, d, self.world.obstacles[*idx].net, self.net, self.world.obstacles.len());
            }
        }
        let Some((near_idx, _d)) = near else {
            self.current.status[pol] = WalkStatus::Done;
            return;
        };
        let ob = self.world.obstacles[near_idx].ob;
        let clr = match ob {
            super::geom::Obstacle::Seg(_) => self.clearance - 4, // net -5 (hullRounding 5, -1 collideSimple)
            _ => self.clearance,
        };
        let collides = (0..line.segment_count()).any(|i| {
            let ps = Seg { a: line.pts[i], b: line.pts[i + 1], width: self.width };
            super::geom::obstacle_collide(ps, ob, clr)
        });
        if !collides {
            self.current.status[pol] = WalkStatus::Done;
            return;
        }
        let cluster_margin = 2 * self.clearance + self.width;
        if std::env::var("PNS_DEBUG2").is_ok() {
            eprintln!("AC BEGIN start={near_idx} margin={cluster_margin}");
        }
        let topo = super::topology::Topology::new(self.world);
        // MaxMarginClusterItems = 2048 (pns_walkaround.cpp:40), aExcludedNet = line.Net()
        let cluster_obj = topo.assemble_cluster(near_idx, self.layer, self.net, cluster_margin, 2048);
        let cluster = cluster_obj.items;
        if std::env::var("PNS_DEBUG2").is_ok() {
            eprintln!("DBG cluster pol={} start={:?} n={} items={:?}", pol,
                match ob { super::geom::Obstacle::Seg(s)=>(s.a.x,s.a.y,s.b.x,s.b.y), _=>(0,0,0,0) },
                cluster.len(),
                cluster.iter().map(|&ci| match self.world.obstacles[ci].ob {
                    super::geom::Obstacle::Seg(s)=>(s.a.x,s.a.y,s.b.x,s.b.y),
                    super::geom::Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy),
                    super::geom::Obstacle::Circle{c,r}=>(c.x,c.y,r,r),
                    super::geom::Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y),
                }).collect::<Vec<_>>());
        }
        let mut path = line.clone();
        // processCluster (pns_walkaround.cpp:212) : timeout wallclock AVANT chaque item
        // (ADVANCED_CFG shim m_PNSProcessClusterTimeout = 0 -> abort dès que elapsed > 0 ms).
        // En cas de timeout, la ligne garde les walks déjà faits et status -> ST_STUCK.
        let start_time = std::time::Instant::now();
        // miroir du shim : m_PNSProcessClusterTimeout = 3600000 (jamais déclenché -> déterministe)
        let timeout_ms: i64 = 3_600_000;
        for &ci in &cluster {
            let elapsed = start_time.elapsed().as_millis() as i64;
            if elapsed > timeout_ms {
                self.current.lines[pol] = path;
                self.current.status[pol] = WalkStatus::Stuck;
                return;
            }
            let cl_item = self.world.obstacles[ci].ob;
            // pad tourné : hull vide côté oracle (SHAPE_POLY_SET -> BuildHullForPrimitiveShape
            // cas default -> SHAPE_LINE_CHAIN vide) => walkaround no-op
            let h = if self.world.obstacles[ci].hull_empty {
                super::geom::LineChain::new()
            } else {
                self.hull_of(cl_item)
            };
            if std::env::var("PNS_DEBUG2").is_ok() {
                let wob = &self.world.obstacles[ci];
                eprintln!("DBG hull ci={} net={} kind={} empty={} ob={:?} hull_n={} hull={:?}",
                    ci, wob.net, wob.kind, wob.hull_empty,
                    match wob.ob { super::geom::Obstacle::Seg(s)=>(s.a.x,s.a.y,s.b.x,s.b.y,s.width), super::geom::Obstacle::Rect{c,hx,hy}=>(c.x,c.y,hx,hy,0), super::geom::Obstacle::Circle{c,r}=>(c.x,c.y,r,r,0), super::geom::Obstacle::Poly{pts,c}=>(c.x,c.y,pts[0].x,pts[0].y,0) },
                    h.pts.len(),
                    h.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
            }
            path.simplify2(); // vendor : aLine.Line().Simplify2() avant chaque Walkaround
            let wa_in_dbg = std::env::var("PNS_DEBUG").is_ok();
            if wa_in_dbg {
                eprintln!("DBG wa-in pol={} cw={} path={:?}", pol, cw, path.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
            }
            match walkaround(&path, &h, cw) {
                Some(np) => path = np,
                None => {
                    self.current.lines[pol] = path;
                    self.current.status[pol] = WalkStatus::Stuck;
                    return;
                }
            }
        }
        self.current.lines[pol] = path;
    }

    /// WALKAROUND::Route
    pub fn route(mut self, initial: &LineChain) -> WalkResult {
        if std::env::var("PNS_DEBUG").is_ok() { self.dbg_route = true; }
        self.initial_length = initial.length().max(1);
        while self.iteration < self.iteration_limit {
            let mut still_in_progress = false;
            for pol in 0..MAX_WALK_POLICIES {
                if !self.enabled[pol] {
                    continue;
                }
                self.single_step_policy(pol, pol == WP_CW);
                let st = self.current.status[pol];
                if st == WalkStatus::InProgress {
                    still_in_progress = true;
                }
                // limite d'expansion de longueur (m_lengthLimitOn)
                if st != WalkStatus::Done {
                    let lf = self.current.lines[pol].length() as f64 / self.initial_length as f64;
                    if lf > self.length_expansion_factor {
                        self.current.status[pol] = WalkStatus::AlmostDone;
                    }
                }
            }
            if !still_in_progress {
                break;
            }
            self.iteration += 1;
        }
        for pol in 0..MAX_WALK_POLICIES {
            let st = &mut self.current.status[pol];
            let ln = &self.current.lines[pol];
            if *st == WalkStatus::InProgress {
                *st = WalkStatus::AlmostDone;
            }
            if ln.segment_count() < 1 || ln.pts.first() != initial.pts.first() {
                *st = WalkStatus::Stuck;
            }
            if ln.point_count() > 0 && ln.last() != initial.last() {
                *st = WalkStatus::AlmostDone;
            }
            if self.dbg_route {
                eprintln!("DBG route-end pol={} st={:?} segs={} last={:?}", pol, *st, ln.segment_count(), ln.pts.last().map(|q|(q.x,q.y)));
                if pol == 0 { eprintln!("DBG route-end pol0 line={:?}", ln.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>()); }
                let near = self.world.nearest_obstacle(ln, self.width, self.net, self.layer);
                eprintln!("DBG route-end pol={} nearest={:?}", pol, near.map(|(i,d)| (i, d, match self.world.obstacles.get(i) { Some(w)=>(w.net, w.kind), None=> (0,0) })));
            }
        }
        self.current
    }
}

#[cfg(test)]
mod led5_tests {
    use super::*;
    use crate::pns::geom::{LineChain, V2};

    #[test]
    fn walkaround_pad_step1() {
        // input = initial line LED5 job B ; hull = pad D6 (LED6) 0.4x0.4 + cl 0.3
        let line = LineChain::from_pts(vec![
            V2::new(-22047589, 50813374),
            V2::new(-3186626, 50813374),
            V2::new(1000000, 55000000),
        ]);
        let hull = LineChain::closed(vec![
            V2::new(-20547589, 50313374),
            V2::new(-19547589, 50313374),
            V2::new(-19547589, 51313374),
            V2::new(-20547589, 51313374),
        ]);
        // vendor walk stat (CW): detour par le bas, sans point parasite
        let expected_cw = vec![
            (-22047589, 50813374),
            (-20547589, 50813374),
            (-20547589, 50313374),
            (-19547589, 50313374),
            (-19547589, 50813374),
            (-3186626, 50813374),
            (1000000, 55000000),
        ];
        let out_cw = walkaround(&line, &hull, true).expect("cw walk");
        let got_cw: Vec<(i64, i64)> = out_cw.pts.iter().map(|p| (p.x, p.y)).collect();
        assert_eq!(got_cw, expected_cw, "CW walkaround LED5 step1");
        let expected_ccw = vec![
            (-22047589, 50813374),
            (-20547589, 50813374),
            (-20547589, 51313374),
            (-19547589, 51313374),
            (-19547589, 50813374),
            (-3186626, 50813374),
            (1000000, 55000000),
        ];
        let out_ccw = walkaround(&line, &hull, false).expect("ccw walk");
        let got_ccw: Vec<(i64, i64)> = out_ccw.pts.iter().map(|p| (p.x, p.y)).collect();
        assert_eq!(got_ccw, expected_ccw, "CCW walkaround LED5 step1");
    }
}


#[cfg(test)]
mod walk_dbg {
    use super::*;
    use super::super::geom::V2;

    #[test]
    fn walk_first_hull_da3() {
        // path initial DA3 (nm) et hull rect du pad P65 (trace oracle)
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 61288200),
            V2::new(54438200, 61288200),
            V2::new(58745000, 56981400),
        ]);
        let hull = LineChain { pts: vec![
            V2::new(50622150, 59842350),
            V2::new(52349450, 59842350),
            V2::new(52349450, 61569650),
            V2::new(50622150, 61569650),
        ], closed: true };
        for cw in [true, false] {
            let r = walkaround(&path, &hull, cw);
            eprintln!("cw={} -> {:?}", cw, r.map(|l| l.pts.iter().map(|q| (q.x, q.y)).collect::<Vec<_>>()));
        }
        // attendu oracle (cw): (46345400,61288200) (50622150,61288200) (50622150,59842350)
        // (52349450,59842350) (52349450,61288200) (54438200,61288200) (58745000,56981400)
    }
}

#[cfg(test)]
mod via_corner_dbg {
    use super::*;
    use super::super::geom::{intersect_strict, V2};
    use super::super::hull;

    #[test]
    fn via_hull_intersection_da3() {
        // via GND (50.5027,61.8397) r=533400, cl = 127000 + 203200/2 = 228600
        let r = 533400i64;
        let cl = 228600i64;
        let ch = hull::circle_hull_chamfer(r, cl);
        eprintln!("chamfer={}", ch);
        let c = V2::new(50502700, 61839700);
        let h = hull::octagonal_hull(V2::new(c.x - r, c.y - r), V2::new(2 * r, 2 * r), cl, ch);
        eprintln!("hull pts={:?}", h.pts.iter().map(|q| (q.x, q.y)).collect::<Vec<_>>());
        let path = LineChain::from_pts(vec![
            V2::new(46345400, 61288200),
            V2::new(54438200, 61288200),
        ]);
        let raw = intersect_strict(&h, &path, false);
        for ip in &raw {
            eprintln!("ip p=({},{}) i_our={} i_their={} c_our={} c_their={}", ip.p.x, ip.p.y, ip.index_our, ip.index_their, ip.is_corner_our, ip.is_corner_their);
        }
    }
}

#[cfg(test)]
mod endpoint_dbg {
    use super::*;
    use super::super::geom::V2;

    #[test]
    fn walk_preserves_endpoints() {
        // path horizontal, hull rect qui le coupe au milieu
        let path = LineChain::from_pts(vec![V2::new(0, 0), V2::new(10_000_000, 0)]);
        let hull = LineChain { pts: vec![
            V2::new(4_000_000, -2_000_000), V2::new(6_000_000, -2_000_000),
            V2::new(6_000_000, 2_000_000), V2::new(4_000_000, 2_000_000),
        ], closed: true };
        for cw in [true, false] {
            let out = walkaround(&path, &hull, cw).unwrap();
            eprintln!("cw={} out={:?}", cw, out.pts.iter().map(|q|(q.x,q.y)).collect::<Vec<_>>());
            assert_eq!(out.pts.first(), Some(&V2::new(0, 0)));
            assert_eq!(out.pts.last(), Some(&V2::new(10_000_000, 0)), "cw={} endpoint perdu", cw);
        }
    }
}

#[cfg(test)]
mod stuck23_dbg {
    use super::*;
    use super::super::geom::V2;

    #[test]
    fn walk_stuck23() {
        let path = LineChain::from_pts(vec![V2::new(46345400,61288200),V2::new(49976569,61288200),V2::new(49831519,61433250),V2::new(49042150,61433250),V2::new(49042150,63465350),V2::new(49831519,63465350),V2::new(50043969,63677800),V2::new(48599974,63677800),V2::new(48387524,63465350),V2::new(48940650,63465350),V2::new(48940650,61433250),V2::new(48032881,61433250),V2::new(47915231,61315600),V2::new(47283969,61315600),V2::new(46837600,61761969),V2::new(46837600,62393231),V2::new(47003418,62559049),V2::new(46912120,62650346),V2::new(46912120,62923894),V2::new(48326427,64338200),V2::new(50835174,64338200),V2::new(51841400,63331973),V2::new(51841400,61569650),V2::new(52349450,61569650),V2::new(52349450,61288200),V2::new(54438200,61288200),V2::new(58745000,56981400)]);
        let hull = LineChain { pts: vec![V2::new(48793400,63871226),V2::new(48793400,64144774),V2::new(48599974,64338200),V2::new(48326426,64338200),V2::new(46912120,62923894),V2::new(46912120,62650346),V2::new(47105546,62456920),V2::new(47379094,62456920)], closed: true };
        for cw in [true, false] {
            let r = walkaround(&path, &hull, cw);
            eprintln!("cw={} -> {:?}", cw, r.map(|l| l.pts.iter().map(|q| (q.x, q.y)).collect::<Vec<_>>()));
        }
        // attendu kicad (k23):
        let _k = vec![(46345400,61288200),(49976569,61288200),(49831519,61433250),(49042150,61433250),(49042150,63465350),(49831519,63465350),(50043969,63677800),(48599974,63677800),(48387524,63465350),(48940650,63465350),(48940650,61433250),(47975350,61433250),(47975350,61770851),(47799499,61595000),(47399701,61595000),(47117000,61877701),(47117000,62226076),(47117000,62456920),(47105546,62456920),(46912120,62650346),(46912120,62923894),(48326427,64338200),(50835174,64338200),(51841400,63331973),(51841400,61569650),(52349450,61569650),(52349450,61288200),(54438200,61288200),(58745000,56981400)];
    }
}
