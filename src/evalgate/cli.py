"""evalgate run FIXTURES --scorer module:attr [--mae-max 1.0] [--cost-max 0.03] [--json out.json]
evalgate inspect LOG [--scorer NAME] [--mae-max 1.0] [--cost-max 0.03] [--json out.json]

Exit code 0 on pass, 1 on fail, 2 on bad input. Drop it into CI after any prompt change.
"""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path

from evalgate.fixtures import load_fixtures
from evalgate.gate import Gates, run


def _load_scorer(spec: str):
    module_name, _, attr = spec.partition(":")
    if not attr:
        raise ValueError("--scorer must look like package.module:attribute")
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())
    target = getattr(importlib.import_module(module_name), attr)
    return target() if isinstance(target, type) else target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evalgate")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="score fixtures and apply the gates")
    run_cmd.add_argument("fixtures", type=Path)
    run_cmd.add_argument("--scorer", required=True)
    run_cmd.add_argument("--mae-max", type=float, default=1.0)
    run_cmd.add_argument("--cost-max", type=float, default=None)
    run_cmd.add_argument("--json", type=Path, default=None, help="write the full report here")
    inspect_cmd = sub.add_parser("inspect", help="apply the gates to a finished Inspect eval log")
    inspect_cmd.add_argument("log", type=Path)
    inspect_cmd.add_argument("--scorer", default=None, help="score name, if the log has several")
    inspect_cmd.add_argument("--mae-max", type=float, default=1.0)
    inspect_cmd.add_argument("--cost-max", type=float, default=None)
    inspect_cmd.add_argument("--json", type=Path, default=None, help="write the full report here")
    args = parser.parse_args(argv)
    gates = Gates(mae_max=args.mae_max, cost_max_usd=args.cost_max)

    try:
        if args.command == "inspect":
            from evalgate.inspect_support import gate_log

            report = gate_log(args.log, gates, scorer=args.scorer)
        else:
            report = run(_load_scorer(args.scorer), load_fixtures(args.fixtures), gates)
    except ImportError as exc:
        hint = (
            " (install evalgate[inspect] to read Inspect logs)" if args.command == "inspect" else ""
        )
        print(f"evalgate: {exc}{hint}", file=sys.stderr)
        return 2
    except (ValueError, AttributeError, FileNotFoundError) as exc:
        print(f"evalgate: {exc}", file=sys.stderr)
        return 2

    print(report.format())
    if args.json:
        args.json.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
