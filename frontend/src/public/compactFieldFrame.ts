/**
 * Reads a field frame in the uncompressed compact form of backend/field_frame_codec.py: eight letters, the length of a
 * JSON header, the header, and the long lists as plain arrays. The result has the same lists as the JSON form.
 */

export const COMPACT_FIELD_FRAME_SCHEMA = 'coilem.compact_field_frame.v1';
const LETTERS = 'COILEMF0';

const READERS: Record<string, (buffer: ArrayBuffer) => ArrayLike<number>> = {
  '<f4': (buffer) => new Float32Array(buffer),
  '<f8': (buffer) => new Float64Array(buffer),
  '<i4': (buffer) => new Int32Array(buffer),
  '|u1': (buffer) => new Uint8Array(buffer),
  '<u2': (buffer) => new Uint16Array(buffer),
  '<u4': (buffer) => new Uint32Array(buffer),
};

interface CompactHeader {
  schema_version: string;
  arrays: Array<{ dtype: string; shape: number[] }>;
  value: unknown;
}

export function readCompactFieldFrame(buffer: ArrayBuffer): Record<string, unknown> {
  const unreadable = () => new Error('The field picture is not readable.');
  if (buffer.byteLength < 16 || new TextDecoder().decode(new Uint8Array(buffer, 0, 8)) !== LETTERS) throw unreadable();
  const headerLength = Number(new DataView(buffer).getBigUint64(8, true));
  let offset = 16 + headerLength;
  if (offset > buffer.byteLength) throw unreadable();
  const header = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 16, headerLength))) as CompactHeader;
  if (header.schema_version !== COMPACT_FIELD_FRAME_SCHEMA) throw unreadable();
  const arrays = header.arrays.map(({ dtype, shape }) => {
    const read = READERS[dtype];
    const end = offset + Number(dtype.slice(2)) * shape.reduce((product, size) => product * size, 1);
    if (!read || end > buffer.byteLength) throw unreadable();
    // A copy: an array may start where its type cannot.
    const values = read(buffer.slice(offset, end));
    offset = end;
    return { values, width: shape.length > 1 ? shape[1] : 0 };
  });
  if (offset !== buffer.byteLength) throw unreadable();

  const value = (item: unknown): unknown => {
    if (Array.isArray(item)) return item.map(value);
    if (item === null || typeof item !== 'object') return item;
    const entry = item as Record<string, unknown>;
    if ('$array' in entry) {
      const { values, width } = arrays[entry.$array as number];
      const words = entry.$strings as string[] | undefined;
      if (words) return Array.from(values, (index) => words[index]);
      if (!width) return Array.from(values);
      // Written out: a mesh has some hundred thousand rows.
      const rows = new Array<number[]>(values.length / width);
      for (let row = 0, at = 0; row < rows.length; row += 1) {
        const cells = new Array<number>(width);
        for (let column = 0; column < width; column += 1, at += 1) cells[column] = values[at];
        rows[row] = cells;
      }
      return rows;
    }
    return Object.fromEntries(Object.entries(entry).map(([key, child]) => [key.startsWith('$$') ? key.slice(1) : key, value(child)]));
  };
  const frame = value(header.value);
  if (frame === null || typeof frame !== 'object' || Array.isArray(frame)) throw unreadable();
  return frame as Record<string, unknown>;
}
