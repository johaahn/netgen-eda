import hashlib
import importlib.util
import inspect
import json
import os
import sys
import traceback

from . import STAGE_ORDER

PLACEMENT_RULES = ("board_outline", "cutout_clearance", "component_clearance",
                   "keep_out", "npth_clearance", "max_component_distance",
                   "pad_grid_alignment")


def _cache_path(design_path):
    return design_path + ".pcbc.json"


def _load_cache(cache_path):
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            return json.load(f)
    return {"stages": {}}


def _save_cache(cache_path, cache):
    with open(cache_path, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=1, default=str)


def _load_module(path):
    name = "pcbc_design_" + os.path.splitext(os.path.basename(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, os.path.dirname(os.path.abspath(path)))
    spec.loader.exec_module(mod)
    return mod


def _stage_functions(mod):
    marked = [
        (fn._pcbc_stage, fn)
        for _, fn in inspect.getmembers(mod, inspect.isfunction)
        if hasattr(fn, "_pcbc_stage")
    ]
    marked.sort(key=lambda t: (STAGE_ORDER.index(t[0]), t[1].__code__.co_firstlineno))
    return marked


def _hash(fn):
    return hashlib.sha256(inspect.getsource(fn).encode("utf-8")).hexdigest()[:16]


def _ser_violation(v):
    if isinstance(v, str):
        return {"message": v, "severity": "error"}
    return {k: getattr(v, k, None) for k in ("rule", "severity", "type", "ref", "message")}


def _current_schematic():
    import netgen_eda as ng
    try:
        return ng.current_schematic()
    except Exception:
        return None


def _current_state():
    import netgen_eda as ng
    try:
        return ng.current_board().state
    except Exception:
        return None


def _state_from_return(ret):
    from netgen_eda.board import BoardState
    if isinstance(ret, BoardState):
        return ret, None
    if isinstance(ret, tuple) and ret and isinstance(ret[0], BoardState):
        violations = ret[1] if len(ret) > 1 and isinstance(ret[1], list) else None
        return ret[0], violations
    return None, None


def _collect_design(sch):
    if sch is None:
        return {"components": [], "nets": [], "bom": [], "errors": [], "warnings": [],
                "netlist": None}
    errors, warnings = sch.check()
    try:
        netlist = sch.netlist()
    except Exception:
        netlist = None
    return {
        "components": [{"ref": c.designator, "type": type(c).__name__} for c in sch.components],
        "nets": [n.name for n in sch.nets],
        "bom": sch.bom(),
        "errors": list(errors),
        "warnings": list(warnings),
        "netlist": netlist,
    }


def _collect_state(state, stage, violations=None, expected_nets=None):
    from netgen_eda.board import run_drc
    if state is None:
        return {"violations": [], "errors": []}
    if violations is None:
        violations = run_drc(state, expected_nets=expected_nets)
    if stage == "placement":
        errors = [v for v in violations
                  if getattr(v, "severity", None) == "error"
                  and getattr(v, "rule", None) in PLACEMENT_RULES]
    else:
        errors = [v for v in violations if getattr(v, "severity", None) == "error"]
    return {
        "violations": [_ser_violation(v) for v in violations],
        "errors": [getattr(v, "message", str(v)) for v in errors],
    }


def run_design(path, only_stage=None, force=False):
    import netgen_eda as ng

    path = os.path.abspath(path)
    cache_path = _cache_path(path)
    cache = _load_cache(cache_path)
    mod = _load_module(path)
    results = []
    state = None
    for stage, fn in _stage_functions(mod):
        h = _hash(fn)
        prev = cache["stages"].get(stage)
        changed = prev is None or prev.get("hash") != h
        if (
            stage != "design"
            and not force
            and not changed
            and prev
            and prev.get("ok")
            and prev.get("board_path")
            and os.path.exists(prev["board_path"])
        ):
            ng.board(prev["board_path"])
            results.append({
                "stage": stage, "fn": fn.__name__, "hash": h,
                "changed": changed, "cached": True, "ok": True,
                "info": prev.get("info"),
            })
            if only_stage == stage:
                break
            continue
        try:
            ret = fn()
            sch = _current_schematic()
            state, ret_violations = _state_from_return(ret)
            if state is None:
                state = _current_state()
            if stage == "design":
                info = _collect_design(sch)
                ok = not info["errors"]
            else:
                expected = [n.name for n in sch.nets] if sch is not None else None
                info = _collect_state(state, stage, ret_violations, expected)
                ok = not info["errors"]
                if state is not None and state.path:
                    state.save()
        except Exception:
            results.append({
                "stage": stage, "fn": fn.__name__, "hash": h,
                "changed": changed, "cached": False, "ok": False,
                "error": traceback.format_exc(limit=8),
            })
            cache["stages"][stage] = {"hash": h, "ok": False}
            _save_cache(cache_path, cache)
            return results
        results.append({
            "stage": stage, "fn": fn.__name__, "hash": h,
            "changed": changed, "cached": False, "ok": ok, "info": info,
        })
        cache["stages"][stage] = {
            "hash": h,
            "ok": ok,
            "info": info,
            "board_path": state.path if state is not None else None,
        }
        if only_stage == stage:
            break
    _save_cache(cache_path, cache)
    return results


def format_report(path, results):
    lines = [os.path.basename(path) + ":"]
    for r in results:
        status = "OK" if r["ok"] else "FAILED"
        tag = "CHANGED" if r["changed"] else "unchanged"
        suffix = " (cache)" if r.get("cached") else ""
        line = "  @%-9s %-11s %s%s" % (r["stage"], tag, status, suffix)
        info = r.get("info") or {}
        if r["ok"] and info:
            if r["stage"] == "design":
                line += "  %d composants, %d nets, DRC: %d erreur(s)" % (
                    len(info.get("components", [])),
                    len(info.get("nets", [])),
                    len(info.get("errors", [])),
                )
            else:
                line += "  DRC: %d erreur(s)" % len(info.get("errors", []))
        elif not r["ok"] and r.get("error"):
            line += "\n" + r["error"].rstrip()
        lines.append(line)
    return "\n".join(lines)
