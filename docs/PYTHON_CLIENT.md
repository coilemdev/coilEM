# Python client

`import coilem` lets you script coilEM: define a motor in Python or load a
design file saved by the app, choose one of its saved run setups, check and
solve it, and read torque, back-EMF, d/q flux linkage, inductances, cogging
and the waveforms as numbers and NumPy arrays, without writing request JSON
by hand. It ships with coilEM; there is nothing extra to install. The same
steps are terminal commands for scripts and coding agents: see
[Command line](COMMAND_LINE.md).

## Quick start

```python
import coilem


def main():
    motor = coilem.Motor(
        topology="SPM",
        stator=coilem.Stator(OD_mm=100, ID_mm=60, slot_count=12, stack_length_mm=50,
                             slot_opening_mm=2, tooth_width_mm=9, yoke_thickness_mm=8),
        rotor=coilem.Rotor(OD_mm=54, pole_count=8, magnet_thickness_mm=2.5, magnet_width_mm=16.5),
        winding=coilem.Winding(type="concentrated", layers=1, turns_per_coil=12),
    )
    result = coilem.solve(
        motor,
        coilem.OperatingPoint(current_A=20, current_angle_deg=30, speed_rpm=3000),
        analyses=["torque", "back_emf", "cogging"],
        quality="quick",
        mesh="coarse",
    )
    print(result.average_torque_Nm, result.torque_ripple_pct, result.back_emf_fundamental_V)
    print(result.dq.L_d_H, result.dq.L_q_H, result.cogging.peak_to_peak_Nm)
    angles, torque = result.torque.angle_deg, result.torque.values  # NumPy arrays


if __name__ == "__main__":  # required: see "Scripts and worker processes" below
    main()
```

Two complete examples run end to end in about 10 s and 12 s:

```bash
python docs/examples/client_spm_motor.py
```

```bash
python docs/examples/client_ipm_motor.py
```

The first solves a surface-magnet motor at one operating point and saves the
request and result as JSON. The second sweeps the current angle of a
flat-buried interior-magnet motor and prints torque, d/q flux linkage and
apparent inductances at each angle. Both write to `coilem-client-output/`, or
to the folder given as the first argument.

## Motors

`Stator`, `Rotor`, `Winding`, `Wire` and `Materials` are the app's own input
models, so their fields, units (mm, degrees), limits and defaults are those
of the Design page; your editor shows them as keyword arguments. `Materials`
defaults to M350-50A steel, N42 magnets and copper.

```python
motor = coilem.Motor.load("benchmarks/abcd-v1.9/fixtures/spm_8p12s_concentrated__baseline__native.json")
longer = motor.replace(stator={"stack_length_mm": 80})        # merge: only the named fields change
stronger = motor.replace(materials={"magnet_grade": "N52"})
longer.save("longer.json")                                      # request JSON the app's /solve accepts
```

A `Motor` is immutable; `replace` returns a changed copy. `Motor.load` reads
a `.coilem` design file saved by the app, a solve request (the plain motor
configuration, as in `benchmarks/*/fixtures/*.json`, or the app's
`{"config": ...}` wrapper), and `save` writes it back unchanged, including
fields this version does not use. Design files from older versions of the
app are refused with a message to open and save them in the app first, which
updates them; the client does not migrate them itself.
`motor.stator`, `motor.rotor`, `motor.operating_point` and `motor.analyses`
show what a loaded file holds.

`coilem.custom_steel` builds a custom steel from a B-H curve CSV and,
optionally, a core-loss table, with the app's own checks and loss fit
(see [Materials](../MATERIALS.md#a-core-loss-table-for-a-custom-steel)). Each
CSV is its text or a `Path`; a problem raises `InputError`:

```python
from pathlib import Path

steel = coilem.custom_steel("My M330-50A", source="Supplier sheet, Epstein, 2025",
                            bh_csv=Path("bh.csv"), loss_csv=Path("loss.csv"),
                            density_kg_m3=7650, lamination_thickness_mm=0.5)
motor = motor.replace(materials={"stator_steel": steel.id, "rotor_steel": steel.id,
                                 "custom_steels": {steel.id: steel}})
print(steel.core_loss.fit_mean_error, steel.core_loss.fit_max_error)
```

## Operating point and solve settings

```python
point = coilem.OperatingPoint(
    current_A=50,              # current in each winding, peak unless current_convention="rms"
    current_angle_deg=30,      # γ from the q-axis; positive is toward flux weakening (negative i_d)
    speed_rpm=3000,            # for back-EMF voltage and losses; 0 is a static solve
    magnet_temperature_C=80,   # optional Br/Hc derating; None is room temperature
)
result = coilem.solve(motor, point, analyses=["torque", "back_emf"], quality="standard", mesh="normal",
                      solve_params={"nonlinear_solver": "newton"})
```

- `analyses` names what runs: `torque`, `back_emf`, `cogging`, `losses`,
  `rotor_loss`, `thd` and `flux_density`. Left out, the motor's saved selection
  is used, or the app's defaults for a motor with none. `rotor_loss` also
  selects `losses` and adds rotor positions of its own: one repeating part of a
  mechanical turn, or the full turn of 384, plus an independently solved
  endpoint. It is an experimental option for full inner-rotor SPM and flat-IPM
  models and outer-rotor SPM models, with sinusoidal excitation and M350-50A
  rotor steel. Rotor loss is unavailable on a sector solve. `coilem.check(...)`
  warns before solving when a requested `rotor_loss` cannot be computed for the
  design, with the reason. With `losses`, a plan that does not already solve a
  full electrical cycle is requested as one, as the app does: 360° at the plan's
  step (14.4° for `quick`, 7.5° for `standard`, or the custom step), with THD
  off. High accuracy, and Standard with back-EMF or six-step drive, are kept.
  Iron loss and efficiency need that full cycle. `coilem.build_request(...)`
  shows the sweep that runs. Results expose `summary.rotor_iron_loss`
  separately; totals include its watts once. A missing requested history
  withholds efficiency instead of using zero.
- `quality` is `quick`, `standard`, `fine` or `custom` (then set
  `rotor_step_deg` and `rotor_sweep_range_deg` in `solve_params`): the app's
  Preview, Standard, High accuracy and Custom plans. `mesh` is `coarse`,
  `normal`, `fine` or `very_fine`, the app's Coarse, Medium, Fine and Very
  fine meshes. Quick and coarse are for trying things; use standard or finer
  for design numbers.
- `solve_params` sets any other request field by name. A name the request
  does not have raises `InputError` and suggests the closest one, as do
  misspelt fields in `Stator(...)`, `Rotor(...)`, `Winding(...)`, `Wire(...)`,
  `Materials(...)` and `Motor.replace(...)`.
- Settings layer in this order: the motor's saved solve settings, then the
  app's new-design solver settings for fields they leave unset (the mesh is
  rebuilt at every rotor position and corner refinement is on), then the
  operating point, `quality`, `mesh` and `solve_params`.
- `coilem.build_request(...)` returns the exact request `solve` would send, and
  `coilem.check(...)` runs the app's pre-solve checks and returns its warnings
  (experimental geometry, winding feasibility, and a requested rotor iron loss
  the design cannot get), both without solving. `coilem.prepare(...)` does both
  and also says which run setup is used (below).

## Saved run setups

A design file saved by the app carries its [saved run setups](SOLVE_SETUPS.md).
Name one with `setup=` (its name, in any case, or its id):

```python
motor = coilem.Motor.load("motor.coilem")
for status in coilem.setups(motor):          # the design's setups, then any Prius reference that fits
    print(status.setup.name, status.usable, status.reason, status.active)
result = coilem.solve(motor, setup="High Speed")
print(result.setup["source"], result.setup["run_setup"])
```

The client applies a setup exactly as the app's setup picker does: an
operating-only setup leaves the design's accuracy, mesh and solver settings
alone, and the Prius reference setups apply only to the unchanged published
motor. Which settings are solved:

1. The setup named with `setup=`, applied to the design's saved settings.
   One that is missing, unreadable (for example saved by a newer coilEM),
   or made for another reference model or current-angle convention, is
   refused with an `InputError` before anything is solved (`error_code`
   `SETUP_NOT_FOUND`, `SETUP_UNREADABLE` or `SETUP_INCOMPATIBLE`). A setup
   saved for the Elmer solver of earlier versions is solved with Magneto2D,
   and `result.setup["notes"]` says so.
2. Otherwise the design's saved settings, as the app solves a reopened
   design file. When the design's active setup still describes them, the run
   is labelled with it; when they were edited after the setup was chosen,
   they are still solved as saved, and `result.setup["notes"]` says so.

The operating point, `analyses`, `quality`, `mesh` and `solve_params` are
applied on top of the setup. When they change it, the result still names the
setup, with `modified` true and no `run_setup` label, as the app shows a
changed setup as Modified. Files and request JSON without saved setups solve
exactly as before. `sweep(..., setup=...)` starts every point from the
setup's operating point.

## Results

| Accessor | Meaning |
| --- | --- |
| `average_torque_Nm`, `torque_ripple_pct` | Loaded torque sweep |
| `back_emf_fundamental_V`, `back_emf_thd_pct` | Phase back-EMF fundamental at the operating point's speed |
| `lambda_pm_Wb`, `Kt_Nm_per_A`, `Ke_Vs_per_rad_mech` | Magnet flux linkage and constants, per winding in SI peak units |
| `connection`, `terminals` | `"wye"` or `"delta"`, and the values at the motor's leads (see below) |
| `dq` | `i_d_A`, `i_q_A`, `lambda_d_Wb`, `lambda_q_Wb`, `lambda_pm_Wb`, `L_d_H`, `L_q_H`, `torque_dq_Nm`, status |
| `cogging` | `peak_to_peak_Nm`, `peak_Nm`, `first_harmonic_Nm`, period, harmonics, status |
| `losses` | `LossTable`: every loss by part, with its status (see [Losses by part](#losses-by-part)) |
| `torque`, `cogging_torque` | `Waveform`: `angle_deg` (electrical) and `values` arrays |
| `back_emf`, `phase_current` | `PhaseWaveforms`: `angle_deg`, `a`, `b`, `c` (and line-to-line `ab`, `bc`, `ca` for back-EMF) |
| `summary["sizing"]` | `airgap_shear_stress_kPa`, `active_mass_kg`, `torque_per_active_mass_Nm_per_kg`, the mass of each part, air-gap radius |
| `metrics()` | The headline numbers as one flat dict |
| `data`, `request` | The full result as the app returns it, and the request that produced it |

Anything the run did not compute is `None`: `cogging` without the cogging
analysis, `dq.L_d_H` without back-EMF (the apparent L_d needs the magnet flux
linkage from the no-load sweep). `result.save(path)` and
`coilem.Result.load(path)` keep a result with its request.

### Losses by part

`result.losses` lists every loss of the run, part by part. It needs the
`losses` analysis, and is `None` without it.

```python
result = coilem.solve(motor, analyses=["torque", "back_emf", "losses"])
for part in result.losses.parts:
    print(part.key, part.loss_W, part.status, part.status_reason)
print(result.losses.total_loss_W, result.losses.left_out)
```

| `part.key` | Loss |
| --- | --- |
| `copper_stack`, `copper_end_turns` | DC copper loss in the slots and in the end turns |
| `winding_ac` | Skin and proximity loss of round wire inside the stack, for sinusoidal current. It needs a wire. `components_W` splits it |
| `stator_iron` | Stator steel. `components_W` splits it into hysteresis and lamination eddy loss, `locations_W` into teeth and yoke |
| `rotor_iron` | Rotor steel, with the `rotor_loss` analysis |
| `magnets` | Eddy-current loss in the magnets. It comes with rotor iron loss (`rotor_loss`) |
| `mechanical` | Bearing friction and air drag at the selected speed |

A loss the run did not calculate has `loss_W = None` and a `status_reason`,
never a zero, and `left_out` names those parts. `total_loss_W` is the sum of
the parts that have a number. `result.losses.part("stator_iron")` picks one.
If a wire is set and `winding_ac` has no number, the efficiency reads too high,
and `result.losses.efficiency_status_reason` says so.
Copper loss has the status of the phase resistance: `experimental` when no wire
is set, because coilEM then sizes the wire itself.
Results saved by earlier versions open with the same table.

The operating point and map use `mechanical_loss_W` at every speed unless you
also set `mechanical_reference_speed_rpm` and `mechanical_air_drag_share`.
Set the share as a fraction from 0 to 1. For example, 8 W measured at
3,000 rpm with a share of 0.25 gives 3.25 W at 1,500 rpm. The bearing
part falls by half and the air drag falls to one eighth. The map stores
the actual loss in `mechanical_loss_by_speed_W`, in speed order.

### Wye or delta: winding values and terminal values

Currents and voltages are entered, solved and stored per winding.
`OperatingPoint(current_A=...)` is the current in each winding,
`back_emf_fundamental_V` is one winding's RMS fundamental, `Kt_Nm_per_A` is
torque per peak winding ampere, and the phase resistance in
`result.summary["winding_resistance"]` is one winding's. A wye and a delta
design (`Winding(connection="delta")`) solved at the same winding current give
the same numbers under these names.

`result.terminals` gives the same run at the motor's three leads, as the
app's Results and a datasheet quote it:

| `result.terminals` | Meaning | Wye | Delta |
| --- | --- | --- | --- |
| `line_current_peak_A`, `line_current_rms_A` | Current in each lead | winding current | √3 × winding current |
| `back_emf_line_to_line_rms_V` | Back-EMF fundamental between two leads, RMS | √3 × winding voltage | winding voltage |
| `Kt_Nm_per_A_rms_line` | Torque per RMS line ampere | √2 × `Kt_Nm_per_A` | √2 / √3 × `Kt_Nm_per_A` |
| `Ke_V_per_krpm` | Line-to-line RMS back-EMF per 1000 rpm | | |
| `Kv_rpm_per_V` | rpm per line-to-line peak volt | | |
| `Km_Nm_per_sqrt_W` | Motor constant: torque per square root of copper loss, at the run's winding temperature | `Kt_Nm_per_A` / √(1.5 R) | same as wye |
| `line_to_line_resistance_ohm`, `line_to_line_resistance_20C_ohm` | Resistance between two leads, at the run's winding temperature and at 20 °C | 2 R | 2/3 R |

```python
delta = motor.replace(winding={"connection": "delta"})
result = coilem.solve(delta, coilem.OperatingPoint(current_A=20), analyses=["torque", "back_emf"])
leads = result.terminals
print(result.connection, leads.line_current_rms_A, leads.Kt_Nm_per_A_rms_line, leads.Kv_rpm_per_V)
```

To solve a delta design at a given line current, divide it by √3 for
`current_A`. A delta can also carry a current that circulates inside it from
third-harmonic back-EMF; coilEM does not include it. Six-step drive accepts
wye windings only.

The field pictures for the app's viewers (field-line frames and playback,
several MB per result) are not built unless you pass `fields=True` to
`solve` or `sweep`: the solve then skips that pass, which is a large part of
its time, and every number is the same. The losses and flux-density
analyses still run it, because the iron loss and the RMS steel flux
densities come from it. `result.without_fields()` and `result.save(path)`
(without `fields=True`) drop any pictures a result carries. As in the app,
d/q quantities, inductances and cogging are experimental outputs;
`dq.status`, `dq.inductance_status` and `cogging.status` carry that label.

## Thermal estimate

`coilem.thermal(result)` estimates the steady-state temperature of each part
from a solved result. It is the app's experimental thermal estimate. The
result must come from a solve that included the `torque` and `losses`
analyses.

```python
result = coilem.solve(motor, analyses=["torque", "back_emf", "losses"])
estimate = coilem.thermal(result, ambient_C=40)

print(estimate.hottest_part, estimate.hottest_C)   # "end_winding", 164.1
print(estimate.winding_margin_K)                    # negative means over the limit
print(estimate.temperatures_C)                      # every part
```

| Argument | Meaning |
| --- | --- |
| `cooling` | `"still_air"` (default), `"forced_air"` or `"liquid_jacket"` |
| `ambient_C` | Temperature of the air or coolant that carries the heat away |
| `insulation_class` | `"A"`, `"B"`, `"F"` (default) or `"H"` |
| `inputs` | Any other thermal input by its name, for example `{"housing_h_W_m2K": 60}` |
| `copper_feedback` | `True` (default) lets the copper loss rise with the winding temperature; `False` keeps the solved loss |

Without cooling arguments the app's still-air starter values are used
(`coilem.thermal_inputs()` returns them). They are illustrative, not
measured, and `estimate.inputs` records every value used. Another kind of
cooling needs its own three heat-transfer values and their source in
`inputs`. An outer-rotor motor takes `mount_to_ambient_K_W`, and a design
with mechanical loss needs `mechanical_split`, the share of that heat in the
bearings, housing and rotor.

`estimate.status` is `"unavailable"` when no temperatures can be given, for
example for a motor that would settle far too hot for the entered cooling;
`estimate.status_reason` says why and `estimate.available` is False.
`estimate.parts` has each part's temperature, limit, margin and heat,
`estimate.metrics()` the headline numbers as one flat dict, and
`estimate.save(path)` writes the estimate with its inputs and
`coilem.ThermalEstimate.load(path)` reads it back, as it reads a document
written by `coilem thermal`. A saved estimate can be passed as `inputs=` to
reuse its inputs. The same estimate from a terminal is `coilem thermal`
([Command line](COMMAND_LINE.md)).

A result solved with the `rotor_loss` analysis heats the rotor with its rotor
iron loss; `estimate.data["rotor_heating"]` records the watts. If you entered
that loss yourself as `extra_rotor_heat_W` for 0.5.10, remove it, or it is
counted twice.

## Efficiency at running temperature

`coilem.thermal_efficiency(result)` gives the efficiency of a solved run at
the temperatures its own losses give. It takes the thermal inputs of
`coilem.thermal`, and needs one or two more solves in most cases.

```python
point = coilem.thermal_efficiency(result, ambient_C=40)
print(point.state, point.efficiency_pct, point.entered["efficiency_pct"])
if point.losses:
    for part in point.losses.parts:
        print(part.key, part.loss_W)
point.save("efficiency.json")
```

`point.efficiency_pct` is None unless `point.state` is `"settled"`;
`point.status_reason` says why. `point.entered` is the run as it was solved
and `point.running` the same values at the running temperatures.
`coilem.ThermalEfficiency.load(path)` reads a saved result or a
`coilem thermal-efficiency` document. See
[Thermal rating](THERMAL_RATING.md#one-run-at-its-own-temperatures).

## Thermal torque curve

`coilem.thermal_curve(motor)` finds the torque the motor can hold at each
speed within its current, voltage and temperature limits. It is the app's
experimental thermally limited torque curve. It solves two torque-speed maps
and one direct solve per speed, so it takes minutes; the maps are stored and
reused.

```python
curve = coilem.thermal_curve("motor.coilem", ambient_C=40, on_progress=print)
for row in curve.rows():
    print(row["speed_rpm"], row["torque_Nm"] if row["held"] else row["reason"])
curve.to_csv("curve.csv")
curve.efficiency_to_csv("efficiency-map.csv")
curve.save("curve.json")
```

It takes the thermal inputs of `coilem.thermal` and the drive limits `dc_bus_V`,
`continuous_current_A`, `peak_current_A` (peak line amperes; for a delta
winding, √3 times the winding current) and `max_speed_rpm`; what is left out
follows the design's saved torque-speed limits, or the app's defaults for a
design without them. `cold_C` and `hot_C` are the magnet temperatures of the two
maps; `hot_C` defaults to the magnet grade's highest operating temperature.
`curve.efficiency_rows()` gives the efficiency at the running temperatures, one
row per speed and torque, with the winding and magnet temperatures. A point the
motor cannot hold, or whose speed fails its direct solve, has no efficiency and
a `reason`. `efficiency_map=False` leaves the map out. `curve.held` lists the
speeds that hold a torque, `curve.metrics()` the headline numbers, and
`coilem.ThermalCurve.load(path)` reads a saved curve or a `coilem thermal-curve`
document. From a terminal it is `coilem thermal-curve`.

## Sweeps

```python
sweep = coilem.sweep(motor, current_A=[25, 50], current_angle_deg=[0, 15, 30, 45, 60],
                     analyses=["torque", "back_emf"], quality="quick")
best = sweep.best("average_torque_Nm")        # the point with the most torque
torque = sweep.grid("average_torque_Nm")       # currents × angles NumPy array, NaN where a point failed
sweep.to_csv("sweep.csv")                       # one row per point, with any error
```

Every point is checked before the first solve. A point that fails keeps its
error (`point.error`) and the sweep goes on, unless `stop_on_error=True`.
`on_point(index, total, point)` reports progress. As with `solve`, field
pictures are left out unless `fields=True`, so long sweeps stay fast and
small in memory.

## Speed

A solve's time goes into meshing each rotor position, the field solves and
packaging the result. The client keeps all three small:

- **No field pictures by default.** See "Results" above.
- **Later points re-use earlier work.** Within one Python process, the mesh
  of each rotor position is cached, so a later solve of the same geometry
  only re-bakes the slot currents. The no-load solves behind back-EMF,
  cogging, the magnet flux linkage and the apparent L_d do not depend on the
  phase current, so a later operating point re-uses them too, and only the
  loaded positions are solved again. (This needs a solve without field
  pictures; with `fields=True`, losses or flux density, every point solves
  its no-load positions again.) Any change to the geometry, the
  materials, the magnet temperature, the speed or the mesh settings solves
  everything afresh. Results are identical to solving each point from
  scratch.
- So run a sweep, or several solves of one design, in one script rather than
  one script per point.
- **Its own cache folder.** Solves in your Python process (and `coilem solve`
  without `--server`) keep their solver cache in `script_solve_cache` under
  the coilEM data folder, apart from the app's. The solver trims old cache
  folders as it goes, and a script never trims the ones behind results open
  in a running app. Set `COILEM_SOLVE_CACHE_ROOT` to use another folder.

On a 16-core Windows desktop, the 8-pole, 12-slot SPM motor of the quick
start (quick preset, coarse mesh) takes about 6 s for its first solve and
about 3 s for each later operating point, with torque, back-EMF and cogging;
the IPM example's five-point angle sweep runs in about 12 s.

`quality` and `mesh` set the resolution: start with `quick` and `coarse`
to explore, then confirm at `standard` or `fine`. The same reuse applies at
every resolution. A solve with `server=` runs in the app with its field
pictures and saved run, so it takes longer than the same solve in your
process.

## Errors

- `InputError` (a `ValueError`): an input or run setup is outside what the
  app accepts. `error.field` is its dotted path, such as `stator.slot_count`,
  `operating_point.current_A`, `rotor.pole_count` or `setup`, and the message
  starts with it. `error.error_code` is `INVALID_INPUT` or a more specific
  code such as `SETUP_NOT_FOUND`, `DESIGN_FILE_UNREADABLE` or
  `OUTSIDE_SOLVE_BOUNDARY`.
- `SolveError`: the solve started but did not finish. `error.error_code` is
  the app's code, for example `NONLINEAR_CONVERGENCE_FAILED`,
  `OUT_OF_MEMORY`, `GMSH_UNAVAILABLE`, `SOLVE_ALREADY_RUNNING` or `SERVER_UNREACHABLE`; the
  original exception is chained.
- `MainModuleError`: see the next section.

All three derive from `coilem.CoilemError`, and `error.to_dict()` gives
`error_code`, `message`, `field` and `suggestion` (None when not known) in
the JSON form the command line writes.

## Scripts and worker processes

The solver meshes and solves rotor positions in worker processes. On Windows
(and wherever Python starts processes with `spawn` or `forkserver`) each
worker imports the main program again, so:

- Call `solve` and `sweep` from under `if __name__ == "__main__":` in a saved
  `.py` file. Without the guard every worker would start another solve.
- A script piped through stdin (`python - < script.py`) cannot be imported
  by the workers at all.

The client checks both before it starts any worker and raises
`MainModuleError` with this advice, instead of the bare `OSError` or
bootstrapping error Python would give. Interactive sessions, notebooks and
`python -m package` need no guard.

## In this process or in a running app

`solve` runs in your Python process by default, through the same checks and
pipeline as the app's `/solve` route: there is no server to start, and sweeps
are not queued behind the app's one-solve-at-a-time lane. To solve in a
running app instead, pass its address:

```python
result = coilem.solve(motor, point, server="http://127.0.0.1:2645")  # the coilem launcher's default port
```

The request then goes to the app's `/solve` route, the run is saved in the
app's run history, and the result has the same accessors. That route reports
no progress, so `on_progress` is for in-process solves only, and a second
solve while one is running fails with `SOLVE_ALREADY_RUNNING`. The `server`
form also avoids the worker-process rules above, because the app's process
does the solving.

## The import name

`import coilem` is the public name. coilEM also installs the `backend`
package, and `from backend import client as coilem` keeps working: both names
are the same objects. Importing either never starts the app, a server or a
solve.

## Tests

```bash
python -m pytest tests/test_python_client.py tests/test_run_setups.py tests/test_cli.py
```

`tests/test_run_setups.py` holds the setup rules to the app's own: its
fixture is generated from `frontend/src/public/solveProfiles.ts` by
`frontend/scripts/test-run-setup-parity.mjs`, which `npm run test:public-ui`
runs to keep the fixture and the shipped reference setups current.

Most tests run without solving; one solves a small motor at the quick preset
on a coarse mesh and then a second operating point that re-uses its no-load
solves (about 15 s). `tests/test_solve_reuse.py` covers the no-load reuse
itself.
