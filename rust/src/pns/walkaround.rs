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

fn are_neighbours(a: i64, b: i64, n: usize) -> bool {
    if a < 0 || b < 0 {
        return false;
    }
    (a - b).abs() == 1 && (a as usize) < n && (b as usize) < n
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

/// Port fidèle de LINE::Walkaround( aObstacle, aPath, aCw ) — modifie aPath en place.
pub fn walkaround(line: &LineChain, obstacle: &LineChain, cw: bool) -> Option<LineChain> {
    if line.segment_count() < 1 {
        return None;
    }
    let p_first = line.pts[0];
    let in_first = obstacle.point_inside(p_first) && !obstacle.point_on_edge(p_first);
    if in_first {
        return None;
    }

    let ips = hull_intersection(obstacle, line);

    let mut pnew = line.clone();
    let mut hnew = obstacle.clone();

    if let Some(isect) = pnew.self_intersecting() {
        if isect.p != *pnew.pts.last().unwrap() {
            pnew.split(isect.p);
        }
    }

    for ip in &ips {
        if pnew.find(ip.p, 1) < 0 {
            pnew.split(ip.p);
        }
        if hnew.find(ip.p, 1) < 0 {
            hnew.split(ip.p);
        }
    }

    for i in 0..pnew.point_count() {
        let p = pnew.point(i);
        if hnew.point_on_edge(p) && hnew.find(p, 0) < 0 {
            hnew.split(p);
        }
    }

    let hnew = if !cw { hnew.reverse() } else { hnew };

    let mut vts: Vec<Vertex> = Vec::new();
    let find_vertex = |vts: &Vec<Vertex>, pos: V2| -> Option<usize> {
        vts.iter().position(|v| v.pos == pos)
    };

    // sommets du chemin, classés
    for i in 0..pnew.point_count() {
        let p = pnew.point(i);
        let on_edge = hnew.point_on_edge(p);
        let inside = hnew.point_inside(p);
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

    // liens chemin (dans les deux sens)
    for i in 0..pnew.point_count().saturating_sub(1) {
        vts[i].neighbours.push(i + 1);
    }
    for i in 1..pnew.point_count() {
        vts[i].neighbours.push(i - 1);
    }

    // sommets du hull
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

    // liens autour du hull (CPoint wrappe modulo le nombre de points)
    for i in 0..hnew.point_count() {
        if let (Some(a), Some(b)) = (
            find_vertex(&vts, hnew.point(i)),
            find_vertex(&vts, hnew.point(i + 1)),
        ) {
            vts[a].neighbours.push(b);
        }
    }

    let in_last = obstacle.point_inside(line.last()) && !obstacle.point_on_edge(line.last());
    let mut append_v = true;
    let mut last_dst: i128 = i64::MAX as i128;

    let mut vi = 0usize; // vts[0] = départ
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
        let mut v_next: Option<usize> = None;

        match vts[vi].vtype {
            VertexType::Outside => {
                out.append(vts[vi].pos);
                let mut fallback: Option<usize> = None;
                for &vn in vts[vi].neighbours.clone().iter() {
                    if are_neighbours(vts[vn].indexp, vts[vi].indexp, pnew.point_count())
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
                            && are_neighbours(vts[vn].indexp, vts[vi].indexp, pnew.point_count())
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
                                let seg = Seg {
                                    a: vts[vi].pos,
                                    b: vts[nxt].pos,
                                    width: 0,
                                };
                                let proj = nearest_point_on_seg(line.last(), seg);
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
        vi = v_next?;
    }

    if append_v {
        out.append(vts[vi].pos);
    }
    let mut out = out;
    out.simplify2();
    Some(out)
}

fn nearest_point_on_seg(p: V2, s: Seg) -> V2 {
    let abx = s.b.x - s.a.x;
    let aby = s.b.y - s.a.y;
    let len_sq = (abx as i128) * (abx as i128) + (aby as i128) * (aby as i128);
    if len_sq == 0 {
        return s.a;
    }
    let t = (((p.x - s.a.x) as i128 * abx as i128 + (p.y - s.a.y) as i128 * aby as i128)
        .clamp(0, len_sq))
        / len_sq;
    V2::new(
        s.a.x + (abx as i128 * t / len_sq) as i64,
        s.a.y + (aby as i128 * t / len_sq) as i64,
    )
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
