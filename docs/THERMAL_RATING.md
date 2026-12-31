# Steady-state thermal coupling and the sampled torque rating (M3b)

This backend builds on M1 and the two-temperature maps. It is an experimental
estimate under the user's cooling assumptions, not a measured continuous
motor rating. The winding and
end-winding limits use the selected insulation-class limit less the explicit
hotspot allowance. The magnet limit is the existing grade-table maximum;
it is not a demagnetisation safety verdict.

## Heat at one operating point

The estimate places the run's DC copper losses in the slot and end windings.
AC winding loss heats only the slots. At a single point the AC watts stay at
the value calculated for the supplied winding temperature. Only DC copper
loss follows the separate winding temperatures in resistance feedback.

With **Rotor iron loss** selected, the calculated rotor iron watts heat the
steel. The magnet watts after the length correction heat the magnets.
Mechanical heat follows the entered split. Additional rotor heat is included
in full, even if it overlaps with a calculated loss. Check the overlap warning
before interpreting temperatures. The sensitivity run removes only the
additional watts and recomputes the DC feedback.

The record lists missing AC, rotor iron and magnet heat in `omitted_losses`.
A measured or calculated zero stays distinct from a missing value. Older
thermal records retain their original temperatures and assumptions.

## Heat along the torque curve

When rotor iron loss is requested, both maps carry rotor iron and magnet
losses. The curve uses their interpolated values at the current, angle
and magnet temperature of each step. Rotor hysteresis scales with speed.
Lamination and magnet eddy losses scale with speed squared. The stator
receives only stator iron loss. A missing requested rotor or magnet
result withholds that point. Without the option, the curve names the
omitted heat. The magnet estimate neglects the field of the eddy currents
themselves and has no verified high-speed range.

With specified wire and slot field data, every temperature step recalculates
skin and proximity losses at the new winding temperature. They heat the
slots once. Missing field data or a strand outside the model's range leaves
this heat unknown. Such a point cannot set the torque of the curve, because
its temperatures would come out too low. If no other point at that speed
meets the limits, the speed has no continuous torque and the record says why.
Without a wire the curve leaves AC heat out and names it.

The final direct solve supplies its own losses. It checks the rotor and
magnet temperatures against the same temperature bands as the other
nodes when rotor loss was requested. At standstill the field is static
and the alternating losses vanish.

## Efficiency at the settled temperatures

Each point of the curve holds its current. The loop repeats the losses, the
winding resistance, the magnet strength and the temperatures until they
agree. The record then keeps every loss at those temperatures in
`loss_table`, the input and shaft power, and a `state`:

| State | Meaning | Efficiency |
|---|---|---|
| `settled` | Every part stays within its temperature limit | Yes |
| `overheats` | No balance exists, or a part settles above its limit. The motor holds the point for a short time only | No |
| `not_converged` | The loop reached its limit of repetitions first | No |
| `outside_maps` | The current, the angle or the magnet temperature is outside the two maps | No |
| `unavailable` | An input or a loss that belongs to the point is missing | No |

A loss that the design does not ask for does not stop the efficiency. The
record names it, and the real efficiency is lower. AC winding loss needs a
wire. With a wire, a strand too thick for the method makes the point
`unavailable`: it has no efficiency and no place on the curve. A point whose direct solve differs from the
maps by more than the allowed amount also loses its efficiency. It keeps its
state, and the record says what differed.

These efficiencies are experimental. They depend on the cooling values you
enter and have not been validated against measured motor efficiency.

## One run at its own temperatures

Results → Thermal can work out the efficiency of a solved run at the
temperatures its own losses give. It holds the current, the current angle and
the speed. It estimates the temperatures, solves the field again with the
magnets at theirs, and repeats until the magnets stay within 0.5 K of the
temperature their field was solved at. The last field is a direct solve, so
no value is read between two maps.

The result stands beside the run as solved, whose numbers do not change. The
columns are headed `As solved (cold)` and `Running (warmed up)`. A run whose
entered temperatures are higher than the running ones is not called cold. The
states are those of the table above. Magnets that would settle above their
grade's limit give `overheats` and no efficiency. A magnet grade without
temperature coefficients cannot be used here.

A run that an earlier version meshed with Gmsh gets its new fields from
MagnetoMesh. Part of each change can then come from the mesh, and a note beside
the two columns says so.

A saved run keeps its last result. The run's PDF and CSV reports include it,
with the losses that are left out, and Compare shows it for each run that has
one. `coilem.thermal_efficiency` ([Python client](PYTHON_CLIENT.md)) and
`coilem thermal-efficiency` ([command line](COMMAND_LINE.md)) run the same
calculation.

## Hot map temperature

The torque curve solves one cold and one hot map and interpolates between
them. When no hot temperature is given, the hot map uses the magnet grade's
highest operating temperature (80 C for a grade without one), so the curve can
follow the magnets up to their own limit and no further.

## Coupling

At each speed, peak current and current angle, start the winding at ambient
and the EM magnet temperature inside the solved brackets. Update winding DC
resistance and copper heat using R(T), and sample flux, torque and iron loss
from the Br-interpolated map. Hysteresis and eddy loss scale from the map's
reference speed with frequency and frequency squared, respectively. At zero
speed the steady iron heat is zero; the original map's nonzero reference
frequency remains only loss-record provenance.

Solve M1, relax winding and magnet temperatures, and repeat to a maximum node
update of 0.1 K by default. Default relaxation is 0.5 and iteration limit 50;
all three are recorded, together with every temperature update and residual.
No FEM is performed inside this loop. A user-set magnet temperature provides
an additional EM sensitivity case at the selected operating point; its EM
magnet temperature and M1's predicted magnet temperature are both retained.

Missing heat/material/cooling data, temperatures outside the Br brackets,
iteration exhaustion and sustained temperature growth are explicit unavailable
outcomes. Growth/runaway is a numerical diagnostic, not a proof of a global
thermal instability boundary. No bracket is silently extended or extrapolated.

## Rating search

At each speed, evaluate a bounded current/angle grid within the user's
continuous/peak cap and map coverage, followed by three local refinements.
Select the largest sampled torque satisfying peak phase voltage, current,
winding/end-winding and magnet-temperature limits. The closest normalized
constraint is reported. MTPA uses lower current as its torque tie-break;
least-loss uses the lower total motor heat at equilibrium. This is a sampled,
locally refined search; it does not certify a global optimum or an exact
controller trajectory. The UI/report must retain that limitation.

An unavailable speed is retained with its reason. Cancellation retains explicit
unavailable entries for the remaining speeds, rather than silently truncating
a curve. The user magnet sensitivity does not replace the predicted-magnet
rating or claim its thermal temperatures are measured.

## Direct limiting-point verification

When a native solver is supplied, re-solve each final limiting point at its
converged magnet and winding temperatures, using the map's rotor sweep. This
occurs after the search, never inside fixed-point iteration. Registered
comparison bands are flux 1% of direct |lambda_dq| (1 micro-Wb floor), torque
1% (0.05 N m floor), voltage 1% (0.1 V floor), iron loss 5% (1 W floor), and
core-node temperature difference 2 K. These follow M3a's frozen bands.

A failed comparison keeps the output experimental and names the failed
quantity. A direct violation of voltage or temperature limits makes that speed
unavailable. Without a native solver the verification is NOT_COMPARED, never
an invented PASS. The full interpolation acceptance status/reason must also
travel with the rating; a passing interpolation check does not qualify M1.

Public controls, cancellation/progress, saved records and PDF/CSV integration
are provided in M4 (#23). FEMM conduction (#20) and bench evidence (#24) remain
separate qualification tracks.

## Native worked example

The search samples integer rpm (nearest integer, bounded by the entered maximum),
matching the native solver's unsigned-integer speed contract. A regression
checks both the reported grid and the final solver input type. In particular,
NumPy float speeds such as 3000.0 must not reach native JSON as floating point.

`benchmarks/thermal-v0.6/spm-rating-native.json`, kept in the private repository,
records an actual concentrated SPM example using the registered 20/80 C preview maps
at 0 and 3000 rpm. The explicit sensitivity cooling inputs are deliberately strong
(housing/end-space 1000, gap 500 W/m2 K), not measured. The entered current cap is
5 A peak, with 48 V bus; this is not a physical continuous-current qualification.

The record retains, for each sampled speed, the coupled and directly solved torque
and winding temperature and the direct check against every frozen limiting-point
band (flux components, voltage, torque, iron loss and propagated core
temperatures), together with iterations/residuals, source map keys, source SHA256,
native computation identity and inputs. This tests the coupling/direct-check path;
it does not replace the broader intermediate/off-grid map acceptance collection,
prove global optimality, or qualify cooling or magnet temperature.

Reproduce with the supported Python environment and PYTHONPATH at the checkout:

```
python -m tools.check_thermal_rating --maps-root /tmp/coilem-spm-temperature-check/maps --out /tmp/coilem-spm-rating.json
```

This resumes or computes the two endpoint maps before the search, then re-solves
the final points. Use a bounded solve cache when collecting alongside other jobs.

## Efficiency at running temperature

The Thermal torque curve in the app includes a running-temperature map.
The efficiency map in the performance view still uses the entered winding
temperature. Older saved thermal curves open with the data they recorded.

The thermal stream accepts `running_torque_points=13`. It defaults to zero
when omitted. The result includes `running_map` with an electromagnetic
torque axis in N·m and one column per positive speed. The white line uses
the continuous torque curve, including its gaps. Each cell keeps the actual
current, current angle, temperatures, losses and power when available.

The PDF shows the map with the best point of each speed and the reasons for
missing points. The CSV lists every point under `running_efficiency_map`,
with one sample index per point. `coilem.thermal_curve` and
`coilem thermal-curve` calculate the same map. These exports give power and
losses only for settled points whose speed did not fail its direct solve.

For each speed the search reuses the fixed-current thermal solutions.
It tries adjacent currents at the same angle that straddle the target,
without crossing a failed sample. It ranks starting estimates by the drive
limits and either current or heat. It then varies current and solves for
the temperatures again until the settled torque is within 0.1% of target
or 0.0000001 N·m, whichever is larger. This finite search can miss a narrow
operating region. It does not certify a global minimum. The temperatures
must stay within the solved magnet temperature range.

Striped cells mark short-time operation above a part limit or the drive's
continuous current. They have no running efficiency or duration estimate.
If heating stops the search before it can find the requested torque,
a stripe requires an overheating sample whose cold map reaches at least
that torque within the voltage limit, using the design winding resistance.
Only the reason is shown. The cold values do not become running results.

Each speed records the direct check of its limiting point in `direct_check`.
If the check fails, the entire column withholds efficiency, including in
each loss table. A pass checks the limiting point only. Grey cells have no
reported efficiency. Select a cell to see its reason.
The cooling assumptions apply at every speed. The result is experimental.
