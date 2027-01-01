# coilEM

**Design an electric motor and see its torque and magnetic field before you
build it.** coilEM is a free, open-source app with its own 2D finite-element
solver. It installs with one command and runs on your computer: no account, and
your designs stay with you.

[Website](https://coilem.com) · [Getting started](https://github.com/coilemdev/coilem/blob/main/docs/GETTING_STARTED.md) · [Compared with real motors](https://github.com/coilemdev/coilem#compared-with-real-motors) · [Python](https://github.com/coilemdev/coilem#use-it-from-python) · [Ask a question](https://github.com/coilemdev/coilem/discussions)

![coilEM landing page showing the 40-pole, 36-slot robot-joint outrunner in 3D](https://raw.githubusercontent.com/coilemdev/coilem/main/docs/images/coilem-landing-page.png)

## Install

This page describes coilEM 0.8.0. After installing, `coilem version` shows the
version you have. If it is 0.7.0, follow the
[0.7.0 install guide](https://github.com/coilemdev/coilem/blob/v0.7.0/README.md#install).

macOS or Linux:

```sh
curl -LsSf https://coilem.com/install.sh | sh
```

Windows PowerShell:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://coilem.com/install.ps1 | iex"
```

This adds a coilEM shortcut. Open it, choose **Use Example Motor**, and follow
Design → Solve → Results.

Already use [uv](https://docs.astral.sh/uv/)? Run `uvx coilem` to try it without
installing, or `uv tool install coilem` to keep it.

<details>
<summary>Supported systems, memory and uninstalling</summary>

coilEM runs on macOS 12 or newer on Apple silicon, macOS 10.15 or newer on
Intel, 64-bit Windows, and x86_64 Linux with glibc 2.27 or newer. On Linux it
needs no extra system libraries. Linux and Windows on ARM are not supported
yet.

**RAM.** We haven't established a minimum RAM requirement. Finer meshes
use more memory. coilEM looks at the free memory before a solve and works
on fewer rotor positions at once when needed, which takes longer. If a
solve still runs out of memory, close other apps and try again. For a
first look, you can also choose a coarser mesh, which can change the
results.

`coilem` starts the app at [http://127.0.0.1:2645](http://127.0.0.1:2645). Press
Ctrl+C in its terminal to stop it. If the command is not found after installing,
run `uv tool update-shell` and open a new terminal. Remove coilEM with
`uv tool uninstall coilem`. [Runtime settings](https://github.com/coilemdev/coilem/blob/main/docs/RUNTIME_SETTINGS.md#the-coilem-launcher)
covers ports and options.

</details>

## What you can do

- **Design** inrunners and outrunners with surface magnets, and inrunners with
  flat or V-shape buried magnets. See the motor in 2D and 3D as you edit it.
- **Solve** for torque, back-EMF, flux linkage and cogging torque, then watch
  the field as the rotor turns.
- **Go further** with torque–speed and efficiency maps, copper and iron loss,
  inductances and temperatures.
- **Compare** saved runs side by side, and export PDF and CSV reports.
- **Learn** from 22 short motor lessons, and try cylindrical and linear [Halbach
  arrays](https://github.com/coilemdev/coilem/blob/main/docs/HALBACH_ARRAY.md).

## Compared with real motors

Open **Examples → Benchmarks** and solve the robot-joint or drone outrunner
without editing it. Results shows your back-EMF and torque alongside the
measurements published by the motor's authors.

The [benchmarks page](https://github.com/coilemdev/coilem/blob/main/docs/benchmarks/README.md)
lists the operating points, sources and modeling assumptions. It also links to
the earlier Honda Accord and Prius comparisons.

**coilEM is a developer preview.** Treat its results as engineering estimates
and test a design before you rely on it. The model is 2D, so it leaves out end
effects and skew. AC copper loss needs a wire and sinusoidal current, and magnet
loss comes only with the optional rotor iron loss. Six-step (BLDC) drive is the ideal current, without PWM, switching,
ESC dynamics or thermal behavior. The app marks results its benchmarks have not covered as **Experimental**.
[Validation](https://github.com/coilemdev/coilem/blob/main/docs/VALIDATION.md) has the full scope and limits.

## Use it from Python

```python
import coilem

if __name__ == "__main__":  # the solver's worker processes import this file again
    motor = coilem.Motor.load("my_motor.coilem")  # or build one in code
    result = coilem.solve(motor, coilem.OperatingPoint(current_A=20, current_angle_deg=30))
    print(result.average_torque_Nm, result.torque_ripple_pct, result.dq.L_d_H, result.dq.L_q_H)
```

The [Python guide](https://github.com/coilemdev/coilem/blob/main/docs/PYTHON_CLIENT.md) covers building a motor in code,
sweeps and waveforms. The `coilem` command does the same from a terminal or a
coding agent, with JSON output: see [Command line](https://github.com/coilemdev/coilem/blob/main/docs/COMMAND_LINE.md).

## Run the benchmark yourself

```sh
coilem benchmark --suite 2.1 --smoke
```

This solves a short selection from [Benchmark 2.1](https://github.com/coilemdev/coilem/blob/main/docs/BENCHMARK_2_1.md), which
covers 66 motors and 207 cells (a motor at one operating point). Compare your
values with the [0.7.0 report](https://github.com/coilemdev/coilEM/tree/main/docs/benchmarks/0.7.0)
from Windows and Apple Silicon.

Without `--suite 2.1` the command runs [Benchmark 2.0](https://github.com/coilemdev/coilem/blob/main/docs/BENCHMARK_2.md),
which covers 29 motors and 124 cells. Both suites use MagnetoMesh.

## Get involved

- **Star the repo** if coilEM is useful to you. It helps other motor designers
  find it.
- **Built and measured a motor?** Share it in
  [Discussions](https://github.com/coilemdev/coilem/discussions). Real
  measurements are what the project needs most.
- **Found a bug?** [Open an issue](https://github.com/coilemdev/coilem/issues).
  [Support](https://github.com/coilemdev/coilem/blob/main/SUPPORT.md) says what to include, and [Security](https://github.com/coilemdev/coilem/blob/main/SECURITY.md) how to
  report a vulnerability privately.

<details>
<summary>Build from source</summary>

To work on coilEM itself you need Python 3.11 to 3.15, Node.js 24 with npm,
and stable Rust (1.84 or newer). Some tests use Gmsh, which on Linux needs a few
[system libraries](https://github.com/coilemdev/coilem/blob/main/docs/GETTING_STARTED.md#2-install-the-backend).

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

</details>

## Updates and privacy

coilEM checks coilem.com at most once a day for a newer version. Turn that off
with `COILEM_UPDATE_CHECK=0`. After an unexpected error it asks before sending a
crash report, shows you the report first, and leaves out error text, file paths
and design data. The [privacy page](https://coilem.com/privacy) lists what is
sent.

## More

[Release notes](https://github.com/coilemdev/coilem/blob/main/RELEASE_NOTES.md) ·
[Architecture](https://github.com/coilemdev/coilem/blob/main/docs/ARCHITECTURE.md) ·
[Solver](https://github.com/coilemdev/coilem/blob/main/docs/MAGNETO2D.md) ·
[Materials](https://github.com/coilemdev/coilem/blob/main/MATERIALS.md) ·
[Saved runs](https://github.com/coilemdev/coilem/blob/main/docs/local_solve_workspace.md) ·
[Release status](https://github.com/coilemdev/coilem/blob/main/PUBLICATION_STATUS.md)

This is coilEM 0.8.0, with the Magneto2D 0.8.0 solver. It is licensed under
AGPL-3.0-or-later. See [LICENSE](https://github.com/coilemdev/coilem/blob/main/LICENSE), the
[third-party notices](https://github.com/coilemdev/coilem/blob/main/THIRD_PARTY_NOTICES.md) and the
[trademark terms](https://github.com/coilemdev/coilem/blob/main/TRADEMARKS.md).
