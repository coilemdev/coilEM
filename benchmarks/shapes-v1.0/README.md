# Surface magnet development suite

These cases exercise the two flat-backed surface magnet profiles, bread-loaf and rectangular. Both are experimental and stay hidden unless `COILEM_EXPERIMENTAL_SHAPES=1` is set. The suite is a development check, independent of the registered A–F benchmark. A development run does not qualify a shape, and its results are not published.

## Preview on macOS

Use the [source build instructions](../../README.md#build-from-source) from this branch. Start the backend with the experimental geometry switches enabled.

```sh
COILEM_EXPERIMENTAL_SHAPES=1 COILEM_SHARED_GEOMETRY=1 .venv/bin/python -m uvicorn backend.public_main:app --host 127.0.0.1 --port 8000
```

In a second terminal run `cd frontend && npm ci && npm run dev`. Open the [inner rotor](http://127.0.0.1:5173/?example=inner-bread_loaf) or [outer rotor](http://127.0.0.1:5173/?example=outer-bread_loaf), then switch between 2D and 3D. The development shortcuts use the [two sample designs](../../frontend/src/public/surfaceExamples/). FEMM is only used for reference comparisons.

Full-motor Gmsh solves of bread-loaf designs use a conforming sliding air gap. The rotor turns on a rigid mesh and the stator stays fixed. Only the central strip is reconnected between angles. The strip covers the rotor's half of the gap. The mesher's graded air stays on the stator half, so the cells at each slot corner keep their refined size. Sector requests keep the previous meshing path.

## Using an experimental design

Set `COILEM_EXPERIMENTAL_SHAPES=1` in the process loading the design. Add these fields to the existing rotor section for a bread-loaf block.

```json
{
  "magnet_shape": "bread_loaf",
  "magnet_width_mm": 12,
  "magnet_thickness_mm": 3,
  "magnet_edge_thickness_mm": 1.2,
  "magnet_seat": "flat"
}
```

For a rectangular block, set `magnet_shape` to `rectangular` and remove the edge thickness. The seat defaults to flat on an inner rotor and round on an outer rotor. Width is the straight block width. The existing embrace entry remains advisory. For half-width *h* and centre-to-edge thickness difference *s*, the front radius is *(h² + s²) / (2s)*. The rise must be positive and less than the half-width.

Only surface mounting is supported. With experimental geometry enabled the Rotor & Magnets panel switches between Arc, Bread-loaf and Rectangle. Changing shape preserves the minimum air gap, width and centre thickness. Both 3D views extrude the same steel and magnet contours used in the 2D preview.

For an inrunner, nominal rotor radius *r* and centre thickness *t* give a swept radius *R = r + t*. The flat back sits at *min(r, sqrt(R² − h²) − e)*, where *e* is edge thickness (equal to *t* for a rectangle). This lets either the crown or a corner set clearance. For an outrunner the flat back sits at half the nominal rotor ID and the closest point is the centre of the face. The two fixtures preserve 1.50 mm and 0.70 mm respectively. The actual iron radius at a flat seat corner is the hypotenuse of the seat distance and half-width.

Flat seats contact the whole back of the magnet. A round can touches both back corners. A round inner rotor touches the centre of the back. Air fills each remaining wedge. The circular sliding interface lies in air, 0.1 mm beyond the inner block envelope or 0.05 mm inside the outer one. The physical clearance uses the magnet envelope. In the product each pole keeps its uniform magnetization. The generic builder also supports radial magnetization.

## Reproducing the native runs

The native lanes (`standard`, `fine` and `cogging`) run from this tree. The reference lanes, the replay's reference mode and the scorer need reference tools that are not part of this tree, and stop with a message that says so.

Use a separate empty directory outside the checkout, a release build of the matching Magneto2D sources and Gmsh.

```powershell
$env:COILEM_EXPERIMENTAL_SHAPES = '1'
$env:COILEM_SHARED_GEOMETRY = '1'
$env:RAYON_NUM_THREADS = '2'
$work = Join-Path $env:TEMP ("shapes-" + [guid]::NewGuid())
cargo +1.94.0 build --release --locked --manifest-path solvers/magneto2d/Cargo.toml --target-dir "$work/target"
$env:COILEM_MAGNETO2D_BINARY = "$work/target/release/magneto2d.exe"
foreach ($lane in 'standard','fine','cogging') {
    python -m tools.shape_benchmark "$work/matrix" $lane --workers 2
    if ($LASTEXITCODE) { throw "Failed $lane" }
}
```

With the reference lanes collected as well, `python -m tools.shape_score` recomputes the report, and its `--check` verifies raw hashes, point counts, configurations, solver identities, angle grids and current integrals. A reproducible failed comparison still fails its numerical gates. Read each case's status separately. Keep measurement outputs out of the repository.

[spec.json](spec.json) fixes the design overrides. Each shape runs on both layouts at zero and 10 A peak, with 48 equally spaced electrical positions. The outer fixture exercises shoes and two layers. The independent inner model draws lines and arcs directly from dimensions at 7.5 electrical degrees. It shares material, winding and block assignment conventions with the generated model. Compare the solved areas of all regions, signed torque and the three-phase flux vector.

The measurement uses full-machine per-angle solves, clockwise rotor torque from weighted stress, N42 and the M350-50A B-H curve. Use the Phase F voltage derivative, A–C amplitude gates and loaded d/q flux gates. Cogging uses 24 intervals and an independently meshed closing point, with the Phase E floor of 0.5% of loaded reference torque. Standard-to-fine mean torque and ripple limits are 2% and 5 percentage points. Identical element counts leave refinement unproven.

Stator losses use each solver's own element fields from the curl of planar Az and the same harmonic loss law. The 23 resolved harmonics are retained separately for diagnosis. Phase G limits apply to hysteresis, eddy and total stator iron loss (10% or 1 mW) and to phase resistance and DC copper loss (1%). The DC reference uses FEMM winding areas, centres and circuit currents with the design's end-turn and wire assumptions. This suite does not measure rotor loss.

## Grading the cogging replay

`tools.shape_replay` runs the ten bread-loaf designs natively. Where the reference tools are present it also runs them in the reference solver, and `compare` grades one run against the other.

```sh
python -m tools.shape_replay check
python -m tools.shape_replay sliding ../loaf
python -m tools.shape_replay remesh ../loaf
```

A design passes when peak to peak and the first harmonic are each within 1% of the reference value or within the reference's own uncertainty, whichever is larger. That uncertainty is the largest of the difference between the reference's rotor and gap integrals, its period closure error and, with `--periods`, its spread between periods. A design whose reference uncertainty or offset exceeds 10% of the reference peak to peak is reported as UNRESOLVED: the reference cannot test it, and it is tracked as a reference limit. Yellow (up to twice the tolerance) fails the run. The registered Phase E result is printed beside each line as acceptance.

## Dependent calculations

| Area | Handling for both blocks |
|---|---|
| Slots, layers, current density, fill and resistance | The unchanged parallel-tooth winding uses the drawn coil regions. Resistance uses the shared drawing for coil centres. |
| Air gap, magnet placement and sizing | Updated in the geometry drawer and outer gap helper. The shared builder draws each flat, crown and wedge. |
| Magnet area and volume | Use the magnet regions and stack length. No magnet mass or cost model is introduced. |
| Stator and rotor iron | Stator uses tooth and yoke fields. Fixed-material rotor motion uses tagged moving regions and the circular air interface. Only the mesh motion was checked for rotor loss. |
| Full and sector solves | Remeshed Gmsh positions carry explicit rotor state and magnetization. An annular fixed-mesh reclassification is invalid. Cache identity includes shape, seat, edge and layout. |
| Preview, estimate and reports | Shared regions, physical clearance, resolved seat, requested dimensions and experimental marking. The diagnostic IPM construction view excludes SPM. |
| Thermal network, analytical benchmark and Elmer | Unsupported for these blocks. Imported geometries, buried magnets and HoleM50 cannot select them. |
| Design view and slots | Opt-in surface profile selection with a bread-loaf edge field, saved files and 2D and 3D previews. Non-default product slots are reserved and refused until their builders exist. |
