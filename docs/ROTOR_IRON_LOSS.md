# Experimental rotor iron loss

Rotor iron loss is an explicit option under **Losses & efficiency**.
It defaults off. The Python/CLI analysis name is `rotor_loss`; the solve-options field is
`rotor_iron_loss`. Enabling it adds rotor poses of its own and a fresh closure
solve, so it can substantially increase run time (see [How much of a turn is
solved](#how-much-of-a-turn-is-solved)). In the app the option is
disabled, with the reason, for a design it does not support; `coilem check`
and `coilem.check` give the same reason as a warning before any solve.

The supported calculation follows fixed rotor steel cells through a complete
mechanical turn and transforms the magnetic field into rotor coordinates.
It estimates rotor hysteresis and classical **lamination** eddy loss using the
bundled M350-50A empirical coefficients. Both components and their total are
reported separately, with method, material, sampling and frequency-coverage
provenance. Completed requested rotor loss enters the operating-point and map
loss balances exactly once. An unavailable requested term is not silently zero;
incomplete loss accounting withholds efficiency.

## How much of a turn is solved

A turn is sampled at 384 poses. Seen from the rotor, a balanced motor repeats
itself several times in that turn: after a few slots the winding looks the same
again, with its currents a fixed angle later, and the rotor has moved with them.
coilEM works out from the winding how many slots that takes and solves only that
part, for example 64 poses for 12 slots and 8 poles, or 16 for 24 slots and 8
poles.

One more pose closes the part. If the field there differs from the field at the
start by more than 1% of its own change, in the steel or in the magnets, the
full turn is solved instead. If that fails and only the magnets needed it, the
steel's loss from the part stands and the magnet loss is unavailable. The
result records the poses per turn (`samples_per_mechanical_turn`), how many
parts are alike (`repeats_per_turn`) and the difference at the closing pose.

## In torque-speed and temperature maps

A torque-speed map solves these losses at nine of its points: at zero current,
at half and at full current with current angles of 0, 45 and 90 degrees, and at
three quarters of the current with 30 and 75 degrees (or the nearest angles and
currents on the grid). The first seven give a smooth estimate for each part of
the loss as a function of id and iq. The last two only check it. If the
estimate misses the rotor iron loss or the magnet loss there by more than 3%,
every point is solved instead, which takes about three times as long. A miss
below 0.05% of all iron and magnet loss at that point is allowed as well, so a
very small loss cannot fail the check. The check fails when the steel is deep in
saturation, at several times the rated current. Otherwise all nine are used for
the estimate at the other points.

The map records this in `rotor_loss_sampling`: the solved and the check points,
the differences and whether the estimate was accepted. An estimated point has
`rotor_loss_interpolated` with the method `between_currents/v1` instead of
`rotor_iron_loss`. Before a run the app shows how many points
solve the rotor and their extra positions.

The efficiency map scales hysteresis with speed, and lamination eddy loss and
magnet loss with the speed squared. Magnet loss has its own table,
`magnet_loss_W`, and is not part of `iron_loss_W`. The scaling leaves out the
eddy currents' own field, so the magnet loss reads high at high speed. No speed
range has been checked yet. The map says so, and from 5% up it also estimates up
to how much too high the loss reads at its top speed.

The thermal curve's two maps, with cold and with hot magnets, hold the same
losses. Between their temperatures both are interpolated, and every point then
carries `rotor_loss_interpolated` with the method
`between_magnet_temperatures/v1`. If one of the nine points has no result, that
loss is unavailable for the whole map, never zero.

## Supported requests and limits

- Full-motor models (`symmetry: full`) of inner SPM or flat-buried IPM rotors,
  and of outer-rotor (outrunner) SPM motors.
- Sinusoidal excitation, positive mechanical speed, the Newton nonlinear solver
  and M350-50A rotor steel.
- Imported reference geometries, V-shape IPM, sector solves, unsupported
  steels and other excitation modes return an unavailable status.

For an outer rotor the loss is that of the steel ring behind the magnets,
treated as laminated M350-50A. Many outrunners use a solid steel shell
instead. Eddy currents in a solid shell are larger than the lamination term
and are not calculated, so for those motors the figure is a lower bound on
the ring's loss. A six-step (BLDC) drive is not supported yet: choose a
sinusoidal drive to get the number.

**Rotor iron loss is experimental.** The material coefficients cover up to 1 kHz and 1.5 T. Results beyond that range use extrapolation.

This model does not include eddy currents in a shaft, sleeve or solid steel
rotor, a separate excess-loss term, minor-loop or rotating-flux corrections,
manufacturing effects, or loss feedback into the magnetic solve.
Classical eddy loss in the laminated rotor steel is included in this feature.

Sector validation is deferred beyond 0.5.9. Existing limited sector solves
remain experimental, and sector rotor loss stays unavailable pending
[#319](https://github.com/coilemdev/coilem/issues/319).

## Magnet loss

The same full turn also gives the eddy-current loss in the magnets, with no
extra solves. It is experimental: it has not been compared with a reference
motor yet.

As the rotor passes the teeth, the field in each magnet changes and drives a
current along the stack and back. coilEM works that current out from the
magnetic vector potential in the magnet, for every harmonic of the turn.

- **Insulated pieces:** each piece carries no net current. Set
  `magnet_segments_across_width` and `magnet_segments_along_stack` for magnets
  that are cut into pieces. In the app they are under Magnet loss in the rotor
  section of Design. Without them each magnet is one piece. Curved
  surface magnets are cut along radii and all others straight. That includes
  buried magnets drawn as arcs, which no comparison covers.
- **Short magnets:** the current also has to turn around at the ends, which
  lowers the loss. The correction is the exact solution for a flat plate in an
  even field. `magnet_loss_2d_W` gives the loss without it, to compare with a 2D
  reference.
- **Resistivity:** 1.3 µΩ·m for neodymium magnets. That is what the
  [Arnold catalogue](https://www.arnoldmagnetics.com/wp-content/uploads/2019/06/Arnold-Neo-Catalog.pdf#page=7)
  (grade N42, Rev. 210607) prints across the magnetization, the way the current
  runs. The loss goes down as the resistivity goes up, and catalogues differ:
  Dexter Magnetic Technologies prints 1.2 to 1.6, and an older Arnold catalogue
  1.8. Ferrite is close to an insulator. Set `magnet_resistivity_uohm_m` for
  your own magnets, or Magnet Resistivity in the app. No change with temperature
  is applied.
- **What it leaves out:** the field of the eddy currents themselves, so the loss
  reads high. The effect is large for a field that is even across a wide piece at
  high speed, and small for the narrow ripple of the slots. From 5% up the
  result says up to how much too high the loss reads, an estimate made from the
  field across each piece. It takes the easiest case, in which the flux of these
  currents returns through steel only. An air gap in its way makes the
  difference smaller, so do not divide the loss by it.
- **Rotor positions:** 384 a turn. The result says so when the highest quarter
  of the harmonics carries 5% of the loss or more, because then some loss can
  be missing.
- **Where it is counted:** it brakes the rotor, like rotor iron loss.
