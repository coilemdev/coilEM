# coilEM 0.7.0 · Benchmark 2.1 on Windows and Apple Silicon

This report covers all 207 cells of [Benchmark 2.1](../../BENCHMARK_2_1.md). A cell is
one of its 66 motors at one operating point. Both computers solved every cell, with
meshes made by MagnetoMesh, the mesher of new designs in 0.7.0. The suite has no
reference values, accuracy thresholds or pass criteria.

| Computer | Motor plots and tables | Tables | Values and curves |
| --- | --- | --- | --- |
| Windows x86-64 | [PDF](windows-x86_64.pdf) | [Markdown](windows-x86_64.md) | [JSON](windows-x86_64.json) |
| Apple Silicon | [PDF](macos-arm64.pdf) | [Markdown](macos-arm64.md) | [JSON](macos-arm64.json) |

| Run detail | Setting |
| --- | --- |
| Measured source | [`4dc465dfded66e303a74d7c0e0f69c2ed16420ed`](https://github.com/coilemdev/coilEM/commit/4dc465dfded66e303a74d7c0e0f69c2ed16420ed), tag `v0.7.0`. Each computer built a wheel from it and installed that. |
| Computers | Windows 11 x86-64, Python 3.12.15 · macOS 27.2 on Apple Silicon, Python 3.12.13 |
| Solver | Magneto2D 0.7.0, weighted stress tensor torque |
| Mesher | MagnetoMesh 0.3.1 |
| Dependencies | meshio 5.3.5, NumPy 2.4.6, Pydantic 2.13.4; Gmsh 4.15.2 installed but not used |
| Mesh | Normal. The 24 cells of the six motors with a distributed winding use Very fine, and so do the six repeated cogging solves. Each cell records its mesh setting and element count. |

The files include solve times. Do not use them to compare the computers: the Mac
ran partly on battery.

## How closely the two computers agree

The table gives the largest difference between the two computers over all cells
that have the quantity.

| Quantity | Cells | Largest difference | In cell | Windows | Apple Silicon |
| --- | ---: | ---: | --- | ---: | ---: |
| Mean torque | 135 | 0.02 % | `ipm_flat_4p12s_micro@angle_60` | 11.236 mN·m | 11.239 mN·m |
| Back-EMF fundamental | 66 | 0.0015 % | `ipm_vshape_8p12s_deep_apex@open_circuit` | 1.4140 V | 1.4140 V |
| Cogging torque, peak to peak | 72 | 0.8 % | `ipm_flat_4p12s_micro@open_circuit` | 1.4850 mN·m | 1.4731 mN·m |
| Torque ripple | 135 | 1.9 % | `spm_outer_14p12s_drone_bread_loaf_constant_tooth@rated` | 6.5416 % | 6.4196 % |
| Peak tooth flux density | 201 | 1.1 % | `ipm_flat_8p12s_fsae_angled_pocket@rated` | 0.54380 T | 0.54977 T |
| Peak yoke flux density | 201 | 0.23 % | `spm_8p12s_shoed@open_circuit` | 1.2346 T | 1.2375 T |

The meshes differ slightly between the two, so small differences are expected. Close
agreement shows that a solve can be repeated on another computer. It does not
show how accurate the solve is.

## Small cogging torque

A cogging torque below 2 % of the rated torque is close to what the mesh itself
adds. For six motors in that range, the cogging torque is solved a second time on
the Very fine mesh. Use the Very fine value. These are the Apple Silicon values,
peak to peak in mN·m:

| Motor | Normal | Very fine | Normal against Very fine |
| --- | ---: | ---: | ---: |
| `spm_outer_30p27s_hub` | 49.88 | 45.42 | +9.8 % |
| `spm_outer_14p12s_drone_bread_loaf_thin_edge` | 0.8287 | 0.8099 | +2.3 % |
| `spm_outer_28p24s_multirotor_u_slot_narrow_mouth` | 2.094 | 2.118 | -1.1 % |
| `spm_8p12s_shoed_parallel_slot_narrow_mouth` | 130.2 | 131.2 | -0.8 % |
| `spm_8p12s_shoed_round_bottom_narrow_mouth` | 140.5 | 141 | -0.3 % |
| `spm_8p12s_shoed_constant_tooth_narrow_mouth` | 183.2 | 183.1 | +0.0 % |

## Magnet and slot shapes

37 of the 66 motors use a magnet or slot shape that the 0.7.0 app does not
offer yet. `coilem benchmark --suite 2.1` turns these shapes on for its own run.
[Benchmark 2.1](../../BENCHMARK_2_1.md#shapes) describes them.

## Run it yourself

With coilEM 0.7.0 installed, start with the short selection of 27 cells:

```sh
coilem --version
coilem benchmark --suite 2.1 --smoke --list
coilem benchmark --suite 2.1 --smoke --out benchmark-2.1-smoke
```

`--list` shows the selected cells with their expected times and solves nothing.
For all 207 cells, leave out `--smoke` and choose a new output folder:

```sh
coilem benchmark --suite 2.1 --out benchmark-2.1-full
```

To continue a run that stopped, keep the same installation and use
`coilem benchmark --resume --out benchmark-2.1-full`.

## Compare a cell

Open `report/grid_report.pdf` in your output folder to see the plots. To compare
numbers, find a cell such as `ipm_vshape_8p12s@rated` in your
`report/grid_results.json` and in the JSON file above for your kind of computer.
Under `cells`, compare `config_sha256` first. A matching hash means the same
motor, operating point and mesh settings.

Then compare `values`, `curves` and `mesh_elements`. The same settings can give a
slightly different mesh on another kind of computer. For values close to zero, such
as the mean torque at no current, compare the difference in N·m, not in percent.
