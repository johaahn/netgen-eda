# Placement Methodology (generic, board-agnostic)

Living document: derived from the analysis of reference production boards
(append to §5 "Observation log" per board). **No board, net, or component
names belong here** — only neutral, reusable rules and the analysis recipe.

Companion skill: `docs/PCB_PLACEMENT_ROUTING.md` (§2 placement).

---

## 1. Analysis recipe (run on any placed board)

From the placed state (positions, rotations, footprints, nets), compute:

1. **Component count and footprint density** = sum of courtyard areas /
   board area → how much free corridor space remains for routing.
2. **Edge components** = footprints whose bbox touches the board outline →
   they must be flagged `on_edge` (and ideally locked) so the placer never
   moves them off the edge.
3. **Rotation histogram** → snap rotations to multiples of 90° (fab and
   courtyard checks assume it).
4. **Decoupling distance** = for each power pin, distance to the nearest
   decoupling capacitor pad on the same rail → skill target: within 3 mm
   (median), > 90 % of pins.
5. **Placement DRC after snap** (outline, courtyard clearance, pad-to-pad
   clearance on the routing grid) → the errors that actually block routing.

## 2. Rules derived from the reference analysis (161-component, 6-layer board)

1. **High density is fine if courtyards are respected**: reference
   footprint density ~84 % with `component_clearance = 0` (courtyard-based)
   and zero overlap errors. Do not add artificial clearance between
   components; use 0 for courtyard-mode footprints.
2. **Edge connectors first and locked**: every footprint touching the
   outline is flagged `on_edge` and placed at its mechanical position; the
   placer must never move them.
3. **Rotations snapped to 90°** (0/90/180/270) — mixed in the reference
   (roughly uniform), all valid; never leave arbitrary angles.
4. **Decoupling within 3 mm of power pins**: reference median 0.98 mm,
   p90 2.96 mm (90 % of power pins within 3 mm of the nearest cap on the
   same rail). Place caps after the IC, at the shortest distance.
5. **Critical ICs central**, functional blocks grouped (skill §2.1–2.2);
   average trace length drops when the high-pin-count IC is central.
6. **Grid = common divisor of pad pitches / clearance** (reference:
   25 µm). Pads are snapped outward (ceil) onto the pose so they always
   land on grid; a snap may eat up to one cell of real clearance, so any
   residual pad-to-pad near-miss is fixed by nudging the component a few
   cells on the grid — never by waiving clearance.
7. **Blocking DRC at placement output**: routing must refuse to start on a
   placement with errors (outline, overlap, pad clearance) — fix the
   placement, don't route around it.

## 3. Applying it in an auto-placement flow

- Seed the placer with an initial placement (e.g. the mechanical/functional
  layout) and lock edge connectors + critical ICs (`on_edge`, fixed).
- Use courtyard clearance 0 and the operator grid; snap rotations to 90°.
- After placement, run placement DRC; auto-correct the remaining
  pad-to-pad near-misses by grid nudges (a few cells) on non-edge
  components; then hard-fail if anything persists.
- Only then route (see `docs/ROUTING_METHODOLOGY.md`).

## 4. Observation log (append per board, neutral entries only)

- Reference board: 161 components on 50.8 × 22.86 mm, footprint density 84.5 %,
  3 edge components flagged `on_edge`, rotations all multiples of 90°,
  decoupling median 0.98 mm / p90 2.96 mm from power pins, placement DRC
  clean at clearance 0.0889 mm once pad geometry is exact and the few
  snap-induced near-misses are nudged on the grid.
