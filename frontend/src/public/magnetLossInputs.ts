/** Design inputs that only the magnet loss uses: how the magnets are cut, and their resistivity. The field solve does not change with them. */

import type { MotorConfig } from './model';

export const MAGNET_PIECE_FIELDS = ['magnet_segments_across_width', 'magnet_segments_along_stack'] as const;
export type MagnetPieceField = typeof MAGNET_PIECE_FIELDS[number];
/** The backend's own limits (backend/models/config.py). */
export const MOST_MAGNET_PIECES: Record<MagnetPieceField, number> = { magnet_segments_across_width: 100, magnet_segments_along_stack: 500 };
const HIGHEST_RESISTIVITY_UOHM_M = 1e12;

/** The value the backend uses for a grade without an entered one (backend/magnet_loss.py), in µΩ·m. */
export const gradeResistivityUohmM = (grade: string) => (grade === 'Ferrite_Y30' ? 1e8 : 1.3);

const isPieceField = (field: string): field is MagnetPieceField => (MAGNET_PIECE_FIELDS as readonly string[]).includes(field);

/** The design with one of these inputs changed, or null for any other field. One piece and the grade's own resistivity are left out, as in the design file. */
export function changeMagnetLossInput(config: MotorConfig, field: string, value: unknown): MotorConfig | null {
  if (isPieceField(field)) {
    const rotor = { ...config.rotor };
    // Never a count that the solve or the design file would refuse.
    const pieces = typeof value === 'number' && Number.isFinite(value) ? Math.min(MOST_MAGNET_PIECES[field], Math.round(value)) : 1;
    if (pieces > 1) rotor[field] = pieces;
    else delete rotor[field];
    return { ...config, rotor };
  }
  if (field === 'magnet_resistivity_uohm_m') {
    const materials = { ...config.materials };
    if (typeof value === 'number' && value > 0) materials.magnet_resistivity_uohm_m = Math.min(HIGHEST_RESISTIVITY_UOHM_M, value);
    else delete materials.magnet_resistivity_uohm_m;
    return { ...config, materials };
  }
  return null;
}

/** Take these inputs from a design file into the design read so far. A file without them leaves it as it is. */
export function readMagnetLossInputs(config: MotorConfig, rotor: Record<string, unknown>, materials: Record<string, unknown>): void {
  for (const field of MAGNET_PIECE_FIELDS) {
    const pieces = rotor[field];
    if (pieces == null) continue;
    if (typeof pieces !== 'number' || !Number.isInteger(pieces) || pieces < 1 || pieces > MOST_MAGNET_PIECES[field]) {
      throw new Error(`Magnet pieces ${field === 'magnet_segments_across_width' ? 'across the width' : 'along the stack'} must be a whole number from 1 to ${MOST_MAGNET_PIECES[field]}.`);
    }
    config.rotor[field] = pieces;
  }
  const resistivity = materials.magnet_resistivity_uohm_m;
  if (resistivity == null) return;
  if (typeof resistivity !== 'number' || !(resistivity > 0 && resistivity <= HIGHEST_RESISTIVITY_UOHM_M)) throw new Error('Magnet resistivity must be a positive number of µΩ·m.');
  config.materials.magnet_resistivity_uohm_m = resistivity;
}
