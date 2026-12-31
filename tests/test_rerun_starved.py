"""Rerun a workflow run only when its failed jobs never got a runner."""

from __future__ import annotations

import json

from tools.release import rerun_starved

# The shape of release run 45676154205, attempt 2: the arm64 wheel never got a runner.
STARVED = [
    {"name": "Wheel (linux-x86_64)", "conclusion": "success", "steps": [{"name": "Build"}]},
    {"name": "Wheel (macos-arm64)", "conclusion": "cancelled", "steps": []},
    {"name": "Publish to PyPI", "conclusion": "skipped", "steps": []},
]


def _fake(jobs):
    calls = []

    def run(arguments):
        calls.append(arguments)
        return "\n".join(json.dumps(job) for job in jobs) if arguments[0] == "api" else ""

    return run, calls


def test_a_job_no_runner_picked_up_is_rerun() -> None:
    run, calls = _fake(STARVED)

    said = rerun_starved.decide("coilemdev/coilem", "45676154205", 2, run)

    assert said == "rerunning jobs no runner picked up: Wheel (macos-arm64)"
    assert calls[0][:3] == ["api", "--paginate", "repos/coilemdev/coilem/actions/runs/45676154205/attempts/2/jobs"]
    assert calls[1] == ["run", "rerun", "45676154205", "--failed", "--repo", "coilemdev/coilem"]


def test_a_job_that_ran_and_failed_is_left_for_a_person() -> None:
    jobs = [*STARVED, {"name": "Acceptance (macos-arm64, Python 3.12)", "conclusion": "failure", "steps": [{"name": "Test"}]}]
    run, calls = _fake(jobs)

    assert rerun_starved.decide("coilemdev/coilem", "1", 1, run) == "a job ran and failed: left for a person"
    assert len(calls) == 1


def test_reruns_stop_after_the_third_attempt() -> None:
    run, calls = _fake(STARVED)

    assert rerun_starved.decide("coilemdev/coilem", "1", rerun_starved.MAX_ATTEMPT, run).startswith("attempt 3")
    assert calls == []


def test_the_summary_of_the_pull_request_checks_does_not_count_as_a_failure() -> None:
    summary = {"name": "ready to land", "conclusion": "failure", "steps": [{"name": "Stop when a needed job did not pass"}]}
    run, _ = _fake([*STARVED, summary])

    assert rerun_starved.decide("coilemdev/coilEM", "1", 1, run) == "rerunning jobs no runner picked up: Wheel (macos-arm64)"
    # With a real failure beside it the run stays with a person, and the summary alone is no reason to rerun.
    failed = {"name": "frontend", "conclusion": "failure", "steps": [{"name": "Build"}]}
    assert not rerun_starved.starved([*STARVED, summary, failed])
    assert not rerun_starved.starved([summary])


def test_a_run_with_nothing_failed_is_not_starved() -> None:
    assert not rerun_starved.starved([{"name": "x", "conclusion": "skipped", "steps": []}])


def test_the_workflow_watches_both_workflows_by_their_names() -> None:
    from pathlib import Path

    workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
    names = [
        (workflows / file).read_text(encoding="utf-8").splitlines()[0].removeprefix("name: ").strip()
        for file in ("release-wheels.yml", "ci.yml")
    ]
    watcher = (workflows / "rerun-starved-release-jobs.yml").read_text(encoding="utf-8")
    assert f"workflows: {json.dumps(names)}" in watcher
    assert "tools/release/rerun_starved.py" in watcher
    # The summary is told apart by its name.
    assert f"    name: {rerun_starved.SUMMARY}\n" in (workflows / "ci.yml").read_text(encoding="utf-8")
