/**
 * The figures a designer reads off a winding, for the Layout view's dock: slots
 * per pole per phase, the winding factor as its distribution and pitch parts,
 * and the parallel-path counts the winding divides into evenly.
 */

/** Slots per pole per phase, q; null without a slot or pole count. */
export function slotsPerPolePerPhase(slotCount: number, poleCount: number): number | null {
  if (!(slotCount > 0) || !(poleCount > 0)) return null;
  return slotCount / (3 * poleCount);
}

/** q as it is usually written: whole, or to three decimals without trailing zeros. */
export function formatSlotsPerPolePerPhase(q: number): string {
  return String(Math.round(q * 1000) / 1000);
}

/**
 * Fundamental pitch factor of a coil spanning `spanSlots` slots: 1 at full pitch
 * (one pole pitch, slots / poles). The same expression as
 * backend/winding_utils.py distributed_pitch_factor, and it holds for a tooth
 * coil, whose span is one slot.
 */
export function pitchFactor(spanSlots: number, slotCount: number, poleCount: number): number {
  if (!(slotCount > 0) || !(poleCount > 0)) return 0;
  return Math.abs(Math.sin((Math.PI * spanSlots * poleCount) / (2 * slotCount)));
}

export interface WindingFactorParts {
  /** k_d: how much the spread of a phase's coils over several slots costs. */
  distribution: number;
  /** k_p: how much a coil shorter or longer than a pole pitch costs. */
  pitch: number;
}

/**
 * The winding factor k_w as k_d × k_p. `knownPitch` is the backend's own pitch
 * factor where it sends one. Null where the split would not mean anything: no
 * factor, a coil that links no fundamental flux, or parts that come out above 1.
 */
export function windingFactorParts(
  windingFactor: number | null,
  spanSlots: number | null,
  slotCount: number,
  poleCount: number,
  knownPitch: number | null = null,
): WindingFactorParts | null {
  if (windingFactor === null || !(windingFactor > 0)) return null;
  const pitch = knownPitch !== null && knownPitch > 0
    ? knownPitch
    : spanSlots !== null && spanSlots > 0 ? pitchFactor(spanSlots, slotCount, poleCount) : 0;
  if (!(pitch > 1e-6)) return null;
  const distribution = windingFactor / pitch;
  if (distribution > 1 + 1e-3) return null;
  return { distribution: Math.min(1, distribution), pitch };
}

/**
 * Parallel-path counts that give every path the same number of coils in series:
 * the divisors of the coils per phase, up to the most the backend accepts
 * (backend/models/config.py WindingConfig.parallel_paths le=32).
 */
export function evenPathCounts(coilsPerPhaseCount: number, maximum = 32): number[] {
  const coils = Math.floor(coilsPerPhaseCount);
  if (!(coils > 0)) return [1];
  return Array.from({ length: Math.min(maximum, coils) }, (_, index) => index + 1)
    .filter((candidate) => coils % candidate === 0);
}
