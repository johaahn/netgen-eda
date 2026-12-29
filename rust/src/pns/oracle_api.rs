// Frontière oracle : conversion mm (f64, JSON Python) <-> nm (i64) UNIQUEMENT ici (R17).

pub const NM_PER_MM: i64 = 1_000_000;

pub fn mm_to_nm(x: f64) -> i64 {
    (x * NM_PER_MM as f64).round() as i64
}

pub fn nm_to_mm(x: i64) -> f64 {
    x as f64 / NM_PER_MM as f64
}
