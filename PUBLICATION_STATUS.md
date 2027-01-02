# Release status

The latest release is **coilEM 0.7.0 Developer Preview** with **Magneto2D 0.7.0**.
See the [release notes](RELEASE_NOTES.md) for changes and known limitations.

## 0.8.0 release candidate

coilEM 0.8.0 is a release candidate and is not published. It builds on 0.7.0 and
bundles Magneto2D 0.8.0. No version 0.7.1 was published. Its application code is
on `main`. After `30fa66e8` only the labels that call a design experimental
changed. The solver, the mesher and the benchmark did not.

Done on `30fa66e8`:

- [all tests](https://github.com/coilemdev/coilEM/actions/runs/53210589803) on
  Linux, Windows and macOS;
- [the packages](https://github.com/coilemdev/coilEM/actions/runs/53210592111),
  built, installed and accepted on Linux, Windows, Apple Silicon and Intel Macs; and
- the full [Benchmark 2.1](docs/BENCHMARK_2_1.md) run on Apple Silicon.

The full Benchmark 2.1 run on Windows used `97febe82`. The solver, the mesher
and the benchmark did not change after it.

These runs compare 0.8.0 with earlier coilEM results. They are not a new
qualification record: the published A–F record remains the one named under
[Benchmark publication](#benchmark-publication).

Still pending: all tests, the packages and the TestPyPI rehearsal of the final
commit, the release review, the tag, the PyPI upload and the installs from PyPI. See the [release notes](RELEASE_NOTES.md) and
[releasing](docs/RELEASING.md).

## 0.7.0 publication

Tag `v0.7.0` points to `4dc465dfded66e303a74d7c0e0f69c2ed16420ed`.
The wheels were published on [PyPI](https://pypi.org/project/coilem/0.7.0/)
on December 27, 2026 (UTC). The [release workflow](https://github.com/coilemdev/coilEM/actions/runs/52183508817)
verified installs from PyPI on Windows, Linux, Apple Silicon and Intel Macs.
The [GitHub release](https://github.com/coilemdev/coilEM/releases/tag/v0.7.0)
followed on December 28 (UTC).

In 0.7.0, new designs started with MagnetoMesh, saved designs kept their mesher,
and Gmsh remained available in the advanced Solve settings.

## 0.6.2 publication

Tag `v0.6.2` points to `d40c746bc70b8b0d76077c699e04a30ca5decb6a`.
The wheels were published on [PyPI](https://pypi.org/project/coilem/0.6.2/)
on December 24, 2026 (UTC). The
[GitHub release](https://github.com/coilemdev/coilEM/releases/tag/v0.6.2)
followed on December 25 (UTC).

coilEM 0.6.2 bundled Magneto2D 0.6.2 and introduced the fourth-generation Prius
reference motor and MagnetoMesh as an experimental option. Gmsh remained the default.

## 0.6.1 publication

Published December 20, 2026 (UTC): **coilEM 0.6.1 Developer Preview**, with
**Magneto2D 0.6.0**, from `main` at `fc6ab3293ae0a4161c43da27f1d1c699e4756dad`
(tag `v0.6.1`).

The 0.6.1 release was merged into `main` by
[PR #367](https://github.com/coilemdev/coilEM/pull/367). Two later pull
requests completed it: [PR #372](https://github.com/coilemdev/coilEM/pull/372)
keeps the magnet axes of flat and V-shape IPM rotors and checks resumed
Benchmark 2.0 runs, and [PR #373](https://github.com/coilemdev/coilEM/pull/373)
adds the Windows Benchmark 2.0 report. Four-platform wheel builds,
installed-package acceptance and a TestPyPI rehearsal
(`0.6.1.dev506744430861`) passed on the merge of PR #373 in run
[`50674443086`](https://github.com/coilemdev/coilEM/actions/runs/50674443086).

Tag run [`50682847792`](https://github.com/coilemdev/coilEM/actions/runs/50682847792)
rebuilt the four wheels and reran installed-package acceptance. After the
release owner approved the `pypi` environment, the run uploaded 0.6.1 to
[PyPI](https://pypi.org/project/coilem/0.6.1/), PyPI install checks passed on
all four platforms, and the
[GitHub release](https://github.com/coilemdev/coilEM/releases/tag/v0.6.1) was
published as Latest.

Shared geometry is on by default. Set `COILEM_SHARED_GEOMETRY=0` to select the
0.6.0 drawing where supported. This build has no published benchmark
qualification: the 0.6.0 benchmark record does not cover the changed geometry
and mesh sources. See the [release notes](RELEASE_NOTES.md) and
[release procedure](docs/RELEASING.md).

## Benchmark publication

The [report for 0.7.0](docs/benchmarks/0.7.0/README.md) records full Magneto2D
runs on Windows and Apple Silicon with the
[Benchmark 2.1 inputs](docs/BENCHMARK_2_1.md) and MagnetoMesh.
The [Windows report for 0.6.1](docs/benchmarks/0.6.1/README.md) records a
full Magneto2D run with the [Benchmark 2.0 inputs](docs/BENCHMARK_2.md).
Both reports identify the measured commit and make no accuracy or qualification claim.
The last qualifying public A–F
record used protocol 1.10.0 at `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`.
Comparisons and internal review records stay private.

## 0.6.0 publication

Published December 18, 2026 (UTC): coilEM 0.6.0 Developer Preview, with
Magneto2D 0.6.0, from `main` at `aa0d177c1d0b21086aa8960d306f3d2565a78bdb`
(tag `v0.6.0`).

The 0.6.0 release was merged into `main` by
[PR #365](https://github.com/coilemdev/coilem/pull/365). Four-platform wheel
builds, installed-package acceptance and a TestPyPI rehearsal
(`0.6.0.dev501755996301`) passed on that commit in run
[`50175599630`](https://github.com/coilemdev/coilem/actions/runs/50175599630).

Tag run [`50196390550`](https://github.com/coilemdev/coilem/actions/runs/50196390550)
rebuilt the four wheels and reran installed-package acceptance. After the
release owner approved the `pypi` environment, the first upload attempt was
refused and nothing was uploaded: the PyPI trusted publisher still named the
repository as it was spelled before a rename. With the publisher entry
corrected, the run's second attempt uploaded 0.6.0 to
[PyPI](https://pypi.org/project/coilem/0.6.0/), PyPI install checks passed on
all four platforms, and the
[GitHub release](https://github.com/coilemdev/coilem/releases/tag/v0.6.0) was
published as Latest.

This build has no published benchmark qualification and no fixture results.
The published A–F record remains the one measured at
`5e6fab283d165dc9e2ccec7e1a477c7080a993c4`. The Phase G and Phase H benchmark
definitions are public; their stored results are kept in the private
repository. See the [release notes](RELEASE_NOTES.md) and
[releasing](docs/RELEASING.md).

## 0.5.8 publication

Published November 16, 2026 (UTC): coilEM 0.5.8 Developer Preview, with
Magneto2D 0.6.0 (0.5.7 bundled Magneto2D 0.5.0). The 0.5.8 release branch was
integrated into `main` by [PR #292](https://github.com/coilemdev/coilem/pull/292);
later 0.5.8 work merged into `main` directly.

## 0.5.8 qualification and publication

The formal release qualification gate passes for measured candidate
`78e6f4fc8aa8695c6f3ba1f4ad4eb9f843cf54f9`. The
[two-platform evidence](benchmarks/qualification-78e6f4fc8aa8/README.md) records
68 supported cases and 468/468 A–F gates passing on each platform, plus all ten
separate Prius checks (17 jobs / 568 field positions each). Trusted carry
validation found no moved values beyond existing limits and no reference
incompatibility; no numerical exception or tolerance change was needed.
The later application, interface, Python client and documentation changes
leave the guarded numerical sources unchanged, so this evidence still applies.

Main CI passed on the final application candidate `a8e87521` in run
`43737595956`. Four-platform wheel builds, installed-package acceptance and a
TestPyPI rehearsal (`0.5.8.dev437475360861`) passed on the same commit in run
`43747536086`.

On November 14, 2026, the release owner accepted deferring the unresolved
Windows cancellation issue (#234) and V-shape convergence work (#285) to the
next release. Both remain open and are disclosed limitations; passing numerical
parity does not resolve them. See the [0.5.8 release
checklist](https://github.com/coilemdev/coilEM/blob/v0.7.0/docs/RELEASE_0_5_8.md)
and [release notes](RELEASE_NOTES.md).

The annotated tag `v0.5.8` points at `a3e70035`, the merge of
[PR #314](https://github.com/coilemdev/coilem/pull/314). Tag run
[`43752888234`](https://github.com/coilemdev/coilem/actions/runs/43752888234)
rebuilt the four wheels and reran installed-package acceptance. On Windows,
the check that an interrupted CLI solve exits with code 130 failed in three of
eight attempts across the run's three attempts: the solve stopped, but the CLI
exited with code 4 ([#234](https://github.com/coilemdev/coilem/issues/234)).
The third attempt passed all 21 acceptance jobs. After the release owner
approved the `pypi` environment, 0.5.8 was uploaded to
[PyPI](https://pypi.org/project/coilem/0.5.8/), PyPI install checks passed on
all four platforms, and the
[GitHub release](https://github.com/coilemdev/coilem/releases/tag/v0.5.8) was
published as Latest.

# Historical release status

Prepared November 11, 2026: **coilEM 0.5.7 Developer Preview**, with
**Magneto2D 0.5.0**. The 0.5.7 release branch is integrated into `main` by
[PR #250](https://github.com/coilemdev/coilem/pull/250).

## 0.5.7 qualification and publication

The formal release qualification gate passed for the 0.5.7 application
physics. The [Windows](benchmarks/qualification-4b41f837f3d8/windows-x86_64/report/benchmark_summary.json) and
[macOS](benchmarks/qualification-4b41f837f3d8/macos-arm64/report/benchmark_summary.json) reports retain measured candidate
`4b41f837f3d89d4fbc836be54ecafff4729491c0`, protocol 1.10.0's full A–F
selection, 68 supported cases and all 468 registered gates per platform. The
planned unsupported Prius suite row is retained; the separate 17-job Prius
collection passes all ten software checks on each platform.

The version bump and release notes change no measured physics and do not
relabel the frozen field candidate. Qualification labels retain their mesh,
rotor-layout and output restrictions; see [Validation](docs/VALIDATION.md).

Main CI and the release-candidate wheel checks passed before this version
bump. Pushing `v0.5.7` starts fresh four-platform wheel builds and installed
acceptance checks. PyPI upload is gated by the workflow's `pypi` environment;
successful PyPI install checks then attach the wheels to a draft GitHub release.
This preparation does not claim that the package or GitHub release is already
published. Follow [the release workflow](docs/RELEASING.md#publishing-a-release).

## Historical 0.5.6 preparation record

Prepared November 9, 2026: **coilEM 0.5.6 Developer Preview candidate**, with
**Magneto2D 0.5.0**. PR #229's two-layer solution reuse is integrated into
`release/v0.5.6`. The application version is bumped before the final run so
its measurements identify the actual versioned release candidate.

## 0.5.6 candidate qualification passed

The frozen versioned candidate `e9eb89e818edf9a579c20e900a9ea93a0731ad28`
passes registered A-D (protocol 1.9.0) and complete Prius software qualification
on Windows and macOS. Each platform has 46 supported cases and 336/336 gates
passing, plus 17 Prius jobs / 568 field positions with all ten software checks
passing. All 69 guarded physics hashes and before-field grader snapshots verify.
The [qualification assessment](benchmarks/qualification-e9eb89e818ed/release-qualification.json)
retains the actual field commit separately from this evidence publication.

The [scoped owner decisions](benchmarks/qualification-e9eb89e818ed/owner-decisions.json)
approve unchanged FEMM reference reuse through the registered Newton bridge and
retain the previously accepted near-zero macOS Prius observation, unchanged
within 5.34e-13 Nm. Approved anchors, gates and tolerances are unchanged.
A separate Windows Phase F diagnostic passes all ten Newton outer-rotor cases
against sealed fresh FEMM references. The earlier
[Windows report](docs/benchmarks/windows-femm-release-v056-20261109.md) retains
its pre-two-layer `8b6b394`/`11aa06b` identities and timing scope.

Outer rotors and cogging remain experimental. Phase F and Phase E are proposed
suites, and inherited LRK and cogging findings remain retained. Their diagnostics
do not expand the registered A-D/Prius acceptance scope.

## 0.5.6 publication pending

[PR #232](https://github.com/coilemdev/coilem/pull/232) integrates the release
branch into `main` after qualification and review. Wheel acceptance and TestPyPI
rehearsal precede the version tag and protected PyPI publishing approval. No
0.5.6 release tag or package publication has been performed by this preparation.

## Historical v0.5.5 status

Prepared November 8, 2026: **coilEM 0.5.5 Developer Preview**, with
**Magneto2D 0.4.0**, passes the [release qualification gate](benchmarks/v0.5.5/release-qualification.json)
for registered A-D parity and Prius software checks. The
[release notes](RELEASE_NOTES.md) describe its scope, including the new,
experimental outer-rotor motors; the
[GitHub releases](https://github.com/coilemdev/coilem/releases) record the
published packages.

### v0.5.5 accepted scope

The [owner's explicit decisions](benchmarks/qualification-34de0f4ca160/owner-decisions.json)
accept reuse of the unchanged reviewed protocol 1.6 FEMM references and the
single near-zero macOS Prius observation difference. Automatic tolerances,
original approved baselines, measured values and reference bundle bytes are
unchanged.

The reference reuse rests on a fresh Windows FEMM collection of all 46
registered cases at `34de0f4`: native versus fresh FEMM records 46 PASS and
336/336 gates, and the reference d/q self-checks pass 12/12. The outer-rotor
layout changed reference-sensitive sources behind switches that leave the
registered inner-rotor cases' inputs unchanged.

Both Windows and macOS record 46 A-D PASS, one planned unsupported legacy
ORNL Prius and 336/336 gates PASS; the native values match 0.5.1 (macOS
identical, Windows within 3×10⁻⁸ relative). Each Prius collection has all 17
jobs, 568 field reports and ten passing software checks. The fields were
measured at `34de0f4`; all 69 guarded physics hashes match the versioned
release code. Publication metadata does not relabel the measured commit.

The macOS Prius `curve-180-16.mean_torque_Nm` observation is the value the
owner accepted for 0.5.1: 0.0301813299 Nm against the approved 0.0265393021 Nm,
beyond its 0.001 Nm automatic carry limit. The owner accepted it again for
0.5.5. All software checks pass; no hardware or expanded performance
qualification is claimed.

Outer-rotor motors are experimental. The proposed outer-rotor benchmark
(Phase F, [protocol 1.8.0](benchmarks/abcd-v1.8/README.md)) passes all 10 cases
and 60/60 gates against a first FEMM collection on Windows; it is registered
once the same comparison passes on macOS.

Cogging remains experimental. Proposed Phase E stays unregistered, its fresh
reference bundle stays REVIEW_REQUIRED and the two normal-mesh YELLOW cases
remain disclosed in the 0.5.1 [Windows packet](benchmarks/windows-v051-20261105-a4f9f4d/README.md).
Phase E acceptance/registration is deferred by the owner and is not a release
gate for this approved scope.

### v0.5.5 packaging and publication

The versioned code candidate receives its own CI on the release pull request
(#218), including four-platform wheel builds and installed-package acceptance
checks. The final matching `v0.5.5` tag uses the protected publication
workflow, including its `pypi` environment approval.

The [v0.5.1](benchmarks/v0.5.1/release-qualification.json) and
[v0.5.0](benchmarks/v0.5.0/release-qualification.json) assessments and all
earlier evidence remain preserved with their original measured identities.
New hardware correlation #69/#82 remains deferred; CREATOR #90 and named
presets #127 are outside this release.
