import type { MotorConfig } from './model';
import { magneticAirgapMm } from './motorAirgap';

export const MAGNIFIER_REST_CAPTION = 'Slot 1 (0°) · hover to move';

/** The solved motor's extent, and the air gap's middle, where slot 1 meets the magnets. */
export interface MagnifierMotor {
  innerMm: number;
  outerMm: number;
  gapMm: number;
}

/** An outer rotor's hub is empty inside the stator's bore; an inner rotor is solid to its centre. */
export function magnifierMotor(config: MotorConfig | null | undefined): MagnifierMotor | null {
  if (!config) return null;
  const outer = config.rotor_layout === 'outer';
  const halfGapMm = magneticAirgapMm(config) / 2;
  const innerMm = outer ? config.stator.ID_mm / 2 : 0;
  const outerMm = (outer ? config.rotor.OD_mm : config.stator.OD_mm) / 2;
  const gapMm = outer ? config.stator.OD_mm / 2 + halfGapMm : config.stator.ID_mm / 2 - halfGapMm;
  return innerMm >= 0 && gapMm > innerMm && outerMm > gapMm ? { innerMm, outerMm, gapMm } : null;
}

/** Where the view draws the motor: its centre in view px, its scale, and its turn clockwise on screen. */
export interface MagnifierPlacement {
  x: number;
  y: number;
  pixelsPerMm: number;
  rotationDeg: number;
}

/**
 * The view point the magnifier centres on. It follows the pointer over the motor
 * and up to `reachPx` past its edges. Anywhere else, or before the first hover, it
 * rests on slot 1, which sits at 0°, so the panel is never empty. Without a motor
 * it only follows the pointer.
 */
export function magnifierPoint(
  pointer: { x: number; y: number } | null,
  motor: MagnifierMotor | null,
  placement: MagnifierPlacement | null,
  reachPx: number,
): { x: number; y: number; atPointer: boolean } | null {
  if (!motor || !placement) return pointer ? { ...pointer, atPointer: true } : null;
  const { x, y, pixelsPerMm, rotationDeg } = placement;
  if (pointer) {
    const radiusPx = Math.hypot(pointer.x - x, pointer.y - y);
    if (radiusPx <= motor.outerMm * pixelsPerMm + reachPx && radiusPx >= motor.innerMm * pixelsPerMm - reachPx) {
      return { ...pointer, atPointer: true };
    }
  }
  const turn = (rotationDeg * Math.PI) / 180;
  const gapPx = motor.gapMm * pixelsPerMm;
  return { x: x + gapPx * Math.cos(turn), y: y + gapPx * Math.sin(turn), atPointer: false };
}

/** How far past the motor's edge the magnifier still follows: a quarter of its window, so the motor stays in it. */
export function magnifierReachPx(width: number, height: number, magnification: number): number {
  return Math.min(width, height) / magnification / 4;
}
