# Skill: PCB Placement & Routing Best Practices (Exhaustive)

Complete guide to component placement and trace routing for reliable, manufacturable, high-performance printed circuit boards. Covers low-speed and high-speed designs, signal/power integrity, EMI, thermal management, and DFM.

---

## 1. Golden Rule: Placement Decides 70–80% of Routing Success

- Plan placement **before** routing a single trace. A good layout makes routing almost intuitive; a bad one creates unfixable bottlenecks.
- Workflow order: mechanical constraints → stackup definition → placement of functional blocks → critical nets → routing → DRC/DFM → verification.

---

## 2. Component Placement

### 2.1 Place critical components first
1. **Connectors and mounting holes** — they define board edges and mechanical constraints.
2. **High-pin-count ICs** (MCU, FPGA, processors) — place centrally to minimize average trace length and via count (can cut total routing length by 20–30%).
3. **Power components** (regulators, inductors, bulk caps) — need dedicated thermal/EMI zones.
4. **RF/antenna components** — keep-out zones and impedance requirements dictate everything around them.

### 2.2 Group related components
- Group by **functional block**: power supply, digital core, analog front-end, connectors. Signal flow in the schematic should map to spatial flow on the board.
- **Decoupling capacitors within 3 mm of their IC power pins** (closer is better). For an STM32: `n × 100 nF + 1 × 4.7 µF` (n = number of VDD pins), smallest value closest to the pins, all on the same side as the chip.
- Leave **9–13 mm (350–500 mil)** between ICs when possible for assembly and rework access.

### 2.3 Separate noisy and sensitive circuits
- Keep switching regulators, motor drivers, and high-speed digital **physically away** from low-noise analog and RF sections.
- Minimum **20 mil (0.5 mm)** separation between analog and digital traces.
- If crossing is unavoidable, cross at **90°** to minimize coupling.
- Use guard traces or ground pours between sensitive sections.
- Keep inductors (magnetic fields, heat) away from sensitive analog circuits.

### 2.4 Orientation and assembly
- Consistent orientation: all diodes same direction, all electrolytic caps + same way, pin 1 of all ICs aligned. Speeds up pick-and-place and visual inspection.
- Put **all SMD components on one side** when possible (single reflow pass, saves 30–40% assembly cost). If both sides are needed: heavier components on the bottom, through-hole on top for wave soldering.
- Orient polarized components in rows/columns; mark polarity on silkscreen.

### 2.5 Thermal placement
- Place heat-generating components **centrally, away from board edges**, near zones with good airflow — the whole board then participates in heat dissipation.
- Keep temperature-sensitive components (electrolytics, sensors, references) away from hot spots.

---

## 3. Layer Stackup

- **2 layers**: only for simple designs without high-speed signals or strict EMC needs.
- **4 layers (recommended minimum for most designs)**:
  1. Layer 1: Signals (horizontal)
  2. Layer 2: **continuous ground plane**
  3. Layer 3: Power plane
  4. Layer 4: Signals (vertical)
- **Every signal layer must be adjacent to a solid, unbroken reference plane** (ground preferred) — this defines return paths, controls impedance, and contains EMI.
- 6+ layers: add internal signal layers as stripline between planes for the most sensitive signals.
- Define the stackup with the manufacturer early; use their stackup calculator or tools like the Saturn PCB Toolkit.

---

## 4. Trace Routing Rules

### 4.1 Keep traces short and direct
- Every millimeter adds inductance, resistance, and noise pickup. Prioritize short traces for high-speed signals, high-impedance analog nodes, and power paths to sensitive ICs.

### 4.2 Corners: 45°, never 90°
- 90° corners radiate EMI, create impedance discontinuities, and can trap etchant (reliability risk).
- Use two 45° bends; for high-speed/RF, curved (arc) traces are best.

### 4.3 Orthogonal routing between layers
- Route **horizontal on one layer, vertical on the adjacent layer**. Eliminates inter-layer inductive crosstalk and keeps routing predictable.

### 4.4 Trace width for current (IPC-2152, more accurate than legacy IPC-2221)

| Current | External trace (1 oz Cu) | Internal trace (1 oz Cu) | Temp rise |
|---------|--------------------------|--------------------------|-----------|
| 0.5 A   | 10 mil (0.25 mm)         | 20 mil (0.5 mm)          | 10 °C     |
| 1 A     | 20 mil (0.5 mm)          | 50 mil (1.25 mm)         | 10 °C     |
| 3 A     | 50 mil (1.25 mm)         | 150 mil (3.8 mm)         | 20 °C     |
| 5 A     | 100 mil (2.5 mm)         | 300 mil (7.6 mm)         | 20 °C     |

- Safe default: **40 mil (1 mm)** for power and ground.
- Internal traces need ~2–3× the width of external ones for the same current.
- Use a trace-width calculator (IPC-2152) for exact sizing; connect high-current traces to large copper pours (can cut trace temperature by 20–50%).

### 4.5 Constant width within a net
- Width changes mid-route cause impedance discontinuities (reflections in high-speed/RF). If necking down to a fine-pitch IC is required, use a **gradual taper**, never an abrupt step.

### 4.6 Spacing: the 3W rule against crosstalk
- Center-to-center spacing between adjacent parallel traces ≥ **3 × trace width (3W)** to suppress capacitive/inductive crosstalk. Guideline, not a substitute for EM simulation at high speed.
- Respect clearance (creepage) requirements per IPC-2221 based on voltage difference between conductors and the operating environment.

---

## 5. Ground, Power, and Return Paths

### 5.1 Solid ground plane
- A continuous ground plane provides a low-impedance return path for every signal, shields between layers, improves thermal spreading, and simplifies decoupling.
- **Never route a signal over a gap/split in the reference plane** — the return current detours around the gap, forming a loop antenna. This is the #1 cause of EMI failures.

### 5.2 Decoupling
- **100 nF ceramic per power pin**, placed within 3 mm, power flowing **to the capacitor before** the IC pin, ground via immediately adjacent to the cap pad (minimizes loop inductance — the trace between cap and IC adds inductance that kills high-frequency effectiveness).
- Tiered approach: 100 nF per pin + 10 µF per IC + 100 µF bulk per board section.
- Use C0G/NP0 (±30 ppm/°C) ceramics for high-frequency decoupling.

### 5.3 Plane splits and layer changes
- If planes must be split (analog/digital grounds), bridge the gap with capacitors at crossing points, or route those signals on a layer with a continuous reference.
- **Every layer change of a signal needs a nearby ground via** (return current path continuity) — essential for signal integrity and EMI control.
- Add stitching vias when the reference plane changes from ground to power; use stitching capacitors.

### 5.4 Via stitching and 20H rule
- **Via stitching** along ground plane edges and near RF traces: pitch between λ/20 and λ/10 (λ = wavelength at the operating frequency) for multiple low-impedance return paths and EMI suppression.
- **20H rule**: pull the power plane back from the board edge by ~20× the dielectric thickness relative to the ground plane to reduce edge radiation.
- Use **multiple vias in parallel** for high-current connections.

### 5.5 Grounding topologies
- Mixed-signal boards: separate analog and digital grounds, joined at a **single star point** near the power entry, so digital switching noise doesn't flow through the analog ground.

### 5.6 Wide power traces
- Power/ground traces 2–4× wider than signal traces; 40 mil (1 mm) minimum for moderate current, 100 mil (2.5 mm) or polygon pours for 5–10 A. Reduces voltage drop and improves transient response.

---

## 6. High-Speed Signal Integrity (> 50 MHz or fast edge rates)

- High-speed is defined by **edge rate, not just clock frequency**; treat traces as transmission lines when length approaches λ/12 or so.

### 6.1 Controlled impedance

| Interface   | Impedance            | Tolerance | Notes              |
|-------------|----------------------|-----------|--------------------|
| USB 2.0/3.x | 90 Ω differential    | ±10%      | D+/D− pair         |
| Ethernet    | 100 Ω differential   | ±10%      | TX/RX pairs        |
| HDMI        | 100 Ω differential   | ±5%       | TMDS pairs         |
| DDR3/DDR4   | 40–60 Ω single-ended | ±10%      | per memory spec    |

- Impedance depends on trace width, spacing, and distance to the reference plane — compute with the manufacturer's stackup calculator.

### 6.2 Differential pairs
- Route both traces **on the same layer**, parallel, with **constant spacing** (typically 5–10 mil tight coupling), symmetric.
- Avoid vias in pairs if possible; if layer change is unavoidable, use the **same number of vias on both traces**.
- **Length matching** (skew): USB within 5 mil (0.127 mm, skew < 400 ps); HDMI within 3 mm per TMDS pair; Ethernet within 50 mil (1.27 mm) per pair. Use serpentine (accordion) tuning on the shorter trace, with smooth curves.
- Minimize via stubs; above ~5 Gbps use back-drilled vias (stub ≤ 3 mil) to avoid resonances and insertion loss.

### 6.3 Reflections and continuity
- Avoid abrupt impedance changes (width steps, stubs, excess via capacitance) — they cause reflections, overshoot, undershoot, ringing, and timing errors.
- Every critical signal layer adjacent to an unbroken plane; never route high-speed traces over plane splits.

---

## 7. Routing Priority Order

Route in this order while the board is still open:
1. **Power distribution** (loops, high-current paths, planes/pours)
2. **High-speed signals** (clocks, differential pairs)
3. **Sensitive analog** nets
4. Everything else

Critical nets are often hand-routed before any auto-routing; auto-routers produce suboptimal results on complex boards.

---

## 8. Thermal Management

- **Thermal vias** under IC thermal pads (e.g. 0.3 mm vias on a 1 mm grid) can reduce component temperature by **10–15 °C**.
- Target surface temp rise ≤ 20 °C; keep at least 20–30 °C margin below max junction temperature.
- Copper pours act as heat spreaders; connect them to internal planes with via arrays.

---

## 9. DFM (Design for Manufacturing) and Verification

- Respect manufacturer limits: minimum trace width/spacing, annular ring ≥ 0.15 mm (6 mil) for standard vias (0.05 mm / 2 mil for IPC Class 3), clearances per voltage (IPC-2221), drill sizes.
- Use recommended values rather than absolute minimums: better yield, lower cost, fewer rejections.
- **Run DRC after every routing change — zero errors tolerated.** Then run DFM checks and verify all Gerber layers in an independent viewer before sending to fab.
- Clear silkscreen: polarity marks, pin 1, reference designators not overlapping pads — speeds assembly and debugging.
- Design for assembly and test (DFA/DFT): test point access, keep-out zones for fixtures.

---

## 10. Common Failure Modes and Their Causes

| Symptom | Likely routing cause |
|---------|----------------------|
| EMI/EMC failure | Signal over plane split, broken return path, 90° corners, missing stitching vias |
| Crosstalk | Parallel traces closer than 3W, long shared runs between layers |
| Signal reflections/ringing | Impedance discontinuities, width steps, via stubs, unmatched pair lengths |
| Power noise / ground bounce | Decoupling caps too far from pins (> 1 cm can triple noise), thin power traces, no bulk capacitance |
| Overheating traces | Undersized width for current (check IPC-2152), internal layers without thermal relief |
| Intermittent digital errors | Unmatched differential pair skew, missing ground via at layer change |

---

## 11. Pre-Routing and Pre-Release Checklists

**Before routing:**
- [ ] Stackup defined with manufacturer
- [ ] Connectors and mounting holes placed
- [ ] Functional blocks grouped, critical ICs central
- [ ] Decoupling caps within 3 mm of IC power pins
- [ ] Analog/digital/RF sections separated
- [ ] DRC rules configured (widths, clearances, via sizes)

**Before release:**
- [ ] DRC clean (0 errors), DFM clean
- [ ] All critical nets hand-checked (return paths, pair matching, impedance)
- [ ] No signal over plane splits
- [ ] Gerbers verified in independent viewer
- [ ] Silkscreen complete and legible
- [ ] Thermal vias and pours in place

---

## 12. Key References

- IPC-2221 (generic PCB design standard), IPC-2152 (trace current capacity), IPC-2226 (HDI)
- NASA High-Speed PCB Design Guide
- Texas Instruments SPRAAR7 — High-Speed Interface Layout Guidelines
- Altium / JLCPCB / Sierra Circuits routing best-practice guides
- Saturn PCB Toolkit (impedance/trace calculators)
