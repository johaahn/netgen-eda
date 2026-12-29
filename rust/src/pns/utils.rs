// Port strict de pns_utils.cpp (fonctions pures utilisées par le moteur).
// SplitAdjacentSegments/SplitAdjacentArcs : no-op ici (ancrage SOLID, pas de joints) — fidèle au flux.

use super::geom::{Seg, V2};

/// LongestCoveringSegment (pns_utils.cpp:683) — traduction 1:1.
pub fn longest_covering_segment(a: Seg, b: Seg) -> Seg {
    let dists = [
        (a.a - b.a).squared_distance(V2::new(0, 0)),
        (a.a - b.b).squared_distance(V2::new(0, 0)),
        (a.b - b.a).squared_distance(V2::new(0, 0)),
        (a.b - b.b).squared_distance(V2::new(0, 0)),
    ];
    let mut max_dist = i128::MIN;
    let mut farthest = 0usize;
    for (i, d) in dists.iter().enumerate() {
        if *d > max_dist {
            max_dist = *d;
            farthest = i;
        }
    }
    match farthest {
        0 => Seg { a: a.a, b: b.a, width: 0 },
        1 => Seg { a: a.a, b: b.b, width: 0 },
        2 => Seg { a: a.b, b: b.a, width: 0 },
        _ => Seg { a: a.b, b: b.b, width: 0 },
    }
}

#[cfg(test)]
mod utils_tests {
    use super::*;

    #[test]
    fn longest_covering() {
        let a = Seg { a: V2::new(0, 0), b: V2::new(10, 0), width: 0 };
        let b = Seg { a: V2::new(0, 5), b: V2::new(10, 5), width: 0 };
        let l = longest_covering_segment(a, b);
        // distances: (0,0)-(0,5)=25, (0,0)-(10,5)=125, (10,0)-(0,5)=125, (10,0)-(10,5)=25 -> farthest=1 (a.A,b.B)
        assert_eq!((l.a, l.b), (V2::new(0, 0), V2::new(10, 5)));
    }
}
