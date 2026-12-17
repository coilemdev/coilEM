import type { MotorConfig } from './model';

type Stator = MotorConfig['stator'];
export type SlotShape = NonNullable<Stator['slot_shape']>;
export type SlotMemory = {
  body?: Pick<Stator, 'slot_opening_mm' | 'tooth_width_mm'>;
  width?: number;
  tooth?: number;
  radius?: number;
  taperedRadius?: number;
  taperedRound?: boolean;
};

function dimensions(config: MotorConfig) {
  const s = config.stator;
  const sign = config.rotor_layout === 'outer' ? -1 : 1;
  const bore = (sign < 0 ? s.OD_mm : s.ID_mm) / 2;
  const back = (sign < 0 ? s.ID_mm : s.OD_mm) / 2 - sign * s.yoke_thickness_mm;
  const pitch = 2 * Math.PI / s.slot_count;
  const min = sign < 0 ? 0.5 : 2;
  const r = Math.min(bore, back);
  const max = 2 * r * Math.sin((pitch - min / r) / 2);
  return { bore, back, pitch, min, max, sign };
}

// Project the physical chord onto both circles for existing arc-width readouts.
export function deriveParallelSlot(config: MotorConfig): MotorConfig {
  const s = config.stator;
  const tooth = s.slot_shape === 'constant_width_tooth';
  if (!tooth && s.slot_shape !== 'parallel_slot' && !(s.slot_shape === 'round_bottom' && s.slot_width_mm != null)) return config;
  const { bore, back, pitch, min, max } = dimensions(config);
  const width = Math.max(0, Math.min(max, tooth ? s.tooth_width_mm : s.slot_width_mm ?? min));
  const arc = (r: number) => 2 * r * Math.asin(Math.min(1, width / (2 * r)));
  if (tooth) return { ...config, stator: { ...s, slot_opening_mm: Math.max(min, bore * pitch - arc(bore)) } };
  return { ...config, stator: { ...s, slot_opening_mm: arc(bore), tooth_width_mm: back * pitch - arc(back) } };
}

export function changeSlotShape(config: MotorConfig, shape: SlotShape, memory: SlotMemory, taperedRound?: boolean): MotorConfig {
  const s = { ...config.stator };
  if (s.slot_width_mm != null) memory.width = s.slot_width_mm;
  else if (s.slot_shape === 'constant_width_tooth') memory.tooth = s.tooth_width_mm;
  else memory.body = { slot_opening_mm: s.slot_opening_mm, tooth_width_mm: s.tooth_width_mm };
  if (s.slot_shape === 'round_bottom') {
    memory.taperedRound = s.slot_width_mm == null;
    if (memory.taperedRound) memory.taperedRadius = s.slot_bottom_radius_mm;
    else memory.radius = s.slot_bottom_radius_mm;
  }
  if (taperedRound != null) memory.taperedRound = taperedRound;
  delete s.slot_shape;
  delete s.slot_width_mm;
  delete s.slot_bottom_radius_mm;
  if (shape !== 'parallel_tooth') s.slot_shape = shape;
  if (shape === 'parallel_slot' || (shape === 'round_bottom' && !memory.taperedRound)) {
    const { bore, min, max } = dimensions(config);
    const opening = memory.body?.slot_opening_mm ?? s.slot_opening_mm;
    const chord = 2 * bore * Math.sin(opening / (2 * bore));
    if (shape === 'round_bottom' && memory.radius != null) s.slot_bottom_radius_mm = memory.radius;
    s.slot_width_mm = memory.width ?? Math.max(min, Math.min(Math.floor(max * 100) / 100, Math.round(chord * 100) / 100));
  } else if (shape === 'constant_width_tooth') {
    const { bore, pitch, min, max, sign } = dimensions(config);
    const shoulder = bore + sign * (s.tooth_shoe_height_mm ?? 1.5);
    const r = Math.min(bore, shoulder);
    const shoeLimit = s.tooth_shoe_enabled ? 2 * r * Math.sin(pitch / 2 - ((s.tooth_shoe_overhang_mm ?? 1.5) + 0.05) / r) : max;
    const initial = memory.body?.tooth_width_mm ?? s.tooth_width_mm;
    s.tooth_width_mm = memory.tooth ?? Math.max(min, Math.min(initial, Math.floor(Math.min(max, shoeLimit) * 100) / 100));
  } else {
    Object.assign(s, memory.body);
    if (shape === 'round_bottom' && memory.taperedRadius != null) s.slot_bottom_radius_mm = memory.taperedRadius;
  }
  return deriveParallelSlot({ ...config, stator: s });
}

// Mirror rounded_slot_wall so the limit stays live during invalid edits, when
// there is no preview. The actual contours always come from the backend.
export function slotControls(config: MotorConfig) {
  const s = config.stator;
  const { bore, back, pitch, sign, min, max } = dimensions(config);
  const depth = Math.abs(back - bore);
  const height = s.tooth_shoe_enabled ? s.tooth_shoe_height_mm ?? 1.5 : 0;
  const overhang = s.tooth_shoe_enabled ? s.tooth_shoe_overhang_mm ?? 1.5 : 0;
  const uSlot = s.slot_shape === 'round_bottom' && s.slot_width_mm != null;
  const shoulder = bore + sign * (uSlot && overhang <= 0 ? 0 : height);
  const width = s.slot_width_mm ?? 0;
  const { full, available } = uSlot
    ? uSlotLimits(width, shoulder, back, sign)
    : taperedLimits(s, bore, back, pitch, height, depth, shoulder, sign);
  const radius = s.slot_bottom_radius_mm ?? full;
  const half = width / 2;
  const tangent = sign < 0 ? back + radius : Math.sqrt((back - radius) ** 2 - (half - radius) ** 2);
  const straight = sign * (tangent - Math.sqrt(shoulder ** 2 - half ** 2));
  let error = '';
  if (s.slot_shape === 'constant_width_tooth') {
    const limit = shoulder * (pitch / 2 - Math.asin(s.tooth_width_mm / (2 * shoulder)));
    if (!(s.tooth_width_mm >= min && s.tooth_width_mm <= max)) {
      error = max < min ? 'Reduce slot count to leave room for the teeth.'
        : `Use a tooth width of ${min} to ${Math.floor(max * 1000) / 1000} mm to keep at least ${min} mm of slot.`;
    } else if (s.tooth_shoe_enabled && overhang >= limit) {
      error = `Reduce shoe overhang below ${limit.toFixed(3)} mm to keep the slot open.`;
    }
  } else if ((s.slot_shape === 'parallel_slot' || uSlot) && !(width >= min && width <= max)) {
    error = max < min ? 'Reduce slot count to leave room for the teeth.'
      : `Use a slot width of ${min} to ${Math.floor(max * 1000) / 1000} mm to keep at least ${min} mm of tooth.`;
  } else if (s.slot_shape === 'round_bottom') {
    if (!(available > 0 && full > 0 && Number.isFinite(full))) error = 'Reduce shoe or yoke height to leave room for the rounded bottom.';
    else if (!(radius > 0 && radius <= full)) error = `Use a positive radius up to ${Math.floor(full * 1000) / 1000} mm or choose Full round.`;
    else if (radius >= available || (uSlot && straight <= 1e-6)) error = `Increase slot depth or use a radius below ${available.toFixed(3)} mm to clear the mouth or shoe.`;
  }
  if (!error && overhang * 2 >= s.slot_opening_mm) error = `Reduce shoe overhang below ${(s.slot_opening_mm / 2).toFixed(3)} mm.`;
  return { min, max, full: Number.isFinite(full) ? Math.max(0, full) : 0, available, error, uSlot, depth, straight, flat: width - 2 * radius };
}

function uSlotLimits(width: number, shoulder: number, back: number, sign: number) {
  const full = width / 2;
  // A fillet can extend only to the end of the straight wall.
  const available = sign < 0 ? Math.sqrt(shoulder ** 2 - full ** 2) - back
    : (back ** 2 - shoulder ** 2) / (2 * (back - full));
  return { full, available };
}

function taperedLimits(s: Stator, bore: number, back: number, pitch: number, height: number, depth: number, shoulder: number, sign: number) {
  const mouth = Math.min(0.48 * pitch, s.slot_opening_mm / (2 * bore));
  const end = Math.min(0.48 * pitch, Math.max(0.5, pitch * back - s.tooth_width_mm) / (2 * back));
  const start = mouth + (end - mouth) * height / depth;
  const x = shoulder * Math.cos(start);
  const y = shoulder * Math.sin(start);
  const slope = (back * Math.sin(end) - y) / (back * Math.cos(end) - x);
  const norm = Math.hypot(1, slope);
  const segment = back ** 2 * (end - Math.sin(end) * Math.cos(end));
  const half = back * Math.sin(end);
  const dx = back * Math.cos(end) + segment / (half + Math.sqrt(half ** 2 + slope * segment)) - x;
  const full = (y + dx * slope) / (norm + sign * slope);
  const available = sign * dx * norm / (norm + sign * slope);
  return { full, available };
}
