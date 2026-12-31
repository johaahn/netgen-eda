<p align="center">
  <img src="logo.svg" alt="pcbc logo" width="180"/>
</p>

# pcbc

**pcbc** is a Python compiler for electronic designs: write a design in Python
(components, nets, board constraints), compile it, get a routed PCB with fab
exports — netlist, Gerber, IPC-2581, KiCad.

```
design.py ──pcbc──▶ schematic ─▶ placement ─▶ routing ─▶ DRC ─▶ Gerber/IPC-2581/KiCad
```

## Features

- **Schematic as Python objects**: components in inheritance chains, `Net` wires, BOM, power analysis
- **Board pipeline**: placement (Rust force-directed), A\* routing (Rust), full DRC
- **Stage markers**: split a design into `@design` / `@placement` / `@routing` and compile stage by stage with `python -m pcbc design.py` — per-stage report with % placed/routed, live progress bars, and caching of unchanged stages
- **Fab exports**: Gerber RS-274X, Excellon drill, IPC-2581, KiCad PCB, pick & place CSV
- **Deterministic**: same input → same output (golden tests)

## Install

```bash
pip install pcbc
```

Installs the prebuilt wheel (Linux x86_64/aarch64, macOS) — the Rust router/placer
is bundled, no Rust toolchain needed. From a source distribution, `pip` builds
the Rust extension at install time (requires cargo; see `rust/build.sh`).

For development from a clone:

```bash
git clone <repo> && cd <repo>
cd rust && ./build.sh && cd ..   # cargo build --release + cp libpcbc_rust.so pcbc_rust.so
pip install -e .
```

## Quickstart

```python
# design.py
import pcbc as ng
from pcbc import Component, IO, IOType, new_schematic, design, placement, routing

@design
def my_design():
    sch = new_schematic("my_design")
    class R(Component):
        ref_prefix = "R"
        def __init__(self, a, b):
            super().__init__(ios=[IO("A", IOType.PASSIVE, number="1"),
                                  IO("B", IOType.PASSIVE, number="2")])
            self.A, self.B = a, b
    R("IN", "OUT")

@placement
def my_board():
    ng.board("board.json", width_mm=20, height_mm=10, layers=2)
    ng.preplace("R1", 10, 5, footprint={"w_mm": 2, "h_mm": 1, "pads": [
        {"net": "IN", "x": -0.95, "y": 0, "size_mm": 0.8},
        {"net": "OUT", "x": 0.95, "y": 0, "size_mm": 0.8}]})

@routing
def my_routing():
    ng.route_all()
```

```bash
python -m pcbc design.py          # stage-by-stage report + cache
python design.py                  # standalone, runs everything
```

Output:

```
design.py:
  @design    CHANGED     OK  1 components, 2 nets, DRC: 0 error(s)
  @placement CHANGED     OK  1/1 components placed (100%), DRC: 0 error(s)
  routing [####################] 1/1 nets (100%) IN
  @routing   CHANGED     OK  1/1 nets routed (100%), DRC: 0 error(s)
```

## Examples

See [`examples/`](examples/): 3-scenario test harnesses on real upstream boards
(`hackrf_scenarios.py`, `jetson_scenarios.py` — kicad/upstream DRC, pcbc_route,
pcbc_full), hierarchical multi-file design (`examples/hier/`), OrangeCrab
KiCad import (`orangecrab.py`), STM32 LED matrix (square + ring), and more.

## Tools

See [`tools/`](tools/):

- **`netlist2py.py`** — generate a working pcbc design script from a KiCad
  netlist (`.net` classic or `.kicad_net`): generic components (IOs = footprint
  pads from a KiCad footprint library), all nets reconnected, optional power
  rails (`--power J1.A1=GND:0.0`), board + placement + routing
  (`--engine astar|pns|kicad`) + DRC:
  ```bash
  python tools/netlist2py.py examples/stm32_led_matrix_8x8_kicadlib.net -o gen.py \
      --footprints examples/kicad-footprints \
      --power "J1.A4=VBUS:5.0" --power "J1.A1=GND:0.0" --power "U1.3=V3V3:3.3"
  python gen.py   # PLACED/ROUTED % + DRC
  ```
- **`netlist_diff.py`** — diff two netlists (legacy KiCad `$NETS` or S-expression
  `.kicad_net`, auto-detected). One line per net, natural sort (`U1.2` before
  `U1.11`):

  ```bash
  python3 tools/netlist_diff.py old.net new.net   # diff old -> new
  python3 tools/netlist_diff.py new.net           # new vs empty netlist
  python3 tools/netlist_diff.py old.net new.net -c   # hide unchanged nets
  ```

  ```
  ++ /NEW  U2.3                        # added net
  -- /OLD  C1.1  R1.2                 # removed net
  == /SIG  +U1.10  -U1.11             # changed net: only the diff, + group then - group
     /VCC  U1.1  U2.1                 # unchanged net (hidden with -c)
  ```

- `gen_kicad_drc_tests.py` — regenerates `tests/test_kicad_drc_*.py` from the
  KiCad QA sources (`KICAD_SRC`, default `/tmp/kicad`).
- `kicad-pns/` — vendored KiCad PNS router (oracle for `engine="kicad"`).

## Tests

```bash
python -m unittest discover -s tests -v
```

## License

LGPL-3.0-or-later (see `LICENSE`). Example designs derived from upstream hardware keep
their own licenses (see file headers, e.g. CERN-OHL for OrangeCrab).
