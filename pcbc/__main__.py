import argparse
import sys

from .markers import STAGE_ORDER
from .runner import format_line, format_debug_line, run_design


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="pcbc",
        description="Compile a design Python marked (@design/@placement/@routing) stage by stage.",
    )
    parser.add_argument("design", help="file design Python")
    parser.add_argument("--stage", choices=STAGE_ORDER, help="stop after cet stage")
    parser.add_argument("--force", action="store_true", help="ignorer the cache, all recalculer")
    parser.add_argument("--debug", action="store_true",
                        help="debug ligne par ligne : fonction exécutée, module, hash, CACHE ou EXEC")
    args = parser.parse_args(argv)
    import importlib
    _project = importlib.import_module("pcbc.board.project")

    def _live_progress(done, total, name, ok=True):
        pct = 100.0 * done / max(total, 1)
        bar = "#" * int(pct / 5) + "-" * (20 - int(pct / 5))
        state = "" if ok else " [FAILURE]"
        print("\r  routing [%s] %d/%d nets (%d%%) %s%s" % (bar, done, total, pct, name, state),
              end="", flush=True)
        if done >= total:
            print(flush=True)

    def _live_placement(done, total, pct):
        bar = "#" * int(pct / 5) + "-" * (20 - int(pct / 5))
        print("\r  placement [%s] %d/%d iterations (%d%%)" % (bar, done, total, pct),
              end="", flush=True)
        if pct >= 100:
            print(flush=True)

    print(args.design + ":", flush=True)
    _project.PROGRESS_CB = _live_progress
    _project.PLACEMENT_PROGRESS_CB = _live_placement
    try:
        results = run_design(
            args.design,
            only_stage=args.stage,
            force=args.force,
            on_result=lambda r: print(format_debug_line(r) if args.debug else format_line(r),
                                       flush=True),
        )
    finally:
        _project.PROGRESS_CB = None
        _project.PLACEMENT_PROGRESS_CB = None
    return 0 if results and all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
