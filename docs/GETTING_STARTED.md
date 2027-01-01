# Getting started: your first motor solve

This guide takes the included example motor from a clean checkout through
geometry review, mesh preparation, a local Magneto2D solve, and an immutable
report export. If you installed coilEM with `uv tool install coilem`, run
`coilem` and start at [6. Load the example motor](#6-load-the-example-motor);
sections 1 to 5 build it from source.

This guide follows the coilEM 0.8.0 development branch with Magneto2D 0.8.0.
Run `coilem version` to identify your installed build.
coilEM requires Python 3.11 to 3.15, Node.js 24 with npm, a Rust
toolchain with Cargo (the locked `faer` dependency requires Rust 1.84+), and Git. The platform-specific commands below are setup
guidance, not a broad operating-system support guarantee. Record the exact
system used for the final release-candidate walkthrough with its evidence.

Use a stable Python release for preview validation. The public CI runtime
check uses Python 3.11 and the frontend check uses Node.js 24. See
[Validation](VALIDATION.md) for the qualified scope and its evidence.

## 1. Get the source

```powershell
git clone https://github.com/coilemdev/coilem.git
cd coilem
```

## 2. Install the backend

On Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

On macOS or Linux:

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.lock
python -m pip install -e ".[dev]"
```

On Linux, coilEM starts and solves without further system libraries. The registered
release benchmarks, some developer tools and part of the tests use Gmsh, which needs
OpenGL and X11. On Ubuntu/Debian, a desktop install usually has all but
`libglu1-mesa`; a minimal one, such as a server or container, needs them all:

```bash
sudo apt-get install libglu1-mesa libgl1 libx11-6 libxcursor1 libxext6 libxfixes3 libxft2 libxinerama1 libxrender1 libfontconfig1 libgomp1
```

The `dev` extra installs the Python Gmsh package. An installed coilEM does not
include it.

## 3. Build Magneto2D

From the repository root:

```text
cargo build --release --locked --manifest-path solvers/magneto2d/Cargo.toml
```

This can take a few minutes on the first build. Later builds are incremental.
The backend can also build the binary on first use, but building now makes
toolchain errors easier to identify before a solve.

## 4. Start the local backend

On Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.public_main:app --host 127.0.0.1 --port 8000
```

On macOS or Linux:

```bash
.venv/bin/python -m uvicorn backend.public_main:app --host 127.0.0.1 --port 8000
```

Leave this terminal running. In another terminal, check the local service:

```text
curl http://127.0.0.1:8000/health
```

The response should include `"status":"ok"`, `"mode":"local"`, and
`"solver":"magneto2d"`.

The service is intentionally bound to loopback. It does not require a cloud
connection and is not exposed to other machines on the network.

## 5. Start the frontend

In a second terminal:

```text
cd frontend
npm ci
npm run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Wait for the connection
indicator to show **Local**, without **checking** or **offline**, before
starting the solve. Starting the frontend first is safe: it keeps retrying the
loopback health check and reconnects after the backend starts.

To run the non-motor workflow instead, select **Halbach arrays →
Design a Halbach array**. **Cylindrical** is selected by default. Its Design stage starts with a 16-segment N42
example; review the ROI and leakage circles, continue to Solve, generate a mesh
preview, and run Magneto2D. The permanent finite-length limitation and all
Halbach exports are described in [Cylindrical Halbach array](HALBACH_ARRAY.md).

## 6. Load the example motor

On the landing page, select **Use Example Motor**.

The example is the 40-pole, 36-slot outer-rotor motor of a robot joint, from
[Zhang et al., Electronics 12(2):397](https://doi.org/10.3390/electronics12020397):

- an 84 mm rotor outside diameter around a 76.4 mm stator;
- a 7 mm stack length;
- a coil on every tooth, 13 turns each;
- N38SH permanent magnets;
- the bundled M350-50A nonlinear steel model;
- 1.27 A RMS phase current; and
- 600 rpm.

The paper measured this motor, so Results shows its back-EMF and torque beside
coilEM's. The [benchmarks page](benchmarks/README.md) explains the comparison.

The Design stage shows the parameter editor, geometry viewport, and design
health panel. For this first run, leave the example values unchanged. Review
the stator, rotor, winding, and material sections, then select
**Continue to Solve**.

Changing a dimension invalidates the old geometry and mesh. Wait for the
geometry to refresh before continuing.

### Choose sinusoidal or ideal six-step excitation

The Solve stage starts in **Sinusoidal** mode and shows three phase-shifted
sine traces in the run plan. To run the guided BLDC workflow, select
**Ideal six-step (120°)**. The run plan changes to stepped A/B/C traces so the
two conducting phases and one floating phase are visible before the solve.

For the release walkthrough, keep **Commutation advance** at `0` electrical
degrees and treat **Conducting phase current** as the terminal phase-current
plateau in amperes. **Phase connection: Wye (MVP)** is fixed. This is an ideal
current excitation: coilEM does not simulate PWM, current ripple, Hall timing,
dead time, startup, or ESC dynamics.

## 7. Prepare and inspect the mesh

The Solve stage begins preparing a mesh when it does not already have one,
and prepares a new one as soon as you change a setting under **Advanced
options → Mesh preparation**. If there is no mesh (for example after a failed
attempt), the run button reads **Prepare mesh** or **Regenerate mesh**; once
the mesh is ready it becomes **Run analysis**.

Under **Analysis**, Torque and Back EMF start on. Cogging torque, Losses &
efficiency and Torque–speed map are optional. The **i** button beside each
analysis says what it calculates. Each analysis can run on its own: Back EMF and
cogging use zero current and do not run a loaded torque sweep. Losses &
efficiency includes the loaded fields it needs even when Torque is off.
Selecting an accuracy preset keeps your analysis choices. Unrequested results
are left out of Results and exports rather than reported as zero.

For experimental rotor iron and magnet losses, enable **Losses & efficiency**
and tick **Include rotor iron loss**. It needs sinusoidal current, the full
motor, M350-50A rotor steel and the Newton solver. It covers surface-magnet
motors with an inner or outer rotor, and flat-buried IPM motors. It adds rotor
positions of its own: 65 for many motors, and 385 when nothing in the turn
repeats. The run plan shows how many. Review the separate hysteresis and lamination eddy terms in Results and exports.

Magnets cut into pieces lose less. Set **Pieces Across Width**, **Pieces Along
Stack** and **Magnet Resistivity** in Design, under **Magnet loss** in the rotor
section. See [Magnet loss](ROTOR_IRON_LOSS.md#magnet-loss).

Under **Operating point**, enter **Mechanical loss** in watts. With a
**Reference speed**, the loss changes with speed: **Air drag share** is the part
that grows with speed cubed, and the rest grows in proportion to speed. Leave
the reference speed at 0 for a loss that stays the same at every speed.

Selecting **Torque–speed map** reveals its peak and continuous phase-current
limits, DC bus, top speed, drive control and map grid. The DC bus is the
design's supply voltage, the same value as **DC bus voltage** under Operating
point; change it in either place. A design that names none uses 48 V, and the
built-in examples that need more carry their own. **Run analysis**
computes the selected operating-point outputs and the map in one saved run.
The map includes its own torque, flux-linkage and loss solves, so it can run
with all other analyses off. Preview uses 29 solves; Standard uses 61.
The Accuracy plan still controls mesh density. Cancel keeps completed map
points for resume, and changing drive limits reuses a covering map when possible.
Results shows the Torque–speed tab only when the map is selected. Unticking
it leaves cached points available for a later requested map without attaching
them to the current run. Its curves, settings and map data are stored with the run.
If a map point fails, the run keeps completed operating-point analyses and
map points, with the failed current, angle and error in Results, PDF and CSV.
Curves are unavailable for that partial map. Run the same analysis again to
retry failed points while reusing successful ones. Winding resistance is
reported even when Losses & efficiency is off; no-current field results show
the actual zero current rather than the design's loaded current setting.

For the first run, keep **Accuracy plan → Standard**:

- **Medium** mesh density (the `normal` configuration value);
- corner refinement off, as the example sets it;
- **MagnetoMesh** as the mesher;
- weighted-stress torque;
- damped Newton nonlinear iteration, with Picard as the per-position fallback; and
- direct Cholesky linear solve.

Magneto2D meshes every design with **MagnetoMesh**. A design file that names
Gmsh, or an older one that names no mesher, still opens and solves. It is
meshed with MagnetoMesh too, and the run says so under **Notes on this run's
inputs**: its values can differ slightly from an earlier Gmsh run. Saved runs
do not change. Each one keeps its results and the name of the mesher it used.

Earlier versions could also use the Elmer solver, when it was installed and
switched on. coilEM no longer includes it. A design or run setup that names Elmer
still opens and solves. Magneto2D solves it, and coilEM says so. Saved Elmer runs
keep their results.

**Solved region → One sector (Experimental)** meshes and solves a repeating
part of the motor, then reconstructs the full field view. coilEM checks whether
the geometry and winding repeat over the chosen sector. If they do not, it
uses the full motor. Check the actual solved region in Results. **Full motor**
is the default. Use it for reference results, particularly cogging torque, and
for experimental rotor iron loss.

When meshing completes, confirm:

- the geometry and mesh views match the intended motor;
- the mesh element count is non-zero;
- the minimum-quality row says **Pass**; and
- the solver gate reports no weak-element blocker.

Changing mesh density, refinement or solved region prepares the new mesh at
once; check these rows again before running the analysis.

## 8. Run the electromagnetic analysis

Select **Run analysis**. coilEM validates the configuration again and streams
progress while it:

1. generates the required meshes with MagnetoMesh;
2. runs Magneto2D at the requested positions;
3. computes torque, flux linkage, Back-EMF, and field outputs;
4. packages the public result; and
5. writes a durable run with reports and provenance.

While the motor is being solved, **Field solution** opens with the first solved
position and follows the sweep. The Run plan shows the newest torque and draws
the torque and back-EMF curves as positions finish. The magnifier starts off.
Turn it on under **More**.

Keep both terminals open until the solve finishes. **Cancel solve** requests a
clean stop and records the attempt as cancelled rather than publishing it as a
completed run.

Tick **Cogging torque** under **Analysis** to add a no-current sweep over one
cogging period, 180·gcd(slots, poles)/slots electrical degrees, at 12, 24 or 48
positions per period for Preview, Standard and High accuracy (Maximum accuracy
uses High accuracy's 48), plus the repeated end. The run estimate includes this
sweep. Keep **Corner refinement** on when inspecting cogging torque. If the
cogging is under about 2% of the loaded torque, solve again with the **Very
fine** mesh to confirm it. See [Validation](VALIDATION.md) for the measured
full-motor cases and mesh conditions. [Solver
convergence](SOLVER_CONVERGENCE.md) explains the convergence block in Results.

If you only want a fast pipeline check, choose **Preview**. Preview does not
report an under-sampled THD value. Use **Standard** for the release walkthrough; it
reports Back-EMF THD and the H1-H12 spectrum. **High accuracy** is the UI name
for the `fine` preset; it uses a fine mesh and extends the spectrum through H24,
but it is not a separate launch benchmark requirement. **Maximum accuracy** is High
accuracy's angle grid on the Very fine mesh. Compared with Medium, Very fine
typically uses about 3 times as many elements. The ratio depends on the motor.
Use Very fine to check how sensitive a result is to mesh density.

## 9. Review the result

After completion, select **View Results →** in the left footer, or **Results**
in the workflow header. **Run again** repeats the analysis; editing settings
restores **Run analysis** for the updated configuration. The Electromagnetic
performance page summarizes:

- average torque and torque ripple;
- returned A/B/C phase currents and all six commutation sectors for an ideal
  six-step run;
- fundamental Back-EMF;
- phase-neutral and line-to-line Back-EMF selection;
- peak tooth and yoke flux density;
- torque constant;
- Back-EMF THD and harmonic spectrum for Standard and High accuracy runs;
- solve time; and
- the exact material, operating point, solver, torque method, mesh, and rotor
  position provenance.

Use the plot tabs **Torque**, **Back EMF**, **Cogging**, **Field map**,
**Losses**, **Torque–speed** and **Thermal** to inspect the run. A tab appears
only when the run has that result, except for **Thermal**, which is always
there. The harmonic spectrum, when available, is inside the **Back EMF** tab. A
run with Cogging torque adds a **Cogging torque** card and a **Cogging** tab:
the waveform over one period in electrical and mechanical degrees, the
peak-to-peak and peak torque, the harmonics per mechanical revolution, the share
of the loaded torque, the method and the status. A plausible-looking plot is not
by itself a validation result: check units, operating point, mesh quality,
angular sampling, and material assumptions before using a result in a design decision.

With **Losses & efficiency**, Results lists the loss of each part: copper in the
stack and in the end turns, winding AC loss, stator iron, rotor iron, magnets
and mechanical loss. A loss that the run did not calculate says why. Winding AC
loss needs a wire and sinusoidal current.

The **Magnet reverse field** card shows how much of the magnet volume sees a
strong reverse field in a run with current. It is experimental and gives no safe
or unsafe verdict.

For temperatures, enter the cooling in **Solve → Thermal** and choose **Run
thermal estimate**. In **Results → Thermal**, **Work out efficiency at running
temperature** solves the run again at the temperatures that its losses give. The
thermal torque curve also gives an efficiency map at running temperature. See
[Thermal rating](THERMAL_RATING.md).

## 10. Compare two saved runs

After a second Magneto2D solve, open **Results** and choose **Compare runs**.
Select one run as the baseline and another as the candidate to compare their
stored design, operating-point, mesh, and headline result values. Comparison is
descriptive: it does not rerun either solver, establish cross-solver parity, or
certify a design.

The clock button at the top right opens **Previous runs**: every saved run,
newest first, with when it ran, how it was driven, and its torque, efficiency
and back EMF. Click a run, or its **Open results**, to bring back its whole
result, field playback included, without solving again. The buttons above the
list show one design's runs.

That dialog also shows workspace usage and each run's size. Deleting a run
requires **Delete** followed by **Delete permanently** for that exact row.
Completed runs are never deleted automatically, and a running solve cannot be
deleted there. Only field playback, most of a run's size, is removed on its own:
each design keeps it for its newest 5 runs. A full workspace also gives up the
oldest runs' playback first. Those runs keep their results and reports, and the
dialog marks them "playback removed".

## 11. Export and preserve the report

The **Saved** bar in Results has **Download PDF**. The other actions are under
**More ▾**:

- **Download PDF** for a human-readable report with the motor's 2D cross-section
  and solved flux-density heatmap;
- **Download CSV** for long-form numerical data;
- **Open result folder** to reveal the durable run;
- **Save replayable run package** for the project, settings, evidence, and
  reports;
- **Open project** to restore the saved inputs; and
- **Rerun settings** to restore the inputs in the Solve stage.

Without thermal results, a download is the file stored when the run completed.
With them, the PDF and CSV are built again from the stored run and its saved
thermal results. A download never reads unsaved form changes or solves anything.

The motor figures use the run's saved mesh and field data. The heatmap shows
the first loaded rotor position, with its angle and flux-density scale in
tesla. It is a snapshot of that position rather than the maximum over the
sweep. Runs without the required field data show an unavailable message.
Existing saved PDFs keep their original layout; new solves include the figures.

A completed run has this shape:

```text
solves/
  <project>/
    <run-id>/
      manifest.json
      project.coilem
      request.json
      result.json
      material.json
      artifacts/
      report/
        summary.json
        report.pdf
        report.csv
        run-package.zip
```

The default user-data root is:

- Windows: `%LOCALAPPDATA%\coilEM`
- macOS: `~/Library/Application Support/coilEM`
- Linux: `$XDG_DATA_HOME/coilem`, or `~/.local/share/coilem`

See [Local solve workspace](local_solve_workspace.md) for integrity, replay,
retention, cleanup, and `COILEM_USER_DATA_ROOT` override details.

## Optional command-line smoke test

The included smoke tool runs real coarse meshes and Magneto2D motor
(sinusoidal and six-step) and cylindrical Halbach solves through the public
FastAPI application. Motor runs are saved in your normal Previous runs storage
and count toward its budget. Set `COILEM_USER_DATA_ROOT` to a separate test
directory before invoking the tool if you want separate motor-run history;
the solver cache moves with that setting:

On Windows:

```powershell
.\.venv\Scripts\python.exe tools\smoke_public_runtime.py
```

On macOS or Linux:

```bash
.venv/bin/python tools/smoke_public_runtime.py
```

This is a runtime check, not a replacement for reviewing the full application
report.

## Troubleshooting

### The frontend says Local · offline

Confirm the backend terminal is still running and that
`http://127.0.0.1:8000/health` responds. Use the documented loopback host and
ports; the public browser client does not accept arbitrary API hosts.

### Cargo or Magneto2D cannot be found

Confirm `cargo --version`, then rerun the release build from the repository
root. The backend expects the binary built from
`solvers/magneto2d/Cargo.toml`.

### Gmsh is unavailable

In a source checkout, the registered release benchmarks and some developer tools
need Gmsh. On Linux, the message names the missing system library and the command that
installs it. Otherwise, run `python -m pip install -e ".[dev]"` again and confirm that
the active virtual environment can import Gmsh:

```text
python -c "import gmsh; print(gmsh.__version__)"
```

Use the virtual environment's Python executable if `python` resolves to a
different installation.

### The mesh fails its quality gate

Return to Design and check the airgap, slot opening, tooth/yoke dimensions,
magnet width, and pole/slot combination. After changing geometry, regenerate
the mesh. Increasing mesh density cannot make physically invalid geometry
valid.

### The run cannot be published

coilEM refuses to publish incomplete evidence or exceed the configured solve
workspace limit, after first removing older runs' field playback to make room.
Select **Manage previous runs** from the error action, review the storage
meter, and explicitly delete an older completed run or retained incomplete
diagnostic that you no longer need. The meter and list refresh immediately;
then retry the analysis. coilEM never silently deletes a completed run.

## Model assumptions

The public motor UI uses WST torque and Direct Cholesky. Damped Newton is the
default nonlinear solver from v0.5.6. It needs far fewer iterations than Picard
and falls back to Picard at any rotor position where it doesn't converge.
Picard stays available in Advanced options, and a design saved with Picard keeps
it. Importing a design with other torque or
linear-solver choices applies the public defaults and displays a notice.

The report is a 2D electromagnetic result. It has part temperatures only when
you have run the [thermal estimate](THERMAL_RATING.md) for that run. It shows
[how hard the run pushes its magnets backwards](../MATERIALS.md#reverse-field-in-the-magnets),
but not whether the magnets are safe. It does not include supplier-specific
core-loss data or axial end effects. Review
[Materials](../MATERIALS.md) and [Magneto2D limitations](MAGNETO2D.md#limitations)
before using results outside an exploratory or validation workflow.

For known release limits, see the [release notes](../RELEASE_NOTES.md).
Use [GitHub Issues](https://github.com/coilemdev/coilem/issues) for public bugs
and [SECURITY.md](../SECURITY.md) for private vulnerability reporting.
