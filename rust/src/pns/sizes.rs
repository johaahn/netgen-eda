// Port strict de pns_sizes_settings.h/cpp (PNS::SIZES_SETTINGS) — getters utilisés.
#[derive(Clone, Copy, Debug)]
pub struct SizesSettings {
    pub track_width: i64,
    pub via_diameter: i64,
    pub via_drill: i64,
    pub track_width_explicit: bool,
}

impl SizesSettings {
    pub fn new(w: i64, vd: i64, vdr: i64) -> Self {
        Self { track_width: w, via_diameter: vd, via_drill: vdr, track_width_explicit: true }
    }
    pub fn track_width(&self) -> i64 {
        self.track_width
    }
    pub fn via_diameter(&self) -> i64 {
        self.via_diameter
    }
    pub fn via_drill(&self) -> i64 {
        self.via_drill
    }
    pub fn track_width_is_explicit(&self) -> bool {
        self.track_width_explicit
    }
}
