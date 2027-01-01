# Numerical evidence for the developer preview

Use the [benchmark index](../benchmarks/README.md) to distinguish the latest full
run, the current default selection and archived runs. The [IPM diagnosis](IPM_BENCHMARK_DIAGNOSIS.md)
links the fixture decision to the open nonlinear-convergence and reporting issues.

## Windows full benchmark report v1.3

The [report v1.3](../benchmarks/main-20261012-0b463b3-rerun/benchmark_report.md),
[HTML plots](../benchmarks/main-20261012-0b463b3-rerun/coilem_benchmark_report.html)
and [JSON evidence](../benchmarks/main-20261012-0b463b3-rerun/benchmark_summary.json)
record a fresh, complete native Windows run at
`0b463b31fc3479360ffaa3668731e3792c034639`: **29 PASS, one planned unsupported
Prius fixture; 42/42 BLDC gates**. It uses the same protocol 1.1.0 inputs and
data-only FEMM reference bundle as v1.2. No FEMM solve or reference regeneration
was performed, and all v1.2 verdicts are retained.

This is the numerical record before the performance changes in PRs #32 (airgap
radius indexing), #33 (post-solve pipeline) and #34 (wall-clock timing). It also
predates the later main responsiveness changes in PRs #29, #30 and #31.
[Per-stage differences from v1.2](../benchmarks/main-20261012-0b463b3-rerun/comparison-to-v1.2.json)
retain mean torque, Back-EMF and waveform comparisons. Runtime/source and input
hashes bind the measurements to the recorded candidate; publishing on a newer
branch does not mean its changes were measured.

[Elapsed job timings](../benchmarks/main-20261012-0b463b3-rerun/execution-timings.json)
use actual start/completion timestamps. They include changing concurrent machine
load, including another full benchmark and an older refined-IPM sweep. Aggregate
solver timings are not benchmark wall time. This headless run does not measure
browser mesh zoom/pan or field-playback responsiveness, and a later speed comparison
requires comparable machine load and settings.

The selected V-shape fixtures passing does not resolve the archived low-output
failures or establish broad V-shape accuracy, spatial convergence, thermal or
hardware accuracy. The application qualification policy remains unchanged.

## Next-release benchmark baseline v1.2

The [report v1.2](../benchmarks/release-baseline-20261011-v1.2/benchmark_report.md),
[HTML plots](../benchmarks/release-baseline-20261011-v1.2/coilem_benchmark_report.html)
and [JSON evidence](../benchmarks/release-baseline-20261011-v1.2/benchmark_summary.json)
use the default protocol 1.1.0 matrix: **29 PASS, one planned coverage item (numerical state UNSUPPORTED)**.
A - SPM: 10 PASS; B - IPM: 12 PASS; C - Distributed Winding: 4 PASS and one
planned coverage (not yet supported); D - BLDC: 3 PASS, 42/42 gates. All numerical gates are unchanged.

This is a compiled baseline for the next release. It retains unchanged native
measurements from the October 10 macOS rerun at
`45e0a5c7662ade04a4be5519b7e5bac771a6122f` and uses two new October 11 designs
measured at `af56962e690ade4816e48f562e380249aac7542e`. Every row binds its actual
candidate, fixture and source evidence. It does not claim a full sweep of the
current or future release commit. Unchanged cases reuse saved FEMM data; the new
designs have fresh matched references from `8b95decda27d475ddbb75e99d92744ebc8e53b28`.

| Replacement | Magnet leg length | Native / FEMM mean (N m) | Torque gap | BEMF H1 / peak gap | Outcome |
| --- | --- | ---: | ---: | ---: | --- |
| Deep apex | 9 -> 12 mm | 0.625690 / 0.582518 | 7.41% | 3.35% / 3.95% | PASS |
| Wide angle | 9 -> 10 mm | 0.789964 / 0.737758 | 7.08% | 3.49% / 3.95% | PASS |

Both measured means exceed 0.5 N m. Only magnet leg length changes: the deep
60-degree V / 17 mm apex and wide 75-degree V / 13.5 mm apex, current, winding,
stack, materials and public numerical defaults are retained. Normal spatial
meshes, 13 loaded points over 0-90 degrees and 48 Back-EMF points are used.
[Qualification evidence and openable designs](../benchmarks/ipm-high-output-20261011-af56962/README.md)
retain before/after source, binary, imported-backend and field artifact hashes.

The old low-output geometries are removed from the default matrix, with their
original FAIL verdicts preserved below and in historical protocol 1.0.0. Their
N m units were correct (deep apex: 11.99 / 18.74 mN m, absolute gap 6.75 mN m).
Changing units does not change relative error. Selecting new geometries does not
fix the original discrepancy or prove spatial convergence. Existing preview
qualification remains scoped to the measured records; broad V-shape accuracy
and a full next-release run remain separate from this matrix update.

### Planned ORNL Prius coverage

The planned item is ORNL Prius 2004: its HoleM50 rotor geometry is outside the
public flat-buried/V-shape IPM policy. Geometry helpers exist, but native
meshing/field solves and matched FEMM qualification are needed before enabling
public support. Numerical status remains UNSUPPORTED; no comparison was
performed and no delivery date is claimed.

## Public main snapshot benchmark report v1.1

The completed [benchmark report v1.1](../benchmarks/main-20261009-bad71d9/benchmark_report.md)
records fresh A/B/C/D measurements of public Coilem commit
`bad71d9cbcb10bf2daa293c5577f9d9e26778a12`, using its public native defaults,
native Gmsh meshes and weighted-stress torque. The separately pinned reference
commit is `8b95decda27d475ddbb75e99d92744ebc8e53b28`. The candidate and
reference are distinct runtime identities. This report is the numerical
qualification record for the 0.2.0 developer preview; [Validation](VALIDATION.md#qualification-status)
lists the qualified rotor, winding and excitation combinations and their limits. A rerun of the same protocol on public
main `45e0a5c` against the retained references reproduced every verdict; see
[the rerun record](VALIDATION.md#rerun-on-public-main-45e0a5c) and its
[evidence package](../benchmarks/main-20261010-45e0a5c-rerun/README.md).

Read the [HTML report](../benchmarks/main-20261009-bad71d9/coilem_benchmark_report.html)
(download and open locally for its plots), [machine-readable summary](../benchmarks/main-20261009-bad71d9/benchmark_summary.json),
and [evidence package index](../benchmarks/main-20261009-bad71d9/README.md).
The package links the exact input fixtures, per-case numerical records,
protocols and artifact hashes. The completed matrix has 27 PASS, two FAIL and
one UNSUPPORTED outcome:

| Phase | Coverage | Recorded outcomes |
| --- | --- | --- |
| A - SPM | Ten sinusoidal operating points | 10 PASS |
| B - IPM | Twelve flat and V-shaped fixtures | 10 PASS, 2 FAIL |
| C - Distributed Winding | Four accepted fixtures and one rejected Prius fixture | 4 PASS, 1 UNSUPPORTED |
| D - BLDC | Three SPM fixtures; four stages per fixture | 3 PASS; 42/42 historical gates |

### Retained IPM failures

| Fixture | Native mean torque (N m) | FEMM mean torque (N m) | Mean torque difference | Back-EMF H1 difference | Back-EMF peak difference | Outcome |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| [Deep apex](../benchmarks/main-20261009-bad71d9/fixtures/ipm_vshape_8p12s_deep_apex_contract.json) | 0.0119906 | 0.0187411 | 36.02% FAIL | 4.88% PASS | 4.77% PASS | FAIL |
| [Wide angle](../benchmarks/main-20261009-bad71d9/fixtures/ipm_vshape_8p12s_wide_angle_contract.json) | 0.0888518 | 0.101438 | 12.41% YELLOW | 36.03% FAIL | 25.16% FAIL | FAIL |

A/B/C retain their registered torque gates (8% PASS / 15% YELLOW, with
absolute limits for near-zero reference torque) and Back-EMF H1/peak gates
(10% PASS / 15% YELLOW). Signed waveform agreement is diagnostic. These
failures are not waived by the aggregate pass count, and V-shape IPM remains
experimental. The other four V-shape fixtures and all six flat-buried IPM
fixtures pass. The Prius request is rejected by the public policy and
receives no numerical PASS.

### BLDC coverage and reference conventions

Phase D measures `spm_4p12s_small`, `spm_8p12s_reference` and
`spm_14p12s_high_pole`. All twelve stages completed: native standard,
FEMM standard, native fine and native low-current analytical. Each fixture
passed all fourteen historical gates, including torque parity, currents and
golden commutation sequences, angular refinement and low-current Back-EMF
power balance. Fine denotes angular sampling on the same normal spatial mesh;
it does not establish spatial mesh convergence. The analytical stage is a
native low-current field solve. Thermal analysis is outside A/B/C/D.

The fresh references use the same M350-50A curve and public magnet
remanence/permeability. The [convention audit](../benchmarks/main-20261009-bad71d9/reference_conventions.md)
records the conversion to the public clockwise frame: reverse reference
angles, axial torque, speed and Back-EMF; reorder currents without negating
their amplitudes. No waveform fitting or data-dependent polarity adjustment
is applied. The original unconverted measurements and reference generation
remain separately identified in the frozen run evidence.

### Repeating A/B/C/D without FEMM

The installed command now runs [Benchmark 2.0](BENCHMARK_2.md).
To investigate the earlier protocol from a checkout with the Python dependencies and
Rust toolchain, run:

```sh
python -m tools.run_benchmarks --phases A B C D --out-dir ../benchmark-output/my-run --pdf
```

The [benchmark harness and protocol](../benchmarks/abcd-v1.1/README.md) are
versioned. Today the command runs cases A to D of protocol 1.10.0. These
requests name Gmsh, which made the meshes of the registered record; MagnetoMesh
meshes them now. Choose an older protocol with `--suite` and `--reference-bundle`. The command builds and
measures the current checkout's public Magneto2D solver, verifies saved
reference and request hashes, and generates HTML, Markdown, JSON, CSV and
optional PDF evidence. It supports Windows, macOS and Linux without installing,
importing or running FEMM or its adapter. A later solver commit may reuse the
data-only reference bundle when the registered requests, material contract and
protocol still match. Changed inputs require new matched reference evidence;
missing references cannot produce a parity PASS. Reports distinguish new native
measurements against retained references from the original fresh FEMM benchmark.

## Historical developer-preview evidence

The earlier measurements below belong to different candidate identities and
protocols. They are supporting evidence; the qualification record is the v1.1
report above.

These results were collected from a frozen, isolated local publication
candidate. All completed and failed
comparison gates are included in [the machine-readable evidence](../benchmarks/preview-evidence/results.json).

Local unpublished candidate commit: `3f5e2722fdf1eb5198d5b225d037d158b45a6497`. Native executable SHA-256:
`bb2e3c54f9b94da67a7e1efca324b880e7a65185a4a9f4b7229d5b12a4547b84`.

The historical audit recorded subsequent native solver, environment and UI
changes: twenty Rust source files differed from each of the three recorded
runtime file sets, including assembly, mesh, solve and torque postprocessing.
The executable identified by `bb2e3c…` is the historical measured binary, not
the final release binary. This is supporting evidence for the recorded
snapshots.
Runtime file hashes distinguish the measured snapshot from later changes.
Source revisions cited below belong to the private development repository;
they are provenance identifiers, not commits available in this public repository.

The tested code uses the public environment isolation policy. Motor protocols use
explicit custom angular grids to align the native and FEMM results. Their labels
“standard” and “fine” refer to protocol sampling, not a certification of the UI presets.
FEMM used the same steel curve and matched magnet remanence/permeability; its executable
is not distributed here. Requests, runtime file hashes, reference executable hashes, methods and gates are
in the JSON. Results contain no reference-machine paths or personal identities.

| Case | Native mean torque (N m) | FEMM mean torque (N m) | Mean difference | Waveform NRMSE | Overall gates |
| --- | ---: | ---: | ---: | ---: | --- |
| bldc_spm_4p12s_small | 0.287059 | 0.286498 | 0.196% | 0.5072% | PASS |
| bldc_spm_8p12s_reference | 8.72867 | 8.80225 | 0.836% | 1.289% | PASS |
| bldc_spm_14p12s_high_pole | 1.63958 | 1.63999 | 0.02508% | 0.864% | FAIL ([corrected PASS below](#high-pole-correction-and-fresh-measurements)) |

For the six-step motor comparisons, the frozen limits are 5% mean-torque
difference and 10% waveform NRMSE. NRMSE is normalized by reference RMS torque.
Angular refinement must change mean torque by at most 2% and ripple by at most
5 percentage points. Current-command, commutation and low-current power/torque
consistency gates are also retained in the JSON. These are comparison tolerances,
not accuracy guarantees for arbitrary designs.
The refinement comparison doubles the angular sample count while retaining
the normal mesh-density setting; it does not establish spatial mesh convergence.

| Case | Mean change with angular refinement | Ripple change (percentage points) |
| --- | ---: | ---: |
| bldc_spm_4p12s_small | 0.2058% | 1.062 |
| bldc_spm_8p12s_reference | 0.1405% | 2.753 |
| bldc_spm_14p12s_high_pole | 0.4063% | 3.448 |

v1.1 Phase D re-measured all three BLDC fixtures against fresh FEMM references
from a public commit; all three pass.

### Superseded sinusoidal rows

This candidate also recorded native results for six preregistered M350-50A
sinusoidal rows on a 3.75° grid. Their FEMM references were never generated,
so these rows have no parity verdict. They are superseded by v1.1: Phase A
measured four of the same operating points, with identical geometry, current
and steel, on a 7.5° grid against fresh FEMM references. The three loaded
v1.1 native torques agree with the historical native values to within 0.13%.

| Historical row | Historical native mean torque (N m) | v1.1 fixture | v1.1 native / FEMM mean torque (N m) | v1.1 outcome |
| --- | ---: | --- | ---: | --- |
| sine_spm_4p12s_m350_launch_no_load | 2.61625e-05 | [spm_4p12s_simple_noload__baseline](../benchmarks/main-20261009-bad71d9/fixtures/spm_4p12s_simple_noload__baseline.json) | 5.46e-06 / -0.00206 | PASS (0.00206 N m absolute) |
| sine_spm_4p12s_m350_launch_rated_load | 0.478238 | [spm_4p12s_simple__baseline](../benchmarks/main-20261009-bad71d9/fixtures/spm_4p12s_simple__baseline.json) | 0.478280 / 0.477514 | PASS (0.16%) |
| sine_spm_4p12s_m350_launch_saturation_stress | 0.717175 | [spm_4p12s_simple__high_current](../benchmarks/main-20261009-bad71d9/fixtures/spm_4p12s_simple__high_current.json) | 0.717238 / 0.716397 | PASS (0.12%) |
| sine_spm_8p12s_m350_launch_no_load | 0.00337772 | Not measured in v1.1 | - | - |
| sine_spm_8p12s_m350_launch_rated_load | 19.1488 | [spm_8p12s_reference_angle30__baseline](../benchmarks/main-20261009-bad71d9/fixtures/spm_8p12s_reference_angle30__baseline.json) | 19.1731 / 19.2347 | PASS (0.32%) |
| sine_spm_8p12s_m350_launch_saturation_stress | 28.7208 | Not measured in v1.1 | - | - |

The preregistered airgap Br/Bt, THD and shared-harmonic gates were not
measured by v1.1.

## High-pole correction and fresh measurements

The original high-pole run above failed phase-current sequence checks at exact
60°, 180° and 300° boundaries. Mechanical angles sent to the native CLI had been
rounded to nine decimal places. With seven pole pairs, that rounding crossed
an electrical boundary. The adapter now preserves full floating-point precision.
The imported mesh source currents retained their original precision; the
reported native phase currents used the rounded CLI angle. The original failure
remains visible above and in the JSON.

Fresh native runs from private source revision `65c340f5` repeat all three high-pole
lanes with identical requests, acceptance limits and the original FEMM reference.
Their overall gate result is **PASS**. The JSON retains both candidates,
raw-result hashes, waveforms and current-sequence checks.

| Mean torque difference | Waveform NRMSE | Current sequence / other protocol gates |
| ---: | ---: | --- |
| 0.02508% | 0.864% | PASS |

The high-pole plot below uses this corrected run. These follow-up measurements
are supporting evidence; v1.1 Phase D re-measured the high-pole fixture from a
public commit and it passed all fourteen gates.

## Replay after runtime hardening

The native comparison grids were replayed from private source revision `763b9d25` after
the environment and UI fixes, using identical requests and the weighted-stress extractor.
The JSON retains both runtime file sets and replay-record hashes.

| Case | Maximum absolute torque difference from the frozen waveform (N m) |
| --- | ---: |
| bldc_spm_4p12s_small | 0 |
| bldc_spm_8p12s_reference | 0 |
| bldc_spm_14p12s_high_pole | 0 |

## Gates that did not pass

- `bldc_spm_14p12s_high_pole` / `native-standard_golden_current_sequence`: **FAIL**, value `native-standard: current phase sequence differs from golden table at 60.0 degrees`, limit `see JSON`.
- `bldc_spm_14p12s_high_pole` / `native-fine_golden_current_sequence`: **FAIL**, value `native-fine: current phase sequence differs from golden table at 60.0 degrees`, limit `see JSON`.
- `bldc_spm_14p12s_high_pole` / `analytical_golden_current_sequence`: **FAIL**, value `analytical: current phase sequence differs from golden table at 60.0 degrees`, limit `see JSON`.

These three failures belong to the original high-pole run; the corrected run
above passes them. The six sinusoidal rows had no reference and are listed
under [Superseded sinusoidal rows](#superseded-sinusoidal-rows).

## Independent analytical field check

A uniformly current-carrying circular conductor is compared against Ampère’s law.
The radius is 10 mm, current density is 5 MA/m², and the outer boundary is at 40 mm.
The sampled maximum relative error was **0.28%**, with an existing 5% test gate.
This checks the linear field solver; it does not validate nonlinear motor torque.

| Radius (mm) | Analytical B (T) | Native B (T) | Error |
| ---: | ---: | ---: | ---: |
| 5 | 0.01570796 | 0.01575145 | 0.28% |
| 8 | 0.02513274 | 0.02515061 | 0.07% |
| 15 | 0.02094395 | 0.02095478 | 0.05% |
| 25 | 0.01256637 | 0.01256392 | 0.02% |

Reproduce the analytical check:

```sh
cargo test --locked --manifest-path solvers/magneto2d/Cargo.toml uniform_current_cylinder_benchmark_reports_theory_error -- --nocapture
```

Replay a motor measurement from a fresh public checkout after the documented setup:

```sh
python -m tools.replay_numerical_case --case bldc_spm_4p12s_small --lane native-standard --output small-replay.json
```

Use the activated backend virtual environment. This performs a real solve and
retains a local run; the output file records the request, current commit and
result. The recorded runs were meshed with Gmsh. The app now meshes with
MagnetoMesh, so a replay gives slightly different values. Motor requests can
also be replayed through the public `/solve` API using the exact `request`
objects in the JSON. The bundled `tools/run_public_benchmark.py` solves the
public-native sinusoidal benchmark rows again. Reference generation requires a
separate FEMM installation. The comparison protocol maps the FEMM reference
coordinate convention to the public frame using angle = -angle modulo 360
degrees and reverses reference torque sign.

## Interpretation limits

Inspect waveform and convergence gates as well as mean torque. A small mean difference
does not establish ripple accuracy. Rotor sweeps remesh or reuse symmetry-equivalent
meshes without a sliding band. Airgap field, THD and harmonic parity and spatial mesh
convergence are not gated by v1.1. No hardware measurement or broad operating-system
certification is implied.

![Torque comparisons](images/torque-comparisons.svg)
