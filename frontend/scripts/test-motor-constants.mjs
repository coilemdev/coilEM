import assert from 'node:assert/strict';

import { importTypeScriptModule } from './import-typescript-module.mjs';

const {
  CONSISTENCY_MAX_CURRENT_ANGLE_DEG,
  CONSISTENCY_TOLERANCE_PCT,
  consistencyNotApplicable,
  formatSignificant,
  hasMotorConstants,
  motorConstantsView,
} = await importTypeScriptModule(new URL('../src/public/machineConstants.ts', import.meta.url));

const shown = (item) => item.text;
const close = (actual, expected, message) => assert.ok(Math.abs(actual - expected) <= 1e-9 * Math.abs(expected), `${message}: ${actual} vs ${expected}`);

// The default example run in #99: 30 A rms, 2,400 rpm, 0°, 8 poles.
const kt = 0.288;
const ke = 0.201;
const view = motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke, lambda_pm_Wb: 0.0501 });

// Kt shows once, per rms A = √2 × the stored per-peak-A value, which is the hover hint.
assert.equal(shown(view.kt), '0.407', 'Kt per rms A');
close(view.kt.value, kt * Math.SQRT2, 'Kt per rms A');
assert.equal(view.kt.unit, 'N·m/A rms');
assert.equal(view.kt.siHint, '0.288 N·m/A per peak ampere (SI)');

// Ke in V/krpm line-to-line rms, derived independently: at 1,000 rpm the
// per-phase peak EMF is Ke·ω, its rms is ÷√2, and line-to-line is ×√3.
const omegaAt1000Rpm = 1000 * 2 * Math.PI / 60;
const lineRmsAt1000Rpm = Math.sqrt(3) * (ke * omegaAt1000Rpm) / Math.SQRT2;
close(view.ke.value, lineRmsAt1000Rpm, 'Ke V/krpm L-L rms');
assert.equal(shown(view.ke), '25.8');
assert.equal(view.ke.unit, 'V/krpm L-L rms');
assert.equal(view.ke.siHint, '0.201 V·s/rad, phase peak per mechanical rad/s (SI)');
assert.equal(view.lambdaPm.siHint, undefined, 'only Kt and Ke carry an SI hint');

// Kv uses peak line-to-line back-EMF, so E_peak = Ke_SI × ω × √3.
close(view.kv.value, 1000 / (Math.sqrt(3) * ke * omegaAt1000Rpm), 'Kv from peak line-to-line voltage');
assert.equal(shown(view.kv), '27.4');
assert.equal(view.kv.unit, 'RPM/V L-L peak');

assert.equal(shown(view.lambdaPm), '50.1', 'λpm in mWb');
assert.equal(view.lambdaPm.unit, 'mWb');

// T·ω = 1.5·E_pk·I_pk, so Kt = 1.5·Ke; the check is their ratio as a percentage.
close(view.consistency.value, kt / (1.5 * ke) * 100, 'consistency');
assert.equal(shown(view.consistency), '95.5');
assert.equal(view.consistencyStatus, 'ok');
// A #80-type error, Ke read at half, would show about 200%.
assert.equal(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke / 2 }).consistencyStatus, 'check');

// OK within ±10 points of 100%, inclusive.
assert.equal(CONSISTENCY_TOLERANCE_PCT, 10);
const statusAt = (percent) => motorConstantsView({ Kt_Nm_per_A: 1.5 * 0.2 * percent / 100, Ke_Vs_per_rad_mech: 0.2 }).consistencyStatus;
assert.equal(statusAt(90), 'ok');
assert.equal(statusAt(110), 'ok');
assert.equal(statusAt(89.9), 'check');
assert.equal(statusAt(110.1), 'check');

// Six-step and no-load runs report no Kt: no consistency either, Ke and λpm stay.
const sixStep = motorConstantsView({ Kt_Nm_per_A: null, Ke_Vs_per_rad_mech: ke, lambda_pm_Wb: 0.0501 });
assert.equal(shown(sixStep.kt), '—');
assert.equal(sixStep.kt.siHint, undefined, 'no hint without a value');
assert.equal(shown(sixStep.consistency), '—');
assert.equal(sixStep.consistencyStatus, 'unavailable');
assert.equal(shown(sixStep.ke), '25.8');
assert.equal(shown(sixStep.kv), shown(view.kv), 'Ke alone is sufficient to estimate Kv');
for (const invalidKe of [undefined, null, 0, -ke, NaN, Infinity]) {
  const { kv } = motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: invalidKe });
  assert.equal(kv.value, null);
  assert.equal(shown(kv), '—');
}
assert.equal(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: 0 }).consistencyStatus, 'unavailable', 'no Ke, no ratio');

// Negative torque (a generating current angle) keeps its sign, with a true minus.
const generating = motorConstantsView({ Kt_Nm_per_A: -kt, Ke_Vs_per_rad_mech: ke });
assert.equal(shown(generating.kt), '−0.407');
assert.equal(generating.kt.siHint, '−0.288 N·m/A per peak ampere (SI)');
assert.equal(generating.consistencyStatus, 'check');

// The check assumes q-axis current and magnet torque only. The Pyleecan Prius loaded case
// runs at γ 50° with saliency 1.73: 118% there is reluctance torque, not an error, so it
// shows without a badge and a note points to the Torque–λdq agreement.
const priusKt = 353.95 / 250;
const priusKe = 4 * 0.1995;
const prius = motorConstantsView({
  Kt_Nm_per_A: priusKt, Ke_Vs_per_rad_mech: priusKe,
  dq_flux_linkage: { torque_agreement_pct: 99.96, current_angle_deg: 49.9997, apparent_L_d_H: 1.20e-3, apparent_L_q_H: 2.07e-3 },
});
assert.equal(shown(prius.consistency), '118.3');
assert.equal(prius.consistencyStatus, 'not-applicable');
assert.match(prius.consistencyNote, /current is at 50\.0°/);
assert.match(prius.consistencyNote, /saliency Lq\/Ld 1\.72/, "2.07 / 1.20 mH");
assert.match(prius.consistencyNote, /Torque–λdq agreement/);
assert.doesNotMatch(consistencyNotApplicable({ current_angle_deg: 30, apparent_L_d_H: 4.7e-5, apparent_L_q_H: 4.8e-5 }), /saliency/,
  'a surface-magnet rotor at 30° loses cos γ of its magnet torque but adds no reluctance torque');
// On the q-axis even an IPM has no d-axis current and so no reluctance torque: the check applies.
assert.equal(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke, dq_flux_linkage: { current_angle_deg: 0.0 } }).consistencyStatus, 'ok');
assert.equal(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke, dq_flux_linkage: { current_angle_deg: 4.9 } }).consistencyStatus, 'ok');
assert.equal(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke }).consistencyNote, null, 'no d/q record: the check stands');
assert.equal(CONSISTENCY_MAX_CURRENT_ANGLE_DEG, 5);

// Three significant figures, never an exponent; whole numbers keep every digit.
assert.equal(formatSignificant(0.288), '0.288');
assert.equal(formatSignificant(25.7795), '25.8');
assert.equal(formatSignificant(9.996), '10.0', 'rounding up to the next decade keeps three figures');
assert.equal(formatSignificant(0.000123456), '0.000123');
assert.equal(formatSignificant(1282.4), '1282');
assert.equal(formatSignificant(0), '0');

assert.equal(hasMotorConstants({}), false, 'older runs without constants render nothing');
assert.equal(hasMotorConstants({ Kt_Nm_per_A: null, Ke_Vs_per_rad_mech: Number.NaN }), false);
assert.equal(hasMotorConstants({ lambda_pm_Wb: 0.05 }), true);

console.log('motor constants: conversions, formatting and the consistency check pass');

// A delta winding (0.5.11): the stored constants are per winding. At the terminals the
// line current is √3 × the winding current, so Kt per rms line ampere is ÷√3, and the
// line-to-line voltage is the winding voltage, so Ke L-L is ÷√3 of the wye reading.
{
  const wyeView = motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke, lambda_pm_Wb: 0.0501 }, 'wye');
  const deltaView = motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke, lambda_pm_Wb: 0.0501 }, 'delta');
  close(deltaView.kt.value, (kt * Math.SQRT2) / Math.sqrt(3), 'delta Kt per rms line A');
  close(deltaView.ke.value, wyeView.ke.value / Math.sqrt(3), 'delta Ke from the line-to-line voltage');
  close(deltaView.kv.value, wyeView.kv.value * Math.sqrt(3), 'delta Kv');
  // The per-winding consistency check does not depend on the connection.
  assert.equal(deltaView.consistency.text, wyeView.consistency.text, 'consistency per winding');
  assert.equal(deltaView.kt.siHint, '0.288 N·m/A per peak winding ampere (SI)');
  assert.deepEqual(motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke }), motorConstantsView({ Kt_Nm_per_A: kt, Ke_Vs_per_rad_mech: ke }, 'wye'), 'wye is the default');
}
console.log('motor constants delta checks passed');

// Motor constant Km = T / √P_cu = Kt_pk / √(1.5·R_w) = Kt_rms_line / √(1.5·R_LL).
// Connection-invariant across wye and delta, and uses winding resistance at the run's temperature.
{
  const phaseOhm = 0.045;
  const phaseOhm20C = 0.036;
  const summaryWithR = {
    Kt_Nm_per_A: kt,
    Ke_Vs_per_rad_mech: ke,
    lambda_pm_Wb: 0.0501,
    winding_resistance: {
      phase_resistance_ohm: phaseOhm,
      phase_resistance_20C_ohm: phaseOhm20C,
      winding_temperature_C: 80,
    },
  };
  const wyeKm = motorConstantsView(summaryWithR, 'wye');
  const deltaKm = motorConstantsView(summaryWithR, 'delta');
  const expectedKm = kt / Math.sqrt(1.5 * phaseOhm);
  const expectedKm20C = kt / Math.sqrt(1.5 * phaseOhm20C);
  close(wyeKm.km.value, expectedKm, 'wye Km');
  close(deltaKm.km.value, expectedKm, 'delta Km matches wye');
  // Check against the datasheet formula Kt_rms_line / √(1.5·R_LL) for both connections.
  close(wyeKm.km.value, wyeKm.kt.value / Math.sqrt(1.5 * (2 * phaseOhm)), 'wye datasheet Km formula');
  close(deltaKm.km.value, deltaKm.kt.value / Math.sqrt(1.5 * ((2 / 3) * phaseOhm)), 'delta datasheet Km formula');
  assert.equal(wyeKm.km.unit, 'N·m/√W');
  assert.equal(shown(wyeKm.km), '1.11');
  assert.equal(wyeKm.km.siHint, `At 80 °C (${formatSignificant(expectedKm20C)} N·m/√W at 20 °C)`);
  assert.equal(deltaKm.km.siHint, wyeKm.km.siHint);

  // At 20 °C the hover hint states the temperature without repeating a separate 20 °C value.
  const at20C = motorConstantsView({
    Kt_Nm_per_A: kt,
    winding_resistance: { phase_resistance_ohm: phaseOhm20C, phase_resistance_20C_ohm: phaseOhm20C, winding_temperature_C: 20 },
  });
  close(at20C.km.value, expectedKm20C, 'Km at 20 °C');
  assert.equal(at20C.km.siHint, 'At 20 °C');

  // Missing temperature omits the hover hint; missing/non-positive Kt or R omits Km.
  const noTemp = motorConstantsView({ Kt_Nm_per_A: kt, winding_resistance: { phase_resistance_ohm: phaseOhm } });
  close(noTemp.km.value, expectedKm, 'Km without temperature');
  assert.equal(noTemp.km.siHint, undefined);

  assert.equal(view.km.value, null, 'no winding_resistance -> no Km');
  assert.equal(shown(view.km), '—');
  for (const badR of [undefined, null, 0, -phaseOhm, Number.NaN, Number.POSITIVE_INFINITY]) {
    const { km } = motorConstantsView({ Kt_Nm_per_A: kt, winding_resistance: { phase_resistance_ohm: badR } });
    assert.equal(km.value, null);
    assert.equal(shown(km), '—');
  }
  for (const badKt of [undefined, null, 0, -kt, Number.NaN]) {
    const { km } = motorConstantsView({ Kt_Nm_per_A: badKt, winding_resistance: { phase_resistance_ohm: phaseOhm } });
    assert.equal(km.value, null);
    assert.equal(shown(km), '—');
  }
}
console.log('motor constant Km checks passed');
