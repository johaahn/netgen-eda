#pragma once
template <typename T, typename U> T dyn_cast(U* p) { return dynamic_cast<T>(p); }
template <typename T, typename U> const T dyn_cast(const U* p) { return dynamic_cast<const T>(p); }
enum KICAD_T {
    PCB_SEGMENT_T, PCB_ARC_T, PCB_VIA_T, PCB_PAD_T, PCB_ZONE_T, PCB_FOOTPRINT_T,
    PCB_TEXT_T, PCB_SHAPE_T, PCB_DIMENSION_T, PCB_BARCODE_T, PCB_TABLE_T, PCB_TABLECELL_T,
    PCB_GENERATOR_T, PCB_TRACK_T, PCB_TRACE_T, HOLE_T, ANY_T, INVALID_T
};
