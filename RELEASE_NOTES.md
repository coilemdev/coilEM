# coilEM 0.8.0 Developer Preview

[coilEM 0.8.0](https://github.com/coilemdev/coilEM/releases/tag/v0.8.0)
bundles Magneto2D 0.8.0. See the [release status](PUBLICATION_STATUS.md#080-publication)
for what was tested and published.

**Saved runs keep their recorded values. A new solve can give different ones.**
Solve the two-pole surface-magnet motors described below again. In other motors,
a new mesh or newly included losses can also change the results.

coilEM 0.8.0 adds the losses that 0.7.0 left out, turns every calculated loss
into heat, and gives the efficiency at the temperature the motor runs at. The
thermal estimates are experimental. The following changes build on 0.7.0.

**coilEM is now licensed under the Apache License 2.0.** You may use, change and
ship it, also inside closed products, as long as you keep the license and the
notices that come with it and mark the files you changed. Version 0.7.0 and earlier stay under
AGPL-3.0-or-later. The coilEM name and logos are not part of the license; see
the [trademark terms](TRADEMARKS.md).

**Solve two-pole surface-magnet motors again.** When their magnets, or the gaps
between the magnets, are 117° or wider, earlier versions could leave small breaks
in the mesh around them, with either mesher. The magnet flux and the back-EMF
then came out too low. Saved results keep the old values until you solve the
motor again.

**Efficiencies can be lower than before.** A run with a wire and sinusoidal
current now counts the AC loss of its winding, and a run with **Rotor iron
loss** counts the loss in its magnets. The motor is the same. The loss was
missing.

**Solves use less memory when little is free.** coilEM works on up to eight
rotor positions at once. It now looks at the free memory first and takes fewer
when eight do not fit, and it keeps fewer meshes in memory between solves. The
solve then takes longer and says so; the results are the same. A solve still
needs room for one rotor position. On Windows, the helper processes of a solve
also reserve far less memory. If memory still runs out, coilEM, if possible,
retries with one position at a time. If that fails too, it says what you can do
instead of reporting an unknown error.

**See how hard a run pushes its magnets backwards.** Every run with current now
shows the reverse field in its magnets on Results, in the PDF and in the CSV: how
much of the magnet volume is above 400, 600, 800, 1,000 and 1,200 kA/m, at the
run's magnet temperature, with the grade's HcJ beside it. It uses the positions
the run solved anyway. The result is experimental and gives no safe or unsafe
verdict, because coilEM has no data for where a grade starts to lose strength.

**Torque-speed maps and thermal curves finish sooner.** Every point of a map used to
draw and store the field at all its rotor positions, although no page shows it. Now
only the run itself does. A **Preview** map of a small motor takes about 80 seconds
instead of 140 on an Apple Silicon Mac, and no longer writes several GB to the disk.
The field playback of your last runs also stays ready. A map used to remove the
oldest of them, and coilEM drew them again when you opened the run. Working out
the torque-speed curve and the efficiency map from the solved points also takes
about 40 % less time. Every torque, loss and efficiency is the same.

**The saved geometry of a motor with the rotor outside has the right air gap.** The
record used the formula of an inner rotor and gave the robot-joint example a gap of
−14.55 mm instead of 0.5 mm. No result used that number. Such a motor is meshed once
more, because the record is part of what identifies a saved mesh. The 3D view's
controls now also fit a 1280 pixel wide window.

**See the field while the motor is still being solved.** The Solve page opens
**Field solution** as soon as the first rotor position is solved, while the other
meshes are still being made. The field then follows the sweep, with the angle and
the torque of the position it shows, and the torque chart marks that position.
Zoom and layers stay when the finished result arrives. If you open **Geometry** or
**Mesh** during the solve, the page stays there. The results are the same.

**Torque and back EMF appear while the motor is being solved.** The Run plan shows
the newest torque with its angle and draws both curves as positions are solved, on
the axis of the whole sweep, with gaps where positions are still to come. Every
value shown is already the final one. The back EMF of a position appears once the
positions on both sides of it are solved.

**coilEM no longer uses Gmsh, and Linux needs no extra system libraries.** Motors,
Halbach arrays, lessons and every benchmark are meshed by coilEM's own MagnetoMesh.
Gmsh and five packages that came with it are no longer part of the installation, and
the source no longer has a path that runs it. On Linux, coilEM used to stop at the
start when a library that Gmsh needs was missing. The setting `COILEM_MESHER` is gone.

**The hidden LRK reference motor is gone.** Versions 0.5.5 to 0.7.0 carried the
drawing and the steel curves of a published 12-slot / 14-pole outrunner. It was never
in the menu, because its source names no license for the data. A design saved with it
no longer opens and says why. No other motor is affected.

**The benchmark is meshed by MagnetoMesh.** That now includes Benchmark 2.0, which was
meshed by Gmsh through 0.7.0, so its values can differ slightly from an earlier run.
`--mesher gmsh` is gone. `coilem benchmark --resume --list --out FOLDER` still lists an
older run, and its report stays as it is. To solve the same cells again, start a new run
in another folder.

**Halbach arrays solve about four times as fast.** A solve spent most of its time checking its own result file number
by number. It now looks at long lists of numbers in one pass, and still checks every value. A **Fine** round array
takes about 7 seconds instead of 27 on an Apple Silicon Mac. The results are the same.

**The magnifier starts off.** The field of a new solve opens without it; turn it on
under **More**. The **Field data** card beside the motor comes and goes with the
magnifier.

- **Every loss, part by part.** Results lists copper in the stack and in the end
  turns, winding AC loss, stator iron, rotor iron, magnets and mechanical loss.
  A loss that the run did not calculate says why and is never shown as zero.
  Compare, the PDF and CSV reports, the command line and the Python client
  (`result.losses`) give the same list.
- **Winding AC loss.** Skin and proximity loss in round wire, worked out from the
  solved slot field at no extra solve. It is at the operating point, in the
  efficiency map and in the thermal torque curve. It needs a wire and sinusoidal
  current, and leaves out the end turns and currents that circulate between
  parallel strands. Where the wire is too thick for the method, the run keeps its
  efficiency and says that it reads too high without this loss. See
  [AC winding loss](docs/VALIDATION.md#ac-winding-loss).
- **Magnet loss.** **Rotor iron loss** now also gives the eddy-current loss in the
  magnets, corrected for short magnets. Each magnet counts as one solid piece
  unless you say how it is cut: under **Magnet loss** in the rotor section of
  Design, in the design file or in the Python client. The magnets' resistivity
  can be entered there too. The estimate leaves out the field of the eddy
  currents themselves, so it reads high at high speed, and from 5% up it says up
  to how much. See [Magnet loss](docs/ROTOR_IRON_LOSS.md#magnet-loss).
- **Rotor iron and magnet loss take fewer solves.** coilEM solves only the part of
  a turn that repeats, and checks that it closes. Torque-speed maps solve these
  losses at nine points and check the estimate for the others. If a check
  fails, everything is solved.
- **Mechanical loss can follow the speed.** Enter the speed at which you know the
  loss and the share that is air drag. The bearing part then grows with speed and
  the air drag with speed cubed. Without these two values the loss stays the same
  at every speed, as before.
- **Each loss heats its own part.** In the thermal estimate, winding AC loss heats
  the slots, rotor iron loss the rotor steel and magnet loss the magnets, at one
  operating point and along the torque curve. The record names any heat it is
  missing. Where the wire is too thick for the AC loss method, the torque curve
  gives no continuous torque and says why.
- **Efficiency at running temperature.** Results → Thermal can solve a run again
  at the temperatures that its own losses give, and shows its efficiency beside
  the run as solved. A motor that would overheat gets no efficiency, only the
  reason.
- **Efficiency map at running temperature.** The thermal torque curve comes with a
  map over speed and torque and the continuous torque line on it. Stripes mark
  points the motor can hold only for a short time, and grey cells have no
  efficiency. Select a cell to see why. Where the motor can hold a torque, coilEM
  checks that speed with a direct solve. A speed that fails the check gets no
  efficiency at all, in the PDF and CSV reports too. The map is also in
  `coilem thermal-curve` and in `coilem.thermal_curve`. Calculate a saved torque
  curve again to get its map.
- **The lessons mesh with MagnetoMesh.** They no longer need Gmsh. Some of their
  numbers change a little. The cogging torque of the lesson motor drops from 1.92
  to 1.75 N·m, nearer to what much finer meshes give.
- **Average fields in the lessons no longer depend on the mesh.** The mean field in
  a gap, outside the magnets and in the steel, and the steel's busiest tenth, are
  now counted by area instead of by number of elements, so small elements at a
  corner no longer pull them. No torque, loss or temperature uses these figures.
- **Every motor is meshed with MagnetoMesh.** The choice of Gmsh under **Mesher** is
  gone. A design file that names Gmsh, or an older one that names no mesher, still
  opens and solves, and its run notes that MagnetoMesh made the mesh. Its values can
  differ slightly from an earlier Gmsh run. The Python client and the command line
  do the same: a request that names no mesher used Gmsh before. Saved runs keep
  their results and still show the mesher they used. **Efficiency at running
  temperature** says so when the run as solved and its warmed-up values come from
  different meshers.
- **The optional Elmer solver is gone.** Only installs with `COILEM_ENABLE_ELMER=1`
  offered it. A design, run setup or request that names Elmer still opens and
  solves: Magneto2D solves it, and the run or the app says so. Its values can differ
  slightly from an earlier Elmer run. Saved Elmer runs keep their results. The
  `COILEM_ELMER_` settings no longer do anything.
- **The experimental Triangle mesher is gone.** Only installs with the optional
  Triangle package offered it. A design that names Triangle still opens and solves:
  MagnetoMesh meshes it, and the run says so. Its values can differ slightly from an
  earlier Triangle run. Saved Triangle runs keep their results and the name of their
  mesher. The `coilem[triangle]` extra no longer exists.
- **Experimental now means one thing: our benchmarks have not covered it.** The
  start page labels only exceptions, so V-shape IPM motors and outrunners carry no
  label there. A V-shape design with a V angle of 45° to 75° no longer carries the
  label. As for other motors, its winding, steel and full-motor solve must be ones
  the benchmark covers. The robot-joint outrunner and the Pyleecan Prius and Prius
  Gen 4 designs under **Examples → Benchmarks** lose it too. Outrunners with
  six-step (BLDC) drive keep it. So do the cogging torque, flux linkages,
  inductances and magnet temperature derating of V-shape and Prius designs. No
  result changes.
- **MagnetoMesh is no longer called experimental.** The Experimental label stays on
  one-sector solves and the experimental shapes. Cogging torque
  below about 2% of the loaded torque, and torque ripple, still need the Very
  fine mesh.
- **Halbach arrays use MagnetoMesh.** Round and linear arrays are meshed with
  MagnetoMesh instead of Gmsh. Their fields change slightly. In linear arrays the
  weak side changes most, because its field is small. The array on the start page
  is solved again with it.
- **A clearer analysis list.** Every analysis on the Solve page has a small
  drawing of what it finds, and the whole row is the button. What an analysis adds
  to the run is behind its **i** instead of below it.
- **The example motor comes first.** **Use Example Motor** is now the main button on
  the start page, before **Start a design**.
- **The mesh on screen always belongs to the open design.** If another design was
  loaded while the last one was still being meshed, the old mesh could appear under
  the new name. Results were not affected: a run never used that mesh.
- **The guided setup keeps its place.** A click on **Next** right after the last
  material, while the motor was still being redrawn, sent the guide back to its
  first step. **Next** now waits for the drawing.

## Known limitations

The new losses, the thermal estimate and the running-temperature efficiencies
are experimental. They depend on the cooling values you enter and have not been
validated against measured motor efficiency. The known limitations of 0.7.0,
listed below, still apply, except that magnet loss and winding AC loss are now
calculated.

# coilEM 0.7.0 Developer Preview

[coilEM 0.7.0](https://github.com/coilemdev/coilEM/releases/tag/v0.7.0)
bundles Magneto2D 0.7.0. See the [release status](PUBLICATION_STATUS.md#070-publication)
for publication details. The following changes build on 0.6.2.

- **A robot-joint motor to start with.** **Use Example Motor** now opens a
  40-pole, 36-slot outer-rotor motor of a robot joint
  ([Zhang et al., Electronics 12(2):397](https://doi.org/10.3390/electronics12020397)),
  and the landing page draws it, solved. The 8-pole, 12-slot motor it replaces
  is still under **Examples** and behind the **SPM** tile.
- **Robot-joint motors look like joint motors in 3D.** An outer-rotor motor
  whose stator bore is at least 70% of its stator diameter, such as the
  robot-joint motor, opens in 3D as the landing page draws it: a wide opening, a
  bolted stator hub, the windings and magnets in view, and a vented bell that
  carries the rotor from behind. Move **Outside in** to the right, or use
  **Parts**, to add its bearings, hollow shaft, closed rotor cover with an output
  bolt circle, and finned rear housing with a three-pin phase connector. The air
  gap's tinted film is in **Parts** too. Other outer-rotor motors keep the open,
  spoked bell. These parts are illustrative and do not change the solve.
- **Smoother round parts in 3D.** Shafts, rotors, housings and bearings are
  shaded as true curves. They used to show flat bands.
- **N38SH magnets.** The new grade uses the typical remanence (1.26 T), coercivity
  and temperature coefficients in Arnold's grade table, and is rated to 150 °C.
  The robot-joint motor uses it, because its authors did.
- **Published measurements beside your results.** The robot-joint motor and the
  36-slot drone outrunner were built and measured by their authors. Solve either
  one unedited and Results shows the measured back-EMF and torque next to
  coilEM's, with the difference. The new
  [benchmarks page](docs/benchmarks/README.md) lists the measurements and sources.
- **New designs start with MagnetoMesh.** Magneto2D uses this native Rust
  mesher for new designs, the robot-joint starter and the SPM 8p/12s example.
  On some motors, including the starter, MagnetoMesh creates more elements
  than Gmsh. These solves take longer and use more temporary disk space.
  To repeat a Gmsh run, select **Gmsh** in the advanced Solve settings.
  Saved designs keep their choice. Files and API requests without a mesher
  still use Gmsh, as do Halbach arrays, lesson fields and Elmer.
  MagnetoMesh retains its experimental status. The existing public benchmark
  qualification covers Gmsh only.
- **Shear stress, mass and torque per kilogram.** Results, Compare, the PDF and
  CSV reports and the Python client gain the air-gap shear stress in kPa, the
  active mass (steel, magnets and winding, without shaft, housing or bearings)
  and the torque per kilogram of it.
- **Motor constant Km.** Results, Compare, the PDF and CSV reports, the command
  line and the Python client gain Km in N·m/√W: the torque a motor makes per
  square root of its copper loss. It is at the run's winding temperature;
  hover over it in Results for the value at 20 °C. A run without load or with
  six-step current has none. Compare now keeps three significant figures for the
  torque constant of a small motor.
- **A note on very small cogging.** When a run's cogging torque is under 2% of
  its loaded torque and the mesh is not Very fine, Results says to solve again
  with the Very fine mesh to confirm it. Cogging that small depends more on the
  mesh than the other results do.
- **The magnifier always shows the motor.** With the pointer off the motor, the
  enlarged view in Solve shows slot 1, at 0°, instead of an empty panel. Hover
  over the motor to magnify another place.
- **A spinning field stays sharp when you zoom in.** While the field played, a
  zoomed view, the sector view and the magnifier enlarged saved pictures, which
  looked blurred, with thick field lines. They now draw the solved mesh and field
  at full resolution, as when paused. The first loop starts with the pictures and
  turns sharp once all its positions are loaded, usually within a few seconds. A
  loop that would take more than 256 MB of memory keeps the pictures.
- **The magnifier shows the magnets.** With **Magnets** or **PM reference** on,
  the enlarged view in Solve now has the magnets and their N and S labels too,
  as the main view does.
- **A smaller 3D view in Design.** The live 3D view in the lower left is half as
  wide and half as high, so it covers less of the motor. Click it to open the
  full 3D view, as before.
- **Slots and rotors that cannot be built are refused in Design.** Tooth shoes
  have to leave 0.1 mm of slot opening. The experimental HoleM50 rotor is
  refused when its magnets or pockets cross each other, the next pole or the
  shaft, or when W1 or H4 is above 0, which coilEM does not draw correctly yet.
  Such rotors used to pass Design. MagnetoMesh then failed on them and Gmsh
  never finished. The message names the dimension to change.
- **Magnets that almost touch are refused in Design.** Neighbouring arc magnets
  have to touch or stand at least 0.01 mm apart, because the sliver of air
  between them cannot be meshed. The message gives the widest magnet that fits.
- **Four-pole ring magnets solve.** A motor with four poles whose magnets touch
  could not be meshed with either mesher. The rotor surface is now drawn with
  the magnets' own corners on it.
- **Benchmark 2.1.** `coilem benchmark --suite 2.1` solves the motors of Benchmark
  2.0 and 37 more with the experimental magnet and slot shapes. It is meshed by
  MagnetoMesh, and Benchmark 2.0 still by Gmsh; the new `--mesher` option picks
  either one for either benchmark. The cogging torque of six motors where it is
  very small is solved on the Very fine mesh too, and the report gives both
  values. See [Benchmark 2.1](docs/BENCHMARK_2_1.md).
- **The benchmark needs less memory.** Its Very fine solves could need more than
  15 GB, and on a 16 GB computer the overflow could fill the disk. The command
  now keeps only what a later solve needs, and with less than 40 GB of memory it
  solves fewer rotor positions at once on that mesh. The results are the same.
- **Rotor iron loss works with MagnetoMesh.** With this mesher, 0.6.2 reported
  the optional rotor iron loss as unavailable for some motors that it can
  calculate with Gmsh. Both meshers now support the same motors.
- **A solve in the app keeps less in memory.** It held the field picture of every
  rotor position until it ended. Now it keeps only the first and reads the
  others from disk. The results are the same.
- **No more "Not publicly qualified".** That label described the build, not the
  design. Results and reports link to the benchmarks instead. A design or an
  output with its own reason to be Experimental still says so.

## Known limitations

The known limitations of 0.6.2, listed below, still apply.

# coilEM 0.6.2 Developer Preview

[coilEM 0.6.2](https://github.com/coilemdev/coilEM/releases/tag/v0.6.2)
bundles Magneto2D 0.6.2. See the [release status](PUBLICATION_STATUS.md#062-publication)
for publication details.

- **Fourth-generation Prius traction motor as a reference.** Under
  **Examples → Benchmarks**, **Prius Gen 4 8p48s · Peak torque** opens the
  motor of Gierczynski et al.,
  [Energies 2024, 17(19), 4796](https://doi.org/10.3390/en17194796) (CC BY
  4.0), built from the paper's one-pole drawing and steel curve: 8 poles of
  three magnets each, 48 slots and a hairpin winding. Its geometry, winding
  and materials are fixed. The operating point and the accuracy are set in
  Solve, with the magnets at 20 or 40 °C, the temperatures of the paper's
  back-EMF and torque tests. The hairpin conductors are entered as round wire
  of the same copper area: the phase resistance comes out above the paper's,
  and the extra loss of hairpins at speed is not modelled. The steel has no
  loss table, so iron loss and efficiency are unavailable. The reference is
  not one of the benchmark's motors and is not qualified.
- **MagnetoMesh, an experimental second mesher.** Under **Mesh preparation**
  in the advanced Solve settings, the **Mesher** choice gains **MagnetoMesh
  (Experimental)**, a 2D mesher written in Rust that runs inside coilEM and
  Magneto2D. Gmsh stays the default, and a design keeps using it unless
  MagnetoMesh is chosen. Each result records the mesher that made its mesh.
  Halbach arrays, the lesson fields and the Elmer solver still use Gmsh. The
  benchmark's qualification covers Gmsh only.
- **Faster hand-off of meshes to the solver.** Solve meshes reach Magneto2D as
  finished text instead of being rebuilt on the way, with either mesher. The
  results are the same.
- **Magneto2D 0.6.2.** The solver's version, 0.6.0 since coilEM 0.5.8, moves so
  that a result names the solver that made it. In this release the solver gains
  the built-in MagnetoMesh mesher, the new mesh hand-off and the magnet grade of
  the Prius reference.
- **HoleM50 rotors keep their own mesh.** Solving two variants of this
  experimental rotor in one process could reuse the first one's mesh for the
  second. Each variant now gets its own.
- **A tooth shoe as tall as the slot is refused before meshing.** On an inner
  rotor, Design and `coilem check` accepted such a stator and the solve then
  failed with a mesh-quality message. Both now name the shoe height and the
  tallest shoe that fits: it has to leave 0.5 mm of the slot for the winding,
  as an outer rotor already required
  ([#368](https://github.com/coilemdev/coilem/issues/368)).
- **Reports from a Git checkout name its own commit.** They named the commit of
  the last published snapshot. Installed packages were stamped correctly
  ([#371](https://github.com/coilemdev/coilem/issues/371)).
- **One peak flux density for a stator drawn in one part.** The published Prius
  drawings do not separate the teeth from the yoke. Results, reports and Compare
  showed "Peak tooth B 0.00 T" for them, and the whole stator's peak as the
  yoke's. They now show one value, "Peak stator B".
- **No false iron loss on a Coarse mesh.** On some motors solved as a sector,
  the Coarse mesh of the stator changed between rotor positions, and the changes
  counted as iron loss, so the loss read far too high. It now reads close to the
  Normal mesh. The Preview plan uses this mesh. Results on Normal and finer
  meshes change very little, and saved torque-speed maps are computed again.
- **Clearer names.** Results and the PDF report name the accuracy plan you
  chose when losses extend its sweep, instead of "Custom"; experimental shapes
  are named in words by the command line, the Python client and saved runs
  ([#370](https://github.com/coilemdev/coilem/issues/370)). Inset magnets that
  sit too close together are reported as a geometry problem, not a material
  one ([#369](https://github.com/coilemdev/coilem/issues/369)).
- **The outrunner's Magnet Seat explains itself.** Under the field, Design now
  says what the seat is, suggests a starting size and shows the ring wall that
  the entered value leaves. A ring that is far too thin or too thick gets a
  note, which does not block the design. The first value typed there is no
  longer replaced by the default.
- **Changed settings reach the worker processes on Linux.** With Python 3.14 or
  newer, a script that changed a `COILEM_` environment setting between two
  solves had its worker processes keep the earlier value. They now use the
  settings in force when the solve starts. The app was not affected.
- **Landing page.** The 3D motor no longer shows a shaft and front bearing.

## Known limitations

A distributed winding still needs the Very fine mesh when torque ripple
matters, with either mesher, and Fine is not enough. On an 8-pole 48-slot and a
12-pole 36-slot motor solved as a sector, the Normal and Fine meshes overstated
the torque swing. Use Very fine when you need torque ripple for these windings.

A motor solved as one sector can stop with a mesh quality error when the rotor
is very close to half a pole pitch but not exactly on it, with either mesher.
The solve stops instead of returning a wrong result. 0.6.1 does this too.
Solving the full motor avoids it.

The known limitations of 0.6.1, listed below, still apply.

# coilEM 0.6.1 Developer Preview

Published December 20, 2026 (UTC). This release bundles Magneto2D 0.6.0. See
[release status](PUBLICATION_STATUS.md).

- **Shared geometry, on by default.** The composable stator and rotor builders
  now draw every inner- and outer-rotor SPM, flat IPM and V-shape IPM design,
  on a coordinate grid of a billionth of a millimetre. The outline is the one
  0.6.0 drew: no corner moves by more than the grid. A full-circle mesh is not
  the same. On the grid Gmsh places its interior nodes differently, so results
  differ from 0.6.0 at mesh-discretization level; cogging torque is the
  quantity most sensitive to the mesh. A sector solve keeps the mesh 0.6.0
  gave it, and its results. Imported reference geometries and HoleM50 rotors
  keep their own drawing and go on the same grid. A result records the change
  in `geometry_shapes`: the drawing is `builders` and the Gmsh sizing version
  is `gmsh-sizing/2`. `COILEM_SHARED_GEOMETRY=0` keeps the 0.6.0 drawing and
  its meshes for this release; see
  [runtime settings](docs/RUNTIME_SETTINGS.md).
- **Faults of the shared geometry fixed.** With the switch on, 0.6.0 refused
  a V-shape rotor whose V angle was under about 29 degrees or over about 174,
  an outer rotor whose ring behind the magnets was 1 mm thick or less and a
  stator whose slots were 1 mm deep or less. It capped a slot at 96 % of its
  pitch where the design file allows 99.8 %, and it meshed the stator iron of
  a sector differently from one rotor position to the next. With the switch
  off, which was the default, this touched only the experimental options that
  always use the shared geometry.
- **Two refusals are kept.** The shared geometry refuses an inner-rotor stator
  whose slots are under 0.5 mm deep, and a stator whose shoes close the slot
  mouth almost completely. 0.6.0 drew both, and its mesh could then fail. The
  design preview now reports the refusal.
- **The solver takes the rotor as the mesh draws it.** Every solve already
  rebuilds the mesh at each rotor position. Magneto2D now solves that mesh as
  it is for every motor type and magnet shape. Before, it placed the arc
  magnets of an inner-rotor SPM itself and accepted other surface-magnet
  shapes only from a list of names in the solver. Results do not change.
- **Large meshes in the app.** The mesh and field views now draw large
  regions in batches. Previously, a region with more than about 466,000
  elements could disappear along with everything drawn after it.
- **Two more experimental magnet options, hidden by default.** Started with
  `COILEM_EXPERIMENTAL_SHAPES=1`, the app offers two more controls for the arc
  magnets of an SPM design. **Between magnets → Steel (inset)** fills the
  space between neighbouring magnets with rotor steel, out to the magnets'
  outer radius. It is for an inner rotor and needs at least 0.5 mm of steel
  between magnets. **Magnetization → Radial** magnetizes each magnet along
  the rotor radius at every point; Parallel, the default, gives a magnet one
  direction, along its own axis. It is for inner and outer rotors. Both are
  always drawn by the shared geometry and are solved with the rotor meshed at
  each position, as a solve is by default: a fixed-mesh rotor sweep and the
  Elmer solver refuse them. Neither is qualified, and a design that uses one
  carries an experimental warning. A design without them, its file and its
  results are unchanged.
- **Preview solves its loss sweep at 25 rotor positions.** With **Losses &
  efficiency** selected, a Preview run solves one electrical cycle. Its 24
  positions, 15° apart, fell on the same four points of the torque ripple in
  each of the ripple's six periods, so part of the ripple could be read as
  mean torque and the ripple itself could come out too small. It now solves
  25 positions, 14.4° apart, which fall on 25 different points of the ripple.
  A Preview run with losses takes about 4 % longer. Its mean torque and
  ripple can differ from 0.6.0. The `quick`
  plan of the Python client and the command line changes the same way; see
  [command line](docs/COMMAND_LINE.md). Standard, High accuracy and a Preview
  run without losses do not change.
- **Benchmark 2.0 replaces the A–F command.** `coilem benchmark` solves the 29 motors of
  the benchmark at named operating points: no current, the rated current and,
  for one motor of each class of geometry, a 30° and a 60° current angle, twice
  the current and magnets at 100 °C, plus three six-step cases. Each of the 124
  cells is one Magneto2D solve. Each worker reuses the meshes for its motor.
  The [run order](docs/BENCHMARK_2.md#run-order) prioritizes coverage.
  `--smoke` selects about 5% of the full run time and `--quick` about 25%.
  `--budget MINUTES` selects cells by estimated time. Torque uses the weighted stress tensor,
  and a loaded cell sweeps the rotor over whole torque periods. All 20 cells for distributed
  windings use the Very fine mesh, including the 16 loaded cells. The cells have
  no reference values and no verdicts. Beside the tables of its report, a run
  writes `report/grid_report.pdf`: a page for each motor with a picture of its
  cross-section, its values and its back-EMF, cogging torque and torque
  curves. Use a new output folder
  for Benchmark 2.0. Older runs can only resume with their original release.
- **Mesh records.** The solver records separate hashes for coordinates and
  triangle connectivity, together with the base rotor angle for reused
  meshes. These details appear in native sweep reports. Benchmark 2.0
  removes per-cell solver files after measurement, even with `--keep-runtime`.
  The same inputs can produce different meshes on different platforms.
- **Reproducible Windows report.** The [0.6.1 Benchmark 2.0 report](docs/benchmarks/0.6.1/README.md)
  includes the measured source commit, plots, values and curves for all 124
  cases. The CLI writes your own run to the output directory you choose.
- **Clearer trust section in the README.** The README, which is also the PyPI
  project page, no longer says that every release is compared with FEMM or
  shows the qualification table as if it applied to this release. It says that
  every electromagnetic result in this build is Experimental, that phase
  resistance and copper loss with a chosen wire stay Qualified, and moves the
  table of what the `5e6fab2` record covered to
  [Validation](docs/VALIDATION.md#qualification-status).

## Known limitations

The shared geometry is on by default but has no published benchmark
qualification yet.

For now a distributed winding needs the Very fine mesh for accuracy. Its
torque has sharp spikes as the magnets pass the slots, and on the Normal mesh
they come out too large: the mean torque and the torque ripple move with them.
The benchmark solves its distributed-winding motors on the Very fine mesh for
that reason.

The other known limitations of 0.6.0, listed below, still apply.

# coilEM 0.6.0 Developer Preview

Published December 18, 2026 (UTC). This release bundles Magneto2D 0.6.0. The
solver keeps the version number it had in 0.5.11, but its Newton solve is new;
see the first item.

- **One field solver for every motor.** Motor solves now run on the shared
  Newton field solver, which does not depend on the motor topology. Current
  continuation, the convergence criteria, the line search controls and the
  Picard fallback are kept. Newton corrections use the linear solver you
  selected and reuse the symbolic factorization of the first solve. Design
  files keep their format and explicit Picard settings still apply. Results
  can differ from 0.5.11 at convergence-tolerance level.
- **Shared geometry, off in this release.** One set of composable stator and
  rotor builders can now draw inner- and outer-rotor SPM, flat IPM and V-shape
  IPM designs for the mesher and the solver. 0.6.0 still draws every existing
  design with the same code as 0.5.11. The shared geometry is planned to be
  turned on in the release after 0.6.0, once it is qualified.
  `COILEM_SHARED_GEOMETRY=1` turns it on for testing; results made that way
  are not qualified.
- **Results say what drew and meshed them.** A Magneto2D run records each
  shape's id, status and version, whether the product drawing or the shared
  builders drew it, and the mesher with the version of its sizing rules
  (`geometry_shapes` in the run's metadata). A reference test fails when an
  outline or a mesh size changes without its version changing.
- **Field lines.** **Show → Field lines** draws flux lines over the field in
  the Solve view, paused and while playing. During playback the arrowheads are
  spaced across the image, so the lines stay readable. A run saved by an older
  version may need its playback regenerated before lines show while playing.
- **A winding layout you can trace.** **Design → Layout** draws the wiring as
  three phase columns with the wye or delta connection, including a wye's
  neutral. The controls below it highlight one phase or one parallel path and
  switch slot numbers, end turns, current direction, coil order and leads on
  or off. They also give slots per pole per phase, the winding factor with
  its distribution and pitch parts, the path counts that split the coils
  evenly and the line-to-line resistance. Click a coil in the ring or in the
  wiring to trace it in both. **Winding table (.csv)** downloads every coil
  with its phase, path, slots, layer and turns.
- **Tooth and slot edits apply as you type.** A tooth or slot dimension
  applies 0.4 s after the last keystroke, and the drawing follows. Enter,
  leaving the field and an arrow-key step apply at once; Escape withdraws an
  edit that is still waiting.
- **3D coils follow the slot.** The 3D view fits the coil turns to the slot's
  contour.
- **Experimental shapes, hidden by default.** Bread-loaf and rectangular
  surface magnets, solved with a sliding air gap, and three more tooth and
  slot profiles (constant-width tooth, parallel slot and round-bottom slot)
  are in the code but not offered. The app shows their pickers, and the
  backend accepts them, only when it is started with
  `COILEM_EXPERIMENTAL_SHAPES=1`. They are not qualified, and a design that
  uses one carries an experimental warning.
- **Experimental Triangle stator mesher.** Where the optional Triangle package
  is installed (`pip install "coilem[triangle]"`; it has its own licence), the
  mesh settings of an SPM design offer **Stator mesher → Triangle
  (experimental)**. Triangle meshes the stator, Gmsh the rotor, and a sliding
  air gap joins them across the full motor. Gmsh stays the default and the
  only qualified mesher.
- **Smaller changes.** The Show options are square buttons like the other
  controls, and the field transport row is named **Spin** instead of Play.
  Design keeps its controls section one height when you switch between
  Materials and Layout. On macOS a benchmark run that was stopped at the
  moment a worker finished could end with a cleanup error; the runner now lets
  that worker finish.

## Known limitations

The shared geometry, the experimental magnet and slot shapes and the Triangle
stator mesher are not qualified. Elmer runs do not record the shape and mesh
versions yet. Thermal estimates, the thermally limited torque curve, rotor iron
loss and iron loss from a fitted loss table remain Experimental. Rotor iron
loss still uses M350-50A only, and is unavailable on a sector solve
([#319](https://github.com/coilemdev/coilem/issues/319)).
**Upgrade and restart** stays off on Windows; there the Update tag gives the
command to run.

This build has no published benchmark qualification; the published A–F record
remains protocol 1.10.0, measured at `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`.
See [Validation](docs/VALIDATION.md#qualification-status).

# coilEM 0.5.11 Developer Preview

Published December 9, 2026 (UTC). This release bundles Magneto2D 0.6.0, as 0.5.10 did.

- **Crash reports you choose to send.** When coilEM hits an error it did not
  expect, it asks whether to send a report to coilem.com. Nothing is sent
  without a click on **Send report**, and **What is sent** shows the report
  first: the coilEM, Python and operating system versions and where in coilEM's
  code the error happened, with no error text, file paths or design data. See
  the [README](README.md#updates-and-privacy).
- **A log file on your computer.** coilEM writes `logs/coilem.log` in its data
  folder, with full error details, including solve failures that were not
  logged before. It is never sent; attach it to an issue if you like.
- **Chapter 0 (Lessons 0.1 to 0.5): Maxwell's Equations & Field Units.**
  Five interactive primers before Chapter 1 covering Gauss's law, no magnetic
  monopoles (with 3D cut-magnet and solved-field views), Faraday's law,
  Ampère-Maxwell's law, and **What is a Tesla?** (tesla, weber, and
  ampere-turns on a wound ring solved by Magneto2D).
- **Revamped Lessons 1 to 9 (Chapters 1 and 2, and the Back-EMF lesson that
  opens Chapter 3).** All foundational field and motor lessons now share a
  zero-scroll guided accordion, collapsible side panels, fixed-height viewport
  dock, 2D/3D motor and coil views, live quiz progress tracking, and
  96-position Magneto2D FEA playback for the 2p/6s three-phase motor and
  Back-EMF lessons.
- **Lesson 10: What Kv Really Measures.** Continues the Motor Constants chapter
  on the 2p/6s motor from Lesson 8. Spin it to read its back-EMF and Kv, drive
  current to read its torque and Kt, check that Kt = 11.7 ÷ Kv and that
  electrical power in equals mechanical power out, repeat it on a 12-slot/14-pole
  outrunner, then decide which battery can do a job. Every number comes from
  the field solver, and the solved field plays above the phase voltages.
- **Lesson 11: Turns Trade Volts for Amps.** Rewind the same motor with half
  the turns of wire twice as thick. At the same current it makes half the
  torque; at the same copper heat it makes exactly the same torque. Then pick
  the turns that fit a battery and a controller: too many run out of volts,
  too few run out of amps.
- **Lesson 12: Km: Torque for the Heat.** The motor as a robot joint holding
  a load: zero speed, so every watt becomes copper heat. Km = torque ÷ √heat
  predicts the heat of any load. Rewinding and wye or delta leave it alone;
  more copper in the slot raises it. Then choose a joint motor from two
  datasheets, where the higher-Kv motor is the better one.
- **Lesson 13: Magnets, Gap and Steel.** What sets the field the coils sit
  in. Follow the magnet's flux round its loop, then change one part at a time
  at the same 5 A: twice the gap costs 6% of the torque, twice the magnet buys
  8%, and a 10% stronger magnet buys only 3%, because the back iron is full.
  More back iron lifts the torque per amp by 23% but takes the copper's room,
  and Km peaks at the back iron the motor already has.
- **Lesson 14: Peak Torque: Where the Line Bends.** Push the motor to 8 and
  16 times its continuous current: the torque comes back 7.3 and 11.9 times
  larger as the steel fills, while the heat rises 64 and 256 times. A burst
  runs on the heat its copper can soak up, so twice the current lasts a
  quarter as long. More back iron raises the peak and shortens the burst.
  Then pick a motor for a 3-second jump.
- **Lesson 15: Continuous Torque: Where the Heat Goes.** Follow a held load's
  heat from the copper to the air and find the current the winding can take
  all day: 11 A and 1.67 N·m in still air. A fan adds 41%; a liquid jacket on
  top adds only 14%, because the slot has become the hardest step, and
  potting it adds 39%. Four times the heat shed buys twice the torque.
- **Lesson 16: Slots and Poles: Many Small Magnets.** The same magnets, steel
  and copper cut into 14 poles and 12 slots make 80% more torque for the
  heat than the two-pole motor, and then let the back iron thin from 12 mm to
  4 mm for 38% more: 2.5 times in all. Twelve slots suit 10 or 14 poles
  better than 8, and 28 poles add only 4% while doubling the frequency.
- **Lesson 17: Inrunner or Outrunner: Where the Gap Sits.** The same motor
  with its rotor inside and outside the stator, in the same envelope. The
  outrunner's longer lever makes 34% more torque per amp, its pinched slots
  hold half the copper, and the two tie on torque for the heat. What
  separates them is the rotor's inertia, 3.3 times larger outside, and the
  heat's way out: with a fan the inrunner holds 32% more all day. Built as
  thin rings round a hole, the two converge.
- **Lesson 18: Cogging: Why Motors Feel Notchy.** Turn a 12-slot, 8-pole
  motor by hand with no current and it pushes back and forth by 1.9 N·m, 24
  times a turn. Ten poles cut that to 0.32 N·m and fourteen to 0.07. On
  the 8-pole rotor, magnets covering 70% of the pole halve it and 85%
  triple it, and a twist of one notch along the rotor averages it away.
  Switching the current on does not remove it.
- **Lesson 19: Torque–Speed & Power Envelope.** Put Lesson 17's inrunner on
  a 48 V battery and trace MTPA, the base-speed corner (8.7 N·m up to
  1,064 rpm), field weakening, peak vs. continuous envelopes, and DC bus
  voltage scaling on coilEM's motor map.
- **Lesson 20: Losses & 2D Efficiency Map.** Hold a load still at 0%
  efficiency (every watt becomes copper heat), spin under load up to 93%
  efficiency at 900 rpm, separate copper, hysteresis, and lamination eddy
  losses on the spatial loss map, and read coilEM's 2D efficiency map.
- **Primer: Gear Ratios & Transmissions + Lesson 21: Actuators: Gearboxes,
  Inertia & Holding Heat.** Explore meshing gears and planetary stages in 2D
  and 3D, map gear ratios along a constant-power hyperbola for a 60 N·m /
  90 rpm knee joint, and balance N² reflected rotor inertia against 1/N²
  holding copper heat.
- **Lesson 22: Capstone: A Motor for a Robot Arm.** The capstone of the
  track. A bench-top arm that carries 1 kg at 0.5 m asks its shoulder to
  hold 10 N·m all day with no fan, lift it at 60 rpm and give 20 N·m in a
  burst, on 24 V and 15 A, without the rotor feeling heavy to a hand. Size a
  motor, a gearbox and a winding by hand with the rules of Chapters 1 to 7,
  then verify every line on coilEM's torque–speed and efficiency maps.
- **Custom steel loss tables** ([#309](https://github.com/coilemdev/coilem/issues/309)).
  Import a measured core-loss table (`f_Hz,B_T,P_W_per_kg`) with a custom
  steel and its mass density. coilEM fits its loss model to the table, shows
  the fit and the range it covers, and then gives that steel iron loss, the
  loss breakdown, efficiency and the efficiency map, all Experimental. A loose
  fit carries a warning. Also `coilem.custom_steel(...)` in the
  [Python client](docs/PYTHON_CLIENT.md). See
  [Materials](MATERIALS.md#a-core-loss-table-for-a-custom-steel).
- **Thermal follow-through.** A thermal estimate made from a run that
  calculated rotor iron loss now puts that loss into the rotor as heat. The
  torque curve's hot map starts at the magnet grade's highest operating
  temperature instead of a fixed 80 °C (N52: 60 °C, N48SH: 150 °C). Every speed
  without a torque gives its reason in the app and the PDF.
- **Why a thermal estimate has no temperatures.** When the copper loss is more
  than the cooling can carry away, the Thermal card now says how many watts of
  copper loss the run has and how hot the winding would get. It also says what
  to change: a phase current that keeps the winding within its insulation class
  with this cooling, stronger cooling, or a design with less copper loss, such
  as a shorter coil span when most of the loss is in the end turns.
- **Rotor iron loss in about half the time.** Each of the 385 rotor positions
  no longer copies the whole mesh before connecting the air gap. A 6-pole,
  36-slot motor's rotor-loss turn took 173 s instead of 377 s on an Apple M-series
  Mac, with a bit-for-bit identical loss history.
- **Wye or delta windings.** Design → Winding → Connection chooses how the
  three windings connect to the drive. The current you enter and the field
  solve stay per winding; Solve shows the line current (√3 × for delta), and
  Results quote the back-EMF, Kt, Ke and Kv at the terminals as a datasheet
  does. Torque–speed and thermal limits are the drive's line current and DC
  bus, and each delta winding gets 1/√3 of the current and the full line
  voltage. The Winding panel adds the resistance between two leads. The PDF
  report of a delta run names the connection and its line current and gives
  Kt per line ampere, the CSV adds a `terminal` section, and the command line
  and Python results carry the same values as `terminals`. The delta-wound
  drone outrunner example (40p / 36s · B) now opens as a delta. Six-step
  drive stays wye-only, and the current that 3rd-harmonic back-EMF can
  circulate inside a delta is not included yet.
- **Wider V angles on V-shape IPM rotors.** The V angle now goes up to 175°
  instead of 120°. A design is accepted while every magnet pocket stays inside
  its own pole and neighbouring poles keep the side bridge thickness of steel
  between their pockets, so some narrow, deep V rotors that were refused before
  now pass. The benchmark still covers V angles of 45° to 75° only.
- **Thermal torque curve outside the app.** `coilem thermal-curve` and
  `coilem.thermal_curve()`, with the app's drive limits and stored maps; saved
  estimates and curves load back with `.load`. A misspelt thermal input names
  the closest one, `coilem schema` gives thermal inputs their units, and
  `--quiet` and `--progress json` control the solver's notes.
- **Winding conductor in the app.** The Winding section offers copper or
  aluminium. **Run again** waits while a torque curve runs, and a thermal
  result's recorded inputs use the setup's labels and units.
- **Install with one command** on macOS, Linux and Windows, from
  [coilem.com/install](https://coilem.com/install). It also adds a coilEM
  shortcut, so coilEM opens like any other app.
- **New installs counted once per computer.** A second data folder on the same
  computer no longer counts as a new install. Still no identifier is sent.
- **Smaller fixes.** The Wound teeth hint says that both alternate and all
  teeth are benchmark-qualified for outer rotors. The Design, Solve and
  Results steps in the header sit over the centre of the motor panel. The 3D
  view draws an outer rotor's end bell in machined aluminium instead of black.
  Magneto2D is built with serde_json 1.0.157, which fixes three advisories
  published on December 6, 2026; the solver's own code is unchanged. A release
  job that GitHub cancels for lack of a runner is rerun by itself.

## Known limitations

Thermal estimates, the thermally limited torque curve, rotor iron loss and iron
loss from a fitted loss table remain Experimental. Rotor iron loss still uses
M350-50A only, and is unavailable on a sector solve
([#319](https://github.com/coilemdev/coilem/issues/319)).
**Upgrade and restart** stays off on Windows; there the Update tag gives the
command to run.

This build has no published benchmark qualification; the published A–F record
remains protocol 1.10.0, measured at `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`.
See [Validation](docs/VALIDATION.md#qualification-status).

# coilEM 0.5.10 Developer Preview

Published November 25, 2026 (UTC). This release bundles Magneto2D 0.6.0, as 0.5.9 did.

- **Experimental thermal estimate.** **Solve → Thermal** estimates the
  steady-state temperature of the winding, end winding, teeth, yoke, housing or
  mount, magnets and rotor from a run's torque and losses, with the winding's
  margin to its insulation limit. Outer-rotor motors have their own heat paths.
  A refused estimate says why and names the input. Temperatures use one unit
  throughout, Celsius by default. Optional inputs show their defaults. The same
  estimate is `coilem thermal` on the [command line](docs/COMMAND_LINE.md) and
  `coilem.thermal()` in the [Python client](docs/PYTHON_CLIENT.md). Calibrated
  estimates remain Experimental in the app and in reports.
- **Experimental thermally limited torque curve.** For each speed, the curve
  finds the torque the motor can hold within its current, voltage and
  temperature limits, then checks that point with a direct solve. A speed whose
  direct solve rejects the point, or cannot run, has no result, and the curve,
  PDF and CSV give the reason. The PDF summarizes the speed table, limits and
  direct checks. The CSV keeps the detailed per-speed diagnostics. The run
  reports its progress, and cancelling it or closing the page stops the solver. See
  [thermal coupling](docs/THERMAL_RATING.md).
- **Thermal results.** Results has a Thermal card and tab. The loss map has its
  own **Losses** tab next to the Field map. Saved thermal results say when the
  thermal inputs have changed since they were computed, in Solve, the Thermal
  tab and the summary card.
- **Rotor iron loss for outer rotors.** The experimental rotor iron loss now
  covers outer-rotor SPM motors. The rotor ring is treated as laminated steel;
  eddy currents in a solid steel shell are not included, and the result says so.
- **Rotor iron loss reads lower where it read high.** The rotor iron loss turn
  now meshes the air gap, slot mouths and magnet corners more finely, and solves
  every position to a tight Newton tolerance whatever the solve quality. Earlier
  builds could read rotor iron loss high, most for saturated IPM rotors at no
  load at the Standard and Quick qualities. Rotor iron loss runs take longer.
- **Motor constants and operating point.** The Motor constants card shows an
  estimated Kv ([#353](https://github.com/coilemdev/coilem/pull/353)). **DC bus
  voltage** is set in the Operating point, and the torque–speed map uses the same
  value; each example motor carries its own bus
  ([#274](https://github.com/coilemdev/coilem/issues/274)). Switching between
  sinusoidal and six-step drive preserves peak current and each drive's angle.
- **Results and runs.** The headline cards share the columns of the cards below.
  **Previous runs** is a list of saved runs with a loading state, and Compare
  lives in Results. The stator-only field view has its own fixed color scale.
  The 0.5.9 display and report follow-ups are done
  ([#348](https://github.com/coilemdev/coilem/issues/348)).
- **Loss and thermal benchmarks.** Phase G (stator, copper and rotor iron loss)
  and Phase H (thermal) are included as standalone benchmark definitions with
  their fixtures and runners. They are separate from the registered A–F suite.
  Their stored results are not part of this release.
- **Windows and stopping runs.** After Gmsh starts, coilEM's tools still find
  Git and Node ([#316](https://github.com/coilemdev/coilem/issues/316)). Solver
  worker processes no longer break when Ctrl+C or Ctrl+Break reaches the
  console. A client that leaves a solve, map, thermal or lesson stream at any
  point frees the solver for the next run.
- **Update check and upgrade from the app.** Once a day `coilem` asks
  coilem.com whether a newer version is released, and an **Update** tag appears
  beside the version when there is one. On macOS and Linux the tag opens
  **Upgrade and restart**, which upgrades coilEM the way it was installed and
  reloads the page; on Windows it gives the command to run. The request
  carries the coilEM version, the operating system and whether it is the first
  check that week or month or the first run on that computer, with no
  identifier and nothing about designs or runs. `COILEM_UPDATE_CHECK=0` turns it off. See the
  [README](README.md#updates-and-privacy).

## Known limitations

The thermal estimate and torque curve remain Experimental with or without
calibration. The curve's interpolation between the cold and hot maps is
reported as not compared for this build. Rotor iron loss
remains experimental and is unavailable on a sector solve
([#319](https://github.com/coilemdev/coilem/issues/319)).

This build has no published benchmark qualification; the published A–F record
remains protocol 1.10.0, measured at `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`.
See [Validation](docs/VALIDATION.md#qualification-status).

Mesh convergence remains open for V-shape cogging, flat-IPM corners and
outer-rotor hub cogging ([#321](https://github.com/coilemdev/coilem/issues/321)).
The intermittent Windows solve cancellation failure
([#234](https://github.com/coilemdev/coilem/issues/234)) remains open: one cause
is fixed in this release. Hardware accuracy, 3D end effects and Experimental
outputs remain outside any software parity claim.

# coilEM 0.5.9 Developer Preview

Published November 23, 2026 (UTC). This release bundles Magneto2D 0.6.0.

- **Experimental rotor iron loss.** In **Solve → Analysis → Losses & efficiency**,
  opt in to estimate rotor hysteresis and classical lamination eddy loss. The
  option supports sinusoidal inner SPM and flat-IPM full-motor runs with the
  bundled M350-50A steel and Newton solver. It adds 384 rotor positions and a
  separate closure solve per requested rotor cycle. Results, saved runs,
  torque–speed maps and exports identify the loss components and their basis.
  See the [rotor iron loss guide](docs/ROTOR_IRON_LOSS.md).
- **Experimental sector modeling.** **Solve → Advanced options → Solved region**
  offers one repeating sector for compatible geometry and windings. Results
  display the reconstructed full motor. Full motor is the default and the
  fallback for designs that do not repeat. Use full motor for reference work.
- **Field inspection.** Switch between the resultant, stator and permanent-magnet
  fields, overlay the stator and magnet arrows, inspect a region with the
  magnifier, or follow the winding phases during playback. The phase traces
  leave gaps outside the solved angles on a partial sweep.
- **Mesh and run planning.** Changing mesh settings prepares a new mesh.
  The run plan uses the prepared mesh to estimate elapsed time. Maximum accuracy
  uses the Very fine mesh with the High accuracy angle grid. The V-shape IPM
  example starts with a Fine mesh and Newton iteration. The flat-IPM and SPM 24p
  examples start on the Standard plan with Newton iteration.
- **Saved setups and Windows runs.** Design files carry named run setups for
  reuse in the UI, CLI and Python. **Open results** opens a saved report directly.
  **Rerun settings** restores its inputs in Solve and prepares the mesh. Windows runs include fixes for cancellation
  and for locating executables after Gmsh loads.
- **Six-step chart.** Sector bands, the pointer readout and the waveform table
  follow the recorded conducting phases ([#345](https://github.com/coilemdev/coilem/issues/345)).
- **Public qualification.** The published A–F record remains protocol 1.10.0,
  measured at `5e6fab283d165dc9e2ccec7e1a477c7080a993c4`. Its scope and
  source identity are recorded in [Validation](docs/VALIDATION.md). This
  release changes solver sources that the record guards, so designs the record
  covers are labelled **Not publicly qualified** and their results
  Experimental. The label describes the build, not your design, and Design
  Health does not count it as a warning.

## Known limitations

Rotor iron loss and sector solves are experimental. Rotor iron loss covers
full-motor inner SPM and flat-IPM runs with sinusoidal current, the bundled
M350-50A steel and the Newton solver; it is unavailable on a sector solve
([#319](https://github.com/coilemdev/coilem/issues/319)). The Solver
convergence card covers the loaded and no-load sweeps, not the rotor iron loss
positions.

This build has no published benchmark qualification; see
[Validation](docs/VALIDATION.md#qualification-status).

Mesh convergence remains open for V-shape cogging, flat-IPM corners and
outer-rotor hub cogging ([#321](https://github.com/coilemdev/coilem/issues/321)).
Windows solve cancellation ([#234](https://github.com/coilemdev/coilem/issues/234))
remains open. Hardware accuracy, 3D end effects and Experimental outputs
remain outside any software parity claim.

# coilEM 0.5.8 Developer Preview

Prepared November 15, 2026. coilEM 0.5.8 bundles Magneto2D 0.6.0, up from 0.5.0
in coilEM 0.5.7, for the solver changes below. Fresh [Windows/macOS qualification](benchmarks/qualification-78e6f4fc8aa8/README.md)
passes all 468 registered A–F gates and all ten separate Prius checks on each
platform at measured candidate `78e6f4fc8aa8`. The later application, interface
and documentation changes leave the guarded numerical sources unchanged.
Historical measurements retain their original identities. See the
[release checklist](https://github.com/coilemdev/coilEM/blob/v0.7.0/docs/RELEASE_0_5_8.md) and [release status](PUBLICATION_STATUS.md).

- **Guided motor design.** New Design exposes parameters progressively, with
  guided setup, rotor construction previews, winding checks and clearer invalid
  input messages. Design Health stays reachable on narrow screens.
- **Outrunner design.** New Design builds an outrunner from its rotor inward and
  fits the stator inside the magnets. When parts overlap or a slot and pole count
  cannot be wound, Design Health names a size or count that fits. Field guides
  stay visible while a preview is refused, and loaded designs use the same panel
  order.
- **Clearer design and field views.** Rotor previews, 3D windings, phase controls,
  layout zoom and field legends make geometry and excitation easier to inspect.
  Halbach 3D views frame the whole array at any viewer size, with the full legend.
- **Saved run setups.** Name and reuse operating conditions and requested
  outputs, optionally including accuracy and solver settings. Immutable Prius
  reference setups apply the shipped complete conditions; edits become Modified
  or user copies. Setups travel with design files and saved runs retain the
  actual setup identity/version. See [Saved run setups](docs/SOLVE_SETUPS.md).
- **Compare saved runs.** Compare two to six analyses with a pinned baseline.
  Inputs, results, losses and elapsed timing share the run columns and baseline
  deltas; torque, back-EMF and cogging overlays retain each run's line style.
  Ld and Lq, the d/q currents and flux linkages and Ke are compared at each
  run's operating point. The Torque–speed and Fields tabs put the runs' maps
  and field plots side by side, and Export CSV writes the whole comparison,
  baseline first. See [Compare runs](docs/COMPARE_RUNS.md).
- **Python scripting and command line.** `import coilem` scripts motor solves
  with typed inputs, results and executable examples ([Python client](docs/PYTHON_CLIENT.md)).
  `coilem check`, `solve`, `setups`, `schema` and `version` do the same from a
  terminal or a coding agent, with one versioned JSON document per command,
  documented exit codes and error codes ([Command line](docs/COMMAND_LINE.md)).
  Both select a design file's saved run setups by name with the app's rules,
  refuse a missing or incompatible setup before solving, and report the setup
  and settings used. Results solved in the script report qualification and
  solver convergence as the app's do, scripts keep their solver cache apart
  from the app's, and Ctrl+C on a `--server` solve also stops it in the app.
- **Solve execution and timing.** Direct Newton execution, worker/thread handling,
  mesh and frame sharing, and repeated-solve reuse reduce overhead. Results and
  reports distinguish elapsed time from combined worker time. The Solve page's
  run-time estimate is refitted to this release's timings, and a torque–speed
  map counts only the points it has not already stored. No release-specific
  speed claim is made until this release is measured.
- **More useful results and reports.** Partial analyses explain unavailable
  losses and efficiency; incomplete totals are labelled Known loss subtotal.
  PDF currents use A peak, resistance rows avoid duplicates, and diagnostic
  plots handle empty bore contours. When a run's solved point lies outside its
  torque–speed map, the map says which drive limit to raise and, for sinusoidal
  runs, about how much DC bus the point needs.
- **Saved runs and tutorials.** Pruned runs keep static results and explain why
  playback is unavailable. Tutorial scale bars follow the displayed geometry;
  capstone completion requires a current solved design meeting its targets and
  a completed run.

## Known limitations

V-shape bridge thickness is a minimum clearance; other geometry inputs also
control the actual bridge. Magnet coverage does not control V-shape pockets.
The [mesh sensitivity study](docs/VSHAPE_MESH_SENSITIVITY_285.md) found material
changes between Fine and Very Fine; spatial convergence remains unproven
([#285](https://github.com/coilemdev/coilem/issues/285)). A warning does not
establish numerical accuracy. The remaining convergence work is deferred to
the next release by the release owner; existing warnings remain in place.

Windows Ctrl+Break cancellation can intermittently hang during a solve
([#234](https://github.com/coilemdev/coilem/issues/234)); passing retries do not
establish a fix. Interrupting an in-process `coilem solve` on Windows can also
exit with code 4 (solve failed) instead of 130 (cancelled); the solve still
stops and no solver process is left running.
Investigation and repeated cancellation checks are deferred
to the next release by the release owner. Sector models and
opt-in pole-pitch mesh reuse are excluded from this release. Hardware accuracy,
3D end effects and Experimental outputs remain outside any software parity
claim; see [Validation](docs/VALIDATION.md).

## Reproduce this record

Install coilEM 0.5.8 after publication, then run:

```sh
coilem benchmark --list
coilem benchmark --quick --out benchmark-output/058-quick
coilem benchmark --phase E --phase F --out benchmark-output/058-ef
coilem benchmark --out benchmark-output/058-af
coilem benchmark --resume --out benchmark-output/058-af
```

The complete-grid requests, frozen reference components and numerical gates
are unchanged. Windows and macOS installations compare their installed
physics with the records measured at `78e6f4fc8aa8695c6f3ba1f4ad4eb9f843cf54f9`.
The [Windows report](benchmarks/qualification-78e6f4fc8aa8/windows-x86_64/report/benchmark_report.md)
and [macOS report](benchmarks/qualification-78e6f4fc8aa8/macos-arm64/report/benchmark_report.md)
retain the full measurements; the separate Prius evidence is linked by each
platform record. A Linux replay is not a Linux numerical qualification.

# coilEM 0.5.7 Developer Preview

Prepared November 11, 2026. coilEM 0.5.7 bundles Magneto2D 0.5.0 and the
combined [protocol 1.10.0 A–F benchmark](benchmarks/af-v1.10/README.md).
The current [Windows](benchmarks/records/windows-x86_64.json) and
[macOS](benchmarks/records/macos-arm64.json) records retain measured candidate
`4b41f837f3d89d4fbc836be54ecafff4729491c0`: 68 supported cases and all 468
registered gates pass on each platform, with the planned unsupported Prius
suite row retained. The separate complete Prius collections pass all ten
software checks on both platforms. The application version changes without
changing measured physics; field commits and historical evidence are not relabeled.

- **A–F in the normal benchmark.** `coilem benchmark` includes cogging and
  outer-rotor cases alongside SPM, IPM, distributed winding and six-step
  excitation. The 69-case selection runs 75 jobs against 68 frozen reference
  records; routine native comparisons need no FEMM installation. The
  repository-owned reference adapter adds batching, per-position resume and
  more reliable progress reporting for reference collection.
- **Qualification stays within the measured scope.** Sinusoidal concentrated
  outer-rotor designs with one or two winding layers can be Qualified;
  distributed and ideal six-step outer-rotor designs remain Experimental.
  Cogging qualification covers qualified inner-rotor designs and requires the
  registered very-fine mesh for distributed windings. Outer-rotor d/q flux
  linkage and magnet-temperature outputs remain Experimental. Changed or
  unverifiable physics still invalidate historical qualification labels.
- **More reliable meshing and cancellation.** Gmsh's runtime owner survives
  short-lived meshing threads, startup failures propagate and can be retried,
  and Windows solver workers use per-pool cancellation markers. Benchmark and
  release checks bind the measured Gmsh and meshio versions, including both
  separate Prius reports. Custom B–H steels honor the linear permeability override.
- **Halbach workflows and exports.** Cylindrical and linear arrays use the
  motor workspace's Design, Solve and Results layout. Narrow screens retain
  the parameter list and zoom controls, invalid values leave the workspace
  usable, and linear-array results gain exports.
- **Cogging playback and result comparisons.** A cogging-only run stores its
  existing no-current positions as field frames, so the Field view can play
  the sweep. Compare preserves the precision of small torque values and the
  correct cogging metrics.
- **Design views and tutorials.** Refreshed landing, 3D and canvas controls,
  combinable field layers and a consistent layout across the ten lessons
  improve the workflow. QA fixes preserve tutorial completion and sequence
  state across reloads and improve Design and Solve behavior.

These are software parity and workflow checks. Hardware accuracy, 3D end
effects and the other Experimental performance outputs remain outside the
qualified scope; see [Validation](docs/VALIDATION.md).

## Reproduce this record

Install coilEM 0.5.7 after publication, then run:

```sh
coilem benchmark --list
coilem benchmark --quick --out benchmark-output/057-quick
coilem benchmark --phase E --phase F --out benchmark-output/057-ef
coilem benchmark --out benchmark-output/057-af
coilem benchmark --resume --out benchmark-output/057-af
```

The complete-grid requests, frozen reference components and numerical gates
are unchanged. Windows and macOS installations compare their installed
physics with the records measured at `4b41f837f3d89d4fbc836be54ecafff4729491c0`.
The [Windows report](benchmarks/qualification-4b41f837f3d8/windows-x86_64/report/benchmark_report.md)
and [macOS report](benchmarks/qualification-4b41f837f3d8/macos-arm64/report/benchmark_report.md)
retain the full measurements; the separate Prius evidence is linked by each
platform record. A Linux replay is not a Linux numerical qualification.

# coilEM 0.5.6 Developer Preview — release candidate

Prepared November 9, 2026. This candidate identifies as coilEM 0.5.6 with
Magneto2D 0.5.0. The frozen post-version-bump candidate passes
[Windows/macOS A-D and Prius qualification](benchmarks/qualification-e9eb89e818ed/README.md).
Main integration, release tagging and package publication are pending; see
[release status](PUBLICATION_STATUS.md) and [the release PR](https://github.com/coilemdev/coilem/pull/232).

- **Newton by default.** The app and the registered A-D requests use Newton.
  Proposed E/F requests explicitly use Newton as well. Frozen FEMM inputs,
  comparison gates and existing review requirements are retained.
- **Less solve overhead.** Mesh work and field processing stay in the workers;
  field processing overlaps native angle solves, native I/O is leaner, and
  solution-reuse fallback solves remain parallel.
- **Two-layer solution reuse.** Eligible conformal two-layer slot-pitch
  rotations reuse physical-layer contributions. Ambiguous or incompatible
  cases continue through real native solves under the existing excitation gate.
- **Playback readiness.** Automatic field playback waits for saved-run images
  to be drawn; image generation stays deferred during solving.
- **Simpler design toolbar.** The regions and build-time readouts are removed.

The [Windows FEMM/Native report](docs/benchmarks/windows-femm-release-v056-20261109.md)
retains the earlier `8b6b394`/`11aa06b` baseline results, including exact
reproduction of all 58 fresh FEMM case/control results. It predates the
two-layer integration and this application version bump. The final candidate's
own measurements and qualification record retain field commit `e9eb89e`;
historical field commits are not relabeled.

Outer rotors and cogging remain experimental. Their proposed suites do not
extend the registered A-D/Prius release scope; inherited review findings remain
visible. No hardware or broader performance qualification is claimed.

# coilEM 0.5.5 Developer Preview — outer-rotor motors

Prepared November 8, 2026. The [release qualification gate](benchmarks/v0.5.5/release-qualification.json)
passes for registered A-D parity and the Prius software checks, measured at
`34de0f4` on Windows and macOS. Outer-rotor motors are new and experimental.
The application version is 0.5.5. The bundled Magneto2D solver keeps version
0.4.0 although it gains outer-rotor support; inner-rotor results are unchanged,
and its version advances with the next requalification.

- **Outrunners in the normal workflow.** Design has an **Inrunner / Outrunner**
  switch. Outer-rotor surface-magnet motors are edited, meshed, solved and
  reported like inner rotors: outward-opening slots, magnets on the rotor's inner
  face, a hub bore, and drone-size limits. A starter 14-pole / 12-slot outrunner
  ships as an example. Conventions, field meanings and limits are in
  [docs/OUTRUNNER.md](docs/OUTRUNNER.md).
- **Same conventions for both layouts.** Torque is the rotor's, positive
  clockwise; pole 0's north faces the air gap, so current angle and six-step
  commutation mean the same for an outrunner.
- **LRK 12-slot / 14-pole reference.** The published sliding-band benchmark
  outrunner runs through the normal pipeline as a pinned reference, next to the
  Prius. Its examples stay hidden until the source data's redistribution rights
  are confirmed.
- **Tooth shoes on outer stators.** An outrunner's teeth can carry shoes at the
  stator OD, set the same way as an inner rotor's: shoe height, and overhang per
  side of the tooth body. Most real outrunners have them. The Benchmarks menu
  adds one: a published 36-slot / 40-pole robot-joint outrunner, with its
  measured back-EMF and torque in its description.
- **A second published outrunner.** The Benchmarks menu adds Model B of the
  36-slot / 40-pole drone outrunners in Koo & Shin, *Energies* 19(16):3845 (2026).
  Its measured back-EMF and torque are in the design's description: coilEM's
  back-EMF lands as close as the authors' own 2D FEM, and its torque about 4% low.
- **Back EMF as rms and peak.** The Results card adds a small table of the phase
  and line-to-line back-EMF as rms and peak, since papers and datasheets often
  quote a peak; the peak comes from the solved waveform, harmonics included, and
  peak-to-peak is twice it. The Back EMF chart gains an RMS / Peak switch that
  shows each trace's value in its legend.
- **Examples by rotor layout.** The Examples menu lists inrunners and outrunners
  side by side in each group.
- **Outrunners in 3D.** An outer-rotor design's 3D view is built like an inner
  rotor's instead of extruding its cross-section: the stator's teeth point out
  from its hub with a wound coil on each, and the rotor is a can round them with
  its magnets on the inner face. A spoked end bell closes the can and is clamped
  to the shaft, so the shaft turns with the rotor; the shaft runs in two bearings
  held by a fixed tube in the stator hub, and the stator mount behind (under End
  caps) bolts the stator to the frame. The explode, part toggles and phase links
  work as before. Published reference motors still extrude their cross-section.
- **Phase wiring as it is wound.** In both layouts the 3D view now draws each
  phase as one continuous wire: every coil has its own start and finish lead, and
  each finish crosses behind the stack to the next coil's start, a short hop
  between neighbouring teeth, from the drive lead to the star point.
- **Sector view for thin-ring motors.** An outrunner whose active ring is a thin
  band (radial thickness up to half its outer radius) opens zoomed on the top of
  the ring in Design and in the solved field, not on the empty hub. **‹ ›**, or
  the arrow keys over the view, turn the motor under the view with a short
  animation, so every sector reads the same way up with its labels level. A dial
  shows where on the ring you are and turns there when clicked; **Sector** and
  **Fit** switch between the ring and the whole motor.
- **Slower preview and field playback.** The Design preview's speed and the
  solved-field playback in Solve and Results go down to 0.1 RPM, in tenths below
  1 RPM, so the phases, the tooth poles and the field can be followed slowly. The
  phase scope's frequency and rev/s keep two figures at these speeds.
- **Up to 64 poles.** The pole limit rises from 32 to 64 for both layouts, so
  36-slot / 40-pole robot-joint and drone outrunners and 46–48-pole hub motors
  can be modelled. Slots were already allowed up to 96.
- **Smaller saved runs.** A saved run keeps each field frame as float32 arrays
  in an xz stream (`.f32.xz`), a quarter to a third of the gzipped JSON, linked
  from the solve cache instead of copied. Its playback images stay out of the
  run: they wait in the solve cache and are drawn again from the run's frames
  when the cache has dropped them. A run of the 8-pole / 12-slot example drops
  from about 242 MB to about 61 MB, its frames and result
  ([public issue 212](https://github.com/coilemdev/coilem/issues/212)).
  The solve still reads its physics from the cache's full-precision JSON, so
  results are unchanged, and runs saved earlier still open.
- **Open an earlier run's results.** **Previous runs** has **Open results** for
  each completed run: its stored result opens in Solve and Results, field
  playback included, as stored evidence for those inputs.
- **Older runs give up field playback.** Each design keeps field playback for its
  newest 5 runs (`COILEM_FIELD_PLAYBACK_KEEP_RUNS`); older runs keep their
  results, report and design, and **Manage previous runs** marks them. A full
  workspace removes the oldest runs' playback before it refuses a solve.
- **Experimental, with first FEMM agreement.** Every outer-rotor design still
  reports experimental. Phase F, proposed as
  [protocol 1.8.0](benchmarks/abcd-v1.8/README.md), adds 10 outer-rotor
  cases, from an 18 mm micro drone motor to a 100 mm hub-motor class, graded
  with Phase A's gates. Against a FEMM 4.2 collection run on Windows
  ([request](docs/OUTRUNNER_FEMM_REQUEST.md)), all 10 cases pass (60/60
  gates): the worst mean-torque error is 0.86% and the worst Back-EMF
  fundamental and peak errors are 0.31% and 0.36%. Qualifying outer rotors
  needs the same comparison on macOS as well.
- **Small readings plot to scale.** Result charts no longer squeeze a
  waveform smaller than one unit into the top of the plot. Small readings show
  in mN·m or mV, axis labels use round steps, and nothing reads −0.00.
- **Diagnostics.** Solver convergence moves to a Diagnostics section at the end
  of Results. It leads with a plain verdict and four facts, charts the share
  of the iteration limit each rotor position used, and lists only the angles
  that need a look, with both sweeps side by side. Solver settings stay under
  Technical details; every position's record stays in the CSV.
- **Limits.** Outer rotors are SPM only, and two-layer windings must be tooth
  coils. Elmer, the fixed-mesh
  lane, the dimension overlay and the solved view's air-gap ring are not
  available for outer rotors. A design saved with an outer rotor opens as an
  inner rotor in coilEM 0.5.1 and earlier.
- **Inner-rotor results are unchanged.** The full two-platform remeasurement
  (A–D and the Prius collection) matches 0.5.1: macOS values are identical
  and Windows values agree within 3×10⁻⁸ relative, with every supported case
  passing 336/336 gates on each platform. The reviewed protocol 1.6 FEMM
  references are reused after owner review, supported by a fresh FEMM
  collection of all 46 cases
  ([decisions](benchmarks/qualification-34de0f4ca160/owner-decisions.json)).

# coilEM 0.5.1 Developer Preview

Prepared November 6, 2026. The [release qualification gate](benchmarks/v0.5.1/release-qualification.json)
passes for registered A-D parity and the Prius software checks. The
[release plan](https://github.com/coilemdev/coilEM/blob/v0.7.0/docs/RELEASE_0_5_1.md) records the freeze, owner decisions and
packaging/publication steps. The application version is 0.5.1;
the bundled Magneto2D solver remains 0.4.0.

- Solve gains guided Analysis choices and standalone no-current analyses;
  torque–speed maps are opt-in, and partial map results survive cancellation.
- The app header shows the running software version. Results and exports
  report recorded solver convergence. Performance PDFs use three decimal places.
- Cogging diagnostics bind source identity and validate waveform summaries.
  The owner chose to keep cogging experimental for this release. Proposed
  Phase E remains unregistered and its fresh references under review; the
  unchanged native requests retain two disclosed YELLOW cases.
- Windows A–D evidence at `a4f9f4d` records 46 PASS and 336/336 gates, with
  one planned unsupported legacy ORNL Prius. An independent overnight run
  completed all 46 fresh FEMM references; every waveform exactly matches the
  reviewed reference. The [evidence packet](benchmarks/windows-v051-20261105-a4f9f4d/README.md)
  preserves outcomes, waveforms, source identities, retry history and hashes.
- Both Windows and macOS record 46 A-D PASS and 336/336 gates; each complete
  Prius collection has 17 jobs, 568 fields and all ten software checks passing.
  The owner accepted the near-zero macOS 180-degree Prius observation change
  from 0.026539 to 0.030181 Nm, preserving the original values and limits.
  No additional hardware or performance qualification is claimed.
- Qualification automation binds collections to immutable candidate refs and
  retains failed attempts while allowing verified collection recovery.

- Correct the performance CSV header to `section,field,unit,value,sample_index`.
  coilEM 0.5.0 accidentally labelled its third and fourth columns `value,unit`,
  although the data already contained unit then value. Data order, precision
  and the `coilem.performance_report.v1` identifier are unchanged. Consumers
  that worked around the 0.5.0 header should remove that swap for new exports;
  retain the workaround when reading an original 0.5.0 file.

# coilEM 0.5.0 Developer Preview

Prepared November 3, 2026. coilEM 0.5.0 is the performance release
([public issue 143](https://github.com/coilemdev/coilem/issues/143)): it answers
"does this motor meet my spec across its operating range?" with torque–speed,
losses and efficiency. It bundles Magneto2D 0.4.0.

The release is measured at clean candidate
`88aae101fd487795e7fe5300737679f4133790fd` on Windows and macOS under
[benchmark protocol 1.6.0](benchmarks/abcd-v1.6/README.md), and the
[release qualification gate](benchmarks/v0.5.0/release-qualification.json)
passes. Every new number either passes a reference gate or is labelled
experimental with its reason. The [release plan](docs/RELEASE_0_5_0.md) has the
full detail and the [evidence index](benchmarks/v0.5.0/README.md) every report.

## Torque–speed, efficiency and d/q

- Results has a **Torque–speed** tab. It solves a flux-linkage map over current
  magnitude and angle (0° to 90°): 5 × 7 points on Preview, 7 × 10 on Standard.
  The map shows its progress, can be cancelled, resumes from its finished
  points and is reused for a lower peak current.
- From the map it draws peak and continuous **torque–speed and power–speed
  curves** for the entered DC bus, currents and top speed, each sample labelled
  MTPA, field weakening or MTPV, with the solved point marked.
- An **efficiency map** over the torque–speed plane, under MTPA or least-loss
  control, and apparent Ld and Lq against current with the MTPA trajectory.
- A **d/q card** in Results gives Ld, Lq, the saliency and the characteristic
  current, then **Torque–λdq agreement**: the solved torque against
  1.5·P·(λd·iq − λq·id), which includes reluctance torque.

## Winding, losses and magnet temperature

- Design takes a wire, strands in hand, an end-turn extension and a winding
  temperature, and shows the phase resistance, mean turn length and slot fill.
  Without a wire, one is derived to fill 45% of the slot, and the app says so.
- A **Losses** card gives copper loss, stator iron loss (hysteresis and eddy
  current, teeth and yoke) and efficiency at the solved point, with a map of
  where the loss is. Iron loss is available for M350-50A, and for M400-50A in
  the pinned Pyleecan Prius. Solve takes a constant **mechanical loss**.
- Solve takes a **magnet temperature**: Br and HcJ are derated linearly from
  20 °C with the grade's cited coefficients for N35, N42, N48, N52 and N48SH.
  Above a grade's rating the run carries a warning.
- The Pyleecan Prius gains an iron loss and a copper loss from its published
  conductor: 612 W iron, 6.72 kW copper and 90.9% efficiency at its loaded
  point, with torque unchanged at 353.95 N·m.

## Exports and smaller changes

- The Torque–speed tab downloads a performance PDF and CSV, an id/iq table and
  the map points. The run PDF and CSV add the d/q record, losses, efficiency,
  winding and magnet temperature.
- Every new output carries its status and reason in the UI, the PDFs and the
  CSVs.
- Kt is labelled per peak or per rms ampere everywhere
  ([#153](https://github.com/coilemdev/coilem/issues/153)), and the Pyleecan
  Prius's tooth and yoke widths display rounded
  ([#154](https://github.com/coilemdev/coilem/issues/154)).
- The nonlinear stopping test now measures the actual permeability mismatch
  ([#11](https://github.com/coilemdev/coilem/issues/11)), and each result
  records its convergence per position
  ([Nonlinear convergence](docs/NONLINEAR_CONVERGENCE.md)). Showing it in
  Results (#12) is planned for 0.5.1.

## What is qualified

| Output | Status |
| --- | --- |
| Torque and back EMF of the tested combinations | Qualified, as in 0.4.0, against the [reviewed protocol 1.6.0 references](benchmarks/reference-baselines/protocol16-reviewed-20261103/README.md) |
| Phase resistance and copper loss, with a wire | Qualified by the hand-calculation gate |
| Loaded λd and λq | Qualified for a qualified single-layer concentrated SPM or flat-buried IPM design under sinusoidal current at γ 0°–60° |
| Magnet temperature derating | Qualified for a qualified design from 20 °C to 100 °C |
| Ld, Lq, saliency, characteristic current | Experimental: the d/q gates do not bound them tightly |
| Flux-linkage map, torque–speed, efficiency map, iron loss, efficiency | Experimental |

The d/q and temperature gates measured up to twice their fixtures' current, at
the derated Br; the grade coefficients are catalogue values. The owner set
these scopes on November 3, 2026 ([decisions](benchmarks/v0.5.0/owner-decisions.json)).
[Validation](docs/VALIDATION.md#050-performance-outputs) gives each output's
claim boundary.

## Benchmark evidence

- **A/B/C/D, protocol 1.6.0:** 52 supported jobs on each platform. Windows and
  macOS each record 46 PASS, the planned unsupported legacy ORNL Prius and
  336/336 gates ([Windows](benchmarks/candidate-qualification-20261103/windows/report/benchmark_report.md),
  [macOS](benchmarks/candidate-qualification-20261103/macos/report/benchmark_report.md)).
  The two platform records match each other within 0.36 of their tolerances.
- **References:** 46 FEMM 4.2 records; the 29 legacy cases reproduce the
  0.4.0 references exactly. The owner accepted the reviewed bundle on
  November 3, 2026.
- **Pyleecan Prius:** the exact-candidate Windows collection passes all 10
  software checks across 17 jobs and 568 field reports
  ([report](benchmarks/candidate-qualification-20261103/prius/README.md)).

Two fixes change numbers that 0.4.0 qualified: the slot current now comes from
each coil side's meshed area, and the nonlinear stopping test is corrected.
On the 24 loaded cases both releases measured:

| Group | Cases | Mean torque error vs FEMM | Worst torque error | Mean back-EMF error |
| --- | ---: | --- | --- | --- |
| A, SPM | 8 | 0.27% → 0.33% | 0.48% → 0.63% | 0.07% → 0.08% |
| B, flat IPM | 6 | 0.34% → 0.31% | 0.64% → 0.66% | 0.33% → 0.30% |
| B, V-shape IPM | 6 | 4.55% → 5.13% | 5.90% → 7.05% | 2.39% → 6.50% |
| C, distributed | 4 | 2.67% → 2.87% | 4.90% → 5.20% | 0.18% → 0.23% |

These are the macOS figures; Windows differs by at most 0.04 points.

## Installation and compatibility

The published package installs with:

```sh
uv tool install coilem
coilem
```

Use `uv tool upgrade coilem` to upgrade. Until 0.5.0 is published, these
commands resolve the published 0.4.0; source and rehearsal wheels identify
their own build commit and version. See [Install](README.md#install) for
platform requirements and source setup.

Wheels bundle the UI and Magneto2D, with Python 3.11–3.15 support on Windows
x64, macOS Apple silicon/Intel and Linux x86_64. The launcher normally serves
at `http://127.0.0.1:2645`; saved motor runs stay in the OS user-data folder.
New `.coilem` and existing `.openem` design files are supported, and new saves
record application version 0.5.0.

`coilem benchmark` now runs protocol 1.6.0: about 6 minutes with `--quick`,
about 2 hours in full.

## Qualification and remaining limits

- Qualification is agreement with FEMM on the measured fixtures, with M350-50A
  steel and Precise meshes; it is a software comparison, not a hardware
  certification. Motor results are 2D estimates.
- **V-shape IPM** stays experimental although all six fixtures pass: its mean
  fundamental back-EMF error grew from 2.4% in 0.4.0 to 6.5%, and the
  refined-reference control does not establish spatial convergence.
- **Losses not modelled:** magnet and rotor eddy-current loss, AC copper loss
  and inverter loss. Iron loss comes from guaranteed grade limits and covers
  the stator only. Mechanical loss is one constant at every speed.
- **Torque–speed** assumes sinusoidal steady-state current without inverter
  drops, dead time, PWM ripple or overmodulation. The continuous curve is a
  current limit, not a thermal rating; winding and magnet temperatures are
  inputs, and irreversible demagnetisation is not modelled.
- **Hardware correlation** with the ORNL Prius and Honda Accord is planned after
  0.5.0. The legacy ORNL Prius benchmark row remains unsupported, distinct from
  the exact Pyleecan Prius.
- Six-step is an ideal current-commanded model. Fast mesh, the fixed Prius
  references and unmeasured combinations remain experimental. Linux and
  Python 3.15 full numerical parity are not established by the hosted tests.
- Elmer is disabled and not probed in the release environment; FEMM is a
  data-only reference and is not bundled. There is no thermal solver, desktop
  installer, automatic update, hosted service, account or telemetry.
