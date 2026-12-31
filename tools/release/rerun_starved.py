"""Rerun a workflow run whose only failures are jobs no runner ever picked up.

GitHub cancels a job that waits too long for a hosted runner, which happens to
the macOS arm64 jobs when that pool is short ("The job was not acquired by
Runner of type hosted even after multiple attempts"). Such a job has no steps.
Rerunning the failed jobs is then the whole fix, so
`.github/workflows/rerun-starved-release-jobs.yml` calls this after each
release run and each run of the pull request checks. A run with any job that
started and failed is left alone: that is a real failure for a person to read.
The job ``ready to land`` only reports the others, so it does not count.

Usage: ``python tools/release/rerun_starved.py <repo> <run id> <attempt>``.
It needs ``gh`` with ``GH_TOKEN`` set.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Iterable, Mapping
from typing import Any

#: Automatic reruns stop after this attempt, so a pool that stays empty does not loop forever.
MAX_ATTEMPT = 3
FAILED = frozenset({"failure", "cancelled", "timed_out", "startup_failure"})
#: Fails whenever another job did not pass, so it says nothing by itself.
SUMMARY = "ready to land"

Run = Callable[[list[str]], str]


def starved(jobs: Iterable[Mapping[str, Any]]) -> bool:
    """Whether every failed job failed before running a single step."""

    failed = [job for job in jobs if job.get("conclusion") in FAILED and job.get("name") != SUMMARY]
    return bool(failed) and all(not job.get("steps") for job in failed)


def _gh(arguments: list[str]) -> str:
    return subprocess.run(["gh", *arguments], check=True, capture_output=True, text=True).stdout


def decide(repo: str, run_id: str, attempt: int, run: Run = _gh) -> str:
    """Rerun the failed jobs when they were all starved; say what was done."""

    if attempt >= MAX_ATTEMPT:
        return f"attempt {attempt}: not rerunning again"
    pages = run(["api", "--paginate", f"repos/{repo}/actions/runs/{run_id}/attempts/{attempt}/jobs", "--jq", ".jobs[]"])
    jobs = [json.loads(line) for line in pages.splitlines() if line.strip()]
    if not starved(jobs):
        return "a job ran and failed: left for a person"
    names = ", ".join(sorted(job["name"] for job in jobs if job.get("conclusion") in FAILED and job["name"] != SUMMARY))
    run(["run", "rerun", run_id, "--failed", "--repo", repo])
    return f"rerunning jobs no runner picked up: {names}"


def main(argv: list[str]) -> int:
    repo, run_id, attempt = argv
    print(decide(repo, run_id, int(attempt)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
