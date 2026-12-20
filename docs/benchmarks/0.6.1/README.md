# coilEM 0.6.1 · Windows Benchmark 2.0

[Motor plots and tables (PDF)](windows-x86_64.pdf) · [Tables (Markdown)](windows-x86_64.md) · [Values and curves (JSON)](windows-x86_64.json)

This report covers all 124 operating points across 29 motors in [Benchmark 2.0](../../BENCHMARK_2.md).
Each case pairs a motor with one operating point. The results describe a
Magneto2D run on Windows. The suite has no reference values, accuracy
thresholds or pass criteria.

| Run detail | Setting |
| --- | --- |
| Measured source | [`9ffcc4028c35ec6375a3d9106f5d8377c2bde017`](https://github.com/coilemdev/coilEM/commit/9ffcc4028c35ec6375a3d9106f5d8377c2bde017) |
| Platform | Windows 11 x86-64, Python 3.12.13 |
| Solver | Magneto2D 0.6.0, weighted stress tensor torque |
| Geometry | Shared builders, coordinates rounded to nine decimal places in millimetres |
| Dependencies | Gmsh 4.15.2, meshio 5.3.5, NumPy 2.4.6, Pydantic 2.13.4 |
| Mesh | The 20 distributed-winding cases use Very fine. Each case records its mesh setting and element count. |

## Run the full suite

With coilEM 0.6.1 installed, choose a new output directory and run the following commands.

```sh
coilem --version
coilem benchmark --suite 2.0 --list
coilem benchmark --suite 2.0 --out benchmark-2-full
```

For an interrupted run, keep the same installation and geometry settings and
use `coilem benchmark --resume --out benchmark-2-full`. The smoke, quick and
time-budget options each select a subset.

## Reproduce the measured checkout on Windows

To use the exact source measured here, start in a fresh PowerShell session
with Git, Python 3.12 and the Rust MSVC toolchain available. The recorded
build used Rust 1.95.0. Leave the geometry environment variables unset.
The commands below keep the virtual environment and run output outside
the source directory.

```powershell
git clone https://github.com/coilemdev/coilEM.git coilem-061
Set-Location coilem-061
git checkout --detach 9ffcc4028c35ec6375a3d9106f5d8377c2bde017
py -3.12 -m venv ..\coilem-061-env
$python = (Resolve-Path ..\coilem-061-env\Scripts\python.exe).Path
& $python -m pip install -r requirements.lock
& $python -m tools.release.artifacts magneto2d --target x86_64-pc-windows-msvc --out ..\coilem-061-native
$env:COILEM_MAGNETO2D_BINARY = (Resolve-Path ..\coilem-061-native\magneto2d.exe).Path
& $python -m backend.launcher benchmark --suite 2.0 --out ..\benchmark-2-full
```

## Compare a case

Open `benchmark-2-full/report/grid_report.pdf` to inspect the plots.
For a numerical comparison, match a case ID such as
`ipm_vshape_8p12s@rated` in your `report/grid_results.json` with the same
ID in [the published JSON](windows-x86_64.json). Under `cells`, compare
`config_sha256` first. A matching hash identifies the same motor
configuration and operating point.

Compare `values`, `curves` and `mesh_elements` for that case. Mesh generation
can vary across platforms even for identical requests. A matching element
count alone does not establish identical nodes and connectivity. For
quantities close to zero, report the absolute difference in physical units.
Runtime also depends on hardware and other workloads.
