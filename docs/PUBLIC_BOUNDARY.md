# Public Runtime Boundary

The API rejects non-loopback `Host` headers, foreign or opaque (`null`)
browser origins, duplicate provenance headers, and originless cross-site browser
requests before invoking routes. CORS alone is not used as authorization.
The default trusted UI origins are HTTP `localhost` or `127.0.0.1` on ports
5173 and 4173. Command-line clients without browser headers remain supported.

For a separate local development port, set `COILEM_LOCAL_UI_ORIGIN` before
backend startup to one exact HTTP loopback origin, for example
`http://127.0.0.1:54173`. Remote hosts, wildcard origins, paths and missing ports
are rejected. Set `VITE_COILEM_LOCAL_API_BASE` in the matching frontend when
using a different API port. Keep the server bound to loopback.

The `coilem` launcher binds `127.0.0.1` itself and serves the built UI from the
same process. It trusts only its own origin, `http://127.0.0.1:<bound port>`,
plus an explicit `COILEM_LOCAL_UI_ORIGIN`; the development ports are not
trusted. The `Host` header must carry the bound port. Pages requested through
another loopback name redirect to the `127.0.0.1` origin. The production
bundle sends API requests to its own origin, which it still checks is loopback.
`/health` reports a hash that identifies the user-data folder without its path,
which a second launch uses to find a running server, and the `build` identity of
an installed package; see [Release wheels](RELEASING.md).

The headless commands (`coilem check`, `solve`, `setups`, `schema`,
`version`; see [Command line](COMMAND_LINE.md)) and `import coilem` open no
listening socket and add no HTTP route. They solve in their own process, or,
with `coilem solve --server URL`, send the same `/solve` request a script or
the UI sends to a running loopback app.

UI files are an exact allowlist, kept separate from the API paths below and
absent from `/openapi.json`: `/`, the tutorial routes defined in
`frontend/src/public/tutorials/lessonRoutes.ts`, the files from
`frontend/public/`, and the hashed build files under `/assets/`. Only those
page routes return `index.html`; there is no prefix fallback, because lesson
pages and lesson API routes share the `/tutorials/` prefix. Unknown paths and
missing assets return 404. Hashed assets are cached as immutable, and
`index.html` is served with `Cache-Control: no-store`.

This is a single-user local application. It does not authenticate other
processes running as the same OS user and is not a network service. Saved-run
paths and replay packages reject pre-existing symbolic links/junctions below
the configured root. Those checks are not isolation from another same-user
process racing filesystem operations. PDF report text is escaped; formula-like
CSV strings are exported as literal text while measured numeric values remain
numeric. Completed historical exports remain immutable.

The coilEM launch service is local-only and exposes exactly these paths:

- `GET /health`
- `GET /materials`
- `POST /materials/import`
- `GET /openapi.json`
- `POST /performance/thermal/point`
- `POST /performance/thermal/running/stream`
- `POST /performance/thermal/stream`
- `GET /performance/thermal/latest/{project_slug}/{run_id}/{kind}`
- `GET /performance/thermal/record/{identity}`
- `GET /performance/thermal/report/{identity}/{kind}`
- `POST /performance/drive`
- `POST /performance/map/status`
- `POST /performance/map/stream`
- `POST /performance/report/{kind}`
- `POST /preview`
- `POST /halbach/preview`
- `POST /halbach/mesh-preview`
- `POST /halbach/solve/validate`
- `POST /halbach/solve`
- `POST /halbach/solve/stream`
- `POST /halbach/export/{export_kind}`
- `POST /halbach/linear/preview`
- `POST /halbach/linear/mesh-preview`
- `POST /halbach/linear/solve/validate`
- `POST /halbach/linear/solve`
- `POST /halbach/linear/solve/stream`
- `GET /runs`
- `GET /runs/{project_slug}/{run_id}`
- `GET /runs/{project_slug}/{run_id}/comparison`
- `GET /runs/{project_slug}/{run_id}/comparison/field`
- `DELETE /runs/{project_slug}/{run_id}`
- `POST /runs/{project_slug}/{run_id}/open-folder`
- `GET /runs/{project_slug}/{run_id}/report.pdf`
- `GET /runs/{project_slug}/{run_id}/report.csv`
- `GET /runs/{project_slug}/{run_id}/package.zip`
- `POST /solve`
- `POST /solve/cancel`
- `POST /solve/field-composition/armature`
- `POST /solve/field-composition/armature/stream`
- `GET /solve/field-frame/{artifact_id}`
- `GET /solve/field-frame/{artifact_id}/drawing`
- `GET /solve/field-frame/{artifact_id}/loaded`
- `GET /solve/playback-frame/{artifact_id}`
- `GET /solve/playback-status/{artifact_id}`
- `POST /solve/stream`
- `POST /solve/validate`
- `POST /solver/mesh-preview`
- `GET /tutorials/progress`
- `POST /tutorials/progress`
- `POST /crash-reports`
- `GET /crash-reports/{report_id}`
- `DELETE /crash-reports/{report_id}`
- `POST /crash-reports/{report_id}/send`
- `GET /updates`
- `POST /updates/upgrade`
- `GET /tutorials/follow-the-flux/solve`
- `GET /tutorials/airgap-tax/solve`
- `GET /tutorials/chapter-1-capstone/solve`
- `GET /tutorials/cogging/geometry`
- `GET /tutorials/cogging/solve`
- `GET /tutorials/cogging/skew-load`
- `GET /tutorials/coil-field/solve`
- `GET /tutorials/speed-gear/geometry`
- `GET /tutorials/speed-gear/solve`
- `GET /tutorials/losses/solve`
- `GET /tutorials/arm-joint/motors`
- `GET /tutorials/arm-joint/solve`
- `GET /tutorials/current-field/solve`
- `GET /tutorials/iron-saturation/solve`
- `GET /tutorials/field-force/solve`
- `GET /tutorials/field-force/wire-only/solve`
- `GET /tutorials/field-force/magnet-only/solve`
- `GET /tutorials/field-force/motor/solve`
- `GET /tutorials/iron-saturation/spm-tooth/solve`
- `GET /tutorials/iron-saturation/tooth/solve`
- `GET /tutorials/rotating-field/sweep`
- `GET /tutorials/rotating-field/motor-sweep`
- `GET /tutorials/rotating-field/motor-geometry`
- `GET /tutorials/three-phase-motor/sweep`
- `GET /tutorials/three-phase-motor/geometry`
- `GET /tutorials/rotor-chase/solve`
- `GET /tutorials/layouts/geometry`
- `GET /tutorials/layouts/playback`
- `GET /tutorials/layouts/solve`
- `GET /tutorials/lesson-1/field-composition/armature`
- `GET /tutorials/lesson-1/field-composition/pm`
- `GET /tutorials/lesson-1/mesh-preview`
- `GET /tutorials/lesson-1/solve/stream`
- `GET /tutorials/heat-path/solve`
- `GET /tutorials/slots-poles/geometry`
- `GET /tutorials/slots-poles/playback`
- `GET /tutorials/slots-poles/solve`
- `GET /tutorials/magnet-circuit/geometry`
- `GET /tutorials/magnet-circuit/playback`
- `GET /tutorials/magnet-circuit/solve`
- `GET /tutorials/motor-constants/geometry`
- `GET /tutorials/motor-constants/playback`
- `GET /tutorials/motor-constants/solve`

The `/tutorials/*` routes serve the lessons. They solve small self-contained
teaching fixtures (magnet and steel return path, airgap reluctance, conductor
field, iron saturation, Lorentz force, rotating two- and three-phase fields,
and rotor chase) meshed with MagnetoMesh and solved by the same local Magneto2D core.
The Lesson 1 routes run the 2p/6s SPM teaching motor: a mesh preview, a
streamed 0-360 degree loaded torque sweep, and exact source-separated field
sweeps for the armature (stator-only, with magnet remanence disabled) and the
permanent magnets (rotor-only, with phase current disabled). They share the
single-solve claim and the same artifact sanitization as the public solve
surface. `POST /solve/cancel` stops the streamed loaded sweep.
`GET /tutorials/motor-constants/solve` runs the same motor for Lesson 11: the
no-load back-EMF sweep at zero current, or the loaded torque sweep at the
requested rms phase current, and returns Ke, Kv or Kt with the waveform and
the field-frame ids for each rotor position. `motor=outrunner` runs the same
two sweeps on the bundled 12-slot/14-pole outrunner. `turns_per_coil` (9, 18,
36 or 72) rewinds the 2p/6s motor for Lesson 12 at the same copper fill, with
the current bounded to the standard winding's ampere-turns.
`GET /tutorials/motor-constants/geometry` returns either motor's design and
geometry preview, so the lesson can draw it as the Design view does;
`copper_fill` (0.30, 0.45 or 0.60) winds the 2p/6s motor's slot emptier or
fuller for Lesson 13.
`GET /tutorials/motor-constants/playback` draws the field of a solve already
made and returns the image ids per rotor position, which
`GET /solve/playback-frame/{artifact_id}` serves.
`GET /tutorials/magnet-circuit/solve` runs the 2p/6s motor at 5 A rms for
Lesson 14 with one of the listed air gaps (0.5, 1 or 2 mm), magnet thicknesses
(2, 4 or 8 mm), magnet grades (N42 or N52) and back-iron
thicknesses (9, 12, 15 or 18 mm, at a fixed outer diameter). It returns the
average torque, the mid-gap field under a magnet, the back-iron field, and the
winding's phase resistance and slot area. Its `geometry` and `playback` routes
mirror the motor-constants ones for the same variant. `phase_current_a_rms`
(5, 20, 40, 60 or 80) drives a variant harder for Lesson 15, which also reads
the tooth field and the copper mass.
`GET /tutorials/heat-path/solve` runs the app's steady-state thermal estimate
on the same motor holding a load at zero speed, for Lesson 16. `cooling`
(`still_air`, `forced_air` or `liquid_jacket`) sets how fast the housing sheds
heat and `potted` how well the slot conducts it. It returns the temperatures
along the heat's way out at the asked current, and at the continuous current
that brings the winding to its class F limit, with torque read off the solved
torque curve. The cooling values are illustrative and uncalibrated.
`GET /tutorials/slots-poles/solve` runs the same stator and rotor sizes cut
into one of Lesson 17's builds (6 slots and 2 poles, 12 slots with 8, 10 or 14
poles, or 24 slots and 28 poles, each with a listed back iron), at the current
that makes 10 W of copper heat. It returns the torque, Km, torque ripple, the
gap, back-iron and tooth fields, and the winding's slot area and turn length.
Its `geometry` and `playback` routes mirror the motor-constants ones.
`GET /tutorials/layouts/solve` runs Lesson 18's 14-pole, 12-slot motor as an
`inrunner` or an `outrunner` in the same 120 mm by 40 mm envelope, or as a
`ring_inrunner` or `ring_outrunner` round an 80 mm hole. `drive` sets the
current: `amps` (5 A), `heat` (10 W of copper heat) or `continuous` (the
current the thermal estimate allows all day with a fan, for the two full
motors). It returns torque, Kt, Km, the gap radius, the rotor's inertia, the
slot area and, for `continuous`, the heat shed. Its `geometry` and `playback`
routes mirror the motor-constants ones.
`GET /tutorials/cogging/solve` runs the zero-current cogging sweep on Lesson
17's 12-slot stator for Lesson 19, with a rotor of 8, 10 or 14 poles whose
magnets cover 74% of their pole pitch, or the 8-pole rotor at 70% or 85%. It
returns the cogging curve over one notch in shaft degrees, its peak-to-peak
value and the notches in a turn. `GET /tutorials/cogging/geometry` returns the
design and preview of the same rotor.
`GET /tutorials/cogging/skew-load` drives the 8-pole motor at 10 W of copper
heat with its magnets straight (`none`), slanted by `half` a notch or a `full`
notch, or `stepped` in three pieces. Each slice of the rotor is one loaded
solve at its own current angle, and the route returns the average torque, its
peak-to-peak swing and the torque curve over one notch.
`GET /tutorials/speed-gear/solve` returns Lesson 20's torque-speed curves for
Lesson 18's inrunner on a `bus_v` of 48 or 24: one curve at the current the
thermal estimate allows all day with a fan, and one at three times that
current. Each has its torque and power against speed, the speed up to which
full torque holds and the speed at which torque is gone. The first call solves
a flux-linkage map, which both voltages then share. It also returns the phase
resistance and the rotor's inertia. `GET /tutorials/speed-gear/geometry`
returns the same motor's design and preview.
`GET /tutorials/losses/solve` returns Lesson 21's losses for the same motor on
48 V, from the same flux-linkage map: a grid of speeds up to 3,200 rpm and
torques up to a little past the all-day torque, with the copper heat, the
stator's iron heat and the efficiency at each point, and `null` where the
motor cannot reach. It also returns the all-day torque-speed curve, the phase
resistance and Km.
`GET /tutorials/arm-joint/motors` returns Lesson 22's three candidate motors:
Lesson 20's motor at 10, 20 and 40 mm of stack, each solved at the current its
winding can take all day in still air, with its torque, torque per amp,
resistance, Km and rotor inertia. `GET /tutorials/arm-joint/solve` takes one
of those lengths and 18, 36 or 72 turns a coil, and returns that design's
all-day and burst torque-speed curves on 24 V behind a 15 A controller, and
its copper heat, stator iron heat and efficiency at every torque and speed it
can reach. The first call for a length and winding solves a flux-linkage map.

In v0.5.1, selected motor analyses also run through `POST /solve` and
`POST /solve/stream`. An incomplete requested map returns a saved result with
`torque_speed_analysis.status="partial"`, a `status_reason`, point-level errors
in `map.points`, and null `envelope` and `efficiency_map`. Other completed
analyses remain available. A successful map has `status="complete"` (the
default for older map records). Consumers must check availability before
reading curves. Retrying the same map reuses successful points. Unselected
maps are absent even when their points are cached.

Synchronous Magneto2D map batches have no overall server deadline, matching
the stream route. Clients must allow long requests or use streaming, and
`POST /solve/cancel` and server shutdown still stop them. Ordinary synchronous
motor solves retain their 1,200-second Magneto2D / 1,800-second Elmer deadlines.
Unrequested operating-point metrics are nullable and their waveforms empty;
consumers must not interpret missing analyses as zero. Older 0.5.0 clients are
not guaranteed to read these new standalone/partial records; retain the new
version for replay. Winding resistance remains independent of selecting losses.

The `/performance/*` routes build the torque–speed envelope and efficiency map.
`POST /performance/map/stream` solves the design over a grid of currents and
current angles (a flux-linkage map) with the same local Magneto2D core and the
single-solve claim, so `POST /solve/cancel` stops it; finished points are kept
under the user data folder and a later map of the same design resumes from them.
`POST /performance/map/status` reports a stored map, and `POST
/performance/drive` derives the envelope and efficiency map from a map and the
drive limits without solving. `POST /performance/report/{kind}` takes the same
request and returns those results as a PDF (`pdf`), the performance CSV (`csv`)
or an id/iq lookup table (`idiq`), built on demand; a run's own exports stay as
written when its solve completed.

The release request policy accepts Magneto2D with MagnetoMesh meshes, or with
the experimental Triangle stator. With
`COILEM_ENABLE_ELMER` unset, it skips Elmer discovery, hides Elmer in the UI,
and rejects direct Elmer requests. Setting `COILEM_ENABLE_ELMER=1` before
startup enables development/testing discovery of a separately installed Elmer
26.2 runtime; it does not expand the release claim. Likewise, setting
`COILEM_EXPERIMENTAL_ROTORS=1` before startup lets the local app preview and
solve experimental rotor families (HoleM50, for the ORNL 2004 Prius); the UI
labels them experimental and they carry no qualification claim. The policy never
substitutes solvers automatically. It rejects FEMM selection, non-native mesh
sources, thermal flags on the electromagnetic solve request, and internal debug diagnostics.
Explicit `/performance/thermal/*` requests support the experimental M1/M3 thermal
estimates under entered cooling assumptions; they do not enable another field solver. The service binds to
`127.0.0.1`; the TypeScript client accepts only loopback API hosts. Completed
solves describe their solved positions in
a generic `coilem.field_playback.v2` layered-raster manifest while retaining one
exact numerical snapshot per solved position, stored compactly in the run. The v2 timeline supports angle, time, phase, and
instructional-step sequences at the contract level; the shipped motor producer
and viewer use angle timelines. The current encoding is `layered-raster-v1`
with 1536 px lossless WebP geometry/flux/mesh layers and lossy WebP field lines.
The image layers are not part of a saved run: they are drawn from its field
frames into a disposable cache after the run is saved, and drawn again when
the viewer asks for one that is missing. The playback-status route reports
how far that drawing has got. Catalogs use
content-defined composition and layer IDs with semantic roles. Existing v1 manifests remain readable through
the frontend compatibility adapter. See `docs/FIELD_PLAYBACK_V2.md`. The image
route serves only those local image layers; the numerical
field-frame route remains the format fallback and inspection path. Its
`/drawing` route returns the same frame as compact arrays, from which a zoomed
view and the magnifier draw the field while it plays. Its `/loaded` route
returns the frame without the PM-only field, also as arrays: the Solve page
shows it while the solve still runs. The
composition route computes an exact Br=0 stator-current sweep for Magneto2D
results; PM-only frames come from the normal Magneto2D solve's exact
zero-current sweep. When the testing override is enabled, Elmer result
visualization remains resultant-field only.

Completed public motor solves are published to the local solve workspace only after
the project, resolved request, material/build provenance, result, artifacts,
and report exports are durable. The `/runs` routes load immutable run evidence,
serve its existing PDF/CSV/replay exports, retrieve a compact comparison record,
reveal its local folder, or delete one explicitly confirmed run. The run list
reports storage usage and each record's size/status; deletion returns refreshed
storage totals. Loading, comparing, or downloading a run never starts a solver,
and completed runs are never silently pruned.

Halbach solves return their reports to the browser session and are not added
to `/runs`. Cylindrical Halbach downloads are generated from the submitted
report through `/halbach/export/{export_kind}`. The linear Halbach UI provides
design-file save/reopen and an in-session report; it has no report-download
route. Disconnecting a Halbach stream does not cancel its backend worker, and
`POST /solve/cancel` applies to the motor and teaching solve controller.

The visual application is rooted at `frontend/src/public/index.html` and
`frontend/src/public/main.tsx`. Its source/import audit recursively permits
`src/public/`, `src/components/landing-3d/`, and `src/components/tutorials/`,
plus these shared files:

- `src/components/LandingWorkflowHero.tsx`;
- `src/api/projectSchema.ts` and `src/api/statorDefaults.ts`; and
- `src/styles/variables.css` and `src/styles/templateselector.css`.

Paths above are relative to `frontend/`. The audit screens every allowed
source and the production bundle
for excluded product surfaces. Development and preview use only
`127.0.0.1:5173` and `127.0.0.1:4173` by default, with their `localhost`
equivalents and the explicit loopback override described above.

The landing preview's compact mesh and field assets are
self-authored outputs from the included 40-pole/36-slot robot-joint example and a
linear Halbach example. Magneto2D solved both, the motor on Gmsh meshes and the
Halbach array on a MagnetoMesh mesh. Their source and solver metadata are
embedded in the JSON files. `tools/build_halbach_fixture.py` makes the two
`hero_linear_halbach_*` assets. They are presentation source assets, not external reference data.

Cloud backends/workers, databases/migrations, identity, billing/quota,
administration/support, telemetry, private solver implementations, private
reports, unreviewed material curves, and generated build outputs are excluded
by the snapshot allowlist. The built-in material table is the reproducible
BSD-attributed `materials/electrical-steel/M350-50A.csv` model. The frontend also
includes an explicitly synthetic custom-steel CSV for demonstrating import;
it is not measured supplier data.
Elmer executable binaries and libraries are also excluded; the adapter invokes
only a user-installed runtime through local subprocesses and files.

Internal plans, sprint records, stories, roadmaps, and backlogs are not part of
the public source snapshot. Published material assumptions and limitations are
documented in `MATERIALS.md`.


### Thermal analysis records (0.6.0 M4)

Thermal settings live outside the guarded electromagnetic config. The point
route uses a source solve's numerical summary; the streamed route owns the
same single solve lane while building/resuming two temperature maps, searching
the thermally limited curve and directly checking final points. Identity and
temperature validation run before the lane is claimed; cancellation releases
only this job after its worker exits.

Completed analyses are frozen in `thermal_analyses` under the local user-data
root. The browser remembers the analysis ID and per-design input preferences.
Run supplements and thermal performance PDF/CSV exports read that record,
including every node status/reason, calibration source, constraints and
convergence evidence. They do not overwrite an original electromagnetic run.
Original run/performance report builders can also include the same thermal
sections when supplied their recorded thermal context.

No cooling coefficient, hotspot allowance or mechanical split is silently
selected. The series slot-conductivity lower bound is labelled as such; a
sourced user value can replace it. Gap coefficients are per surface. Native
interpolation acceptance is matched to the bracket's computation identity
and grids, and never grants thermal qualification. Windows conduction and
physical bench evidence remain separate tracks.
