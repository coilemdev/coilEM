"""Run the pinned Magneto2D benchmark on this installation."""

from __future__ import annotations

import argparse
from pathlib import Path

from backend.benchmark_suite import design, grid, grid_run
from backend.benchmark_suite.cli import DEFAULT_MIN_FREE_GB
from backend.benchmark_suite.contract import read


def build_parser():
    parser = argparse.ArgumentParser(
        prog="coilem benchmark",
        description="Run Benchmark 2.0 with Magneto2D. Each cell is one motor at one operating point. "
        "The report contains measured values and curves without reference values or grading.",
        epilog="Use --list to see the selected cells and estimated run time before solving.",
    )
    parser.add_argument("--suite", choices=tuple(grid.SUITES), default="2.0",
                        help="benchmark version (default 2.0). 2.1 adds the shape motors: the other magnet and slot shapes")
    parser.add_argument("--mesher", choices=tuple(grid.MESHERS),
                        help="mesh every cell with this mesher (default: magnetomesh for 2.1, gmsh for 2.0)")
    parser.add_argument("--motor", action="append", metavar="NAME", help="run only this motor, repeat for several")
    size = parser.add_mutually_exclusive_group()
    for name, share in design.TIERS.items():
        size.add_argument(f"--{name}", action="store_true",
                          help=f"run the first cells in coverage order, up to {round(100 * share)}%% of the full run time")
    size.add_argument("--candidate", action="store_true",
                      help="20 fixed cases of suite 2.1 covering every motor family and operating point; "
                           "use the full suite for a final release")
    size.add_argument("--budget", type=float, metavar="MINUTES", help="select cells by estimated run time")
    parser.add_argument("--out", type=Path, help="output folder (default: a new coilem-benchmark-<date>-<time> folder here)")
    parser.add_argument("--resume", action="store_true", help="continue a stopped run in --out with its original options")
    parser.add_argument("--list", action="store_true", help="list the selected cells and expected times, then exit")
    parser.add_argument("--min-free-gb", type=float, default=DEFAULT_MIN_FREE_GB, metavar="GB",
                        help=f"stop before a motor when the output drive has less free space (default {DEFAULT_MIN_FREE_GB:g})")
    parser.add_argument("--keep-runtime", action="store_true", help="skip cleanup after each motor (the worker still removes per-cell files)")
    # The grid runner still checks these attributes. Neither is a public CLI option.
    parser.set_defaults(phase=None, sector=False)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.resume and args.out is None:
        parser.error("--resume needs --out, the folder of the run to continue")
    if args.budget is not None and args.budget <= 0:
        parser.error("--budget needs a positive number of minutes")
    if args.out is not None and (args.resume or not args.list):
        options = args.out / grid_run.OPTIONS_FILE
        try:
            saved = read(options) if options.is_file() else {"suite": grid.SUITES[args.suite]}
        except (OSError, ValueError) as error:
            parser.error(f"Cannot read {options}: {error}")
        # A resumed run keeps the version it started with; a new run takes the folder only for its own version.
        allowed = set(grid.SUITES.values()) if args.resume else {grid.SUITES[args.suite]}
        if (args.out / "run_manifest.json").exists() or not isinstance(saved, dict) or saved.get("suite") not in allowed:
            parser.error(f"This folder belongs to another benchmark. Choose a new --out folder for Benchmark {args.suite}.")
    return grid_run.run_command(args, parser)
