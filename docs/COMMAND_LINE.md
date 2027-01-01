# Command line

The `coilem` command opens the app. Followed by a command, it works headless
for scripts, CI jobs and coding agents: it checks or solves a design file,
lists its saved run setups and describes every input. The commands use the
[Python client](PYTHON_CLIENT.md), so a design solves exactly as it does from
Python and through the app's `/solve` route.

```bash
coilem setups motor.coilem
```

```bash
coilem check motor.coilem --setup "High Speed"
```

```bash
coilem solve motor.coilem --setup "High Speed" --out result.json
```

```bash
coilem thermal motor.coilem --ambient 40 --out thermal.json
```

```bash
coilem schema --out motor-schema.json
```

```bash
coilem version
```

`python -m coilem ...` is the same command, for environments whose scripts
folder is not on `PATH`. Bare `coilem`, its `--port`, `--no-browser` and
`--version` options and `coilem-serve` are unchanged. `coilem benchmark` runs
[Benchmark 2.0](BENCHMARK_2.md) with Magneto2D. Use `--list` to preview the cells.
`coilem benchmark --suite 2.1` adds the [shape motors](BENCHMARK_2_1.md): the motors of
Benchmark 2.0 with the experimental magnet and slot shapes. Both suites use MagnetoMesh.
Use `--resume --list --out FOLDER` to inspect an older Gmsh run. Start a new
run in a separate folder to solve those cases with MagnetoMesh.

## Commands

| Command | What it does | Solver work |
|---|---|---|
| `coilem check DESIGN` | Chooses the run setup, builds the request and reports the effective settings and warnings about experimental geometry, winding feasibility and unavailable rotor iron loss | No mesh or solve |
| `coilem solve DESIGN` | Solves the design and writes compact results | Yes |
| `coilem thermal DESIGN` | Estimates the steady-state temperature of each part (experimental). A design file is solved first; a result file from `coilem solve` is used as it is | Only for a design file |
| `coilem thermal-efficiency DESIGN` | Works out the efficiency at the temperatures the losses give, beside the efficiency as solved (experimental). Starts like `coilem thermal` | Yes: usually one or two more solves |
| `coilem thermal-curve DESIGN` | Finds the torque the design can hold at each speed within its current, voltage and temperature limits (experimental) | Yes: two torque–speed maps and one direct solve per speed; minutes |
| `coilem setups DESIGN` | Lists the design's saved run setups, which one is active, and whether each can be used | None |
| `coilem schema` | Describes every design input with its unit, limits and allowed values, the run-setup format, the output documents, exit codes and error codes | None |
| `coilem version` | The installed coilEM, its build, Python and platform | None |

`DESIGN` is a `.coilem` file saved by the app (schema 4) or a request JSON
that the Python client reads.

`check`, `solve`, `thermal` and `thermal-efficiency` (for a design file) take the same settings.
`thermal` and `thermal-efficiency` also take `--analyses` and `--timeout`; `thermal-curve` takes
`--setup` and `--set` only, because it chooses its own solves:

| Option | Meaning |
|---|---|
| `--setup NAME` | Apply this saved run setup, by name (any case) or id. `--profile` is the same option. |
| `--analyses LIST` | Comma-separated analyses: `torque`, `back_emf`, `cogging`, `losses`, `rotor_loss`, `thd`, `flux_density`. With `losses`, a plan that does not already solve a full electrical cycle is solved as one, as the app does: 360° at 14.4° (`quick`, 25 positions), 7.5° (`standard`) or the custom step. `effective` shows the sweep that runs. |
| `--quality NAME` | `quick`, `standard`, `fine` or `custom`: the app's Preview, Standard, High accuracy and Custom plans; its Maximum accuracy plan is `--quality fine --mesh very_fine` |
| `--mesh NAME` | `coarse`, `normal`, `fine` or `very_fine`: the app's Coarse, Medium, Fine and Very fine meshes |
| `--set NAME=VALUE` | Set any `solve_params` field, for example `--set current_amplitude_A=20`. VALUE is read as JSON when it parses (`20`, `true`, `null`), else as text. Repeat for more fields. |

`solve` also takes:

| Option | Meaning |
|---|---|
| `--server URL` | Solve in a running app (for example `http://127.0.0.1:2645`); the run joins its history, labelled with the setup |
| `--timeout SECONDS` | How long to wait for `--server` (default 3600) |
| `--fields` | Also keep the field pictures for the app's viewers (several MB) |
| `--progress MODE` | Progress on standard error: `text`, `json`, `none`, or `auto` (text on a terminal, none otherwise). With `json` every line on standard error is one JSON object with an `event`: `progress` (`done`, `total`, `stage`), `message` (the command's own lines), `note` (the solver's, and any library warning) or `error` (why the command failed) |

Every command takes `--out PATH` (default: standard output), `--compact`
(JSON on one line) and `--quiet` (no messages on standard error, except
errors; the solver's routine notes are dropped too, and a note that reports
a failure is kept).

## Thermal estimate

`coilem thermal` gives the steady-state temperature of the winding, teeth,
yoke, housing or mount, magnets and rotor, with the winding's margin to its
insulation limit. It is the same experimental estimate as the app's Thermal
setup, and it starts from the torque and losses of a solved run.

```bash
coilem thermal motor.coilem --out thermal.json
```

solves the design first, with the torque and losses analyses added to
whatever the design had selected, and takes the same settings as `solve`
(`--setup`, `--quality`, `--mesh`, `--set`, `--server`, `--progress`).

```bash
coilem solve motor.coilem --analyses torque,back_emf,losses --out result.json
```

```bash
coilem thermal result.json --ambient 40 --out thermal.json
```

uses a result that is already solved. Nothing is solved again, so trying
several cooling assumptions on one result takes a moment each.

| Option | Meaning |
|---|---|
| `--cooling NAME` | `still_air` (default), `forced_air` or `liquid_jacket` |
| `--ambient C` | Temperature of the air or coolant that carries the heat away (default 25) |
| `--insulation CLASS` | Winding insulation class `A`, `B`, `F` (default) or `H` |
| `--thermal NAME=VALUE` | Set any thermal input, for example `--thermal housing_h_W_m2K=60`. Repeat for more. `coilem schema` lists them with their units and limits |
| `--thermal-inputs PATH` | A JSON file of thermal inputs. A document written by `coilem thermal` works too: its inputs are reused |
| `--no-copper-feedback` | Keep the solved copper loss instead of letting it rise with the winding temperature |

Without cooling options the app's still-air starter values are used. They are
illustrative, not measured, and the output records every input in
`thermal_inputs`, starter values included.

- **Another kind of cooling needs its own numbers.** With `--cooling
  forced_air` or `liquid_jacket`, give `housing_h_W_m2K`,
  `end_space_h_W_m2K`, `airgap_h_W_m2K` and a `coefficient_source` saying
  where they come from. The still-air values are not carried over.
- **An outer-rotor motor** is cooled through its mount and its rotor shell.
  `mount_to_ambient_K_W` (default 10) is the resistance from the stator hub
  through the mount to the surroundings, and `housing_h_W_m2K` acts on the
  rotor shell.
- For speed-dependent mechanical loss, pass all three settings, for example
  `--set mechanical_loss_W=8 --set mechanical_reference_speed_rpm=3000 --set mechanical_air_drag_share=0.25`.
  With only watts specified, the same loss applies at every speed.
- **A design with mechanical loss** needs `mechanical_split`, the share of
  that heat in each part, for example
  `--thermal 'mechanical_split={"bearings": 1, "housing": 0, "rotor": 0}'`.

The document has `metrics` (hottest part and its temperature, winding
temperature, limit and margin, magnet temperature, total heat), `thermal`
(its `nodes` hold every part with its temperature, limit, margin and heat)
and `thermal_inputs`.
When no estimate can be given, for example for a motor that would settle far
too hot for the entered cooling, the command still exits 0:
`thermal.status` is `unavailable` and `thermal.status_reason` says why.

A misspelt input name is refused with the closest name as a suggestion.
`mount_to_ambient_K_W` is used by outer-rotor motors only; on an inner rotor
it is left out of the recorded inputs.

When the solved result includes a rotor iron loss (`--analyses rotor_loss`),
that loss heats the rotor in the estimate. See [thermal
coupling](THERMAL_RATING.md#heat-at-one-operating-point).

## Efficiency at running temperature

`coilem thermal-efficiency` gives the efficiency of a run at the temperatures
its own losses give. The current, its angle and the speed stay the same. The
field is solved again with the magnets at their estimated temperature until
the losses and the temperatures agree.

```bash
coilem thermal-efficiency result.json --ambient 40 --out efficiency.json
```

It takes a design file or a solved result, and the same options as
`coilem thermal` except `--no-copper-feedback`. The extra solves run on this
computer, also with `--server`.

The document has `metrics` (state, efficiency at the running temperatures and
as solved, winding and magnet temperature, shaft torque and power, input
power, total loss), `efficiency` (`entered` and `running` hold both points,
each with every loss in its `loss_table`) and `thermal_inputs`. Only the state
`settled` has an efficiency. For any other state the command still exits 0
and `efficiency.status_reason` says why. See
[one run at its own temperatures](THERMAL_RATING.md#one-run-at-its-own-temperatures).

## Thermal torque curve

`coilem thermal-curve` finds the torque the design can hold at each speed
without passing its current, voltage or temperature limits. It is the app's
experimental thermally limited torque curve.

```bash
coilem thermal-curve motor.coilem --ambient 40 --out curve.json
```

It solves two torque–speed maps, one with cold magnets and one with hot
magnets (58 solves when none is stored), then checks each speed's limiting
point with a direct solve. Expect minutes. The maps are stored in the user
data folder and reused by later curves and by the app. The command always
solves in its own process; it has no `--server`.

| Option | Meaning |
|---|---|
| `--cooling`, `--ambient`, `--insulation`, `--thermal`, `--thermal-inputs` | The thermal inputs, as for `coilem thermal` |
| `--dc-bus V` | DC bus voltage. Default: the design's, or 48 V |
| `--continuous-current A`, `--peak-current A` | Current limits of the drive, in peak line amperes (for a delta winding, √3 times the winding current). Default: the design's own current rounded up to 0.5 A, and twice that |
| `--max-speed RPM` | Highest speed. Default: three times the design's speed |
| | A design saved with torque–speed limits uses those limits and its control instead of the three defaults above |
| `--cold C`, `--hot C` | Magnet temperatures of the two maps. Default: 20, and the magnet grade's highest operating temperature |
| `--magnet C` | Also report each held speed with the magnets held at this temperature, between `--cold` and `--hot` (`magnet_case_torque_Nm` in `rows`) |
| `--control mtpa` or `least_loss` | How the current angle is chosen |
| `--speeds N` | Number of speeds from zero to the highest (default 13) |
| `--preset preview` or `standard` | Map grid |
| `--no-efficiency-map` | Leave out the efficiency at running temperature |

The document has `rows`, one per speed: `held` says whether the speed holds a
torque. A held speed has `torque_Nm`, the current, the winding and magnet
temperatures, `limited_by` and the `direct_solve` check; a speed without a
torque has `reason`. `efficiency_rows` has one row per speed and torque with
the efficiency at running temperature, or the `reason` there is none.
`metrics` counts the held speeds and gives the best efficiency, `limits` and
`options` record what was used, and `curve` is the full record as the app
saves it.

## Which settings are solved

1. With `--setup`, that saved setup applied to the design's saved settings, as
   the app's setup picker applies it. An operating-only setup leaves the
   design's accuracy, mesh and solver settings alone. A setup that is missing,
   unreadable, or made for another reference model or current-angle
   convention is refused before anything is solved. A setup saved for the
   Elmer solver of earlier versions is solved with Magneto2D, with a note.
2. Without it, the design's saved settings, as the app solves a reopened
   design file. When the design's active setup still describes them, the run
   is labelled with it; when they were edited after the setup was chosen, the
   saved settings are still solved and a note says so.

`--analyses`, `--quality`, `--mesh` and `--set` apply on top. When they change
the setup, the output still names it, with `modified: true` and no
`run_setup` label. Both `check` and `solve` report this in `setup` and the
resulting `effective` settings.

## Output

Standard output (or `--out`) receives exactly one JSON document; progress and
messages go to standard error. Every document has:

- `schema`: `coilem.cli.check/v1`, `coilem.cli.solve/v1`,
  `coilem.cli.thermal/v1`, `coilem.cli.thermal_curve/v1`,
  `coilem.cli.thermal_efficiency/v1`, `coilem.cli.setups/v1`,
  `coilem.cli.schema/v1`, `coilem.cli.version/v1`, or `coilem.cli.error/v1` when
  the command failed;
- `ok`, `command` and `coilem_version`.

A `solve` document holds:

- `solver`: an object with `name` (`magneto2d`), `mode` (`in_process` or
  `server`) and `server` (the URL, or null);
- `design`: its path and name;
- `setup`: the source, the setup's id, version, name and kind, `modified`,
  the `run_setup` label and notes;
- `effective`: the solved `solve_params`, `solve_options` and
  `torque_speed_analysis`;
- `warnings`: the pre-solve warnings `check` reports;
- `metrics`: the headline numbers;
- `losses`: every loss by part, with its status and the reason when it has no
  value, or null without the losses analysis;
- `terminals`: the same run at the motor's leads (see below);
- `request`: the exact request solved;
- `result`: the app's result without the field pictures.

Units are in the names (`_Nm`, `_V`, `_A`, `_Wb`, `_H`, `_s`, ...), as in the
app's results. A quantity the run did not compute is `null`,
never 0, and the result keeps each output's status and reason as the app
reports them. Read the file back in Python with
`coilem.Result.load("result.json")`.

Currents and voltages in `metrics` and `result` are per winding, as they are
entered and solved: `current_amplitude_A` is the current in each winding,
`back_emf_fundamental_V` one winding's RMS fundamental and `Kt_Nm_per_A`
torque per peak winding ampere. A wye and a delta design
(`winding.connection`) solved at the same winding current give the same
numbers there. `terminals` holds what the motor's three leads show, as the
app's Results and a datasheet quote it:

- `connection`: `wye` or `delta`;
- `line_current_peak_A` and `line_current_rms_A`: the winding current for
  wye, √3 times it for delta;
- `back_emf_line_to_line_rms_V`: the fundamental between two leads, √3 times
  the winding's for wye and the winding's own for delta;
- `Kt_Nm_per_A_rms_line`: torque per RMS line ampere;
- `Ke_V_per_krpm`: line-to-line RMS back-EMF per 1000 rpm, and
  `Kv_rpm_per_V`: rpm per line-to-line peak volt;
- `Km_Nm_per_sqrt_W`: the motor constant, torque per square root of copper
  loss at the run's winding temperature, the same for wye and delta;
- `line_to_line_resistance_ohm` and `line_to_line_resistance_20C_ohm`: the
  resistance between two leads, 2 R for wye and 2/3 R for delta, at the run's
  winding temperature and at 20 °C.

To solve a delta design at a given line current, divide it by √3 for
`current_amplitude_A`.

## Errors and exit codes

A failed command writes a `coilem.cli.error/v1` document to the same place
(standard output, or `--out` when it can be written). The document has
`exit_code` and an `error` with these fields:

- `error_code` and `message`;
- `field`: the input at fault, such as `setup`, `solve_params.current_amplitude_A` or `design`;
- `suggestion`, when there is one;
- `problems`, for input errors.

It also prints the message on standard error.

| Exit code | Meaning |
|---|---|
| 0 | Success |
| 1 | Unexpected internal error (set `COILEM_DEBUG=1` for a traceback) |
| 2 | Invalid command line; usage on standard error, no document |
| 3 | Invalid input: design file, run setup, settings or `--out` path. Nothing was solved. |
| 4 | The solve started but failed: solver, convergence, timeout, or no app at `--server` |
| 130 | Cancelled with Ctrl+C, Ctrl+Break (Windows) or SIGTERM. The solve's worker processes are stopped; with `--server`, the app's solve is cancelled too. |

`coilem schema` lists every `error_code` with its meaning. Common ones:

- `SETUP_NOT_FOUND`, `SETUP_UNREADABLE`, `SETUP_INCOMPATIBLE`;
- `DESIGN_FILE_UNREADABLE`, `DESIGN_SCHEMA_UNSUPPORTED`;
- `INVALID_INPUT`, `OUTSIDE_SOLVE_BOUNDARY`;
- `NONLINEAR_CONVERGENCE_FAILED`, `OUT_OF_MEMORY`, `SOLVER_FAILED`,
  `SOLVER_CANCELLED`, `SERVER_UNREACHABLE`.

## For coding agents

- Run `coilem schema` once to learn the inputs, their units and limits, and
  the documents and codes above.
- Run `coilem setups DESIGN` to find setup names, then `coilem check DESIGN`
  with the same options before `coilem solve`. `check` does no solver work.
- Branch on the exit code and `error.error_code`, not on message text.
- Read results from `metrics` and `result`. Treat `null` as not computed.
- Run one solve at a time per machine: each solve already uses every core.

## Windows

The command starts its solver worker processes safely. A Python script that
calls `coilem.solve` must do so from under `if __name__ == "__main__":`; see
[Scripts and worker processes](PYTHON_CLIENT.md#scripts-and-worker-processes).
Ctrl+Break, or `CTRL_BREAK_EVENT` sent to a process started with
`CREATE_NEW_PROCESS_GROUP`, cancels a solve like Ctrl+C.
