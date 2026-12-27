// A field as the server sends it for drawing (backend/field_frame_drawing.py), for the tests.
// Each level is a list of field-line segments: [x1, y1, x2, y2, |B|].
export function drawingBytes({ nodes, triangles, b, bx, by, levels = [], schema = 'coilem.field_drawing.v1' }) {
  let header = JSON.stringify({ schema_version: schema, nodes: nodes.length, triangles: triangles.length, directions: Boolean(bx), levels: levels.map((level) => level.length) });
  header = header.padEnd(Math.ceil(header.length / 4) * 4);
  const floats = (values) => new Uint8Array(Float32Array.from(values).buffer);
  const parts = [
    new Uint8Array(Uint32Array.of(header.length).buffer),
    new TextEncoder().encode(header),
    floats(nodes.flat()),
    new Uint8Array(Uint32Array.from(triangles.flat()).buffer),
    floats(b),
    ...(bx ? [floats(bx), floats(by)] : []),
    floats(levels.flat().flatMap((segment) => segment.slice(0, 4))),
    floats(levels.flat().map((segment) => segment[4] ?? NaN)),
  ];
  const bytes = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
  parts.reduce((offset, part) => { bytes.set(part, offset); return offset + part.length; }, 0);
  return bytes.buffer;
}
