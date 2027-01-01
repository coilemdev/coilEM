# CI feedback and coverage

There are two lanes. `tools/ci_plan.py` chooses the lane, the jobs and the test groups from the
complete Git diff.

- **Quick lane:** ordinary pull requests. Ubuntu 24.04 and Windows with Python 3.11, and what the
  change can break. It never waits for a macOS runner: GitHub often has none free.
- **Full lane:** the nightly run on `main`, manual runs, every push to a release branch and pull
  requests from a `release/` branch. Every check, also on macOS and on Python 3.15. A pull request
  whose changed paths cannot be read takes this lane too.

A merge into `main` starts no run of its own. The full lane takes about half of the computers that
GitHub gives the project at a time, and the next pull requests would wait for them. To check `main`
before the night, start `coilEM public candidate` by hand on it.

The last job, `ready to land`, is the one result to wait for. It passes when every job passed or was
left out by the plan, and fails when a job failed, was cancelled or never got a runner.
GitHub sometimes gives up on a macOS job that no runner took. Such a job starts again by itself, at
most twice, as long as no other job failed.

In the quick lane the change selects the jobs. An unknown path selects all of them, and a rename
counts with its old and new path. Publication validation, lint and the qualification evidence check
always run.

| Changes | Python tests | Frontend build | Browser workflows | Native tests | Audit |
| --- | --- | --- | --- | --- | --- |
| Frontend | Those that name the frontend | Yes | All | No | No |
| `backend/`, `coilem/` | All | If the frontend checks read the file | All | No | No |
| `tests/`, `tools/` (Python) | Those that can reach the file | No | No | No | No |
| `tests/fixtures/` | All | Yes | All | Yes | No |
| Solver and mesher sources | All | No | All | Yes | Yes |
| Packaging, dependencies, workflows, unknown paths | All | Yes | All | Yes | Yes |
| Markdown, snapshot manifest | None | If the frontend checks read the file | None | No | No |

The quick lane leaves three things to the full lane, which runs them every night, on a manual start
and on a pull request from a `release/` branch:

- **Long Python tests.** `@pytest.mark.weekly` marks tests that mesh or solve for 10 seconds or more
  to check a number. They have groups of their own. The quick lane runs all of them on Linux when the
  change can move a solved number: the solver, the meshers, packaging, an unknown path, and every file
  of `backend/` except those in `QUIET_BACKEND` of `tools/ci_plan.py`, which only show, store, send or
  start things. After any other change it runs those of a changed test file and those whose file names
  a changed file.
- **The torque-speed map in the browser.** The quick lane runs it when a number can move.
- **Standard accuracy and 3D drawing in the browser.** The release rehearsal solves its sine and
  six-step runs on Preview (`COILEM_TEST_REHEARSAL_PLAN=preview`), about one minute instead of eleven.
  Tests that are not about the 3D motors get an empty view in their place (`frontend/tests/app-test.ts`):
  the hosted computers have no graphics card and need about 15 seconds to draw them. Tests about the 3D
  motors ask for them with `test.use({ motor3D: 'drawn' })`, and the full lane draws them in every test
  (`COILEM_TEST_DRAW_3D=1`).

A fault that only one of these would show is therefore found in the night after the merge, not before it.

`tools/ci_test_groups.py` finds the tests that can reach a tool or a test helper: through imports,
through a module, script or folder that the code names, or because the test walks the repository. A
deleted file and a file that no test reaches select every test. The modules of `backend/` import one
another inside functions, so a change there selects every test. The same choice for a local change:

```bash
python -m pytest -q $(python -m tools.ci_test_groups changed --base origin/main)
```

The Windows cancellation job also runs whenever one of its test files is selected. Draft PRs skip
ordinary jobs. Manual performance-only acceptance still runs only its own acceptance job.

## Package checks

`release-wheels.yml` is a workflow of its own. It builds the package of each platform and tests the
installed result. `tools/release/coverage.py` chooses how much:

| Start | Acceptance tests |
| --- | --- |
| Release tag, manual start, every night, a pull request that changes the version | All 21: four platforms with Python 3.11 to 3.15, and the bare Linux container |
| Any other pull request that changes packaging | 5: Python 3.13 on Linux and Windows, 3.11 and 3.15 on Linux, and the bare Linux container |

Nothing is published unless all 21 passed.

A pull request that changes packaging has no macOS package, because GitHub often has no free Mac. Build
and test it on a Mac at hand before the merge. The check works on the committed state, in a temporary
checkout, and prints the commit that passed:

```bash
python -m tools.release.check_mac
```

It tests the Mac's own processor type. The nightly run builds both macOS packages, and so does a release.

Each platform is a chain of its own (`release-package.yml`): build, then acceptance, without waiting for
another platform. A pull request takes Magneto2D from an earlier build when its sources, the toolchain
and the build tools are the same. Every other start compiles it.

The checksum of the packaged benchmark data has its own file, `backend/benchmark_data.sha256`. It changes
with every reviewed geometry renewal, and such a change does not need a package build: the Python tests
compare it with the data.

## Shared native build and test groups

One job per system builds Magneto2D and MagnetoMesh and hands them to that system's test jobs. In
the quick lane it takes an earlier build of exactly the same sources; the full lane always builds. After
a merge that changes the solver, pull requests build it themselves until the nightly run has stored it.

The Python tests run in up to 3 groups on Linux, 5 on Windows and 4 on macOS, about two minutes of
tests each when fewer are selected, and the long tests in up to 2 more. GitHub runs 20 of our jobs at a
time. With more groups than that a pull request takes longer, because the last ones wait for a computer
and then still install everything. A test file is not split, but for its long tests. A group starts its longest files first, so that the last
ones to finish are short.

Each group prints the time of every test file at the end of its log. To balance the groups with them,
save the log of each `runtime` job in a file of its own, and record those of Linux as the common times and those of another
system under its own name. The same tests can take half as long again on another of GitHub's computers, so
take the logs of several runs; a test counts with its mean time:

```bash
python -m tools.ci_test_groups record --logs logs/ubuntu-*.log
python -m tools.ci_test_groups record --system windows-latest --logs logs/windows-*.log
```

A record replaces the times of the tests it ran and keeps the others. Where a system has no time for a
test, the common time stands in, at the pace of that system.

Until times are recorded in `tools/ci_test_times.json`, the size of a test file stands in.
A run warns about test files that have no time there yet; the groups count them as average ones.

## Parallel Python audit

Use `python -m pytest -q tests -n 2 --dist loadfile` after installing `.[dev]`.
Two processes bound memory and avoid multiplying native worker pools excessively.
The hosted Linux and Windows computers have four processors and 16 GB, and run the ordinary tests
with four processes and the long ones with two. `-m "not weekly"` leaves out the long tests.
Tests within each file stay on one worker to retain existing module lifecycle
assumptions. The separate Windows cancellation regression job remains serial.

The audit found that real HTTP servers request ephemeral ports (`bind(..., 0)`);
fixed port literals in other tests are mocked or in-process `TestClient` URLs.
Existing filesystem writes use temporary directories. Process-global monkeypatches
are isolated by worker processes and restored by pytest. The shared default
`COILEM_USER_DATA_ROOT` was a risk: an autouse fixture now gives every test its
own temporary user directory, also inherited by spawned processes. Individual
tests can override the environment to exercise explicit storage paths. This
also prevents local tests from writing to real user data.

The seven allowed-cancellation security cases previously used a fake solver
that set its cancellation flag but never released its fake solve lane. Each
case therefore waited the production 60-second timeout. The fake now releases
its lane and the tests assert the completed cancellation response, removing
seven minutes of artificial waiting per environment. Production cancellation,
release-wait timeout tests and launcher shutdown regressions are unchanged.

## Random designs for the mesher

After a change to a mesher, its sizing rules or the sector cut, mesh a large sample of
random designs:

```bash
COILEM_EXPERIMENTAL_SHAPES=1 python -m tools.mesh_robustness --designs 10000 --out runs/mesh
```

Each design varies a benchmark or example motor and is accepted by Design. It depends
only on `--seed` and its number, so `--only 1234` repeats one. The command exits with 1
when the mesher crashes, hangs, or refuses a design that the other mesher can mesh.
`summary.json` lists those apart from designs that neither can mesh. Each failure is
saved with its design, and `--replay` meshes it again with both. 10,000 designs at three
rotor positions take about 15 minutes with four workers, and meshing the failures again
up to 10 more. The test suite runs 48 designs and those that failed once
(`tests/test_mesh_robustness.py`).

## Caches and browser groups

Pip caches are keyed by Python/runtime requirements and development dependency
metadata. npm caches use the frontend lockfile. Cargo caches include OS,
architecture, the exact Rust/LLVM compiler fingerprint, lockfile, sources and
artifact group (release, runtime, tests or audit). Separate groups prevent a
fast debug-only job from claiming the release-build cache key. Cargo still
checks/builds the requested artifacts. Playwright browser downloads
use OS/architecture and the frontend lockfile. Browser system dependencies are
installed even on a browser-cache hit. Measurement workflows and qualification
publication are unchanged.

The browser groups are listed in `tools/ci_plan.py`. The tests that solve a motor, or draw one in 3D
during a solve, have groups of their own. All other tests of the public configuration are in shares,
whatever their file, so that a new file is never left out. Playwright shares out tests by their number
and not by their time, so `_SHARE_SIZES` gives each share as many tests as fill the same time. To renew
these numbers, save the log of every `public-browser (workflows-…)` job of one pull request, and run:

```bash
python -m tools.ci_test_groups browser --shares 4 --logs workflows-1.log workflows-2.log workflows-3.log workflows-4.log
```

Each job owns one backend and one browser worker, so no app receives concurrent
solves. Playwright test-level sharding keeps explicitly serial groups together.
The full lane selects every test; none is quarantined or automatically retried.
Timing JSON is retained even on success to measure the slowest group.
The capstone completion regression checks the automatic 3D reveal, then switches
to 2D for its remaining stale-result checks; continuously rendering software
WebGL had exhausted its CI time budget before the final completion timer.

Progressive tests use the public `/?new=1` shortcut. It initializes the same
blank New Design workspace before the first render and consumes the query
parameter. Normal startup and File → New Design are still covered separately.
The shortcut avoids constructing the animated landing WebGL scene, without
mocking motor configuration or numerical requests.

The goal is five minutes on average for an ordinary pull request. It still needs
hosted-run measurements, including cold and warm caches. Local timings alone
cannot establish Windows reliability or CI performance. Issue #234's installed-wheel interruption case remains an
explicit release concern; passing source-run cancellation tests is insufficient
to close it.

The reference-recovery regression now holds completed worker processes with an
explicit event wait until controller cleanup terminates them. Its former
one-second atexit sleep allowed an early worker to exit before the other result
arrived, making the assertion depend on runner scheduling.
