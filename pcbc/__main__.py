import argparse
import sys

from . import STAGE_ORDER
from .runner import format_report, run_design


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="pcbc",
        description="Compile un design Python marqué (@design/@placement/@routing) étage par étage.",
    )
    parser.add_argument("design", help="fichier design Python")
    parser.add_argument("--stage", choices=STAGE_ORDER, help="s'arrêter après cet étage")
    parser.add_argument("--force", action="store_true", help="ignorer le cache, tout recalculer")
    args = parser.parse_args(argv)
    results = run_design(args.design, only_stage=args.stage, force=args.force)
    print(format_report(args.design, results))
    return 0 if results and all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
