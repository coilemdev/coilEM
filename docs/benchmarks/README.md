# Benchmarks

## Compare a solve with published measurements

Open either motor under **Examples → Benchmarks** and run the **Standard** plan
without editing the design. Results shows how your run compares with the
published measurements below. The measurements are reference values, and the
app assigns no pass or fail grade.

| Motor | Line back-EMF, peak | Torque |
| --- | --- | --- |
| Robot-joint outrunner, 40 poles, 36 slots | 7.3 V at 600 rpm | 0.21 N·m at 1.27 A RMS |
| Drone outrunner, 40 poles, 36 slots, delta | 8.86 V at 1000 rpm | 1.56 N·m at 11.6 A peak per winding |

**Robot joint.** [Zhang et al., Electronics 12(2):397 (2023)](https://doi.org/10.3390/electronics12020397).
This is the app's example motor. The published back-EMF and torque imply
different magnet flux linkages, so a single model cannot match both exactly.
The magnets are N38SH, as in the paper, at the typical remanence in
Arnold's grade table (1.26 T) because the paper gives none. M350-50A steel stands
in for its 20WTG1500, and the tooth shoes are read from its cross-section.

**Drone.** [Koo and Shin, Energies 19(16):3845 (2026)](https://doi.org/10.3390/en19163845),
model B. The steel curves are read from the paper's plots, and the teeth, shoes
and magnet arc from its scale drawing. The back-EMF is the voltage between two
leads of the delta.

For earlier hardware comparisons, see the
[2005 Honda Accord hybrid motor](../hardware-validation/honda-accord-2005/real-winding-comparison/README.md)
and the [2004 Prius motor](../hardware-validation/ornl-prius-2004/first-comparison/README.md).

## Run the suite yourself

Neither suite has reference values: use them to compare machines and versions.

- [Benchmark 2.1](../BENCHMARK_2_1.md) covers 66 motors and 207 cells, meshed by
  MagnetoMesh. The [report for coilEM 0.7.0](0.7.0/README.md) has motor plots,
  values and curves from Windows and Apple Silicon.
- [Benchmark 2.0](../BENCHMARK_2.md) covers 29 motors and 124 cells, meshed by
  MagnetoMesh. The [Windows report for coilEM 0.6.1](0.6.1/README.md) was made
  with Gmsh. It has motor plots, values and curves.

[Validation](../VALIDATION.md) records what earlier qualifications covered, by
motor type and output.
