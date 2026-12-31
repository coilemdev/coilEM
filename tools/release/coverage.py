"""Choose the Python versions on which a package run tests each wheel.

A tag, a manual start, the nightly run and a pull request that changes the
package version test every supported Python on every platform. Any other pull
request takes the middle version on Linux and Windows, and on Linux the oldest
and the newest too: a wheel holds no compiled Python module, so one version shows
whether a platform's wheel installs and solves, and the ends show whether the
code runs on every version. It has no macOS package, because GitHub often has no
free Mac: ``tools.release.check_mac`` builds and tests that one on a Mac at hand,
and the nightly run tests the rest within a day.

The publishing jobs need ``coverage=full``. Anything unknown counts as full.

    python -m tools.release.coverage [--github-output FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from tools.release import version
from tools.release.policy import SUPPORTED_PYTHONS, TARGETS

ROOT = Path(__file__).resolve().parents[2]
FULL, SHORT = "full", "short"


def version_changed(root: Path = ROOT) -> bool:
    """Whether the pull request gives the package another version than its base branch has.

    GitHub checks out a merge of the two, whose first parent is the base branch.
    """

    git = shutil.which("git") or "git"
    command = [git, "-C", str(root), "show", f"HEAD^1:{version.VERSION_FILE}"]
    try:
        before = subprocess.run(command, capture_output=True, check=True).stdout.decode("utf-8")
        return version.version_in(before) != version.application_version(root)
    except (OSError, subprocess.CalledProcessError, version.VersionError):
        return True


def choose(event: str, *, new_version: bool) -> tuple[str, dict[str, list[str]]]:
    """The coverage, and the Python versions of each platform that is built."""

    if event != "pull_request" or new_version:
        return FULL, {target.key: list(SUPPORTED_PYTHONS) for target in TARGETS}
    middle = SUPPORTED_PYTHONS[len(SUPPORTED_PYTHONS) // 2]
    ends = [SUPPORTED_PYTHONS[0], middle, SUPPORTED_PYTHONS[-1]]
    return SHORT, {target.key: ends if target.system == "linux" else [middle] for target in TARGETS if target.system != "macos"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--github-output", type=Path, help="append `coverage=` and `pythons=` for a GitHub Actions step")
    args = parser.parse_args(argv)
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    coverage, pythons = choose(event, new_version=event == "pull_request" and version_changed())
    values = {"coverage": coverage, "pythons": json.dumps(pythons, separators=(",", ":"))}
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as output:
            output.write("".join(f"{name}={value}\n" for name, value in values.items()))
    print(f"Coverage: {coverage}")
    for target, versions in pythons.items():
        print(f"  {target}: Python {', '.join(versions)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
