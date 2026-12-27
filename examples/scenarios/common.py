"""Helpers communs aux scénarios de routage (un fichier par scénario)."""

from netgen_eda.board import BoardState, run_drc


def make_state(w, h, layers=2):
    st = BoardState()
    st.set_board(w, h, layers=layers, ipc_class="2")
    return st


def two_pads(w=40, h=20, layers=2):
    st = make_state(w, h, layers)
    fp = {"w_mm": 2, "h_mm": 1, "pads": [
        {"number": "1", "net": "SIG", "x": -1, "y": 0, "size_mm": 1.0},
        {"number": "2", "net": "SIG", "x": 1, "y": 0, "size_mm": 1.0}]}
    st.place("R1", 5, h / 2, footprint=fp)
    st.place("R2", w - 5, h / 2, footprint=fp)
    return st


def clean(state, expect_errors=False):
    errs = [v for v in run_drc(state) if v.severity == "error" and v.rule != "same_net_clearance"]
    if expect_errors:
        return errs
    assert not errs, [str(v) for v in errs]
    return errs


def scenario(name, fn):
    try:
        fn()
        print("OK   %s" % name)
    except AssertionError as e:
        print("KO   %s : %s" % (name, str(e)[:200]))
        raise
