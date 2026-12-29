# Routing Methodology (generic, board-agnostic)

Living document: derived from the analysis of reference production boards
(see §5 "Observation log" to append new boards). **No board, net, or component
names belong here** — only neutral, reusable rules and the analysis recipe.

Companion skill: `docs/PCB_PLACEMENT_ROUTING.md` (best practices).

---

Voir aussi [STRATEGY_INVENTORY.md](STRATEGY_INVENTORY.md) : inventaire de stratégie par classe (ordre, fanout, échappement de footprint, couches, largeurs) + profiling.

## 1. Analysis recipe (run on any routed board)

From the routed state (segments, vias, planes, nets), compute:

1. **Segment count and routed length per layer** → which layers carry signal
   vs. which are reserved as planes.
2. **Trace width histogram** → the dominant signal width and the wider
   classes (power).
3. **Via count, pad/drill sizes, vias per net** → stitching vs. signal vias.
4. **Segment directions** (orthogonal / 45° / other) → routing style.
5. **Layers used per net** → how many layer changes a typical net makes.
6. **Route order effects**: which nets got the direct paths (critical first).

## 2. Rules derived from the reference analysis (6-layer board)

1. **Outer layers first.** On the reference board, ~64 % of segments are on
   the two outer layers and ~33 % on one inner signal layer; the remaining
   inner layers are planes. Route signals on outer layers + the inner signal
   layers, keep plane layers free of signal traces.
2. **Orthogonal inner layers.** When two signal layers are used, they are
   orthogonal (one predominantly horizontal, the other vertical).
3. **One net, few layers.** Most nets live on a single layer, or on an
   outer+inner pair; layer changes happen through a via placed at the
   crossing point. Avoid zig-zagging a net across many layers.
4. **Planes are sacred.** Plane layers get only small stitching vias
   (reference: pad 0.28–0.30 mm, drill 0.15 mm) concentrated on plane nets;
   never route signal traces on a plane layer.
5. **Constant width per net class.** One dominant signal width (reference:
   ~0.12 mm); wider widths (0.15–0.25 mm) only for power/current nets.
   No width steps mid-net.
6. **Routing style is mixed** (orthogonal + 45° + short diagonals) — do not
   force a single style; the router may use any direction that respects
   clearance.
7. **Order (skill §7):** power/planes first, then critical nets (clocks,
   differential pairs, fast I/O) **while the board is still open**, then the
   remaining nets sorted by increasing bounding-box length (short nets
   first — they free corridors less).
8. **Fine-pitch fanout before the batch:** connectors and fine-pitch ICs
   get their pads connected to an escape via (or a direct short trace)
   before the batch routing, so the batch can reuse those stubs.

## 3. Applying it in an auto-routing flow

- Declare planes from the schematic rails / zone geometry before routing;
  plane nets are then stitched, not routed.
- Pre-route critical nets individually (higher per-net time budget) before
  `route_all`, and set an explicit route priority list.
- Let the batch route the rest by increasing HPWL.
- Use a routing grid that is a common divisor of pad pitches and clearance
  (reference: 25 µm) so pads snap cleanly; the snap must not eat the real
  clearance — if it does, nudge the offending component by a few grid cells
  rather than waiving clearance.
- After routing: DRC must be clean (0 errors); classify any residual error
  as tool-approximation (pad shape) vs. real, and fix the real ones.
- Placement source: always record it (`auto_place` vs `model <name>`). A
  model may indicate the placement from its own in-context analysis of the
  netlist, but it must NOT reuse the placement produced for another scenario
  or imported from a reference board file — that would bias the measurement.
- Unconnected pins go on the `NC` constant net (language rule: no pin may be
  left unassigned). Single-pad nets and the `NC` net are NOT routing targets
  and are excluded from routed-net counts.
- The algorithm is not the lever: a human routes a dense board to 100 % by
  hand WITHOUT rip-up/reroute — by strategy (layer discipline, escape vias
  before the batch, route order). If an auto pass saturates, fix the
  strategy/order, not the per-net budget or a rip-up loop.
- Per-net last resort: if a net finds no path, allow it to cross power
  planes ("dig through the plane") via `net_options[net].allow_plane_passage`
  — the crossing is expensive (`plane_mult`, default 50x per plane cell) so
  the path returns to signal layers as soon as possible.
- The A* grid must never emit a DRC error: obstacle blocking is inflated by
  half a cell diagonal (rasterization margin), so any segment between free
  cell centers stays ≥ clearance from every obstacle.

## 4. Common residual failure modes

| Symptom | Generic cause | Fix |
|---|---|---|
| "no path" on a net near a connector | dense pad field blocks all directions on the pad layer | escape fanout COMPLET (every fine-pitch pad gets an escape via, incl. other nets' pads) BEFORE the batch / via-in-pad for PTH; a partial fanout leaves corridors closed |
| net fails in auto but routes in the human reference | compare the reference route (layers/vias/length): usually the reference freed the corridors first (escape vias) or kept the net on an outer layer — fix the strategy/order, not the A* budget |
| clearance errors on plane nets after stitching | stitching via too close to another net's copper | stitch earlier (before batch), smaller via, respect clearance |
| clearance errors at board edge | stitch/escape via placed outside the outline | clamp all auto-placed vias inside the outline with margin |
| nets counted differently between runs | single-pad nets and the `NC` net are not routable | exclude them from the routable-net count (never route them) |

## 5. Fine-pitch pad fields (pixel math, grid-quantized)

Between two adjacent pads of pitch p (ball/pad radius r, clearance c), the
straight corridor has a free interval of width `p - 2r - 2c - w` for a trace
of width w (the halo of each pad reaches `r + c + w/2` from its center). A
grid cell is usable only if a whole cell fits inside the free interval, so
the usable condition is roughly `grid < p - 2r - 2c - w` AND a cell boundary
must fall inside the interval (alignment matters: a 0.042 mm interval does
not admit a 0.025 mm cell if no cell fits fully inside it).

Generic levers, in order:
1. route fine-pitch nets FIRST (priority), while the board is still open —
   later nets' halos are what close the corridors;
2. reduce the trace width under the fine-pitch field only (per-net width
   option) — opens the corridor without refining the grid;
3. refining the grid below ~p/10 explodes the cell count (memory) — avoid;
   diagonal corridors between pad rows are wider (~p·√2/2 scale) and stay
   usable at coarser grids.

Detect fine-pitch nets generically from the minimum pad-to-pad pitch of each
component (no net/component names): pitch <= ~0.6 mm typically needs the
above treatment.

## 6. Observation log (append per board, neutral entries only)

- Reference 6-layer board (2 signal outer + 1 inner signal + 3 plane layers):
  7280 segments / 441 vias; L1 36 %, L6 28 %, L3 33 %, plane layers ~4 %;
  widths 0.089–0.25 mm dominant 0.121 mm; vias all 0.28–0.30/0.15 mm,
  mostly stitching on plane nets; most nets on 1 layer or an outer+inner
  pair. DRC clean at 0.0889 mm clearance when pad geometry is exact
  (circles/capsules), i.e. residual errors came from pad-shape
  approximation, not from the routing itself.
- Fine-pitch field (0.5 mm pitch, 0.23 mm pads, 0.0889 mm clearance, grid
  0.025 mm): straight corridor free interval = 0.0922 − w; at w = 0.0889 the
  interval (0.0033 mm) admits no 0.025 mm cell (halo touch-marking), so nets
  escaping the field fail with "no path" when routed late. Reducing w to
  0.05 mm widens the interval to 0.0422 mm; a single net then routes in
  isolation, but in a batch the corridors are still closed by halos of nets
  routed earlier — routing the fine-pitch nets first (priority, board still
  open) is what makes them pass. Grids finer than 0.02 mm crash the router
  (index overflow) and >0.01 mm grids exhaust memory, so the grid cannot be
  the lever; per-net width + priority order is.
- Reference 4-layer board (120 × 75 mm, signals on the two outer layers,
  inner layers reserved as planes): 3817 segments / 498 vias; ~75 % of
  segments on one outer layer, ~24 % on the other, <2 % on inner layers;
  planes on both inner layers (one ground plane, two power planes) carry
  almost no signal traces. Dominant signal width 0.2032 mm; wider classes
  0.254–0.508 mm and up to 1.27 mm reserved for power; no mid-net width
  steps. Vias 0.686–1.067 mm pad / 0.330–0.635 mm drill; the nets with the
  most vias (up to 43) are plane/stitching nets. Mixed style: ~53 %
  orthogonal, ~46 % at 45°. 221 of 318 routed nets live on a single layer,
  95 on two layers; layer changes happen through a via at the crossing.
  Fine-pitch fields: pad-to-pad gaps down to 0.066 mm (0.4 mm pitch packages)
  and 0.135 mm (micro-USB) — escape fanout before the batch is required, the
  generic threshold pitch ≤ 0.6 mm covers both.
