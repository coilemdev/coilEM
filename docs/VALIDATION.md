# Developer-preview validation

The last public full-motor A-F record used protocol 1.10.0 and measured commit `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`. Its results apply to that measured physics. The application checks its physics against that record before assigning a benchmark-qualified status.

[Benchmark 2.0](BENCHMARK_2.md) provides pinned inputs for local runs. The
[0.6.1 Windows report](benchmarks/0.6.1/README.md) gives the Magneto2D
measurements and curves for comparison. [Benchmark 2.1](BENCHMARK_2_1.md) adds
shape motors and uses MagnetoMesh. The [0.7.0 report](benchmarks/0.7.0/README.md)
gives its measurements on Windows and Apple Silicon. Neither report has
reference values or pass criteria. The A–F qualification record remains separate.

[Protocol 1.10.0](../benchmarks/af-v1.10/README.md) is the default A–F
benchmark. The [qualification reports](../benchmarks/qualification-5e6fab283d16/publication-projection.json)
identify the measured candidate on Windows x86-64 and macOS arm64.
The comparisons use the frozen, reviewed FEMM references. The separately
collected Prius software evidence accompanies both platform reports.

The [v0.4.0 evidence report](../benchmarks/v0.4.0/README.md) and
[protocol 1.6.0 comparison](../benchmarks/candidate-qualification-20261103/README.md)
preserve their original candidates and claims. Linux and Python 3.15 full
numerical parity have not been measured. Passing hosted CI or wheel acceptance
does not establish numerical parity or hardware accuracy.

See [Numerical evidence](NUMERICAL_EVIDENCE.md) for measured comparisons. They
keep their tested runtime identities explicit.

The [benchmark index](../benchmarks/README.md) identifies the latest full run,
the current selection and archived evidence. The [IPM diagnosis](IPM_BENCHMARK_DIAGNOSIS.md) explains
the fixture replacement and the solver/convergence work that remains open.

## coilEM 0.3.0 on macOS and Windows

Reports [v1.7](../benchmarks/macos-rc-20261013-1fac3a1/README.md) (macOS, Apple M4) and [v1.8](../benchmarks/windows-rc-20261013-1fac3a1/README.md)
(Windows, Ryzen 7 7700) measure the released commit
`1fac3a17fca7501d054a12b64b4a0472916ade98` (coilEM 0.3.0, Magneto2D 0.3.3) with
harness 1.2.1 and protocol 1.1.0, from the same source hash. On both platforms
all 35 supported native jobs completed, and the registered gates record 29 PASS,
the planned unsupported Prius case and 42/42 BLDC gates PASS.

Each report matches its platform's run of the earlier release candidate
`04f87a5` exactly, in every numerical value: v1.7 matches v1.5 on macOS, and v1.8
matches v1.6 on Windows. The changes since then, the 0.3 QA fixes, touch no
benchmark input or numerical path. Across the two platforms all 30 verdicts and
every gate status agree. Values differ only because Gmsh builds slightly
different meshes on each platform; candidate mean torque differs by at most
0.23% (V-shape deep apex), far inside every gate. The v1.8 run was resumed after
a host reboot, which leaves its results unchanged but makes its wall-clock time
an observation only. The generated PDFs and comparisons are committed with the
reports.

### Earlier release candidate `04f87a5`

[Report v1.5](../benchmarks/macos-rc-20261013-04f87a5/README.md) measured the earlier release
candidate `04f87a5013415997cdef96a9bfa35125ce625bc5` on macOS: all 35 supported
native jobs completed in 56.5 minutes, with 29 PASS, the same planned
unsupported Prius case and 42/42 BLDC gates PASS. A cross-platform comparison
with v1.4 is committed with the report.

All 30 verdicts and every gate status match v1.4. The values are not
bit-identical, because v1.4 ran on Windows: Gmsh builds slightly different
meshes on each platform, so element counts differ by a few to a few tens of
elements and candidate mean torque moves by at most 0.23% (V-shape deep apex),
far inside every gate. Since `02fa24b` the candidate changes no solver input or
numerical path. This record preserves the existing fixture metrics and does not
broaden the developer-preview qualification policy.

## Full Windows rerun with process-pool improvements

[Report v1.4](../benchmarks/windows-process-pools-20261012-02fa24b/README.md)
measures clean candidate `02fa24b7e9f00643d3d5931f55e79de0b623a9ec`, including
the performance changes in PRs #32, #33, #34 and #36 and the Windows process
pools in PR #37. All 35 supported native jobs completed in 44.66 minutes;
the registered gates record 29 PASS, the same planned unsupported Prius case
and 42/42 BLDC gates PASS. The generated PDF and full numerical comparison are
committed with the report.

All 30 verdicts and all reference gate values match v1.3. Registered inputs,
resolved configurations, mesh element counts and angle grids match; every
native torque, Back-EMF and phase-current waveform is exactly equal. Physical
summary values also match exactly except teeth/yoke steel RMS floating-point
accumulation differences below 6e-14 T. Before/after worker identities,
registered request/result hashes and frozen reference gates were verified.

The measured application and native solver remain coilEM 0.2.0 and Magneto2D
0.3.2; the report records the exact commit, source and binary hashes. The CLI
includes field-frame extraction and result construction but does not invoke
public HTTP playback packaging or durable UI run saving. The older run had
concurrent workloads, so the elapsed-time ratio is an observation across all
intervening changes, rather than a controlled process-pool-only A/B test. This
record preserves the existing fixture metrics and does not broaden the
developer-preview qualification policy.

## Full Windows rerun before later performance changes

[Report v1.3](../benchmarks/main-20261012-0b463b3-rerun/README.md) measures the
complete selected protocol 1.1.0 matrix at clean candidate
`0b463b31fc3479360ffaa3668731e3792c034639`: A - SPM 10 PASS, B - IPM 12 PASS,
C - Distributed Winding 4 PASS / one planned unsupported Prius fixture,
D - BLDC 3 PASS / 42 gates. All native field jobs are new; comparisons read the
frozen, data-only FEMM bundle. FEMM and its adapter were not installed or run.

This candidate predates performance PRs #32, #33 and #34, and the later main
responsiveness changes in PRs #29, #30 and #31. The report provides a recorded
numerical baseline for comparing later candidates without claiming those later
changes were measured. Its elapsed timings include concurrent workloads and
result generation, and do not benchmark browser responsiveness. A controlled
speed comparison requires comparable load and settings.

Inputs, reference arrays, material contracts, angle grids and gates are unchanged
from v1.2. The original failed low-output geometries and the scoped preview
qualification table below remain visible; this rerun does not broaden that policy.

## Next-release benchmark selection

[Baseline report v1.2](../benchmarks/release-baseline-20261011-v1.2/benchmark_report.md)
is the updated benchmark selection for the next release: A - SPM 10 PASS,
B - IPM 12 PASS, C - Distributed Winding 4 PASS / one planned coverage item (not yet supported), and
D - BLDC 3 PASS / 42 gates. Protocol 1.1.0 replaces the two low-output Phase B
cases with higher-output designs; all other inputs, saved references and gates
are unchanged. Deep apex uses 12 mm magnet legs, wide angle 10 mm. Their
fresh native/FEMM means exceed 0.5 N m and their torque/Back-EMF gates PASS.

The baseline compiles retained macOS measurements at `45e0a5c` and the new
two-case qualification at `af56962`, identifying each row's candidate and source.
It is not a complete run of a single next-release commit. The original failures
and preview qualification record below remain archived. New geometry passing
does not establish a solver fix or broaden the previous qualification claim.
V1.3 now records that full selected matrix at `0b463b3`; subsequent release
candidates still require their own run before updating a qualification claim. V1.7 (macOS)
and v1.8 (Windows) are those runs for coilEM 0.3.0 at `1fac3a1`.

A source checkout runs cases A to D of the current protocol without FEMM on
macOS, Windows and Linux. These requests name Gmsh, which made the meshes of
the registered record. MagnetoMesh meshes them now, so the values can differ
slightly from that record:

```sh
python -m tools.run_benchmarks --phases A B C D --out-dir ../benchmark-output/my-run --pdf
```

An installed coilEM needs no checkout: `coilem benchmark` runs Benchmark 2.0, or
2.1 with `--suite 2.1`. It reports values and curves and gives no grade (see
[Run the benchmark yourself](#run-the-benchmark-yourself)).

Historical protocol 1.0.0 remains selectable with `--suite` and its matching
`--reference-bundle`. Changed physical inputs require new matched references;
changing only the candidate solver can reuse compatible frozen data.

### Pyleecan Prius software reference (#126)

The [versioned Prius report](benchmarks/pyleecan-prius-v1/README.md) documents the
exact pinned Pyleecan model in the normal Design/Solve workspace. Its tutorial
BEMF and loaded-torque cases retain separate temperature/speed conditions and
stable case IDs. It preserves the complete thirteen-angle upstream comparison,
including discrepancies, independently checked explicit winding extraction,
and mesh/angular controls. Software reproduction does not establish identity
with the original Yang paper or measured ORNL hardware. The legacy registered
ORNL A/B/C/D row below is unchanged and remains unsupported.

### ORNL Prius coverage deferred to v0.5.0

The planned item is ORNL Prius 2004: its HoleM50 rotor geometry is outside the
public flat-buried/V-shape IPM policy. Geometry helpers exist, but native
meshing/field solves and matched FEMM qualification are needed before enabling
public support. Numerical status remains UNSUPPORTED; no comparison was
performed. Hardware correlation #69/#82 is assigned to v0.5.0 and does not
block the 0.4.0 software-model release.

### Existing Honda Accord hardware comparison

The [real-winding comparison](hardware-validation/honda-accord-2005/real-winding-comparison/README.md)
retains its own pins: `738d951` for no-load/zero-position scans and `50fe405`
for 198 locked-rotor solves. It uses the blind N35 assumption and simplified
single-bar rotor; nothing was fitted and there is no hardware pass/fail.
Mean back-EMF error across 18 speeds is +0.6% (−2.6% to +5.4%); mean peak-torque
error across nine currents is −3.6% (−8.3% to +1.8%). Rotor approximation,
unknown magnet grade, assumed steel and angular/cogging sampling remain limits.
A fitted variant was planned but is not claimed as a completed measurement.
These historical data do not extend A/B/C/D qualification or substitute for a
final-candidate run.

## Run the benchmark yourself

Install the coilEM version you want to test.
[Benchmark 2.0](BENCHMARK_2.md) uses Magneto2D with
the release's pinned requests. The complete suite covers 29 motors and 124 cells.

```sh
coilem benchmark --list
coilem benchmark --smoke
coilem benchmark --quick
coilem benchmark --budget 10
coilem benchmark --motor spm_4p12s_simple
coilem benchmark --suite 2.0 --out benchmark-output
coilem benchmark --resume --out benchmark-output
```

The full run writes values and curves to `report/grid_results.json`, tables to
`report/grid_report.md` and plots to `report/grid_report.pdf`. For a comparison,
check the version, solver identity and request hashes. The output contains
Magneto2D measurements without reference results or a qualification verdict.
The default free-space check is 3 GB. Resume a stopped run with its original
installation and folder. Use a fresh folder when switching from an older suite.

## What the model leaves out

- It is 2D: end effects and skew are not modelled.
- Six-step drive is the ideal commanded current, without PWM, switching, ESC dynamics or thermal behavior.
- Electromagnetic solves use entered winding and magnet temperatures. Solve → Thermal estimates steady-state part temperatures from losses and cooling assumptions. When the run has them, AC winding loss heats the slots, rotor iron loss heats the rotor steel, and magnet eddy-current loss after the length correction heats the magnets. The thermal record lists the losses it is missing. See [Heat at one operating point](THERMAL_RATING.md#heat-at-one-operating-point).
- Losses omit the inverter and eddy currents in a solid steel rotor. [Magnet loss](ROTOR_IRON_LOSS.md#magnet-loss) comes only with the optional rotor iron loss. [AC winding loss](#ac-winding-loss) needs a wire and sinusoidal current, and leaves out the end turns.
- Each rotor position is meshed separately, so check mesh and angle settings
  before reading meaning into small torque-ripple or cogging differences.

## Qualification status

The earlier [registered parity reports](../benchmarks/qualification-70c5e3404c19/README.md)
cover 68 supported A–F cases and 468 passing gates on each platform, plus one
planned unsupported Prius fixture. The separate Prius software benchmark
passes all 10 checks across 17 jobs and 568 field reports on each platform.
All 47 A–D rows agree with the previous record on their platform within
the existing replay tolerances.

The platform records were measured again at `5e6fab2`, after V-shape rotors
gained a fine mesh patch at the magnet and pocket corners ([#317](https://github.com/coilemdev/coilem/pull/317)). The
[evidence](../benchmarks/qualification-5e6fab283d16/publication-projection.json)
covers the same 68 supported cases and 468 passing gates on each platform, and
the same Prius checks. Only the six V-shape cases moved; every other suite and
Prius value agrees with the previous record within the replay tolerances.
Windows was collected on a hosted runner. macOS was collected on a local Apple
silicon Mac (macOS 27.2) with the same workflow commands, because hosted macOS
runners were not available; the linked receipt records this.

The app compares its installed solver sources with the sources that record
measured. When they differ or cannot be checked, no result is called
Qualified: the public record does not describe that build. coilEM 0.5.9 and
every release since are such builds. From 0.7.0 a design the record covers then
carries no label, and the app, PDF and CSV link to the
[benchmarks](benchmarks/README.md) instead; 0.5.9 to 0.6.2 labelled it "Not
publicly qualified". That was a fact about the build, not a finding about the
design. A design or output with its own reason to be Experimental keeps that
label and its reason.

### MagnetoMesh

The `5e6fab2` record measured Gmsh meshes. A record covers only the mesher it
names, and one that names none measured Gmsh. MagnetoMesh now meshes every
design. A design is not Experimental for that reason; it carries no label.

There is no registered A–F record for MagnetoMesh yet. Two limits to know:

- Cogging torque below about 2% of the loaded torque, and torque ripple, can be
  set by the mesh. Use the Very fine mesh for them.
- MagnetoMesh makes more elements than Gmsh did on some motors. Those solves take
  longer and use more temporary disk space.

One-sector solves and the experimental shapes keep their own Experimental label.

### What the `5e6fab2` record covered

This table describes the record measured at `5e6fab2`. It applies to a build
whose solver sources match that record, which no release from 0.5.9 on does.
Phase resistance and copper loss are checked against hand calculations
instead, so their status does not depend on the build.

| Output | Inner-rotor SPM | Flat-buried IPM | V-shape IPM | Outrunner SPM |
| --- | --- | --- | --- | --- |
| Torque and back-EMF, sinusoidal current | Qualified | Qualified | Qualified | Qualified |
| Torque and back-EMF, six-step (BLDC) drive | Qualified | — | — | Experimental |
| Cogging torque | Qualified | Qualified | Experimental | Experimental |
| d/q flux linkage (λd, λq) | Qualified | Qualified | Experimental | Experimental |
| Inductances (Ld, Lq) and flux-linkage map | Experimental | Experimental | Experimental | Experimental |
| Magnet temperature (20–100 °C) | Qualified | Qualified | Experimental | Experimental |
| Phase resistance and copper loss | Qualified | Qualified | Qualified | Qualified |
| Stator iron loss | Experimental | Experimental | Experimental | Experimental |
| Rotor iron loss (opt-in) | Experimental | Experimental | — | Experimental |
| Efficiency | Experimental | Experimental | Experimental | Experimental |
| Torque–speed and efficiency maps | Experimental | Experimental | Experimental | Experimental |
| Thermal estimate and thermally limited torque | Experimental | Experimental | Experimental | Experimental |

AC winding loss, magnet loss, the reverse field in the magnets and the
efficiency at the running temperature came later and are experimental.

- **Qualified**: passed that record's benchmark on motors of that type against
  the frozen FEMM references, or, for phase resistance and copper loss with a
  wire chosen, hand calculations.
- **Experimental**: available, but not checked against a second solver or a
  measurement. The app, PDF and CSV label it.
- **—**: not available for that motor type.

Qualified covered the windings the benchmark measured: single-layer concentrated
windings (one or two layers on an outrunner), and two-layer distributed windings
on inner-rotor SPM for torque, back-EMF and cogging, where cogging needs the
very fine mesh. d/q flux linkage was qualified at current angles of 0–60°, and
V-shape IPM at V angles of 45° to 75°. Other windings were Experimental. Agreement with FEMM is agreement between two
solvers, not a hardware measurement.

The [protocol 1.6.0 comparison](../benchmarks/candidate-qualification-20261103/README.md)
and its review retain the historical 46-record basis. The current combined
registry retains the reviewed FEMM source identities and scope for each
component, including the separate refined cogging and hub cohorts.

The table below defines the application qualification scope. A combination
must have passing evidence and matching physics hashes, and meet the listed
conditions. Registered E/F parity does not extend this policy to arbitrary
cogging and outer-rotor requests. A V-shape design with a V angle outside the
measured 45° to 75° is experimental. Up to 0.7.0 every V-shape design was.

| Rotor | Winding | Excitation | Registered coverage | Outcome | Status |
| --- | --- | --- | --- | --- | --- |
| SPM | Single-layer concentrated | Sinusoidal | Phase A: 19 points, including the shoed example, temperature and d/q points | 19 PASS | Qualified |
| SPM | Single-layer concentrated | Ideal six-step 120-degree wye (BLDC) | Phase D: 4-pole, 8-pole and 14-pole 12-slot designs | 3 PASS; 42/42 gates | Qualified |
| SPM | Two-layer distributed, full pitch or 5/6 short pitch | Sinusoidal | Phase C: 8p/24s, 8p/48s, 8p/48s 5/6-chorded, 12p/36s | 4 PASS | Qualified |
| Flat-buried IPM | Single-layer concentrated | Sinusoidal | Phase B: 14 cases, including temperature and d/q points | 14 PASS | Qualified |
| V-shape IPM | Single-layer concentrated | Sinusoidal | Phase B: six fixtures | 6 PASS; fundamental-EMF error 0.3–1.6% with the corner mesh patch; cogging not mesh-converged | Qualified for torque and back-EMF |
| Multi-layer IPM (legacy ORNL Prius fixture) | - | - | Phase C | Rejected by public policy | Unsupported |

The application also accepts combinations that the benchmark did not measure.
They are experimental:

- SPM with distributed windings under ideal six-step excitation;
- SPM with single-layer distributed windings;
- two-layer concentrated windings (a coil on every tooth) on inner rotors;
- outer-rotor SPM with distributed windings or ideal six-step excitation;
- flat-buried or V-shape IPM with distributed windings;
- V-shape IPM with a V angle below 45° or above 75°; and
- Halbach, lessons and generic field mode, which are outside A/B/C/D.

Ideal six-step excitation is available for SPM only.

The application applies this table to every design. `backend/qualification.py`
classifies the topology, IPM rotor, winding type, layers and pitch, excitation
and steel, and returns the status with a one-sentence reason. Design health,
the Solve page and the Results page show it, and each saved run records it in
its provenance, PDF and CSV. A qualified combination using custom steel is
experimental, because qualification used the bundled M350-50A curve. The
pinned Pyleecan Prius and Prius Gen 4 designs, three entries under **Examples →
Benchmarks**, keep the steel of their published reference and were compared with
it. Their torque and back-EMF carry no label. The optional ORNL 2004 Prius entry
is a different model and stays experimental. A
Preview run notes that its coarse mesh was not part of qualification. Tests
check each reason against the registered A–D outcomes. A change to a winding,
current-angle, geometry, mesh, material or native-solver source needs new
measured evidence before the application can keep a qualified status.

Qualified means agreement with FEMM within the registered gates for the
measured A–D fixtures, under these conditions: native Gmsh meshes
at the normal density used by the Standard plan, weighted-stress torque, the
bundled M350-50A curve, the public magnet grades and angular grids matched to
the reference.
The sinusoidal gates are mean torque within 8% (0.01 N m absolute for
near-zero references) and Back-EMF fundamental and peak within 10%. The BLDC
fixtures pass fourteen gates each, covering torque parity, commanded currents,
commutation sequence, angular refinement and low-current power balance.

The bundled **Example SPM 8p/12s** design uses a qualified combination
(SPM with a single-layer concentrated winding, under sinusoidal or six-step
excitation). Its shoed sinusoidal configuration is now a registered protocol
1.6 fixture. Designs in a qualified
combination but outside the measured geometry range use the same solver path,
but their accuracy has not been measured individually. Check
mesh and angular convergence before relying on small differences.

Up to the `70c5e34` evidence, V-shape results on the Normal mesh read high.
The baseline's peak-EMF error was 9.0128% (14.7787% in the v0.4 report) and
its fundamental error 8.2864% (2.0563% in v0.4). Across all six V-shape cases,
mean fundamental error was 6.5029%, against unchanged retained reference data.

The [mesh-sensitivity study](VSHAPE_MESH_SENSITIVITY_285.md) traced this to
the magnet and pocket corners, and V-shape rotors now always get a fine mesh
patch there ([#317](https://github.com/coilemdev/coilem/pull/317)). Measured
at `5e6fab2` on Windows against the same reference data:

| V-shape fixture | Mean torque error, before → after | Fundamental-EMF error, before → after | Peak-EMF error, before → after |
| --- | --- | --- | --- |
| Baseline | 7.02% → 0.73% | 8.29% → 0.94% | 9.01% → 1.77% |
| Deep apex | 5.08% → 1.79% | 8.20% → 1.38% | 8.60% → 1.05% |
| Narrow angle | 4.40% → 0.70% | 4.71% → 0.63% | 4.79% → 1.99% |
| Pocket offset | 5.08% → 0.69% | 8.11% → 0.93% | 9.81% → 1.19% |
| Thin bridge | 2.58% → 0.58% | 1.11% → 0.30% | 0.61% → 1.58% |
| Wide angle | 6.59% → 0.99% | 8.61% → 1.57% | 9.63% → 1.55% |

Mean fundamental error across the six cases falls from 6.5029% to 0.9575%,
and mean torque error from 5.1273% to 0.9146%. macOS agrees with Windows to
within 0.05 percentage points on every entry.

From 0.8.0 the torque and Back-EMF of V-shape designs with V angles of 45° to 75°
are no longer experimental, when their winding, steel and full-motor solve are
also covered. Their other outputs stay experimental. The six fixtures are one 8-pole, 12-slot family.
Torque and Back-EMF converge with corner refinement, but cogging does not yet
([#321](https://github.com/coilemdev/coilem/issues/321)), and flat-buried
corners have not been checked the same way. Earlier failed fixtures and
diagnostic reports remain intact in their historical folders.

The [older Mac comparison](../benchmarks/windows-v050-20261102-88aae101/macos-comparison.txt)
preserves its original `5b7cad8` and `f6c9fbb` pins. The new A–F evidence
measures both platforms at `70c5e34`; the earlier results keep their original
scope. The guard still requires fresh evidence when the measured physics
sources change.

## 0.5.0 performance outputs

0.5.0 adds loaded d/q flux linkage, a flux-linkage map, the torque–speed
envelope, an efficiency map, copper and iron loss, efficiency at the operating
point, magnet temperature derating and phase resistance
([public issue 143](https://github.com/coilemdev/coilem/issues/143)). This
section is the claim boundary for each of them: what is qualified and by which
gate, what is experimental and why, and what is not modelled.

**Phase resistance and copper loss are qualified for a design with a wire.
Loaded λd and λq and the magnet temperature derating are qualified inside the
scope their protocol 1.6.0 gates measured, by the owner's decision of
November 3, 2026 ([owner decisions](../benchmarks/v0.5.0/owner-decisions.json)).
Every other output is experimental, including Ld and Lq.** Phase resistance
passes its hand-calculation gate; the d/q and temperature gates pass on Windows
and macOS at `88aae101` against the reviewed references. Each output shows
its status and the reason in the UI, the run PDF
and CSV, and the performance PDF and CSV. The reasons quoted below are the
strings the app prints, from `backend/models/performance.py`,
`backend/iron_loss.py`, `backend/loss_breakdown.py` and
`backend/drive_performance.py`. `frontend/src/public/outputStatus.ts` mirrors
the d/q, phase-resistance and magnet-temperature reasons, and
`tests/test_output_status.py` checks that they match.

[Protocol 1.6.0](../benchmarks/abcd-v1.6/README.md) registers the reference
gates for loaded λd/λq and magnet temperature, and the phase-resistance gate.
The FEMM records for the first two are now
[reviewed for registered parity](../benchmarks/reference-baselines/protocol16-reviewed-20261103/README.md);
the phase-resistance gate
needs no solve or reference and already passes. An output
becomes qualified only for the fixture combinations whose gates pass in the
freeze report, and only once the app's status for it changes. Passing a gate
does not qualify other topologies, currents or angles.

The app sets the qualified status only inside each scope below, when it stores
a run (`backend/solve_workspace.py`, from `backend/qualification.py`); the
solver records both outputs as experimental, so the measured physics sources
are unchanged. `tests/test_qualification.py` checks each scope boundary.

| Output | Status now | Gate that could qualify it | Gate result |
| --- | --- | --- | --- |
| Loaded λd and λq | Qualified in scope: a qualified inner-rotor single-layer concentrated SPM or flat-buried IPM design, sinusoidal current, γ 0°–60°; experimental elsewhere | Protocol 1.6.0 `lambda_d`, `lambda_q` and `reference_dq_torque`, 12 points on two fixtures | All 36 added gates PASS on Windows and macOS `88aae101` |
| Apparent Ld and Lq, saliency, characteristic current | Experimental | None; see below | — |
| Flux-linkage map | Experimental | None beyond the 12 d/q points | — |
| Torque–speed envelope | Experimental | None; hardware correlation deferred until after 0.5.0 | Deferred by the owner on October 30, 2026 |
| Efficiency map | Experimental | None; hardware correlation deferred until after 0.5.0 | Deferred by the owner on October 30, 2026 |
| Phase resistance, with a wire | Qualified | Protocol 1.6.0 `phase_resistance`, three hand-calculated cases | PASS, all three within 0.001% |
| Phase resistance, derived wire | Experimental | None: the wire is an estimate | — |
| Copper loss | Same as phase resistance | Follows phase resistance | — |
| Iron loss, M350-50A and M400-50A | Experimental | None planned for 0.5.0 | — |
| Efficiency at the operating point | Experimental | None; it uses the iron loss | — |
| Magnet temperature derating | Qualified in scope: a qualified inner-rotor SPM or flat-buried IPM design from 20 °C to 100 °C; experimental elsewhere | Protocol 1.6.0 temperature cases, four cases on two fixtures | All four cases PASS on Windows and macOS `88aae101` |

### Loaded d/q flux linkage, Ld and Lq

The loaded phase flux linkages and the applied currents are transformed with
the amplitude-invariant Park transform and averaged over the loaded positions.
The d-axis is placed from the no-load flux linkage, which also checks the
current angle independently. A run without a no-load sweep places it from the
commanded angle instead, and the record says so in `d_axis_source`. Apparent
Ld = (λd − λpm) / id and Lq = λq / iq are secant values at the solved point.

- **Qualified:** λd and λq for an inner-rotor design that is itself qualified, with a
  single-layer concentrated winding on an SPM or flat-buried IPM rotor, under
  sinusoidal current at γ from 0° to 60°. Protocol 1.6.0 compares λd and λq with FEMM at
  12 points: the 8p/12s concentrated SPM at 20 and 40 A peak and the FSAE flat
  IPM at 50 and 100 A peak (1× and 2× each fixture's baseline current), each at
  γ 0°, 30° and 60°.
  - `lambda_d` and `lambda_q` pass within 3% of the reference's |λdq|
    (YELLOW within 6%).
  - `reference_dq_torque` checks FEMM's own d/q torque against its solved
    torque, within 2% (YELLOW 5%).
  - The harness applies coilEM's transform to FEMM's raw waveforms, so the two
    cannot differ by convention.
  - All 36 gates pass on Windows and macOS at `88aae101`. The qualified status
    says that the benchmark measured up to 2× its fixtures' current.
  - The reason the app prints: "Passes the loaded d/q gates of benchmark
    protocol 1.6.0: the d- and q-axis flux linkage within 3% of the reference at
    12 operating points on two such designs, current angles 0 to 60 degrees, up
    to twice the benchmark's current."
- **Ld and Lq stay experimental even if the λd/λq gates pass.** The gate bounds
  λd and λq as a share of |λdq|. Ld depends on λd − λpm, and on an SPM Lq
  depends on a small λq, so a passing point can leave them tens of percent
  uncertain. At `spm_8p12s_concentrated__dq_I20_g30`, coilEM's λd is
  1.35 mWb below its γ 0° value and λq is 2.46 mWb, while the 3% band is
  0.52 mWb. The owner confirmed this boundary on November 3, 2026. Ld, Lq,
  the saliency and the characteristic current carry their own status in the d/q
  card and the run PDF and CSV: "The d/q gates bound each flux linkage within 3%
  of its magnitude, which can leave the apparent Ld and Lq, and the saliency and
  characteristic current from them, tens of percent uncertain."
- **Experimental elsewhere because:** "Outside the loaded d/q gates of benchmark
  protocol 1.6.0, which cover qualified inner-rotor SPM and flat-buried IPM designs with a
  single-layer concentrated winding under sinusoidal current, at current angles
  from 0 to 60 degrees."
- **Consistency check, not a reference:** Torque–λdq agreement compares the
  solved torque with 1.5·P·(λd·iq − λq·id) from the same solve. In every loaded
  benchmark case at `5b7cad8` it reads 99.86–100.29%. It catches a bookkeeping
  error; it cannot show that both sides are right.
- **Not modelled:** incremental (differential) inductances. Only position
  averages are reported, not λd and λq at each rotor position. An open-circuit
  run has no current angle, inductance or torque check.

### Flux-linkage map

The map solves the design over a grid of current magnitude |I| and angle γ
from 0° to 90°: 5 currents × 7 angles on Preview, 7 × 10 on Standard. Each
point is an ordinary loaded solve over half an electrical cycle. Half-wave
symmetry completes the cycle for iron loss, and only the zero-current point
runs the no-load sweep. Each point stores torque, λd, λq and iron loss at the
design's rated speed.

- **Qualified:** nothing. The map's points use the same solve as the 12 gated
  d/q points, but the gate covers only those points. Map points above 2× the
  fixture current, at γ beyond 60°, or for other designs are not covered.
- **Development check, not a gate:** half-cycle points agree with full-cycle
  sweeps within 0.01% on torque and λd/λq and within 0.2% on iron loss
  (4p/12s and 8p/12s concentrated SPM).
- **Experimental because:** "The d/q gates cover 12 operating points, not a
  map's full range of currents and angles, and do not bound the inductances."
- **Cache identity:** stored points and assembled maps are keyed by the design,
  map preset, installed physics-source hashes (including the solver's stamped
  Rust identity in wheels), map-processing source hashes and the configured
  steel's loss coefficients. An explicitly overridden solver is keyed by its
  executable bytes. Missing physics/build identities refuse map caching rather
  than reusing unverified values. A computation change makes older directories
  unreachable; they are not deleted. Pre-identity maps are recomputed once.
  Imported steels embed their B-H curve, thickness and provenance in the hashed
  `materials.custom_steels` config. They do not accept user loss coefficients:
  steels outside `LOSS_GRADES` have unavailable iron loss (`iron_loss: null` in
  the computation identity). The pinned Prius custom steel is in `LOSS_GRADES`,
  so its M400-50A coefficients are hashed explicitly. Hashing whole processing
  files deliberately invalidates cached maps even after cosmetic source edits.
- **Not modelled:** values between grid points are interpolated, not solved.
  The map has one magnet temperature, and its largest current bounds every
  curve derived from it.

### Torque–speed envelope: MTPA, field weakening and MTPV

The envelope is interpolated from the map. The voltage limit uses the loaded
λd and λq with the phase resistance, against a peak phase voltage of
m · V_dc / 2, with m at most 2/√3, the linear limit of space-vector
modulation. Each sample is labelled MTPA, field weakening or MTPV. MTPV appears
only when a smaller current gives more torque than the current-limit circle.

- **Qualified:** nothing. Issue 143 plans a comparison with the ORNL Prius and
  Honda Accord torque–speed test data, as hardware correlation and not
  qualification. The owner deferred it until after 0.5.0 on October 30, 2026.
- **Development checks, not gates:** against an analytic SPM with resistance,
  the curve is within 1% and the base speed matches the closed form. An
  analytic IPM reaches its MTPA torque within 0.5%.
- **Experimental because:** "Not yet compared with measured torque-speed data.
  Interpolated from the flux-linkage map with sinusoidal current; inverter
  drops and dead time are ignored." A current limit above the map's largest
  current is clamped to it, and the reason says so.
- **Not modelled:** inverter voltage drops, dead time, PWM current ripple and
  overmodulation. Current is sinusoidal and steady state. The continuous curve
  is the current limit the user enters, not a thermal rating.

### Efficiency map

The map uses MTPA control by default: the smallest current for each torque
within the voltage limit. Least-loss control, the current with the least
copper plus iron loss, is the option. Copper loss is at the winding
temperature. Iron loss is scaled from the map's reference speed, hysteresis
with frequency and eddy current with its square. The torque axis is
electromagnetic torque.

- **Qualified:** nothing. As for the envelope, a hardware correlation is
  planned, not a qualification. Issue 143 keeps iron loss and the efficiency
  map experimental unless a reference is recorded.
- **Experimental because:** "Not yet compared with measured efficiency data."
  The reason then names the control and how the losses were computed.
- **Not modelled:** the losses listed under
  [What the losses leave out](#what-the-losses-leave-out), at every point of
  the map.

### Phase resistance and copper loss

Phase resistance comes from the wire, the turns and the mean turn length. The
mean turn is two stack lengths plus two half-circle end turns, with IEC 60028
copper or IEC 60889 aluminium data; see
[Materials](../MATERIALS.md#winding-conductors). Copper loss is
3 · I_rms² · R at the winding temperature, split into the stack and end-turn
parts.

- **Qualified, for a design with a wire:** the `phase_resistance` gate of
  protocol 1.6.0 compares coilEM's phase resistance with independent hand
  calculations ([PHASE-RESISTANCE.md](../benchmarks/abcd-v1.6/PHASE-RESISTANCE.md)).
  - The cases ([`phase_resistance_gate.json`](../benchmarks/abcd-v1.6/phase_resistance_gate.json))
    are the 8p/12s concentrated SPM in copper at 80 °C, and the 8p/24s
    distributed SPM in copper and in aluminium at 120 °C. Each declares a wire
    with several strands in hand and a straight end-turn extension.
  - It passes within 1% (YELLOW within 3%). All three cases PASS, within
    0.001%.
  - The resistance is closed-form, so the gate needs no solve and no
    reference bundle. `tests/test_phase_resistance_gate.py` runs it with every
    test run.
  - The pinned Pyleecan Prius uses its published conductor, the same
    calculation with a specified wire, so it is qualified too.
- **Qualified because:** "Passes the phase-resistance gate of benchmark
  protocol 1.6.0: within 1% of independent hand calculations (half-circle end
  turns, IEC conductor data) for a concentrated and a distributed winding. Not
  compared with a measured winding." Copper loss carries the same status and
  reason.
- **Experimental, for a derived wire:** "No wire is set, so the wire is sized
  to fill the slot to its limit: an estimate, not the resistance of a real
  winding. Set the wire for a resistance the phase-resistance gate covers."
- **Experimental, for a record stored before the gate:** "Recorded without a
  status, before the phase-resistance gate; solve the design again to see
  whether the gate covers it."
- **What the gate does not show:** that the half-circle model matches a real
  winding. It checks the calculation, not the end-winding shape. Two
  development checks against other sources, not gates:
  - The 2005 Honda Accord's published winding gives 9.80 mOhm at 21 °C,
    against 9.7 mOhm measured (+1.0%; ORNL/TM-2006/535, Table 2.3).
  - For the Pyleecan Prius, coilEM reproduces Pyleecan's own 35.95 mOhm when
    its end-turn arcs are removed.
- **Not modelled:**
  - AC loss: copper loss is DC I²R. [AC winding loss](#ac-winding-loss) is a separate part of the loss table.
  - The winding temperature is an input. Only the efficiency at the running
    temperature works it out from the losses.
  - End turns are half circles, not the real end-winding shape.
  - Lead and coil-to-coil connection lengths.

### AC winding loss

Alternating current and the alternating slot field add loss to the DC copper
loss: skin effect and proximity effect. coilEM works both out from the slot
field that the solve already saves, so it needs no extra solves. The result is
experimental: it has not been checked against a whole or measured motor. The
tests compare the formulas for one wire with an independent numerical solution
and with the textbook limits for thin wire.

- **When it is given:** a wire is set, the current is sinusoidal, and the loaded
  sweep covers one electrical cycle or half of one in equal steps. Otherwise the
  result says what is missing and gives no number.
- **Method:** the exact solution for a round wire in a uniform alternating
  field, summed over the harmonics of the slot field.
- **Layout it assumes:** strands spread evenly over the slot, each with the same
  share of the current.
- **Harmonics used:** the highest ones are left out while they hold at most 1%
  of the proximity loss together, because they are partly numerical noise.
- **Strand limit:** 1.5 skin depths at the highest harmonic used. Thicker
  strands get no number. The run keeps its efficiency, says that this loss is
  left out and that the efficiency reads too high, and calls the sum of the
  losses **Known loss subtotal**.
- **In the efficiency map:** each map point keeps its slot field, and the loss
  is worked out from it at every speed. Where the strand is too thick, at high
  speed, the map leaves the loss out, says from which speed, and its efficiency
  there reads too high. Maps saved before 0.8.0 have no slot field.
- **Not included:** AC loss in the end turns, and current that circulates
  between parallel strands or paths. With parallel strands the real loss can be
  higher, and the result says so.
- **Where it is counted:** with the copper loss, on the supply side. The part
  that the magnets' field drives would in truth brake the rotor. The total loss
  is the same, but shaft torque leaves out that small drag.
- **Rotor positions:** with few positions per cycle the loss reads low, because
  the higher harmonics of the slot field are missing. Use 48 or more. A
  Standard map has 48 and a Preview map 24, so a Preview map reads low.

### Iron loss

Stator iron loss uses the grade-limit model in
[Materials](../MATERIALS.md#core-loss). It is available for the bundled
M350-50A, and for M400-50A in the pinned Pyleecan Prius, whose imported B-H
curve is that grade. Other steels show iron loss as unavailable. The estimate
needs a nonzero speed and a loaded sweep over one electrical cycle, or half of
one, in equal steps.

- **Qualified:** nothing, and no reference is planned for 0.5.0.
- **Evidence, not a motor check:** against the M400-50A loss table in
  Pyleecan's material library, the M400-50A model is within a mean of ±8% from
  50 Hz to 1 kHz above 0.5 T. Its worst point is near 22%, and it reads about
  24% high at 2.5 kHz. The M350-50A model meets the grade's guaranteed maxima,
  so it reads high against typical sheet at 50 Hz.
- **Experimental because:** "Estimated from the M350-50A grade limits and the
  lamination eddy-current term; not checked against a measured motor." The
  Prius's reason names M400-50A.
- **Range:** results report the share of the loss from harmonics above 1 kHz
  and from flux densities above 1.5 T, outside what the grade limits cover. In
  the Prius loaded case 67% of the iron loss is above 1.5 T, so treat that
  value as an order of magnitude.
- **Not modelled by the stator estimate:** rotor iron loss, excess loss as a
  separate term, and the extra loss from cutting and pressing.

### Rotor iron loss in 0.5.9

An explicit opt-in adds experimental full-motor rotor hysteresis and classical
lamination eddy loss for supported inner SPM, flat-IPM and outer-rotor SPM
sinusoidal requests using M350-50A. It defaults off and adds the poses of one repeating part of a turn, at 384 a turn, plus a fresh closure solve.
Requested completed rotor loss is included exactly once in totals and maps;
an unavailable requested term withholds efficiency instead of implying zero.

Rotor loss and efficiency remain experimental. Sector rotor loss is unavailable. See [Rotor iron loss](ROTOR_IRON_LOSS.md) for supported requests, sampling and material limits.
[Benchmark Phase G](../benchmarks/g-v2.0/README.md) checks stator iron loss and copper loss against FEMM on four motors, and rotor iron loss on its own convergence checks; rotor iron loss has no second solver behind it yet.

### Efficiency at the operating point

Efficiency = P_shaft / P_in, with P_shaft = T_em · ω − P_iron − P_mech and P_in
= T_em · ω + P_copper. P_iron includes rotor iron and magnet loss, and P_copper
includes AC winding loss, when the run has them.

- **Qualified:** nothing. It depends on the experimental iron loss.
- **Experimental because:** it uses the experimental iron loss. The app also
  names the other losses that it used.
- **Unavailable:** at zero speed, for zero or negative torque, when there is no
  iron loss (another steel, or a sweep that is not a full or half cycle in
  equal steps), and when the losses exceed the electromagnetic power. The run
  says which.
- **Not modelled:** the losses listed below.

### Magnet temperature derating

Br is scaled linearly from 20 °C by the grade's reversible coefficient, from
the Arnold grade table in [Materials](../MATERIALS.md#magnet-temperature). HcJ
is derated and recorded, but the solve's straight recoil line does not use it.
Above a grade's maximum operating temperature the run carries a warning. A
temperature is refused for magnets without cited coefficients.

- **Qualified:** the derating for an inner-rotor SPM or flat-buried IPM design that is
  itself qualified, from the catalogue's 20 °C to 100 °C. Protocol 1.6.0 adds the 8p/12s concentrated SPM
  and the FSAE flat IPM with N42 magnets at 60 °C and 100 °C (Br 1.25188 T and
  1.18876 T). They carry the usual A/B gates: mean torque within 8% (YELLOW
  15%), and Back-EMF fundamental and peak within 10% (YELLOW 15%).
  All four cases PASS on Windows and macOS at `88aae101`.
  - FEMM models the same derated Br. The gate therefore checks the solve at a
    derated Br, not the coefficient. The coefficient is the catalogue's, and no
    reference measures it.
- **The reason the app prints:** "Br and HcJ derated linearly with the grade's
  cited reversible coefficients; passes the temperature gates of benchmark
  protocol 1.6.0 (back EMF and torque at the derated Br, N42 at 60 and 100 deg C
  on two qualified designs). The coefficients are catalogue values, and
  irreversible demagnetisation is not modelled."
- **Experimental elsewhere because:** "Br and HcJ derated linearly with the
  grade's cited reversible coefficients; the temperature gates of benchmark
  protocol 1.6.0 cover qualified inner-rotor SPM and flat-buried IPM designs from
  20 to 100 deg C only."
- **Not modelled:** irreversible demagnetisation (a run reports the reverse
  field in its magnets, without a limit), temperature dependence beyond the
  linear coefficient, a temperature that varies within a magnet, and magnet
  heating. The steel and winding temperatures are set separately. Only the
  efficiency at the running temperature works out the magnet and winding
  temperatures.

### What the losses leave out

Every efficiency leaves out:

- inverter loss, from switching and conduction;
- eddy currents in a solid steel rotor.

These losses count only when a run has them:

- rotor iron loss and [magnet loss](ROTOR_IRON_LOSS.md#magnet-loss), when you
  turn on rotor iron loss;
- [AC winding loss](#ac-winding-loss), at the operating point, in the
  efficiency map and in the thermal torque curve;
- mechanical loss, when you enter it under Operating point. The default is
  a constant number of watts. To scale it, set the reference speed and the
  share of air drag there. The bearing part grows with speed and air drag
  with speed cubed. At half speed a measured 8 W with 25% air drag becomes
  3 W of bearing loss plus 0.25 W of air drag. The operating point, efficiency
  map and thermal torque curve use this same rule.

The Losses card names what a run leaves out. No efficiency here is a measured
one.

## Cogging torque

Cogging torque came with 0.5.1 ([public issue
185](https://github.com/coilemdev/coilem/issues/185)). From 0.5.7 it is
qualified inside the Phase E scope below and experimental elsewhere.

- **What is solved.** With **Cogging torque** on, the backend solves one
  cogging period, 180·gcd(S, P)/S electrical degrees (360/LCM(S, P)
  mechanical), with no current. The preset sets the positions per period:
  12 for Preview, 24 for Standard and High accuracy's 48, plus the repeated
  end. The sweep uses per-position meshes with slot-pitch reuse, without a
  sliding band; angles the Back-EMF grid shares are solved once. A derated
  magnet temperature applies to the cogging sweep too.
- **Torque method.** Weighted stress tensor (WST), whatever the loaded sweep
  uses. The [convergence study](COGGING_CONVERGENCE.md) chose it: on the 8p/12s
  example its peak-to-peak does not move between 12 and 96 positions per
  period, and its mean and end mismatch stay under 0.5% of the peak-to-peak.
  Contour MST and Arkkio carry remesh noise of 15–25% of the peak-to-peak,
  and the area MST series reads about 1/60 of the others. Normal and fine
  meshes agree within 0.7%; Preview's coarse mesh reads about 13% high, and
  without corner refinement the noise rises to 10% of the peak-to-peak, so the
  Solve page warns when it is off.
- **What is reported.** The waveform in electrical and mechanical degrees,
  peak-to-peak, peak, the harmonics per mechanical revolution with the
  fundamental at LCM(S, P), the peak-to-peak as a share of the loaded mean
  torque, the method, and two noise measures: the mean over the period and
  the mismatch between its two ends, which an exact solve makes zero. Results,
  the run PDF and the CSV carry the same record (`backend/cogging.py`), and a
  0 A run's "Cogging torque p-p" is the sweep's own when it has one.
  End mismatch is unavailable when the endpoints share a mesh or solution,
  the closing endpoint is missing, or cached reports do not record endpoint
  independence. A zero copied by reuse cannot measure remesh noise.
- **Status in the app.** Cogging torque is Qualified for a qualified
  inner-rotor SPM or flat-buried IPM design, with very-fine mesh required for distributed windings,
  matching the scope the 12 Phase E cases of protocol 1.10.0 measured. It is
  Experimental otherwise, including distributed normal/fine requests, V-shape rotors
  and outer rotors, which Phase E does not cover. Both reasons say that the sweep uses
  per-position meshes with slot-pitch reuse, without a sliding band, so mesh noise sets a floor
  under small cogging values. `backend/qualification.py` decides,
  `frontend/src/public/outputStatus.ts` mirrors the wording and
  `tests/test_output_status.py` checks the two match.
- **Benchmark scope.** [Protocol 1.10.0](../benchmarks/af-v1.10/README.md)
  registers 12 SPM, flat-buried IPM and distributed-winding cases against
  reviewed FEMM 4.2 waveforms. The gates cover peak-to-peak and the first
  cogging harmonic with the original case floors. Three distributed cases
  use the registered very-fine native requests. This software comparison
  does not promote arbitrary application cogging requests.
- **Not modelled.** Skew, end effects and other 3D effects, manufacturing
  tolerances (magnet and slot variation, eccentricity), and the load-dependent
  part of torque ripple: cogging is the zero-current torque only.

## Outer-rotor motors

Outer-rotor (outrunner) SPM motors are new in 0.5.5
([OUTRUNNER.md](OUTRUNNER.md)). From 0.5.7 an outer-rotor SPM design is
**Qualified inside what Phase F measured**: concentrated windings with one or
two layers under sinusoidal current. Distributed windings and ideal six-step
drive on an outer rotor were not measured and stay Experimental.

- **What has been checked.** The LRK 12-slot / 14-pole motor, which coilEM
  carried up to 0.7.0, against its published solution: all 11 torque points pass Phase A's mean-torque rule
  (9 of 11 under the stricter max(2%, 0.05 mN·m) rule used before November 9,
  2026), the source point is −0.39% and the back-EMF fundamental −0.62%. On two hobby designs, the mean torque
  agrees with 1.5·p·λ·I within 0.3%, and the mesh study moves it less than
  0.05%. [OUTRUNNER.md](OUTRUNNER.md#validation) has the detail.
- **The reasons the app prints** (`backend/qualification.py`): "Outer-rotor
  SPM, concentrated winding, sinusoidal current: all 10 benchmark cases pass.",
  or that distributed windings or ideal six-step excitation on an outer rotor
  were not measured by the benchmark. The bundled SPM outrunner 14p/12s
  example runs ideal six-step, so the Examples menu still tags it
  Experimental.
- **Benchmark scope.** [Protocol 1.10.0](../benchmarks/af-v1.10/README.md)
  registers 10 outer-rotor SPM cases over five motors, from an 18 mm micro
  drone motor to a 100 mm hub-motor class, using Phase A's unchanged gates
  and explicitly reviewed original and hub FEMM 4.2 source cohorts.
  These torque and Back-EMF checks do not extend the protocol 1.6.0 d/q
  flux-linkage or magnet-temperature gates; both outputs remain Experimental
  for outer rotors.
  The SPM outrunner
  14p/12s example shares its frame with Phase F's 2806-class drone motor, but
  has no tooth shoes and runs ideal six-step, which Phase F does not measure.
- **Not modelled.** IPM outer rotors, and end effects such as an outrunner's
  bell and magnet overhang.

## Benchmark report v1.1

The completed v1.1 report measures public Coilem commit
`bad71d9cbcb10bf2daa293c5577f9d9e26778a12` with public native defaults against
fresh, matched FEMM references from the separately pinned reference commit
`8b95decda27d475ddbb75e99d92744ebc8e53b28`. The [HTML report](../benchmarks/main-20261009-bad71d9/coilem_benchmark_report.html),
[numerical summary](../benchmarks/main-20261009-bad71d9/benchmark_summary.json),
and [evidence package](../benchmarks/main-20261009-bad71d9/README.md) retain
the exact fixtures, gates, runtime identities and reference provenance.

| Phase | Coverage | Recorded outcomes |
| --- | --- | --- |
| A - SPM | Ten sinusoidal operating points | 10 PASS |
| B - IPM | Twelve flat and V-shaped fixtures | 10 PASS, 2 FAIL |
| C - Distributed Winding | Four accepted fixtures and the rejected Prius fixture | 4 PASS, 1 UNSUPPORTED |
| D - BLDC | Three SPM fixtures; four stages and fourteen gates per fixture | 3 PASS; 42/42 gates |

Phase D covers ideal six-step 120-degree wye BLDC; thermal analysis is outside
A/B/C/D. See [Numerical evidence](NUMERICAL_EVIDENCE.md#public-main-snapshot-benchmark-report-v11)
for the measured values and interpretation limits.

### Rerun on public main `45e0a5c`

The [rerun evidence package](../benchmarks/main-20261010-45e0a5c-rerun/README.md)
publishes this run's per-fixture results, gates, native inputs and runtime
identity, including the source and Magneto2D binary hashes. The v1.1 package
is unchanged.

On 2026-10-10 the same harness and protocol (1.0.0) measured public main
`45e0a5c7662ade04a4be5519b7e5bac771a6122f` on macOS 15.7.3 arm64 (Python
3.12.13, Gmsh 4.15.2) against the retained v1.1 FEMM references. It
reproduced every v1.1 verdict:

| Phase | v1.1 at `bad71d9` | Rerun at `45e0a5c` |
| --- | --- | --- |
| A - SPM | 10 PASS | 10 PASS |
| B - IPM | 10 PASS, 2 FAIL | 10 PASS, 2 FAIL (same fixtures) |
| C - Distributed Winding | 4 PASS, 1 UNSUPPORTED | 4 PASS, 1 UNSUPPORTED |
| D - BLDC | 3 PASS; 42/42 gates | 3 PASS; 42/42 gates |

Across passing A/B/C fixtures, the gated torque and Back-EMF differences
moved by at most 0.17 percentage points. The failing V-shape metrics moved by
at most 0.9 points: wide-angle mean torque went from 12.41% to 13.28% (still
YELLOW), and its Back-EMF peak from 25.16% to 25.78%. This is new native
evidence against retained references, not a regenerated FEMM baseline; the
command above reproduces it.

To measure a new checkout against the saved, audited FEMM data after the
documented Python and Rust setup:

```sh
python -m tools.run_benchmarks --phases A B C D --out-dir ../benchmark-output/my-run --pdf
```

The [versioned benchmark protocol](../benchmarks/abcd-v1/README.md) documents
resuming, reference integrity checks, native-only runs and macOS execution.
The command runs the current public native solver without a FEMM installation
or reference adapter. A changed fixture, material contract or protocol requires
new matched reference evidence. New native results against retained references
are identified separately from the original fresh-reference benchmark. Rerun
the suite on the commit you tag, and keep the qualification claim only if the
recorded verdicts do not regress.

## Candidate identity

`snapshot-manifest.json` records the original source export, the listed public
patches, and the current SHA-256 and byte count of each distributed file. Each
patch entry identifies its public base commit and the file hash before that
patch; Git history records the corresponding changes. The public repository has its own commit history; private source history
is not transferred. A release must pin the public commit as well as this
manifest. Source archives and their checksums must be generated from that
same public commit.

Exporting source without its development history does not anonymize the public
repository's own commits. Before publication, review its author and committer
metadata, historical file contents, tags, release assets, and issue attachments
for unintended personal information or secrets. A clean current snapshot does
not prove that this earlier material is clean.

## Automated checks

The public CI workflow checks the snapshot manifest, publication contents,
Python dependencies, lint and exported tests, the locked native solver build,
real native-mesh sinusoidal and six-step smoke solves, frontend contracts and
production build, and native Rust tests. Dependency audits cover the Python,
JavaScript and Rust locks. A separate Chromium job exercises real sine and six-step runs, save/reopen, report downloads, comparison, history and cancellation against an isolated local workspace.

An ordinary pull request runs the Python tests on Linux and Windows with Python
3.11, and a shorter browser rehearsal. macOS, Python 3.15 and the Standard runs
follow every night and before a release. See [CI](CI.md).

These are build and behavior checks. The smoke tool uses a coarse, reduced
grid; its result is not a Standard-tier accuracy benchmark. Automated checks
on hosted runners do not constitute a supported operating-system matrix or a
complete interactive release walkthrough.

To run the browser rehearsal after the documented Python/native setup:

```sh
cd frontend
npm ci
npx playwright install chromium
npm run test:browser
```

Activate the backend virtual environment first, or set `COILEM_TEST_PYTHON` to
its Python executable. On Linux, install browser system dependencies with `npx
playwright install --with-deps chromium`, as CI does. The suite starts its own
loopback servers on free ports (set `COILEM_TEST_UI_PORT` and
`COILEM_TEST_API_PORT` to choose them), writes disposable results below
`frontend/test-results`, and writes its HTML report below
`frontend/playwright-report`. The automated rehearsal covers part of the
walkthrough below; it does not replace numerical reference comparisons or manual
recovery checks.

`verify_snapshot.py --publication` is a content check. It verifies the manifest
and the publication rules encoded in the tool; it does not inspect Git history,
validate the completeness of `public_patches`, enable private vulnerability
reporting, perform numerical qualification, or
grant release signoff. Those checks require separate evidence.

## Release checks

Every numerical candidate lane must request `weighted_stress` and record
`solve_metadata.torque_method = weighted_stress`. Missing extractor provenance
or a fallback method fails qualification even if numerical deltas pass. The
report shows the requested and actual methods separately.

The earlier preregistered six-case comparison in
`benchmarks/m350-launch/benchmark_spec.json` was not completed; v1.1 replaces
it as the qualification record. v1.1 measured four of its six operating points
with the same geometry, current and steel against fresh FEMM references, all
PASS, on a 7.5° grid rather than the preregistered 3.75° grid. The 8p/12s
no-load and 1.5× saturation points, and the preregistered airgap, THD and
harmonic gates, were not measured. See [Numerical evidence](NUMERICAL_EVIDENCE.md#superseded-sinusoidal-rows)
for the row-by-row mapping.

The release record must distinguish earlier source benchmarks from results
collected from public commits. Source results cannot silently be relabelled as
public-candidate evidence. The automated browser rehearsal runs in [CI](CI.md).

Before tagging a release, record the interactive walkthrough on the tagged
commit. It covers startup in both orders, Standard sine and six-step runs,
phase currents and commutation sectors, phase/line Back-EMF, THD/harmonics,
field playback, saved-run comparison, project save/reopen, PDF/CSV/replay
downloads, cancellation, backend reconnection, and storage-limit recovery.
Record the exact OS, architecture, Python/Node/Rust versions, public
commit, commands, and accepted limitations.

## Claim boundaries

- Qualification is agreement with FEMM, a reference 2D finite-element solver,
  on the measured fixtures. It is not a hardware measurement and does not
  establish arbitrary-motor accuracy.
- v1.1 does not gate cogging torque, THD, airgap field harmonics, spatial mesh
  convergence, losses or efficiency. Fine BLDC stages refine angular sampling
  on the same spatial mesh. Cogging torque is reported as experimental; see
  [Cogging torque](#cogging-torque).
- Phase resistance and copper loss are qualified for a design with a wire,
  by the hand-calculation gate. The other 0.5.0 performance outputs (d/q flux
  linkage and inductances, the flux-linkage map, torque–speed and efficiency
  maps, iron loss, efficiency and magnet temperature) are experimental unless
  [their own section](#050-performance-outputs) records a passing gate.
  [What the losses leave out](#what-the-losses-leave-out) lists the losses that
  no efficiency has, and those that a run has only when you ask for them.
- V-shape IPM passes all six fixtures. Its torque and back-EMF are no longer
  experimental; its cogging, d/q and magnet-temperature results are. The Prius
  fixture is unsupported. Failed, yellow and unsupported outcomes must remain
  visible.
- PWM and dynamic ESC behavior, IPM BLDC, outer-rotor IPM, native desktop
  installers, and broad operating-system certification are outside this preview.
  Thermal estimates are experimental.
- No engineering certification, supplier-specific loss prediction, or
  thermal/safety suitability is claimed.

See [Release notes](../RELEASE_NOTES.md), [Materials](../MATERIALS.md), and
[Getting started](GETTING_STARTED.md). Report reproducible defects through
[Support](../SUPPORT.md), and vulnerabilities through [Security](../SECURITY.md).


## Development candidates and release qualification

A development build whose installed physics differ from the measured platform
record reports affected combinations as **experimental**. Passing unit tests,
historical report replay, or a dependency audit does not promote that build.
Missing source or solver identity also fails closed. Existing immutable saved
runs retain the qualification that was recorded when they were collected.

Historical platform records are rebuilt with their original source registry
using `tools.build_benchmark_record --historical-record`; no measured hash,
number, or tolerance is rewritten to match a development checkout.

For 0.5.9, the release owner reviews private Windows and macOS qualification
for the registered A–F protocol 1.10.0 and Prius runs before tagging the exact
final commit. The public workflow checks the tag and the commit recorded in
each wheel. The public A–F records retain their original measured commit.
See the [release procedure](RELEASING.md#publishing-a-release).
