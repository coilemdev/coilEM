# coilEM

coilEM is an open-source app for designing electric motors. Draw a motor, mesh
it, solve it with the built-in 2D finite-element solver, and read off torque,
back-EMF and field plots. It runs on your computer, with no account, and
your designs stay there.

Website: [coilem.com](https://coilem.com)

![coilEM workspace](docs/images/coilem-landing-page.png)

## Install

One command installs coilEM and adds a coilEM shortcut (Applications on macOS,
the applications menu on Linux, the Start menu on Windows). On macOS or Linux:

```sh
curl -LsSf https://coilem.com/install.sh | sh
```

On Windows PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://coilem.com/install.ps1 | iex"
```

See [coilem.com/install](https://coilem.com/install). The installer uses uv,
as below. If you already use [uv](https://docs.astral.sh/uv/), install coilEM
and start it directly:

```sh
uv tool install coilem
coilem
```

`coilem` opens [http://127.0.0.1:2645](http://127.0.0.1:2645) in your browser.
Press Ctrl+C in its terminal to stop it. To try it once without installing,
run `uvx coilem`. Nothing else is needed: the wheel includes the solver and the
UI, and uv fetches a compatible Python (3.11 to 3.15) if you do not have one.

If you do not have uv yet, install it and open a new terminal:

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

Supported platforms: macOS 12 or newer on Apple silicon, macOS 10.15 or newer
on Intel, 64-bit Windows, and x86_64 Linux with glibc 2.27 or newer. Linux and
Windows on ARM are not supported yet. On Debian and Ubuntu, install the
libraries the mesher needs first:

```sh
sudo apt-get install libglu1-mesa libgl1 libx11-6 libxcursor1 libxext6 libxfixes3 libxft2 libxinerama1 libxrender1 libfontconfig1 libgomp1
```

Remove it with `uv tool uninstall coilem`.
If `coilem` is not found after installing, run `uv tool update-shell` and open
a new terminal. [The `coilem` launcher](docs/RUNTIME_SETTINGS.md#the-coilem-launcher)
covers ports and options.

## What you can do

Choose **Use Example Motor**, or one of the motor types on the first screen,
and follow Design → Solve → Results. The
[Getting started guide](docs/GETTING_STARTED.md) walks through it.

- **Design** inner-rotor and outer-rotor (outrunner) surface-magnet motors, and
  flat-buried and V-shape IPM motors, with concentrated or distributed
  windings. See the motor in 2D and 3D as you edit it.
- **Drive** it with sinusoidal current, or with ideal six-step (BLDC)
  commutation for surface-magnet motors.
- **Solve** for loaded torque, phase and line back-EMF, flux linkage and
  cogging torque, then play the field back as the rotor turns.
- **Go further** with d/q flux linkage and inductances, torque–speed and
  efficiency maps, copper and iron loss, and magnet temperature.
- **Keep your work**: saved runs, side-by-side comparison, and PDF and CSV
  exports.
- **Learn**: ten solver-backed lessons, and workspaces for cylindrical and
  linear [Halbach arrays](docs/HALBACH_ARRAY.md).

## How far to trust it

coilEM is a developer preview. Treat its results as engineering estimates, and
check a design by test before you build it.

### Local benchmarks

[Benchmark 2.0](https://github.com/coilemdev/coilem/blob/main/docs/BENCHMARK_2.md)
covers 29 motors and 124 cells. Each cell pairs a motor with an operating
point. Run the same inputs on your computer to inspect torque, back-EMF,
cogging torque and flux density. [Check it yourself](#check-it-yourself)
explains how to start with a short run.

**[Windows report for 0.6.1](https://github.com/coilemdev/coilEM/tree/main/docs/benchmarks/0.6.1)**
includes the measured commit, motor plots and machine-readable values and curves.
Run `coilem benchmark --suite 2.0 --out benchmark-2-full` with a fresh output
directory to compare your machine. Mesh generation can vary across platforms,
even with the same inputs. Compare the mesh and solver settings before
interpreting a difference in the results.

### Qualified and Experimental results

The app, PDF and CSV label each result **Qualified** or **Experimental**. In
this release every electromagnetic result (torque, back-EMF, cogging, flux
linkage, inductance, iron loss, efficiency, maps and the thermal estimate) is
**Experimental**, and a design that the last benchmark qualification covered
is labelled **Not publicly qualified**. That qualification measured commit
`5e6fab2`. The solver and geometry code have changed since, no qualification
of the current code has been published, and the app checks its installed
solver sources against that record before it calls anything Qualified.

Phase resistance and copper loss stay **Qualified** when you choose a wire:
they are checked against hand calculations, which do not depend on the solver.
A wire coilEM derives for you is an assumption, so those results stay
Experimental.

What the `5e6fab2` qualification covered, by motor type and output, is in
[Validation](https://github.com/coilemdev/coilem/blob/main/docs/VALIDATION.md#qualification-status). It describes that
record, not this release.

Things the model leaves out:

- It is 2D: end effects and skew are not modelled.
- Six-step drive is the ideal commanded current, without PWM, switching, ESC dynamics or thermal behavior.
- Electromagnetic solves use entered winding and magnet temperatures. Solve → Thermal estimates steady-state part temperatures from losses and cooling assumptions. Its heat balance includes the rotor iron loss when the electromagnetic run calculated one, and omits magnet eddy-current loss.
- Losses omit magnet and rotor eddy currents, AC copper loss and the inverter.
- Each rotor position is meshed separately, so check mesh and angle settings
  before reading meaning into small torque-ripple or cogging differences.

[Validation](https://github.com/coilemdev/coilem/blob/main/docs/VALIDATION.md) has the full scope and limits, and the
[benchmark index](https://github.com/coilemdev/coilem/blob/main/benchmarks/README.md) has every qualification record.

## Check it yourself

Start a short [Benchmark 2.0](https://github.com/coilemdev/coilem/blob/main/docs/BENCHMARK_2.md) run on your computer.

```sh
coilem benchmark --smoke
```

It solves each motor at its operating points and reports every value, with no
reference and no grading. The smoke tier solves the first cells of the
benchmark's [run order](https://github.com/coilemdev/coilem/blob/main/docs/BENCHMARK_2.md#run-order),
which puts the cells that cover the most motor types and operating points per
minute first, in about 5% of the full run time; `--quick` takes about 25%,
`--budget 10` runs what fits in ten minutes, and no tier option runs all 124
cells. Use `--list` to see the selection and estimated run times. It needs no
Git, Rust, Node.js or FEMM.

To compare two local runs, install the same coilEM version on both machines
and run `coilem benchmark --suite 2.0` without a tier. The JSON report
includes the solver identity and a hash of each request. Benchmark 2.0
supersedes the A–F command. Earlier qualification records keep their original
measured commits.

## Script it from Python or the command line

Define a motor, solve it and read the results from Python, with no request
JSON to write by hand:

```python
import coilem

if __name__ == "__main__":  # the solver's worker processes import this file again
    motor = coilem.Motor.load("my_motor.coilem")  # or build one from coilem.Stator(...), Rotor(...), Winding(...)
    result = coilem.solve(motor, coilem.OperatingPoint(current_A=20, current_angle_deg=30))
    print(result.average_torque_Nm, result.torque_ripple_pct, result.dq.L_d_H, result.dq.L_q_H)
```

The [Python client guide](docs/PYTHON_CLIENT.md) covers typed inputs and
their errors, current and current-angle sweeps, waveforms as arrays, solving
in a running app, and two example scripts.

The `coilem` command does the same from a terminal or a coding agent, with
one JSON document per command and the design file's saved run setups:

```bash
coilem setups my_motor.coilem
coilem solve my_motor.coilem --setup "High Speed" --quality quick --out result.json
```

See [Command line](docs/COMMAND_LINE.md) for every command, its options and
exit codes.

## Build from source

To work on coilEM itself you need Python 3.11 to 3.15, Node.js 24 with npm,
and stable Rust (1.84 or newer). On Debian and Ubuntu, install the Linux
libraries above first.

macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install -e ".[dev]"
cargo build --release --locked --manifest-path solvers/magneto2d/Cargo.toml
.venv/bin/python -m uvicorn backend.public_main:app --host 127.0.0.1 --port 8000
```

Windows PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
cargo build --release --locked --manifest-path solvers/magneto2d/Cargo.toml
.\.venv\Scripts\python.exe -m uvicorn backend.public_main:app --host 127.0.0.1 --port 8000
```

Then, in a second terminal:

```sh
cd frontend
npm ci
npm run dev
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). Keep the backend bound to
loopback.

## Updates

When you start coilEM, it checks coilem.com at most once a day for a newer
version and shows an **Update** tag in the app if there is one. On macOS and
Linux the tag offers **Upgrade and restart**; elsewhere, stop coilEM and run
`uv tool upgrade coilem`. Turn the check off with `COILEM_UPDATE_CHECK=0`. The
[privacy page](https://coilem.com/privacy) lists what it sends.

### Crash reports and the log file

If coilEM hits an error it did not expect, it asks whether to send a crash
report to coilem.com. Nothing is sent unless you click **Send report**, and
**What is sent** shows the report first: the coilEM, Python and operating
system versions and where in coilEM's code the error happened, with no error
text, file paths or design data. The full error is written to `logs/coilem.log`
in coilEM's data folder, which stays on your computer; attach it to an issue if
you like.

## More

- [Release notes](RELEASE_NOTES.md) and [release status](PUBLICATION_STATUS.md).
  This is coilEM 0.6.2, with the Magneto2D 0.6.2 solver.
- [Architecture](docs/ARCHITECTURE.md), the [Magneto2D solver](docs/MAGNETO2D.md)
  and [solver convergence](docs/SOLVER_CONVERGENCE.md).
- [Materials](MATERIALS.md), [runtime settings](docs/RUNTIME_SETTINGS.md) and
  [where saved runs live](docs/local_solve_workspace.md).
- Design files use `.coilem`; older `.openem` files still open.
- Report bugs through [Support](SUPPORT.md), and vulnerabilities privately
  through [Security](SECURITY.md).

coilEM is licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE), the
[third-party notices](THIRD_PARTY_NOTICES.md) and the
[trademark terms](TRADEMARKS.md).
