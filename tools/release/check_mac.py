"""Build this commit's macOS package on this Mac and test the installed result.

An ordinary pull request has no macOS job, because GitHub often has no free Mac.
This runs the same steps as release-package.yml here, on the committed state:
UI and solver, wheel, content and library checks, and the acceptance test in a
new environment. Works in a temporary checkout and leaves the working folder alone.
Left out is delocate, which would have to be installed: the solver is the package's
only native file, and native_deps lists its libraries too.

    python -m tools.release.check_mac [--python python3.13 ...]
"""

from __future__ import annotations

import argparse
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tools.release import policy

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = Path(".github/workflows/release-package.yml")
TARGETS = {"arm64": ("macos-arm64", "aarch64-apple-darwin"), "x86_64": ("macos-x86_64", "x86_64-apple-darwin")}


def toolchain(root: Path) -> str:
    """The Rust version that the release build uses."""

    found = re.search(r'^  RUST_TOOLCHAIN: "([\d.]+)"$', (root / WORKFLOW).read_text(encoding="utf-8"), re.MULTILINE)
    if found is None:
        raise SystemExit(f"{WORKFLOW} names no RUST_TOOLCHAIN")
    return found[1]


def interpreter(name: str) -> str:
    """The full path of an interpreter, because the installed package is tested from another folder."""

    found = shutil.which(name)
    if found is None:
        raise SystemExit(f"No Python found at {name}")
    return os.path.abspath(found)  # not resolved: a virtual environment's Python is a link


def check(source: Path, commit: str, pythons: list[str]) -> None:
    """Build and test the package in ``source``, a clean checkout of ``commit``."""

    key, triple = TARGETS[platform.machine()]
    entry = policy.compute_policy(policy.read_lock(source / "requirements.lock"))[key]
    tag, minimum = str(entry["platform_tag"]), str(entry["macosx_deployment_target"])
    release, wheels = source / "dist/release", source / "dist/wheels"
    environment = {
        **os.environ, "PYTHONPATH": str(source), "RUSTUP_TOOLCHAIN": toolchain(source), "COILEM_BUILD_COMMIT": commit,
        "COILEM_BUILD_UI_DIST": str(release / "ui"), "COILEM_BUILD_MAGNETO2D_BINARY": str(release / "magneto2d/magneto2d"),
        "COILEM_WHEEL_PLATFORM_TAG": tag,
    }

    def run(*command: str, folder: Path = source) -> None:
        subprocess.run([sys.executable, *command], cwd=folder, env=environment, check=True)

    # The two builds share nothing, so they run at the same time.
    artifacts = [sys.executable, "-m", "tools.release.artifacts"]
    ui = subprocess.Popen([*artifacts, "ui", "--out", str(release)], cwd=source, env=environment)
    try:
        run("-m", "tools.release.artifacts", "magneto2d", "--target", triple, "--out", str(release / "magneto2d"),
            "--macos-deployment-target", minimum)
    finally:
        built = ui.wait()
    if built:
        raise subprocess.CalledProcessError(built, "tools.release.artifacts ui")
    run("-m", "pip", "wheel", ".", "--no-deps", "--wheel-dir", str(wheels))
    [wheel] = wheels.glob("*.whl")
    run("-m", "tools.release.verify_wheel", str(wheel), "--platform-tag", tag, "--expect-commit", commit)
    run("-m", "tools.release.native_deps", str(wheel))
    # Outside the checkout, so that the test can only find the installed package.
    outside = source.parent / "acceptance"
    outside.mkdir()
    shutil.copy(source / "tools/release/acceptance.py", outside)
    environment.pop("PYTHONPATH")
    for python in pythons:
        run("-I", "acceptance.py", "--install", str(wheel), "--python", python, folder=outside)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--python", nargs="+", default=[sys.executable], help="interpreters to test the installed package with")
    args = parser.parse_args(argv)
    if platform.system() != "Darwin" or platform.machine() not in TARGETS:
        print("This check needs a Mac.", file=sys.stderr)
        return 2
    pythons = [interpreter(name) for name in args.python]
    git = [shutil.which("git") or "git", "-C", str(ROOT)]
    commit = subprocess.run([*git, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    if subprocess.run([*git, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip():
        print("Changes that are not committed are left out of this check.", flush=True)
    started = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="coilem-mac-package-")).resolve()
    try:
        subprocess.run([*git, "worktree", "add", "--quiet", "--detach", str(work / "source"), commit], check=True)
        check(work / "source", commit, pythons)
    except subprocess.CalledProcessError as exc:
        print(f"FAILED on {commit}: {exc}", file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(work, ignore_errors=True)
        subprocess.run([*git, "worktree", "prune"], check=False)
    print(f"macOS package passed on {commit} ({platform.machine()}, {len(pythons)} Python) in {(time.monotonic() - started) / 60:.1f} min")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
