import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent } from 'react';
import { createPortal } from 'react-dom';
import { useMagnifierCanvas, ViewportMagnifier } from './ViewportMagnifier';
import { MAGNIFIER_REST_CAPTION, magnifierMotor, magnifierPoint, magnifierReachPx } from './magnifierView';

import {
  buildDimensionAnnotations,
  RESTING_DIMENSIONS,
  type DimensionAnnotation,
  type DimensionId,
} from './dimensionAnnotations';
import type {
  GeometryPreview,
  MeshPreview,
  MotorConfig,
  PublicMotorComponentKind,
  PublicMotorComponentSelection,
} from './model';
import { sectorCutAnglesDeg, sectorCutAt, sectorRings, type RingSector } from './sectorCuts';
import {
  computeMagnetPoleFaces,
  computeSpmMagnetPolarityHalves,
} from './magnetPoleFaces';
import { PUBLIC_MOTOR_COLORS, PUBLIC_PHASE_COLORS } from './motorPalette';
import { polygonLabelSpot } from './canvasLabels';
import { MAX_PATH_EDGES, MAX_PATH_TRIANGLES, PathBatch, paintAsOnePath } from './canvasPathBatch';
import { buildWindingTurnDots, type WindingTurnDots } from './windingTurnDots';
import { fitTransform, viewportFrameContains, viewportScaleBar } from './viewportTransform';
import {
  PHASE_SCOPE_WINDOW_S,
  STRIP_END,
  STRIP_LABEL,
  coilSideOutOfPage,
  electricalFrequencyHz,
  formatHz,
  formatRevPerSecond,
  phaseCurrents,
  phaseDriveFrame,
  phaseStrips,
  TRACE_AMPLITUDE,
  phaseChargeShift,
  phasePanelTop,
  rotorElectricalDeg,
  slotCurrents,
  toothPoleFillOpacity,
  toothPoleLabelOpacity,
  toothPoleLabelSize,
  toothPoles,
  toothPosition,
  waveformTrace,
  windingSymbolSide,
  type PhaseDrive,
  type Rect,
} from './phaseDrive';
import { drawCurrentMarker, drawPhaseDriveWired } from './phaseDrivePanel';
import { isRotorRegionName, meshRotorElements } from './meshRotorSide';
import { pointInContours, previewContours, type Contour } from './previewContours';
import { publishedReference } from './publishedReferences';
import { outerRotorRing, ringKey, sectorView } from './sectorFraming';
import {
  useViewportNavigation,
  ViewportNavigationControls,
} from './ViewportNavigation';
import {
  publicMeshQualityBand,
  type PublicMeshQualityBand,
} from './meshQuality';

export type PublicMeshDisplayMode = 'geometry' | 'quality' | 'problems';

export interface PublicMeshElementSelection {
  index: number;
  quality: number;
  band: PublicMeshQualityBand;
  region: string;
}

const EMPTY_MESH_QUALITIES: number[] = [];

/** Optional live operating-point visual overlay for tutorial motor views (thermal glow + torque/stall vectors). */
export interface MotorOperatingVisual {
  torqueNm: number;
  speedRpm: number;
  copperHeatW: number;
  ironHeatW: number;
  shaftWorkW: number;
  efficiencyPct: number;
  /** 0..1 thermal glow on stator copper coils (slots & end turns). */
  copperGlow: number;
  /** 0..1 thermal glow on stator steel (teeth & yoke). */
  ironGlow: number;
}

interface MotorCanvasProps {
  geometry: GeometryPreview | null;
  /** Never label old polygons with dimensions from a newer configuration. */
  geometryStale?: boolean;
  mesh: MeshPreview | null;
  mode: 'geometry' | 'mesh';
  layer?: PublicCanvasLayer;
  /** Labels drawn over the motor, each on or off by itself. Left out, they follow `layer`. */
  overlays?: PublicCanvasOverlays;
  rotorAngleDeg?: number;
  windingType?: 'concentrated' | 'distributed';
  selectedComponent?: PublicMotorComponentSelection | null;
  highlightComponentKind?: PublicMotorComponentKind | null;
  onComponentSelect?: (component: PublicMotorComponentSelection | null) => void;
  /** Needed by the Dims layer: tooth, slot, magnet and yoke sizes are config-only. */
  config?: MotorConfig;
  activeDimension?: DimensionId | null;
  /** The focused parameter uses its Dims measurement without enabling the full overlay. */
  editingDimension?: DimensionId | null;
  /** Previewed from the readout without committing a selection. */
  hoveredDimension?: DimensionId | null;
  onDimensionSelect?: (dimension: DimensionId | null) => void;
  /** Display-only polarity treatment; it never changes geometry or solver inputs. */
  magnetPolarityView?: PublicMagnetPolarityView;
  /** Tint each stator tooth N / S by the pole the drive currents make it. */
  showToothPoles?: boolean;
  /** Preview speed: the Phases waveforms show the electrical frequency it makes. */
  previewRpm?: number;
  /**
   * The rotor is turning (Spin, or the rotor turned during a solve). A sector mesh is
   * then drawn whole: which identical copy is solved changes as the rotor turns, so
   * the solved sector is shown only when the rotor stops.
   */
  rotorTurning?: boolean;
  meshDisplayMode?: PublicMeshDisplayMode;
  showMeshEdges?: boolean;
  /** Element-edge colour in place of the usual grey. */
  meshEdgeColor?: string | null;
  /** Mesh view: show the area under the pointer enlarged in a corner. */
  magnifier?: boolean;
  magnifierSlot?: HTMLElement | null;
  /** Draw every coil side in one plain colour instead of its phase colour. */
  plainWinding?: boolean;
  meshQualities?: number[];
  meshQualityThreshold?: number;
  focusedMeshElementIndex?: number | null;
  onMeshElementHover?: (element: PublicMeshElementSelection | null) => void;
  onMeshElementSelect?: (element: PublicMeshElementSelection | null) => void;
  /** Where the zoom controls go; without one they float over the canvas. */
  navigationSlot?: HTMLElement | null;
  /** Optional operating-point visual cues (copper/iron heat glow, torque arrows, stall shaft lock). */
  operatingVisual?: MotorOperatingVisual | null;
}

/** 'none' = every overlay off, leaving the bare cross-section. */
export type PublicCanvasLayer = 'none' | 'dimensions' | 'slots' | 'windings' | 'phases' | 'materials';
/** The label overlays: dimension lines, slot numbers, tooth numbers and coil-side labels (A+, A-). */
export interface PublicCanvasOverlays { dimensions: boolean; slots: boolean; teeth: boolean; windings: boolean }
export const NO_CANVAS_OVERLAYS: PublicCanvasOverlays = { dimensions: false, slots: false, teeth: false, windings: false };
export type PublicMagnetPolarityView = 'dominant' | 'split';

interface HitRegion {
  points: Array<[number, number]>;
  loops?: Contour[];
  selection: PublicMotorComponentSelection;
}

/** A drawn dimension line in canvas space, so clicking near it can name it. */
interface DimensionHit {
  id: DimensionId;
  from: [number, number];
  to: [number, number];
}

interface MeshTriangleHit {
  points: Array<[number, number]>;
  selection: PublicMeshElementSelection;
}

/** What one pass of drawMesh leaves out or changes. */
interface MeshDrawOptions {
  /** Only the elements that turn with the rotor, or only those that do not. */
  part?: 'all' | 'fixed' | 'rotor';
  /** False leaves the region fills out, for a mesh drawn over the geometry. */
  fill?: boolean;
  /** Each element's phase when it is in a coil side (meshCoilPhases). */
  coilPhases?: Array<string | null> | null;
  /** Draw only elements touching this box, in canvas px: left, top, right, bottom. */
  cull?: [number, number, number, number] | null;
  edgeWidthScale?: number;
  /**
   * How a sector mesh's copies are told apart: 'mesh' dims the copies the mesh
   * lists after its solved sector; 'bright' and 'dim' draw every element one way
   * (for a picture clipped to the part solved at another rotor angle).
   */
  shading?: 'mesh' | 'bright' | 'dim';
}

/** Where a drawn mesh sits on the canvas: the motor centre and its outer radius, in px. */
interface MeshDrawFrame {
  origin: [number, number];
  radiusPx: number;
  scale: number;
}

const MESH_FILL_KEY_SEPARATOR = '\u0000';
/** Magnification relative to the main view. */
const MESH_LOUPE_MAGNIFICATION = 3;
/** Keep a full rotor bitmap within 16 MiB, even at the highest viewport zoom. */
const MAX_ROTOR_CACHE_SIDE_PX = 2048;
const ROTOR_CACHE_PADDING_PX = 16;

const meshRotorRadiusCache = new WeakMap<MeshPreview, number>();
function meshRotorRadiusMm(mesh: MeshPreview): number {
  let radius = meshRotorRadiusCache.get(mesh);
  if (radius === undefined) {
    radius = 0;
    const rotorElements = meshRotorElements(mesh);
    for (let index = 0; index < mesh.triangles.length; index += 1) {
      if (!rotorElements[index]) continue;
      for (const node of mesh.triangles[index]) radius = Math.max(radius, Math.hypot(...mesh.nodes_mm[node]));
    }
    meshRotorRadiusCache.set(mesh, radius);
  }
  return radius;
}

const meshOuterRadiusCache = new WeakMap<MeshPreview, number>();
function meshOuterRadiusMm(mesh: MeshPreview): number {
  let radius = meshOuterRadiusCache.get(mesh);
  if (radius === undefined) {
    radius = 0;
    for (const [x, y] of mesh.nodes_mm) radius = Math.max(radius, Math.hypot(x, y));
    meshOuterRadiusCache.set(mesh, radius);
  }
  return radius;
}

const meshCoilPhaseCache = new WeakMap<MeshPreview, { geometry: GeometryPreview; phases: Array<string | null> }>();
/**
 * The phase of each mesh element that lies in a coil side, null elsewhere. The
 * mesh names its coil regions without a phase, so it is read from the geometry
 * preview's coil sides: the one that contains the element's centre.
 */
function meshCoilPhases(mesh: MeshPreview, geometry: GeometryPreview): Array<string | null> {
  const cached = meshCoilPhaseCache.get(mesh);
  if (cached && cached.geometry === geometry) return cached.phases;
  const coilSides = geometry.regions.flatMap((region) => {
    const winding = windingToken(region.region_type);
    if (!winding || region.points.length < 3) return [];
    const xs = region.points.map(([x]) => x);
    const ys = region.points.map(([, y]) => y);
    return [{
      phase: winding.phase as string,
      points: region.points,
      box: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)],
    }];
  });
  const phases = mesh.triangles.map((triangle, index) => {
    if (coilSides.length === 0 || !/slot|winding|coil/i.test(mesh.regions[index] || '')) return null;
    const x = (mesh.nodes_mm[triangle[0]][0] + mesh.nodes_mm[triangle[1]][0] + mesh.nodes_mm[triangle[2]][0]) / 3;
    const y = (mesh.nodes_mm[triangle[0]][1] + mesh.nodes_mm[triangle[1]][1] + mesh.nodes_mm[triangle[2]][1]) / 3;
    const side = coilSides.find(({ box, points }) => (
      x >= box[0] && x <= box[2] && y >= box[1] && y <= box[3] && pointInPolygon([x, y], points)
    ));
    return side?.phase ?? null;
  });
  meshCoilPhaseCache.set(mesh, { geometry, phases });
  return phases;
}

const REGION_COLORS: Array<[RegExp, string]> = [
  [/stator/i, '#6b7280'],
  [/rotor/i, '#3d4350'],
  [/magnet.*(?:n|0|2|4|6)/i, PUBLIC_MOTOR_COLORS.magnetNorth],
  [/magnet/i, PUBLIC_MOTOR_COLORS.magnetSouth],
  [/slot|winding/i, '#d18b32'],
  [/shaft/i, '#242a34'],
  [/air/i, '#18202a'],
];

function regionColor(name: string, fallback = '#697386'): string {
  return REGION_COLORS.find(([pattern]) => pattern.test(name))?.[1] ?? fallback;
}

const PHASE_COLORS = PUBLIC_PHASE_COLORS;

function windingToken(regionType: string): { phase: keyof typeof PHASE_COLORS; direction: '+' | '−' } | null {
  const match = regionType.match(/\(([abc])([+\-−])\)/i);
  if (!match) return null;
  return {
    phase: match[1].toUpperCase() as keyof typeof PHASE_COLORS,
    direction: match[2] === '+' ? '+' : '−',
  };
}

function slotNumberFromRegion(regionType: string): number | null {
  const match = regionType.match(/slot[_-]?(\d+)/i);
  return match ? Number(match[1]) : null;
}

/** Keep the polygon part on the non-negative side of the line through the origin with this normal. */
function clipPolygonToHalfPlane(
  points: Array<[number, number]>,
  normal: [number, number],
): Array<[number, number]> {
  const signedSide = (point: [number, number]) => normal[0] * point[0] + normal[1] * point[1];
  const clipped: Array<[number, number]> = [];
  for (let index = 0; index < points.length; index += 1) {
    const previous = points[(index + points.length - 1) % points.length];
    const current = points[index];
    const previousSide = signedSide(previous);
    const currentSide = signedSide(current);
    if ((previousSide >= 0) !== (currentSide >= 0)) {
      const fraction = previousSide / (previousSide - currentSide);
      clipped.push([
        previous[0] + (current[0] - previous[0]) * fraction,
        previous[1] + (current[1] - previous[1]) * fraction,
      ]);
    }
    if (currentSide >= 0) clipped.push(current);
  }
  return clipped;
}

/** A drawn region, by its name. A mesh element goes by `meshRotorElements`: its name does not always settle the side. */
function isRotorRegion(regionType: string): boolean {
  return isRotorRegionName(regionType);
}

function componentSelectionFromRegion(regionType: string, regionIndex: number): PublicMotorComponentSelection | null {
  const slotMatch = regionType.match(/slot[_-]?(\d+)/i);
  const poleMatch = regionType.match(/magnet[^0-9]*(\d+)/i);
  const winding = windingToken(regionType);
  const base = { id: `region-${regionIndex}`, regionType, regionIndex };

  if (/magnet/i.test(regionType)) {
    const poleIndex = poleMatch ? Number(poleMatch[1]) + 1 : undefined;
    const polarity = /(?:magnet.*n|magnet_n)/i.test(regionType) ? 'N' : /(?:magnet.*s|magnet_s)/i.test(regionType) ? 'S' : '';
    return {
      ...base,
      kind: 'magnet',
      label: `Magnet${polarity ? ` ${polarity}` : ''}${poleIndex ? ` · pole ${poleIndex}` : ''}`,
      role: 'Permanent-magnet field source',
      poleIndex,
    };
  }
  if (slotMatch || /winding|coil/i.test(regionType)) {
    const slotIndex = slotMatch ? Number(slotMatch[1]) : undefined;
    return {
      ...base,
      kind: 'winding',
      label: `${slotIndex ? `Slot ${slotIndex}` : 'Winding'}${winding ? ` · phase ${winding.phase}${winding.direction}` : ''}`,
      role: 'Current-carrying stator winding',
      slotIndex,
      phase: winding?.phase,
      direction: winding?.direction === '+' ? '+' : winding ? '-' : undefined,
    };
  }
  if (/stator/i.test(regionType)) {
    return {
      ...base,
      kind: 'stator',
      label: /tooth/i.test(regionType) ? 'Stator tooth' : /yoke/i.test(regionType) ? 'Stator yoke' : 'Stator core',
      role: 'Stationary magnetic flux path',
    };
  }
  if (/shaft/i.test(regionType)) {
    return { ...base, kind: 'shaft', label: 'Shaft', role: 'Mechanical rotor support' };
  }
  if (/air.?gap|inter_pole_air|air/i.test(regionType)) {
    return { ...base, kind: 'airgap', label: /inter_pole/i.test(regionType) ? 'Inter-pole air' : 'Air gap', role: 'Magnetic clearance region' };
  }
  if (/rotor/i.test(regionType)) {
    return { ...base, kind: 'rotor', label: 'Rotor core', role: 'Rotating magnetic flux path' };
  }
  return null;
}

function pointInPolygon(point: [number, number], polygon: Array<[number, number]>): boolean {
  let inside = false;
  for (let current = 0, previous = polygon.length - 1; current < polygon.length; previous = current, current += 1) {
    const [currentX, currentY] = polygon[current];
    const [previousX, previousY] = polygon[previous];
    const crosses = (currentY > point[1]) !== (previousY > point[1])
      && point[0] < (previousX - currentX) * (point[1] - currentY) / (previousY - currentY) + currentX;
    if (crosses) inside = !inside;
  }
  return inside;
}

function rotatePoint([x, y]: [number, number], angleDeg: number): [number, number] {
  if (!angleDeg) return [x, y];
  const angle = angleDeg * Math.PI / 180;
  const cosine = Math.cos(angle);
  const sine = Math.sin(angle);
  return [x * cosine - y * sine, x * sine + y * cosine];
}

/** How hard each phase is driven right now, 0..1 (phaseDrive.ts). */
type PhaseLevels = Record<keyof typeof PHASE_COLORS, number>;

function phaseFill(phase: keyof typeof PHASE_COLORS, layer: PublicCanvasLayer, phaseLevels: PhaseLevels | null, plain = false): string {
  if (layer === 'phases' && phaseLevels) {
    // Each phase as bright as the current the solver drives through it at this
    // rotor position, so a phase six-step switches off goes dark.
    const strength = 0.48 + phaseLevels[phase] * 0.52;
    // With Coil colors off the coils stay copper, and only their brightness follows the current.
    const color = plain ? PUBLIC_MOTOR_COLORS.winding : PHASE_COLORS[phase];
    const red = Math.round(Number.parseInt(color.slice(1, 3), 16) * strength);
    const green = Math.round(Number.parseInt(color.slice(3, 5), 16) * strength);
    const blue = Math.round(Number.parseInt(color.slice(5, 7), 16) * strength);
    return `rgb(${red}, ${green}, ${blue})`;
  }
  return plain ? PUBLIC_MOTOR_COLORS.winding : PHASE_COLORS[phase];
}

function parseColorChannels(color: string): [number, number, number] {
  if (color.startsWith('#') && color.length >= 7) {
    return [
      Number.parseInt(color.slice(1, 3), 16),
      Number.parseInt(color.slice(3, 5), 16),
      Number.parseInt(color.slice(5, 7), 16),
    ];
  }
  const match = color.match(/rgba?\((\d+)[,\s]+(\d+)[,\s]+(\d+)/);
  return match ? [Number(match[1]), Number(match[2]), Number(match[3])] : [105, 115, 134];
}

function shadeColor(color: string, factor: number): string {
  const [red, green, blue] = parseColorChannels(color)
    .map((channel) => Math.max(0, Math.min(255, Math.round(channel * factor))));
  return `rgb(${red}, ${green}, ${blue})`;
}

/** Radial light falloff per component family — fakes the 3D key light in 2D. */
const REGION_SHADING: Array<[RegExp, Array<[number, number]>]> = [
  [/stator_yoke/i, [[0, 0.82], [0.55, 1.08], [0.9, 0.96], [1, 0.78]]],
  [/stator_tooth/i, [[0, 0.74], [1, 1.08]]],
  [/rotor/i, [[0, 1.12], [0.72, 0.96], [1, 0.74]]],
  [/magnet/i, [[0, 0.76], [0.6, 1], [1, 1.22]]],
  [/shaft/i, [[0, 1.5], [0.55, 1], [1, 0.58]]],
  [/slot|winding|coil/i, [[0, 0.84], [0.55, 1], [1, 1.16]]],
];

function shadedRegionFill(
  context: CanvasRenderingContext2D,
  regionType: string,
  baseColor: string,
  center: [number, number],
  innerRadiusPx: number,
  outerRadiusPx: number,
): string | CanvasGradient {
  const stops = REGION_SHADING.find(([pattern]) => pattern.test(regionType))?.[1];
  if (!stops || outerRadiusPx <= 0 || outerRadiusPx <= innerRadiusPx + 0.5) return baseColor;
  const highlightOffset = /shaft/i.test(regionType) ? outerRadiusPx * 0.32 : 0;
  const gradient = context.createRadialGradient(
    center[0] - highlightOffset,
    center[1] - highlightOffset,
    Math.max(0, innerRadiusPx),
    center[0],
    center[1],
    outerRadiusPx,
  );
  stops.forEach(([offset, factor]) => gradient.addColorStop(offset, shadeColor(baseColor, factor)));
  return gradient;
}

function radialExtentMm(points: Array<[number, number]>): [number, number] {
  let minRadius = Number.POSITIVE_INFINITY;
  let maxRadius = 0;
  for (const [x, y] of points) {
    const radius = Math.hypot(x, y);
    if (radius < minRadius) minRadius = radius;
    if (radius > maxRadius) maxRadius = radius;
  }
  return [minRadius === Number.POSITIVE_INFINITY ? 0 : minRadius, maxRadius];
}

function magnetAirgapPolarity(regionType: string): 'north' | 'south' {
  if (/magnet.*(?:north|[_-]n(?:[_-]|$))/i.test(regionType)) return 'north';
  if (/magnet.*(?:south|[_-]s(?:[_-]|$))/i.test(regionType)) return 'south';
  const poleIndex = Number(regionType.match(/magnet[^0-9]*(\d+)/i)?.[1] ?? 0);
  return poleIndex % 2 === 0 ? 'north' : 'south';
}

/** A magnet, or one pole's half of it, to letter N or S; canvas px. */
interface MagnetPoleLabel {
  points: Array<[number, number]>;
  north: boolean;
  /** Split view: each half's own pole, lettered when both fit. */
  halves?: MagnetPoleLabel[] | null;
}

function drawVShapeMagnetPolarityHalves(
  context: CanvasRenderingContext2D,
  magnetPoints: Array<[number, number]>,
  map: (point: [number, number]) => [number, number],
  regionType: string,
): MagnetPoleLabel[] | null {
  const faces = computeMagnetPoleFaces(magnetPoints);
  if (!faces) return null;

  const airgapIsNorth = magnetAirgapPolarity(regionType) === 'north';
  const airgapColor = airgapIsNorth
    ? PUBLIC_MOTOR_COLORS.magnetNorth
    : PUBLIC_MOTOR_COLORS.magnetSouth;
  const backColor = airgapIsNorth
    ? PUBLIC_MOTOR_COLORS.magnetSouth
    : PUBLIC_MOTOR_COLORS.magnetNorth;
  const centeredPoints = magnetPoints.map<[number, number]>(([x, y]) => [
    x - faces.center[0],
    y - faces.center[1],
  ]);
  const airgapHalf = clipPolygonToHalfPlane(
    centeredPoints,
    faces.airgapNormal,
  ).map<[number, number]>(([x, y]) => [
    x + faces.center[0],
    y + faces.center[1],
  ]);
  const backHalf = clipPolygonToHalfPlane(
    centeredPoints,
    [-faces.airgapNormal[0], -faces.airgapNormal[1]],
  ).map<[number, number]>(([x, y]) => [
    x + faces.center[0],
    y + faces.center[1],
  ]);

  const fillHalf = (points: Array<[number, number]>, color: string) => {
    if (points.length < 3) return;
    const canvasPoints = points.map(map);
    context.beginPath();
    context.moveTo(canvasPoints[0][0], canvasPoints[0][1]);
    for (const point of canvasPoints.slice(1)) context.lineTo(point[0], point[1]);
    context.closePath();
    context.fillStyle = color;
    context.fill();
  };

  context.save();
  context.globalAlpha = 0.94;
  fillHalf(airgapHalf, airgapColor);
  fillHalf(backHalf, backColor);
  context.restore();
  return [
    { points: airgapHalf.map(map), north: airgapIsNorth },
    { points: backHalf.map(map), north: !airgapIsNorth },
  ].filter((half) => half.points.length >= 3);
}

function drawSpmMagnetPolarityHalves(
  context: CanvasRenderingContext2D,
  magnetPoints: Array<[number, number]>,
  map: (point: [number, number]) => [number, number],
  regionType: string,
): MagnetPoleLabel[] | null {
  const halves = computeSpmMagnetPolarityHalves(magnetPoints);
  if (!halves) return null;

  const airgapIsNorth = magnetAirgapPolarity(regionType) === 'north';
  const drawHalf = (points: Array<[number, number]>, color: string) => {
    const canvasPoints = points.map(map);
    if (canvasPoints.length < 3) return;
    context.beginPath();
    context.moveTo(canvasPoints[0][0], canvasPoints[0][1]);
    for (const point of canvasPoints.slice(1)) context.lineTo(point[0], point[1]);
    context.closePath();
    context.fillStyle = color;
    context.fill();
  };

  context.save();
  context.globalAlpha = 0.94;
  drawHalf(
    halves.airgapHalf,
    airgapIsNorth ? PUBLIC_MOTOR_COLORS.magnetNorth : PUBLIC_MOTOR_COLORS.magnetSouth,
  );
  drawHalf(
    halves.backHalf,
    airgapIsNorth ? PUBLIC_MOTOR_COLORS.magnetSouth : PUBLIC_MOTOR_COLORS.magnetNorth,
  );
  context.restore();
  return [
    { points: halves.airgapHalf.map(map), north: airgapIsNorth },
    { points: halves.backHalf.map(map), north: !airgapIsNorth },
  ].filter((half) => half.points.length >= 3);
}

/**
 * Region types bounded by concentric circles; stroking those circles instead
 * of the tessellated polygon hides the polygon's radial closing seam.
 */
const ANNULAR_REGIONS = /^(stator_yoke|rotor_core|shaft)$/i;

function regionFill(regionType: string, sourceFill: string | null | undefined, layer: PublicCanvasLayer, phaseLevels: PhaseLevels | null, plainWinding = false): string {
  const winding = windingToken(regionType);
  // One colour for every coil side, so the eye stays on the N / S fields. Phases keeps the copper and shades it by current.
  if (plainWinding && winding && layer === 'phases') return phaseFill(winding.phase, layer, phaseLevels, true);
  if (plainWinding && winding && layer !== 'windings' && layer !== 'materials') return PUBLIC_MOTOR_COLORS.winding;
  if (layer === 'materials') {
    if (/stator/i.test(regionType)) return PUBLIC_MOTOR_COLORS.statorSteel;
    if (/rotor/i.test(regionType)) return PUBLIC_MOTOR_COLORS.rotorSteel;
    if (/magnet.*(?:n|0|2|4|6)/i.test(regionType)) return PUBLIC_MOTOR_COLORS.magnetNorth;
    if (/magnet/i.test(regionType)) return PUBLIC_MOTOR_COLORS.magnetSouth;
    if (winding || /winding/i.test(regionType)) return PUBLIC_MOTOR_COLORS.winding;
  }
  if (winding && (layer === 'windings' || layer === 'phases')) {
    return phaseFill(winding.phase, layer, phaseLevels);
  }
  return sourceFill || regionColor(regionType);
}

function drawGeometry(
  context: CanvasRenderingContext2D,
  data: GeometryPreview,
  width: number,
  height: number,
  layer: PublicCanvasLayer,
  rotorAngleDeg: number,
  windingType: 'concentrated' | 'distributed',
  hitRegions: HitRegion[],
  selectedComponent: PublicMotorComponentSelection | null,
  hoveredComponent: PublicMotorComponentSelection | null,
  highlightComponentKind: PublicMotorComponentKind | null,
  viewportScale: number,
  pan: [number, number],
  /** The sector turntable's rotation about the motor centre, clockwise on screen. */
  rotationRad: number,
  annotations: DimensionAnnotation[],
  activeDimension: DimensionId | null,
  hoveredDimension: DimensionId | null,
  dimensionHits: DimensionHit[],
  magnetPolarityView: PublicMagnetPolarityView,
  phaseDrive: PhaseDrive | null,
  showToothPoles: boolean,
  previewRpm: number,
  plainWinding = false,
  overlays: PublicCanvasOverlays = NO_CANVAS_OVERLAYS,
  turnDots: ReadonlyMap<GeometryPreview['regions'][number], WindingTurnDots> | null = null,
  editingDimension: DimensionId | null = null,
  operatingVisual: MotorOperatingVisual | null = null,
): number | null {
  const points = data.regions.flatMap((region) => region.points);
  if (points.length === 0) return null;
  // Fit the complete stator envelope, including the future teeth of an outrunner.
  // Construction circles stay separate from steel, winding and hit-test regions.
  if (data.stator_guide) {
    const radius = Math.max(data.stator_guide.outerDiameterMm, data.stator_guide.boreConfigured === false ? 0 : data.stator_guide.innerDiameterMm) / 2;
    points.push([-radius, -radius], [radius, radius]);
  }
  // Phases: the motor moves right, a little smaller, to make room for the A / B / C
  // waveforms wired into it, and its phases light with the currents they carry.
  const driveFrame = layer === 'phases' && phaseDrive ? phaseDriveFrame(width, height) : null;
  if (driveFrame) {
    // The small 3D view sits over the canvas's bottom-left corner: the waveforms move up to clear it.
    const canvasBox = context.canvas.getBoundingClientRect?.();
    const insetBox = context.canvas.ownerDocument?.querySelector('.public-viewport-3d-inset')?.getBoundingClientRect();
    const covered = canvasBox && insetBox && insetBox.right > canvasBox.left + driveFrame.panel.x
      ? Math.max(0, canvasBox.bottom - insetBox.top)
      : 0;
    driveFrame.panel.y = phasePanelTop(driveFrame.panel, height, covered);
  }
  // The phase chart and motor are separate panes, including while zooming and
  // panning. Clip all motor geometry, labels and marks to its own pane.
  context.save();
  if (driveFrame) {
    context.beginPath();
    context.rect(driveFrame.motor.x, driveFrame.motor.y, driveFrame.motor.width, driveFrame.motor.height);
    context.clip();
  }
  const rotorElecDeg = phaseDrive ? rotorElectricalDeg(rotorAngleDeg, phaseDrive.poleCount) : 0;
  const currents = (layer === 'phases' || showToothPoles) && phaseDrive ? phaseCurrents(phaseDrive, rotorElecDeg) : null;
  // Phases keeps each coil at its full, steady colour: the waveforms, the wires and
  // the ⊙ / ⊗ marks carry the change, and coils pulsing as well were too much to follow.
  const phaseLevels: PhaseLevels | null = null;
  // Tooth poles, with or without Phases: each stator tooth turns N or S with the
  // slot currents either side of it.
  const statorSlotCount = Number(data.metadata.slot_count || 0);
  const poleByTooth = showToothPoles && currents && data.winding_layout?.length && statorSlotCount > 0
    ? toothPoles(slotCurrents(data.winding_layout, statorSlotCount, currents), data.metadata.rotor_layout === 'outer' ? 'outward' : 'inward')
    : null;
  const toothPoleLabels: Array<{ x: number; y: number; north: boolean; opacity: number; size: number }> = [];
  const magnetPoleLabels: MagnetPoleLabel[] = [];
  const { map, scale } = fitTransform(points, width, height, viewportScale, pan, driveFrame?.motor, rotationRad);
  const slotCount = Number(data.metadata.slot_count || 0);
  // Slots draw as the backend lays them out (#91): a single-layer tooth-coil slot
  // holds one coil side, a two-layer one arrives as two side-by-side regions,
  // each with its own phase and the backend's ⊙/⊗ marker.
  const concentratedWinding = windingType === 'concentrated' && slotCount >= 3;
  const origin = map([0, 0]);
  const [, boundingRadiusMm] = radialExtentMm(points);
  const outerRadiusPx = Math.max(1, (Number(data.metadata.stator_od_mm || 0) / 2 || boundingRadiusMm) * scale);
  const pendingMarkers: Array<{ x: number; y: number; radius: number; outOfPage: boolean; ring: string }> = [];
  const directionTargets: Array<{ contours: Contour[]; x: number; y: number; radius: number }> = [];
  interface ComponentPath {
    points: Array<[number, number]>;
    loops?: Contour[];
    annulus?: {
      center: [number, number];
      innerRadiusPx: number;
      outerRadiusPx: number;
    };
  }
  const selectedPaths: ComponentPath[] = [];
  const hoveredPaths: ComponentPath[] = [];
  const editedPaths: ComponentPath[] = [];
  const trackComponentPath = (
    selection: PublicMotorComponentSelection,
    canvasPoints: Array<[number, number]>,
    annulus?: ComponentPath['annulus'],
    loops?: Contour[],
  ) => {
    const componentPath = { points: canvasPoints, annulus, loops };
    if (selectedComponent?.id === selection.id) selectedPaths.push(componentPath);
    if (hoveredComponent?.id === selection.id && selectedComponent?.id !== selection.id) {
      hoveredPaths.push(componentPath);
    }
    if (highlightComponentKind === selection.kind) editedPaths.push(componentPath);
  };

  // Grounding shadow beneath the whole cross-section, echoing the 3D scene.
  const groundShadow = context.createRadialGradient(
    origin[0] + outerRadiusPx * 0.04,
    origin[1] + outerRadiusPx * 0.09,
    outerRadiusPx * 0.82,
    origin[0] + outerRadiusPx * 0.04,
    origin[1] + outerRadiusPx * 0.09,
    outerRadiusPx * 1.2,
  );
  groundShadow.addColorStop(0, 'rgba(0, 0, 0, 0.5)');
  groundShadow.addColorStop(1, 'rgba(0, 0, 0, 0)');
  context.fillStyle = groundShadow;
  context.beginPath();
  context.arc(origin[0] + outerRadiusPx * 0.04, origin[1] + outerRadiusPx * 0.09, outerRadiusPx * 1.2, 0, Math.PI * 2);
  context.fill();

  context.lineJoin = 'round';
  // Coil-side marks: ⊙ for current out of the page, ⊗ into it, drawn as rings at
  // the preview glyphs' places and sizes (its two-bar ⊗ became two squares on
  // small motors; one ring per side here). With Phases each mark shows the way its
  // current flows now, so a phase driven negative turns all its marks round and a
  // switched-off phase shows none; otherwise it shows the winding's own sense.
  let lastCross: { phase: string; x: number; y: number; marker: number | null } | null = null;
  const coilSideMark = (region: (typeof data.regions)[number]): boolean => {
    if (region.region_type !== 'winding_symbol' || layer === 'materials') return false;
    const side = windingSymbolSide(region.label);
    if (!side) return false;
    const corners = region.points.slice(0, -1);
    const [cx, cy] = corners.reduce<[number, number]>(
      (sum, [x, y]) => [sum[0] + x / corners.length, sum[1] + y / corners.length],
      [0, 0],
    );
    const radiusMm = Math.max(...corners.map(([x, y]) => Math.hypot(x - cx, y - cy)));
    if (side.direction === 'out' && lastCross?.phase === side.phase && Math.hypot(cx - lastCross.x, cy - lastCross.y) < radiusMm) {
      // The ⊗'s second bar: centre the mark between the two.
      if (lastCross.marker !== null) {
        const [x, y] = map([(cx + lastCross.x) / 2, (cy + lastCross.y) / 2]);
        Object.assign(pendingMarkers[lastCross.marker], { x, y });
      }
      lastCross = null;
      return true;
    }
    const live = layer === 'phases' && currents !== null;
    const outOfPage = live
      ? coilSideOutOfPage(side.direction, currents[{ A: 0, B: 1, C: 2 }[side.phase]])
      : side.direction === 'in';
    let marker: number | null = null;
    if (outOfPage !== null) {
      const [x, y] = map([cx, cy]);
      const ring = (layer === 'phases' && !plainWinding) || layer === 'windings' ? PHASE_COLORS[side.phase] : 'rgba(226, 232, 240, 0.8)';
      marker = pendingMarkers.push({ x, y, radius: Math.max(3, radiusMm * scale * 1.1), outOfPage, ring }) - 1;
    }
    lastCross = side.direction === 'out' ? { phase: side.phase, x: cx, y: cy, marker } : null;
    return true;
  };
  data.regions.forEach((region, regionIndex) => {
    if (region.points.length < 2) return;
    if (coilSideMark(region)) return;
    const slotNumber = slotNumberFromRegion(region.region_type);
    const [innerRadiusMm, outerRadiusMm] = radialExtentMm(region.points);
    if (region.region_type === 'construction_outline') {
      context.beginPath();
      context.arc(origin[0], origin[1], outerRadiusMm * scale, 0, Math.PI * 2);
      context.strokeStyle = PUBLIC_MOTOR_COLORS.statorSteel;
      context.lineWidth = 2;
      context.stroke();
      return;
    }
    if (/^airgap$/i.test(region.region_type)) {
      // The airgap reads as a glowing clearance ring, like the 3D torus cue.
      const midRadiusPx = ((innerRadiusMm + outerRadiusMm) / 2) * scale;
      const bandPx = Math.max(1.2, (outerRadiusMm - innerRadiusMm) * scale);
      context.save();
      context.beginPath();
      context.arc(origin[0], origin[1], midRadiusPx, 0, Math.PI * 2);
      context.strokeStyle = 'rgba(94, 231, 247, 0.16)';
      context.lineWidth = bandPx;
      context.stroke();
      context.strokeStyle = 'rgba(94, 231, 247, 0.55)';
      context.lineWidth = Math.max(0.8, bandPx * 0.2);
      context.shadowColor = 'rgba(94, 231, 247, 0.7)';
      context.shadowBlur = bandPx * 1.8;
      context.stroke();
      context.restore();
      const airgapSelection = componentSelectionFromRegion(region.region_type, regionIndex);
      if (airgapSelection) {
        const airgapPoints = region.points.map(map);
        hitRegions.push({ points: airgapPoints, selection: airgapSelection });
        trackComponentPath(airgapSelection, airgapPoints, {
          center: origin,
          innerRadiusPx: innerRadiusMm * scale,
          outerRadiusPx: outerRadiusMm * scale,
        });
      }
      return;
    }
    const transformedPoints = isRotorRegion(region.region_type)
      ? region.points.map((point) => rotatePoint(point, -rotorAngleDeg))
      : region.points;
    const isSpmMagnet = String(data.metadata.topology || '').toUpperCase() === 'SPM'
      && /magnet/i.test(region.region_type);
    const isVShapeMagnet = data.metadata.ipm_topology === 'v_shape'
      && /magnet/i.test(region.region_type);
    const usesSplitPolarity = magnetPolarityView === 'split'
      && (isSpmMagnet || isVShapeMagnet);
    const canvasPoints = transformedPoints.map(map);
    const canvasLoops = previewContours(region).map((loop) => loop.map((point) => map(
      isRotorRegion(region.region_type) ? rotatePoint(point, -rotorAngleDeg) : point,
    )));
    context.beginPath();
    for (const loop of canvasLoops) {
      if (!loop.length) continue;
      context.moveTo(...loop[0]);
      for (const [x, y] of loop.slice(1)) context.lineTo(x, y);
      context.closePath();
    }
    context.fillStyle = shadedRegionFill(
      context,
      region.region_type,
      usesSplitPolarity
        ? PUBLIC_MOTOR_COLORS.magnetBody
        : regionFill(region.region_type, region.fill, layer, phaseLevels, plainWinding),
      origin,
      /shaft/i.test(region.region_type) ? 0 : innerRadiusMm * scale,
      outerRadiusMm * scale,
    );
    context.globalAlpha = /air/i.test(region.region_type) ? 0.45 : 0.94;
    context.fill('evenodd');
    context.globalAlpha = 1;
    const turns = layer !== 'materials' ? turnDots?.get(region) : null;
    if (turns) {
      const [x, y] = map(turns.marker.point);
      directionTargets.push({ contours: canvasLoops, x, y, radius: Math.min(9, turns.marker.radius * scale) });
      // A turn passes through each coil side once. These are schematic copper
      // sections; they do not stand for individual strands or change slot fill.
      const radius = turns.radius * scale;
      if (radius >= 0.65) {
        context.save();
        context.clip('evenodd');
        context.beginPath();
        for (const point of turns.points) {
          const [dx, dy] = map(point);
          context.moveTo(dx + radius, dy);
          context.arc(dx, dy, radius, 0, Math.PI * 2);
        }
        context.fillStyle = PUBLIC_MOTOR_COLORS.windingTurn;
        context.fill();
        context.strokeStyle = 'rgba(247, 185, 111, 0.45)';
        context.lineWidth = Math.min(0.7, radius * 0.22);
        context.stroke();
        context.restore();
        // Restore the region path for its outline and any selection treatment.
        context.beginPath();
        for (const loop of canvasLoops) {
          if (!loop.length) continue;
          context.moveTo(...loop[0]);
          for (const point of loop.slice(1)) context.lineTo(...point);
          context.closePath();
        }
      }
    }
    if (operatingVisual && operatingVisual.copperGlow > 0.02 && windingToken(region.region_type)) {
      const glow = Math.min(1, Math.max(0, operatingVisual.copperGlow));
      context.save();
      context.shadowColor = `rgba(249, 115, 22, ${(0.35 + 0.55 * glow).toFixed(2)})`;
      context.shadowBlur = 4 + 10 * glow;
      context.fillStyle = `rgba(249, 115, 22, ${(0.18 + 0.34 * glow).toFixed(2)})`;
      context.fill('evenodd');
      context.shadowBlur = 0;
      context.strokeStyle = `rgba(253, 186, 116, ${(0.42 + 0.48 * glow).toFixed(2)})`;
      context.lineWidth = Math.max(1.1, Math.min(2.2, scale * 0.06));
      context.stroke();
      context.restore();
    }
    if (operatingVisual && operatingVisual.ironGlow > 0.02 && /stator_tooth|stator_yoke/i.test(region.region_type)) {
      const glow = Math.min(1, Math.max(0, operatingVisual.ironGlow));
      const toothBoost = /stator_tooth/i.test(region.region_type) ? 1.35 : 0.72;
      context.save();
      context.fillStyle = `rgba(56, 189, 248, ${(Math.min(0.42, (0.08 + 0.2 * glow) * toothBoost)).toFixed(2)})`;
      context.fill('evenodd');
      context.restore();
    }
    if (poleByTooth && /stator_tooth/i.test(region.region_type)) {
      // The tooth as an electromagnet pole: red N, blue S, as the magnets are, and
      // as strong as its share of the stator MMF.
      const { center, index } = toothPosition(region.points, statorSlotCount);
      const strength = poleByTooth[index] ?? 0;
      const fillOpacity = toothPoleFillOpacity(strength);
      if (fillOpacity > 0) {
        context.fillStyle = strength > 0 ? PUBLIC_MOTOR_COLORS.magnetNorth : PUBLIC_MOTOR_COLORS.magnetSouth;
        context.globalAlpha = fillOpacity;
        context.fill();
        context.globalAlpha = 1;
      }
      const opacity = toothPoleLabelOpacity(strength);
      if (opacity > 0) {
        const [labelX, labelY] = map(center);
        const radiusPx = Math.hypot(labelX - origin[0], labelY - origin[1]);
        const size = Math.min(14, toothPoleLabelSize(radiusPx, statorSlotCount));
        if (size >= 8) toothPoleLabels.push({ x: labelX, y: labelY, north: strength > 0, opacity, size });
      }
    }
    let splitHalves: MagnetPoleLabel[] | null = null;
    if (isVShapeMagnet && usesSplitPolarity) {
      splitHalves = drawVShapeMagnetPolarityHalves(
        context,
        transformedPoints,
        map,
        region.region_type,
      );
    } else if (isSpmMagnet && usesSplitPolarity) {
      splitHalves = drawSpmMagnetPolarityHalves(
        context,
        transformedPoints,
        map,
        region.region_type,
      );
    }
    if (/magnet/i.test(region.region_type)) {
      // Every magnet says which pole faces the airgap; split, each half its own.
      magnetPoleLabels.push({ points: canvasPoints, north: magnetAirgapPolarity(region.region_type) === 'north', halves: splitHalves });
    }
    const diagnosticMagnet = Boolean(data.metadata.diagnostic_only && /magnet/i.test(region.region_type));
    context.strokeStyle = diagnosticMagnet ? '#fb7185' : 'rgba(6, 8, 12, 0.68)';
    context.setLineDash(diagnosticMagnet ? [4, 3] : []);
    context.lineWidth = diagnosticMagnet ? 1.8 : Math.max(0.7, Math.min(1.5, scale * 0.035));
    if (ANNULAR_REGIONS.test(region.region_type) && !region.loops?.length) {
      // Concentric boundaries: stroke true circles so the polygon's radial
      // closing seam never shows.
      context.beginPath();
      context.arc(origin[0], origin[1], outerRadiusMm * scale, 0, Math.PI * 2);
      if (innerRadiusMm > 0.5 && innerRadiusMm < outerRadiusMm * 0.94) {
        context.moveTo(origin[0] + innerRadiusMm * scale, origin[1]);
        context.arc(origin[0], origin[1], innerRadiusMm * scale, 0, Math.PI * 2);
      }
      context.stroke();
      if (/stator_yoke/i.test(region.region_type)) {
        context.save();
        context.strokeStyle = 'rgba(255, 255, 255, 0.24)';
        context.lineWidth = Math.max(1, scale * 0.02);
        context.beginPath();
        context.arc(origin[0], origin[1], outerRadiusMm * scale - context.lineWidth, Math.PI * 0.82, Math.PI * 1.62);
        context.stroke();
        context.restore();
      }
    } else {
      context.stroke();
    }
    context.setLineDash([]);
    let selection = componentSelectionFromRegion(region.region_type, regionIndex);
    if (selection && concentratedWinding && selection.kind === 'winding' && slotNumber !== null) {
      selection = {
        ...selection,
        label: `Slot ${slotNumber} coil side`,
        role: 'One side of a concentrated coil wound around an adjacent tooth',
      };
    }
    if (selection) hitRegions.push({ points: canvasPoints, loops: canvasLoops, selection });
    if (selection) {
      trackComponentPath(
        selection,
        canvasPoints,
        ANNULAR_REGIONS.test(region.region_type) && !region.loops?.length
          ? {
            center: origin,
            innerRadiusPx: innerRadiusMm * scale,
            outerRadiusPx: outerRadiusMm * scale,
          }
          : undefined,
        canvasLoops,
      );
    }
  });

  // Directional sheen over the whole cross-section — the 2D cousin of the
  // 3D scene's key and rim lights.
  context.save();
  context.beginPath();
  context.arc(origin[0], origin[1], outerRadiusPx + 1, 0, Math.PI * 2);
  context.clip();
  const sheen = context.createLinearGradient(
    origin[0] - outerRadiusPx,
    origin[1] - outerRadiusPx,
    origin[0] + outerRadiusPx,
    origin[1] + outerRadiusPx,
  );
  sheen.addColorStop(0, 'rgba(255, 255, 255, 0.2)');
  sheen.addColorStop(0.48, 'rgba(255, 255, 255, 0)');
  sheen.addColorStop(1, 'rgba(3, 7, 15, 0.34)');
  context.globalCompositeOperation = 'soft-light';
  context.fillStyle = sheen;
  context.fillRect(
    origin[0] - outerRadiusPx - 1,
    origin[1] - outerRadiusPx - 1,
    outerRadiusPx * 2 + 2,
    outerRadiusPx * 2 + 2,
  );
  context.restore();

  pendingMarkers.forEach((marker) => {
    const target = directionTargets.find(({ contours }) => pointInContours([marker.x, marker.y], contours));
    if (target && target.radius < 1.8) return; // Inspection zoom makes narrow coil sides readable.
    drawCurrentMarker(context, target?.x ?? marker.x, target?.y ?? marker.y, target?.radius ?? marker.radius, marker.outOfPage, marker.ring);
  });

  // N / S on every magnet, upright. A thin SPM magnet is narrower than a readable
  // letter, so the letter may overhang its band (outlined to stay legible); only a
  // magnet too short for it goes unlabelled.
  if (magnetPoleLabels.length) {
    context.save();
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.lineJoin = 'round';
    const letter = (north: boolean, x: number, y: number, size: number) => {
      context.font = `800 ${size.toFixed(1)}px ui-monospace, monospace`;
      context.lineWidth = Math.max(2, size * 0.24);
      context.strokeStyle = 'rgba(8, 10, 14, 0.5)';
      context.strokeText(north ? 'N' : 'S', x, y + 0.5);
      context.fillStyle = '#f8fafc';
      context.fillText(north ? 'N' : 'S', x, y + 0.5);
    };
    for (const label of magnetPoleLabels) {
      // Split: each half its own letter, but only where both fit inside their
      // halves; two letters overhanging a thin band would run into each other.
      const halfSpots = (label.halves ?? []).map((half) => ({ half, spot: polygonLabelSpot(half.points, origin) }));
      const halvesFit = halfSpots.length === 2
        && halfSpots.every(({ spot }) => spot.thickness * 0.85 >= 8 && spot.span >= spot.thickness * 0.85 * 1.6);
      if (halvesFit) {
        halfSpots.forEach(({ half, spot }) => letter(half.north, spot.x, spot.y, Math.min(14, spot.thickness * 0.85)));
        continue;
      }
      // Otherwise the pole facing the airgap, as the Pole view colours it.
      const spot = polygonLabelSpot(label.points, origin);
      const size = Math.min(14, Math.max(9, spot.thickness * 0.8));
      if (spot.span < size * 1.6) continue;
      letter(label.north, spot.x, spot.y, size);
    }
    context.restore();
  }

  // N / S on the teeth that are clearly poles, where a letter fits.
  if (toothPoleLabels.length) {
    context.save();
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    for (const label of toothPoleLabels) {
      context.font = `800 ${label.size.toFixed(1)}px ui-monospace, monospace`;
      context.fillStyle = `rgba(248, 250, 252, ${label.opacity.toFixed(2)})`;
      context.fillText(label.north ? 'N' : 'S', label.x, label.y + 0.5);
    }
    context.restore();
  }

  // Slots and Winding are labels only, each on or off by itself; the coil
  // colours have their own toggle. With both on, the slot numbers go down first
  // and the winding labels step clear of them.
  const badgeKinds = (['slots', 'windings'] as const).filter((kind) => overlays[kind]);
  const placed: Array<[number, number]> = [];
  for (const badgeKind of badgeKinds) {
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    // The badges sit on the yoke just behind each slot, clear of the ⊙ / ⊗
    // marks drawn inside it. The yoke is outside the slots on an inner-rotor
    // machine and inside them on an outer-rotor one.
    const badgeRadius = badgeKind === 'slots' ? 10 : 12;
    const yokeInside = data.metadata.rotor_layout === 'outer';
    const [originX, originY] = map([0, 0]);
    const [unitX, unitY] = map([1, 0]);
    const pixelsPerMm = Math.max(1e-6, Math.hypot(unitX - originX, unitY - originY));
    const slotRegions = data.regions.filter((region) => /slot_(\d+)/i.test(region.region_type) && region.points.length > 0);
    const slotRadii = slotRegions.flatMap((region) => region.points.map(([px, py]) => Math.hypot(px, py)));
    const slotBackMm = slotRadii.length ? (yokeInside ? Math.min(...slotRadii) : Math.max(...slotRadii)) : 0;
    const slotFrontMm = slotRadii.length ? (yokeInside ? Math.max(...slotRadii) : Math.min(...slotRadii)) : 0;
    const badgeStepMm = (badgeRadius + 4) / pixelsPerMm;
    // Slots numbers each slot once, however many coil sides it holds; Winding
    // labels every coil side.
    const badges = new Map<string, { sumX: number; sumY: number; count: number; slot: string; region: (typeof slotRegions)[number] }>();
    slotRegions.forEach((region, index) => {
      const slot = region.region_type.match(/slot_(\d+)/i)?.[1];
      if (!slot) return;
      const center = region.points.reduce<[number, number]>(
        (current, point) => [current[0] + point[0], current[1] + point[1]],
        [0, 0],
      ).map((value) => value / region.points.length) as [number, number];
      const key = badgeKind === 'slots' ? slot : `${slot}:${index}`;
      const badge = badges.get(key) ?? { sumX: 0, sumY: 0, count: 0, slot, region };
      badge.sumX += center[0];
      badge.sumY += center[1];
      badge.count += 1;
      badges.set(key, badge);
    });
    // A small yoke (the inside of an outer-rotor stator) has no room for a ring of
    // badges: they would pile onto each other. There each badge sits in its own
    // coil side instead, between the ⊙ / ⊗ mark and the slot opening, where the
    // slot is widest.
    const yokeRadiusMm = slotBackMm + (yokeInside ? -badgeStepMm : badgeStepMm);
    const badgeAngles = [...badges.values()].map(({ sumX, sumY }) => Math.atan2(sumY, sumX)).sort((a, b) => a - b);
    const closestGapRad = badgeAngles.reduce((closest, angle, index) => {
      const next = index + 1 < badgeAngles.length ? badgeAngles[index + 1] : badgeAngles[0] + Math.PI * 2;
      return Math.min(closest, next - angle);
    }, Math.PI * 2);
    const yokeCrowded = badgeAngles.length > 1
      && Math.max(0, yokeRadiusMm) * pixelsPerMm * closestGapRad < badgeRadius * 2 + 2;
    for (const { sumX, sumY, count, slot, region } of badges.values()) {
      const slotMatch = [slot, slot];
      const angle = Math.atan2(sumY, sumX);
      const centroidMm = Math.hypot(sumX, sumY) / Math.max(1, count);
      // Two coil sides stacked in one slot share an angle: the second badge
      // steps further back rather than landing on the first.
      // Inside the slot, with both kinds on, the slot number takes the back of the slot and the winding label the front.
      const inSlotMm = badgeKind === 'slots' && badgeKinds.length > 1
        ? centroidMm + (slotBackMm - centroidMm) * 0.6
        : centroidMm + (slotFrontMm - centroidMm) * 0.55;
      let radiusMm = yokeCrowded ? inSlotMm : yokeRadiusMm;
      let [x, y] = map([Math.cos(angle) * radiusMm, Math.sin(angle) * radiusMm]);
      for (let attempt = 0; !yokeCrowded && attempt < 3 && placed.some(([px, py]) => Math.hypot(px - x, py - y) < badgeRadius * 2); attempt += 1) {
        radiusMm += (yokeInside ? -1 : 1) * (badgeRadius * 2 + 2) / pixelsPerMm;
        [x, y] = map([Math.cos(angle) * radiusMm, Math.sin(angle) * radiusMm]);
      }
      placed.push([x, y]);
      const winding = windingToken(region.region_type);
      const label = badgeKind === 'slots' ? slotMatch[1] : winding ? `${winding.phase}${winding.direction}` : slotMatch[1];
      context.beginPath();
      context.arc(x, y, badgeRadius, 0, Math.PI * 2);
      context.fillStyle = 'rgba(8, 10, 14, 0.78)';
      context.fill();
      context.strokeStyle = winding ? PHASE_COLORS[winding.phase] : 'rgba(255,255,255,.34)';
      context.lineWidth = 1.2;
      context.stroke();
      context.fillStyle = '#f8fafc';
      context.font = `700 ${badgeKind === 'slots' ? 9 : 10}px ui-monospace, monospace`;
      context.fillText(label, x, y + 0.5);
    }
  }

  if (overlays.teeth) {
    // Tooth k stands between slot k and slot k + 1, as the tooth poles count them.
    // Its number sits toward the yoke, clear of the N / S letter at the tooth's middle.
    const slotAngles = new Map<number, { x: number; y: number }>();
    for (const region of data.regions) {
      const slot = Number(region.region_type.match(/slot_(\d+)/i)?.[1]);
      if (!slot || region.points.length === 0) continue;
      const sum = slotAngles.get(slot) ?? { x: 0, y: 0 };
      for (const [px, py] of region.points) { sum.x += px; sum.y += py; }
      slotAngles.set(slot, sum);
    }
    const slotTotal = Math.max(0, ...slotAngles.keys());
    const turn = (angle: number) => ((angle % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
    const yokeInside = data.metadata.rotor_layout === 'outer';
    context.save();
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    for (const region of data.regions) {
      if (!/stator_tooth/i.test(region.region_type) || region.points.length < 3) continue;
      const [meanX, meanY] = region.points.reduce<[number, number]>(
        (sum, [px, py]) => [sum[0] + px / region.points.length, sum[1] + py / region.points.length],
        [0, 0],
      );
      const toothAngle = Math.atan2(meanY, meanX);
      // The slot just behind the tooth, going the way the slots count up.
      let number = 0;
      let nearest = Infinity;
      for (const [slot, sum] of slotAngles) {
        const next = slotAngles.get(slot === slotTotal ? 1 : slot + 1);
        if (!next) continue;
        const from = Math.atan2(sum.y, sum.x);
        const span = turn(Math.atan2(next.y, next.x) - from);
        const forward = span <= Math.PI;
        const offset = forward ? turn(toothAngle - from) : turn(from - toothAngle);
        const width = forward ? span : Math.PI * 2 - span;
        if (offset <= width && offset < nearest) { nearest = offset; number = slot; }
      }
      if (!number) continue;
      const [innerMm, outerMm] = radialExtentMm(region.points);
      const backMm = yokeInside ? innerMm : outerMm;
      const centreMm = Math.hypot(meanX, meanY);
      const radiusMm = centreMm + (backMm - centreMm) * 0.6;
      const [x, y] = map([Math.cos(toothAngle) * radiusMm, Math.sin(toothAngle) * radiusMm]);
      const text = `T${number}`;
      context.font = '700 9px ui-monospace, monospace';
      const half = Math.max(9, context.measureText(text).width / 2 + 4);
      context.beginPath();
      context.roundRect(x - half, y - 8, half * 2, 16, 4);
      context.fillStyle = 'rgba(8, 10, 14, 0.78)';
      context.fill();
      context.strokeStyle = 'rgba(255,255,255,.34)';
      context.lineWidth = 1.2;
      context.stroke();
      context.fillStyle = '#f8fafc';
      context.fillText(text, x, y + 0.5);
    }
    context.restore();
  }

  const addComponentPath = (path: Path2D, componentPath: ComponentPath) => {
    if (componentPath.loops) {
      for (const loop of componentPath.loops) {
        if (!loop.length) continue;
        path.moveTo(...loop[0]);
        for (const [x, y] of loop.slice(1)) path.lineTo(x, y);
        path.closePath();
      }
      return;
    }
    if (componentPath.annulus) {
      const { center, innerRadiusPx, outerRadiusPx: componentOuterRadiusPx } = componentPath.annulus;
      path.moveTo(center[0] + componentOuterRadiusPx, center[1]);
      path.arc(center[0], center[1], componentOuterRadiusPx, 0, Math.PI * 2);
      if (innerRadiusPx > 0.5) {
        path.moveTo(center[0] + innerRadiusPx, center[1]);
        path.arc(center[0], center[1], innerRadiusPx, 0, Math.PI * 2);
      }
      return;
    }
    if (componentPath.points.length < 2) return;
    path.moveTo(componentPath.points[0][0], componentPath.points[0][1]);
    for (const [x, y] of componentPath.points.slice(1)) path.lineTo(x, y);
    path.closePath();
  };
  const strokeComponentPaths = (
    paths: ComponentPath[],
    color: string,
    widthPx: number,
    shadowColor: string,
    shadowBlur: number,
  ) => {
    if (paths.length === 0) return;
    context.save();
    context.strokeStyle = color;
    context.lineWidth = widthPx;
    context.lineJoin = 'round';
    context.shadowColor = shadowColor;
    context.shadowBlur = shadowBlur;
    for (const componentPath of paths) {
      const path = new Path2D();
      addComponentPath(path, componentPath);
      context.stroke(path);
    }
    context.restore();
  };

  if (selectedPaths.length > 0) {
    // A committed selection lowers the surrounding motor without muting the
    // selected region itself. This keeps the engineering colour of the part
    // visible while making the cyan selection cue unambiguous.
    const focusMask = new Path2D();
    focusMask.rect(0, 0, width, height);
    selectedPaths.forEach((componentPath) => addComponentPath(focusMask, componentPath));
    context.save();
    context.fillStyle = 'rgba(2, 5, 10, 0.22)';
    context.fill(focusMask, 'evenodd');
    context.restore();
  }

  strokeComponentPaths(
    editedPaths,
    'rgba(251, 191, 36, 0.92)',
    2.2,
    'rgba(245, 158, 11, 0.72)',
    14,
  );
  strokeComponentPaths(
    hoveredPaths,
    'rgba(34, 211, 238, 0.72)',
    2,
    'rgba(34, 211, 238, 0.5)',
    8,
  );
  strokeComponentPaths(
    selectedPaths,
    '#22d3ee',
    3.2,
    'rgba(34, 211, 238, 0.9)',
    14,
  );

  if (overlays.dimensions || editingDimension) {
    drawDimensionAnnotations(
      context,
      map,
      annotations,
      editingDimension ?? activeDimension,
      editingDimension ? null : hoveredDimension,
      dimensionHits,
      editingDimension ? { width, height } : undefined,
    );
  }

  drawRotorZeroMark(context, origin, Math.max(outerRadiusPx, boundingRadiusMm * scale), rotorAngleDeg, rotationRad);
  if (operatingVisual) {
    let rotorCoreOuterMm = 0;
    let shaftOuterMm = 0;
    for (const region of data.regions) {
      if (/^rotor_core/i.test(region.region_type)) {
        const [, maxMm] = radialExtentMm(region.points);
        rotorCoreOuterMm = Math.max(rotorCoreOuterMm, maxMm);
      } else if (/^shaft/i.test(region.region_type)) {
        const [, maxMm] = radialExtentMm(region.points);
        shaftOuterMm = Math.max(shaftOuterMm, maxMm);
      }
    }
    const rotorCorePx = rotorCoreOuterMm > 0 ? rotorCoreOuterMm * scale : outerRadiusPx * 0.48;
    const shaftPx = shaftOuterMm > 0 ? shaftOuterMm * scale : outerRadiusPx * 0.16;
    drawOperatingOverlay(context, origin, rotorCorePx, shaftPx, operatingVisual);
  }
  context.restore();
  if (driveFrame && phaseDrive && currents) {
    drawPhaseDrive(context, driveFrame.panel, phaseDrive, rotorElecDeg, currents, origin, outerRadiusPx, previewRpm, driveFrame.motor);
  }
  return scale;
}

/** Draw torque push arcs, locked-shaft hold jaws (at 0 rpm), and crisp live callout pills on the rotor hub. */
function drawOperatingOverlay(
  context: CanvasRenderingContext2D,
  origin: [number, number],
  rotorCorePx: number,
  shaftPx: number,
  visual: MotorOperatingVisual,
): void {
  if (rotorCorePx < 42) return;
  const stalled = visual.speedRpm <= 0.5;
  const accent = stalled ? '#fbbf24' : '#34d399';
  const arcR = Math.max(shaftPx + 12, Math.min(rotorCorePx * 0.84, rotorCorePx - 5));
  const [cx, cy] = origin;

  context.save();
  // Two symmetric clockwise curved electromagnetic torque arrows inside the rotor core annulus.
  const drawArcArrow = (startDeg: number, endDeg: number) => {
    const startRad = (startDeg * Math.PI) / 180;
    const endRad = (endDeg * Math.PI) / 180;
    context.beginPath();
    context.arc(cx, cy, arcR, startRad, endRad, false);
    context.strokeStyle = accent;
    context.lineWidth = Math.max(2, Math.min(3.2, rotorCorePx * 0.032));
    context.lineCap = 'round';
    context.shadowColor = accent;
    context.shadowBlur = 7;
    context.stroke();
    context.shadowBlur = 0;

    // Arrowhead pointing clockwise along the tangent at endRad.
    const tipX = cx + arcR * Math.cos(endRad);
    const tipY = cy + arcR * Math.sin(endRad);
    const tangent = endRad + Math.PI / 2;
    const headLen = Math.max(6.5, Math.min(10, rotorCorePx * 0.1));
    const spread = 0.44;
    context.beginPath();
    context.moveTo(tipX, tipY);
    context.lineTo(tipX - headLen * Math.cos(tangent - spread), tipY - headLen * Math.sin(tangent - spread));
    context.lineTo(tipX - headLen * Math.cos(tangent + spread), tipY - headLen * Math.sin(tangent + spread));
    context.closePath();
    context.fillStyle = accent;
    context.fill();
  };
  drawArcArrow(-142, -38);
  drawArcArrow(38, 142);

  // At stall (0 rpm), show opposing mechanical hold clamps gripping the shaft so 0 rpm is unmistakable.
  if (stalled) {
    const clampR = Math.max(shaftPx + 4, Math.min(arcR * 0.56, shaftPx + 11));
    context.strokeStyle = 'rgba(103, 232, 249, 0.85)';
    context.lineWidth = Math.max(2, Math.min(3, rotorCorePx * 0.028));
    context.lineCap = 'round';
    for (const [a1, a2] of [[-32, 32], [148, 212]] as const) {
      context.beginPath();
      context.arc(cx, cy, clampR, (a1 * Math.PI) / 180, (a2 * Math.PI) / 180, false);
      context.stroke();
    }
    // Small radial hold-jaw ticks bracing against the shaft collar.
    context.lineWidth = 1.6;
    for (const deg of [0, 180]) {
      const rad = (deg * Math.PI) / 180;
      context.beginPath();
      context.moveTo(cx + (clampR + 1) * Math.cos(rad), cy + (clampR + 1) * Math.sin(rad));
      context.lineTo(cx + (clampR + 8) * Math.cos(rad), cy + (clampR + 8) * Math.sin(rad));
      context.stroke();
    }
  }

  // Crisp pill labels inside the rotor disc (only when large enough to read comfortably).
  if (rotorCorePx >= 64) {
    const fontSize = Math.max(9.5, Math.min(11.5, rotorCorePx * 0.115));
    const drawPill = (text: string, y: number, fg: string, border: string, bg = 'rgba(9, 13, 21, 0.9)') => {
      context.font = `700 ${fontSize.toFixed(1)}px ui-monospace, SFMono-Regular, Menlo, monospace`;
      const metrics = context.measureText(text);
      const padX = 7;
      const w = metrics.width + padX * 2;
      const h = fontSize + 8;
      const x = cx - w / 2;
      const top = y - h / 2;
      context.beginPath();
      if (typeof context.roundRect === 'function') context.roundRect(x, top, w, h, h / 2);
      else context.rect(x, top, w, h);
      context.fillStyle = bg;
      context.fill();
      context.strokeStyle = border;
      context.lineWidth = 1.1;
      context.stroke();
      context.fillStyle = fg;
      context.textAlign = 'center';
      context.textBaseline = 'middle';
      context.fillText(text, cx, y + 0.5);
    };

    const offsetY = Math.min(arcR * 0.54, rotorCorePx * 0.44);
    const fmtHeatW = (w: number) => `${w < 10 ? w.toFixed(1) : Math.round(w).toLocaleString()} W`;
    drawPill(
      `τ = ${visual.torqueNm.toFixed(2)} N·m`,
      cy - offsetY,
      stalled ? '#fde68a' : '#6ee7b7',
      stalled ? 'rgba(251, 191, 36, 0.7)' : 'rgba(52, 211, 153, 0.7)',
      'rgba(11, 15, 23, 0.92)',
    );
    drawPill(
      stalled ? 'LOCKED · 0 rpm' : `${Math.round(visual.speedRpm).toLocaleString()} rpm`,
      cy,
      stalled ? '#e2e8f0' : '#f8fafc',
      stalled ? 'rgba(103, 232, 249, 0.55)' : 'rgba(52, 211, 153, 0.5)',
    );
    drawPill(
      stalled
        ? `0 W work · ${fmtHeatW(visual.copperHeatW)} Cu`
        : `${fmtHeatW(visual.shaftWorkW)} work · ${visual.efficiencyPct.toFixed(1)}%`,
      cy + offsetY,
      stalled ? '#fdba74' : '#6ee7b7',
      stalled ? 'rgba(249, 115, 22, 0.55)' : 'rgba(52, 211, 153, 0.55)',
    );
  }
  context.restore();
}

/**
 * Where the rotor is: a tick fixed at 0° just outside the motor, and a dot that
 * starts on it and goes round with the rotor.
 */
function drawRotorZeroMark(
  context: CanvasRenderingContext2D,
  origin: [number, number],
  motorRadiusPx: number,
  rotorAngleDeg: number,
  /** The view's own rotation (the sector turntable), clockwise on screen. */
  viewRotationRad: number,
): void {
  const at = (radius: number, angleRad: number): [number, number] => [
    origin[0] + radius * Math.cos(angleRad),
    origin[1] + radius * Math.sin(angleRad),
  ];
  const zero = viewRotationRad;
  // The rotor turns clockwise on screen as its angle grows, as the drawing does.
  const rotor = viewRotationRad + (rotorAngleDeg * Math.PI) / 180;
  context.save();
  const [tickFromX, tickFromY] = at(motorRadiusPx + 5, zero);
  const [tickToX, tickToY] = at(motorRadiusPx + 19, zero);
  context.beginPath();
  context.moveTo(tickFromX, tickFromY);
  context.lineTo(tickToX, tickToY);
  context.strokeStyle = 'rgba(148, 163, 184, 0.7)';
  context.lineWidth = 1.5;
  context.lineCap = 'round';
  context.stroke();
  const [dotX, dotY] = at(motorRadiusPx + 12, rotor);
  context.beginPath();
  context.arc(dotX, dotY, 4, 0, Math.PI * 2);
  context.fillStyle = '#fbbf24';
  context.shadowColor = 'rgba(251, 191, 36, 0.8)';
  context.shadowBlur = 6;
  context.fill();
  context.shadowBlur = 0;
  context.strokeStyle = 'rgba(8, 10, 14, 0.9)';
  context.lineWidth = 1;
  context.stroke();
  context.restore();
}

/**
 * Phases: the A / B / C terminal currents as scrolling waveforms on the left (now
 * at the right end), each wired to its lead out of the motor at nine o'clock. A
 * wire is as bright and thick as its phase's current, so the phase six-step
 * switches off goes dark with its slots.
 */
function drawPhaseDrive(
  context: CanvasRenderingContext2D,
  panel: Rect,
  drive: PhaseDrive,
  rotorElecDeg: number,
  currents: [number, number, number],
  origin: [number, number],
  statorRadiusPx: number,
  previewRpm: number,
  motorFrame: Rect,
): void {
  const strips = phaseStrips(panel);
  // Drawn like a schematic: each wire runs level out of its strip, turns once through
  // a right angle, and from its terminal dot goes level into the motor. A enters
  // above the centre and C below. The turns are staggered so that no wire crosses
  // another: whichever way the wires have to drop, the one that drops furthest turns last.
  const stripRight = panel.x + panel.width;
  const entryStep = statorRadiusPx * Math.sin((16 * Math.PI) / 180);
  const motorLeft = Math.max(motorFrame.x, origin[0] - statorRadiusPx);
  const lane = Math.max(6, Math.min(16, (motorLeft - stripRight) / 5));
  const wiresDrop = strips[1].y + strips[1].height / 2 <= origin[1];
  const leads = [-1, 0, 1].map((side, index) => {
    const y = origin[1] + side * entryStep;
    const turn = motorLeft - lane * (wiresDrop ? index + 1 : 3 - index);
    return {
      motor: [Math.max(motorFrame.x, origin[0] - Math.sqrt(Math.max(0, statorRadiusPx ** 2 - (side * entryStep) ** 2))), y] as [number, number],
      terminal: [turn, y] as [number, number],
    };
  });

  drawPhaseDriveWired(context, panel, drive, rotorElecDeg, currents, leads, previewRpm);
}

/**
 * The Dims layer's lines. Every annotation is drawn faint so the whole set reads as
 * one measured drawing, and the selected one is drawn bright — clicking a line and
 * clicking its row in the readout are the same act, which is why the hit segments
 * are collected here in canvas space rather than recomputed on click.
 */
function drawDimensionAnnotations(
  context: CanvasRenderingContext2D,
  map: (point: [number, number]) => [number, number],
  annotations: DimensionAnnotation[],
  activeDimension: DimensionId | null,
  hoveredDimension: DimensionId | null,
  dimensionHits: DimensionHit[],
  captionBounds?: { width: number; height: number },
): void {
  const TICK = 5;
  // A pick shows that dimension and only that dimension. With nothing picked the
  // two orienting diameters rest on screen, so the layer is never blank.
  const picked = activeDimension ?? hoveredDimension;
  const shown = picked ? [picked] : RESTING_DIMENSIONS;
  context.save();
  context.lineCap = 'butt';

  for (const annotation of annotations) {
    if (!shown.includes(annotation.id)) continue;
    const isPicked = annotation.id === picked;
    // Hover is a preview, so it reads a step below a click.
    context.strokeStyle = isPicked
      ? (activeDimension ? 'rgba(251, 191, 36, 0.98)' : 'rgba(251, 191, 36, 0.75)')
      : 'rgba(245, 158, 11, 0.5)';
    context.lineWidth = isPicked ? 1.8 : 1;

    for (const shape of annotation.shapes) {
      if (shape.kind === 'segment') {
        const from = map(shape.from);
        const to = map(shape.to);
        context.setLineDash(annotation.dash);
        context.beginPath();
        context.moveTo(from[0], from[1]);
        context.lineTo(to[0], to[1]);
        context.stroke();
        context.setLineDash([]);
        // Ticks perpendicular to the span, so short spans stay findable.
        const dx = to[0] - from[0];
        const dy = to[1] - from[1];
        const length = Math.hypot(dx, dy) || 1;
        const nx = (-dy / length) * TICK;
        const ny = (dx / length) * TICK;
        context.beginPath();
        for (const end of [from, to]) {
          context.moveTo(end[0] - nx, end[1] - ny);
          context.lineTo(end[0] + nx, end[1] + ny);
        }
        context.stroke();
        dimensionHits.push({ id: annotation.id, from, to });
      } else {
        // Arcs are sampled rather than using context.arc: map() may flip y, and a
        // sampled polyline gives the hit test the same points that were drawn.
        const steps = 28;
        const points: Array<[number, number]> = [];
        for (let i = 0; i <= steps; i += 1) {
          const angle = shape.startRad + ((shape.endRad - shape.startRad) * i) / steps;
          points.push(map([
            (shape.centerMm?.[0] ?? 0) + shape.radiusMm * Math.cos(angle),
            (shape.centerMm?.[1] ?? 0) + shape.radiusMm * Math.sin(angle),
          ]));
        }
        context.setLineDash(annotation.dash);
        context.beginPath();
        points.forEach(([x, y], index) => (index ? context.lineTo(x, y) : context.moveTo(x, y)));
        context.stroke();
        context.setLineDash([]);
        for (let i = 0; i < points.length - 1; i += 1) {
          dimensionHits.push({ id: annotation.id, from: points[i], to: points[i + 1] });
        }
      }
    }
    if (isPicked && captionBounds) {
      const shape = annotation.shapes[0];
      const middle = !shape ? map([0, 0]) : shape.kind === 'segment'
        ? map([(shape.from[0] + shape.to[0]) / 2, (shape.from[1] + shape.to[1]) / 2])
        : map([(shape.centerMm?.[0] ?? 0) + shape.radiusMm * Math.cos((shape.startRad + shape.endRad) / 2), (shape.centerMm?.[1] ?? 0) + shape.radiusMm * Math.sin((shape.startRad + shape.endRad) / 2)]);
      const text = `${annotation.label}  ${annotation.value}${!shape && annotation.note ? ` · ${annotation.note}` : ''}`;
      context.font = '600 11px ui-monospace, monospace';
      const labelWidth = context.measureText(text).width + 16;
      const x = Math.max(labelWidth / 2 + 8, Math.min(middle[0], captionBounds.width - labelWidth / 2 - 8));
      const y = Math.max(18, Math.min(middle[1] - 16, captionBounds.height - 18));
      context.fillStyle = 'rgba(15, 17, 22, 0.94)';
      context.beginPath();
      context.roundRect(x - labelWidth / 2, y - 11, labelWidth, 22, 4);
      context.fill();
      context.fillStyle = '#fbbf24';
      context.textAlign = 'center';
      context.textBaseline = 'middle';
      context.fillText(text, x, y);
    }
  }

  context.restore();
}

function drawMesh(
  context: CanvasRenderingContext2D,
  data: MeshPreview,
  width: number,
  height: number,
  rotorAngleDeg: number,
  viewportScale: number,
  pan: [number, number],
  /** The sector turntable's rotation about the motor centre, clockwise on screen. */
  rotationRad: number,
  displayMode: PublicMeshDisplayMode,
  showEdges: boolean,
  qualities: number[],
  qualityThreshold: number,
  focusedElementIndex: number | null,
  meshHits: MeshTriangleHit[],
  /** Replaces the usual grey of the element edges (the Solve page's field-solve glow). */
  edgeColor: string | null,
  options: MeshDrawOptions = {},
): MeshDrawFrame | null {
  if (data.nodes_mm.length === 0 || data.triangles.length === 0) return null;
  const { map, scale } = fitTransform(data.nodes_mm, width, height, viewportScale, pan, undefined, rotationRad);
  const part = options.part ?? 'all';
  const fillRegions = options.fill ?? true;
  const cull = options.cull ?? null;
  const coilPhases = options.coilPhases ?? null;
  const rotorElements = meshRotorElements(data);
  // Elements left out of this pass: the other layer's, or those outside the magnifier's window.
  const skipped = part !== 'all' || cull ? new Uint8Array(data.triangles.length) : null;
  const fillPaths = new Map<string, PathBatch<Path2D>>();
  const qualityColors: Record<PublicMeshQualityBand, string> = {
    good: '#2a9d8f',
    acceptable: '#4c78a8',
    marginal: '#f59e0b',
    failing: '#ef4444',
  };
  // A sector solve's preview holds the solved sector first, then its copies
  // around the motor. The copies are drawn dimmed so the solved part stands out.
  const solvedTriangles = solvedSectorTriangleCount(data);
  const shading = options.shading ?? 'mesh';
  const isCopy = (index: number) => (shading === 'mesh' ? index >= solvedTriangles : shading === 'dim');
  const COPY_DIM = 0.3;
  const rotorAngleRad = -rotorAngleDeg * Math.PI / 180;
  const rotorCosine = Math.cos(rotorAngleRad);
  const rotorSine = Math.sin(rotorAngleRad);
  const mapMeshNode = (nodeIndex: number, rotateRotor: boolean): [number, number] => {
    const [x, y] = data.nodes_mm[nodeIndex];
    return map(rotateRotor
      ? [x * rotorCosine - y * rotorSine, x * rotorSine + y * rotorCosine]
      : [x, y]);
  };

  data.triangles.forEach((triangle, index) => {
    const region = data.regions[index] || 'mesh';
    const rotateRotor = rotorElements[index] === 1;
    if (skipped && part !== 'all' && rotateRotor !== (part === 'rotor')) {
      skipped[index] = 1;
      return;
    }
    // A coil side takes its phase colour, so the winding reads in the mesh too.
    const phase = coilPhases?.[index] ?? null;
    const copy = isCopy(index);
    const regionKey = phase ? `${region}${MESH_FILL_KEY_SEPARATOR}${phase}` : region;
    const fillKey = copy ? `${regionKey}${COPY_PATH_SUFFIX}` : regionKey;
    const a = mapMeshNode(triangle[0], rotateRotor);
    const b = mapMeshNode(triangle[1], rotateRotor);
    const c = mapMeshNode(triangle[2], rotateRotor);
    if (skipped && cull && (
      Math.max(a[0], b[0], c[0]) < cull[0] || Math.min(a[0], b[0], c[0]) > cull[2]
      || Math.max(a[1], b[1], c[1]) < cull[1] || Math.min(a[1], b[1], c[1]) > cull[3]
    )) {
      skipped[index] = 1;
      return;
    }
    const quality = qualities[index] ?? 0;
    const band = publicMeshQualityBand(quality, qualityThreshold);
    meshHits.push({
      points: [a, b, c],
      selection: { index, quality, band, region },
    });
    if (displayMode === 'geometry' && !fillRegions) return;
    if (displayMode === 'geometry') {
      // An explicit closing edge, not closePath(): Chromium's closePath() cost
      // grows with the path built so far, so per-region paths of thousands of
      // triangles made every zoom and pan step take about a second.
      let batch = fillPaths.get(fillKey);
      if (!batch) {
        batch = new PathBatch(MAX_PATH_TRIANGLES, () => new Path2D());
        fillPaths.set(fillKey, batch);
      }
      const path = batch.next();
      path.moveTo(a[0], a[1]);
      path.lineTo(b[0], b[1]);
      path.lineTo(c[0], c[1]);
      path.lineTo(a[0], a[1]);
      return;
    }
    const weak = band === 'marginal' || band === 'failing';
    context.beginPath();
    context.moveTo(a[0], a[1]);
    context.lineTo(b[0], b[1]);
    context.lineTo(c[0], c[1]);
    context.closePath();
    context.fillStyle = displayMode === 'problems' && !weak
      ? '#202733'
      : qualityColors[band];
    context.globalAlpha = (displayMode === 'problems' && !weak ? 0.13 : 0.82) * (copy ? COPY_DIM : 1);
    context.fill();
  });

  if (displayMode === 'geometry') {
    for (const [fillKey, batch] of fillPaths) {
      const copy = fillKey.endsWith(COPY_PATH_SUFFIX);
      const regionKey = copy ? fillKey.slice(0, -COPY_PATH_SUFFIX.length) : fillKey;
      const [region, phase] = regionKey.split(MESH_FILL_KEY_SEPARATOR);
      const fillStyle = phase ? PHASE_COLORS[phase as keyof typeof PHASE_COLORS] : regionColor(region, '#697386');
      const alpha = (phase ? 0.78 : /air/i.test(region) ? 0.25 : 0.68) * (copy ? COPY_DIM : 1);
      paintAsOnePath(context, batch.paths, alpha, 'lighter', (target, path) => {
        target.fillStyle = fillStyle;
        target.fill(path);
      });
    }
  }
  context.globalAlpha = 1;

  if (showEdges) {
    const uniqueEdges = new Set<string>();
    const edges = new PathBatch(MAX_PATH_EDGES, () => new Path2D());
    const copyEdges = new PathBatch(MAX_PATH_EDGES, () => new Path2D());
    data.triangles.forEach((triangle, triangleIndex) => {
      if (skipped?.[triangleIndex]) return;
      const rotateRotor = rotorElements[triangleIndex] === 1;
      const copy = isCopy(triangleIndex);
      const triangleEdges: Array<[number, number]> = [
        [triangle[0], triangle[1]],
        [triangle[1], triangle[2]],
        [triangle[2], triangle[0]],
      ];
      triangleEdges.forEach(([startIndex, endIndex]) => {
        const edgeKey = startIndex < endIndex
          ? `${rotateRotor ? 'rotor' : 'fixed'}:${startIndex}:${endIndex}`
          : `${rotateRotor ? 'rotor' : 'fixed'}:${endIndex}:${startIndex}`;
        if (uniqueEdges.has(edgeKey)) return;
        uniqueEdges.add(edgeKey);
        const start = mapMeshNode(startIndex, rotateRotor);
        const end = mapMeshNode(endIndex, rotateRotor);
        const path = (copy ? copyEdges : edges).next();
        path.moveTo(start[0], start[1]);
        path.lineTo(end[0], end[1]);
      });
    });
    context.strokeStyle = edgeColor ?? (displayMode === 'problems'
      ? 'rgba(226, 232, 240, 0.12)'
      : 'rgba(226, 232, 240, 0.28)');
    context.lineWidth = (edgeColor ? 0.5 : 0.4) * (options.edgeWidthScale ?? 1);
    edges.paths.forEach((path) => context.stroke(path));
    context.globalAlpha = COPY_DIM;
    copyEdges.paths.forEach((path) => context.stroke(path));
    context.globalAlpha = 1;
  }

  if (displayMode === 'problems') {
    for (const hit of meshHits) {
      if (hit.selection.band !== 'marginal' && hit.selection.band !== 'failing') continue;
      const centroidX = (hit.points[0][0] + hit.points[1][0] + hit.points[2][0]) / 3;
      const centroidY = (hit.points[0][1] + hit.points[1][1] + hit.points[2][1]) / 3;
      context.save();
      context.beginPath();
      context.arc(
        centroidX,
        centroidY,
        hit.selection.band === 'failing' ? 3.3 : 2.4,
        0,
        Math.PI * 2,
      );
      context.fillStyle = hit.selection.band === 'failing' ? '#ef4444' : '#f59e0b';
      context.shadowColor = context.fillStyle;
      context.shadowBlur = 6;
      context.fill();
      context.restore();
    }
  }

  if (
    focusedElementIndex !== null
    && focusedElementIndex >= 0
    && focusedElementIndex < data.triangles.length
    && !skipped?.[focusedElementIndex]
  ) {
    const triangle = data.triangles[focusedElementIndex];
    const rotateRotor = rotorElements[focusedElementIndex] === 1;
    const points = triangle.map((nodeIndex) => mapMeshNode(nodeIndex, rotateRotor));
    context.save();
    context.beginPath();
    context.moveTo(points[0][0], points[0][1]);
    context.lineTo(points[1][0], points[1][1]);
    context.lineTo(points[2][0], points[2][1]);
    context.closePath();
    context.strokeStyle = '#f8fafc';
    context.lineWidth = 2.2;
    context.shadowColor = '#22d3ee';
    context.shadowBlur = 10;
    context.stroke();
    context.restore();
  }
  const origin = map([0, 0]);
  const [edgeX, edgeY] = map([meshOuterRadiusMm(data), 0]);
  return { origin, radiusPx: Math.hypot(edgeX - origin[0], edgeY - origin[1]), scale };
}

const COPY_PATH_SUFFIX = '\u0000copy';

/**
 * Ring sectors around the motor centre, in mesh angles (degrees, counter-clockwise)
 * and radii (mm), mapped to the canvas as one path; an inner radius of zero reaches
 * the centre.
 */
function meshRingSectorsPath(map: (point: [number, number]) => [number, number], sectors: RingSector[]): Path2D {
  const path = new Path2D();
  const at = (radiusMm: number, deg: number) => map([radiusMm * Math.cos((deg * Math.PI) / 180), radiusMm * Math.sin((deg * Math.PI) / 180)]);
  for (const { startDeg, sweepDeg, innerMm, outerMm } of sectors) {
    const steps = Math.max(2, Math.ceil(sweepDeg / 2));
    for (let step = 0; step <= steps; step += 1) {
      const [x, y] = at(outerMm, startDeg + (sweepDeg * step) / steps);
      if (step === 0) path.moveTo(x, y);
      else path.lineTo(x, y);
    }
    if (innerMm > 0) {
      for (let step = steps; step >= 0; step -= 1) {
        const [x, y] = at(innerMm, startDeg + (sweepDeg * step) / steps);
        path.lineTo(x, y);
      }
    } else {
      const [cx, cy] = map([0, 0]);
      path.lineTo(cx, cy);
    }
    path.closePath();
  }
  return path;
}

/**
 * How many of a mesh preview's triangles are actually solved. A sector solve
 * lists its solved sector first and then the copies that complete the motor;
 * any other mesh is solved whole.
 */
export function solvedSectorTriangleCount(data: { triangles: unknown[]; mesh_info?: Record<string, unknown> }): number {
  const sector = data.mesh_info?.sector as { repeats?: number } | undefined;
  const solved = Number(data.mesh_info?.num_triangles);
  if (!sector || !Number.isInteger(solved) || solved <= 0 || solved >= data.triangles.length) {
    return data.triangles.length;
  }
  return solved * Number(sector.repeats ?? 0) === data.triangles.length ? solved : data.triangles.length;
}

export function MotorCanvas({
  geometry,
  geometryStale = false,
  mesh,
  mode,
  layer = 'dimensions',
  overlays,
  rotorAngleDeg = 0,
  windingType = 'concentrated',
  selectedComponent = null,
  highlightComponentKind = null,
  onComponentSelect,
  config,
  activeDimension = null,
  editingDimension = null,
  hoveredDimension = null,
  onDimensionSelect,
  magnetPolarityView = 'dominant',
  showToothPoles = false,
  previewRpm = 20,
  rotorTurning = false,
  meshDisplayMode = 'geometry',
  showMeshEdges = true,
  meshQualities = EMPTY_MESH_QUALITIES,
  meshQualityThreshold = 0.01,
  focusedMeshElementIndex = null,
  meshEdgeColor = null,
  magnifier = false,
  magnifierSlot = null,
  plainWinding = false,
  onMeshElementHover,
  onMeshElementSelect,
  navigationSlot = null,
  operatingVisual = null,
}: MotorCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [pixelsPerMm, setPixelsPerMm] = useState<number | null>(null);
  const scaleRef = useRef<number | null>(null);
  // Phases: the solve's drive settings with the geometry's phase-A axis and poles.
  const solveParams = config?.solve_params;
  const turnDots = useMemo(() => buildWindingTurnDots(geometry, config?.winding.turns_per_coil ?? 0),
    [geometry, config?.winding.turns_per_coil]);
  const metadataAxis = Number(geometry?.metadata.phase_axis_offset_elec_deg);
  const metadataPoles = Number(geometry?.metadata.pole_count);
  const phaseDrive = useMemo<PhaseDrive | null>(() => (solveParams
    ? {
      mode: solveParams.excitation_mode,
      currentAngleDeg: solveParams.current_angle_deg,
      currentAngleReference: geometry?.metadata.phase_current_convention === 'pyleecan_d_axis'
        || publishedReference(config)?.phaseCurrentConvention === 'pyleecan_d_axis' ? 'pyleecan_d_axis' : 'q_axis',
      currentAmplitudeA: solveParams.current_amplitude_A,
      commutationAdvanceDeg: solveParams.commutation_advance_deg,
      axisOffsetDeg: Number.isFinite(metadataAxis) ? metadataAxis : 0,
      poleCount: Number.isFinite(metadataPoles) && metadataPoles > 0 ? metadataPoles : config?.rotor.pole_count ?? 2,
    }
    : null), [
    solveParams?.excitation_mode,
    solveParams?.current_angle_deg,
    solveParams?.current_amplitude_A,
    solveParams?.commutation_advance_deg,
    metadataAxis,
    metadataPoles,
    config?.rotor.pole_count,
    config?.geometry_reference,
    geometry?.metadata.phase_current_convention,
  ]);
  const hitRegionsRef = useRef<HitRegion[]>([]);
  const dimensionHitsRef = useRef<DimensionHit[]>([]);
  const meshHitsRef = useRef<MeshTriangleHit[]>([]);
  const [hoveredComponent, setHoveredComponent] = useState<PublicMotorComponentSelection | null>(null);
  const phaseFrameEnabled = mode === 'geometry' && layer === 'phases' && phaseDrive !== null;
  const navigationFrame = useCallback((width: number, height: number) => (
    phaseFrameEnabled ? phaseDriveFrame(width, height)?.motor ?? null : null
  ), [phaseFrameEnabled]);
  const ring = outerRotorRing(config);
  const ringInnerMm = ring?.innerMm;
  const ringOuterMm = ring?.outerMm;
  // fitTransform pads the motor by 7.5% of the frame's smaller side, then fits its diameter.
  const sectorForSize = useCallback((width: number, height: number) => {
    const box = navigationFrame(width, height) ?? { width, height };
    const padding = Math.min(box.width, box.height) * 0.075;
    return sectorView(
      ringInnerMm !== undefined && ringOuterMm !== undefined ? { innerMm: ringInnerMm, outerMm: ringOuterMm } : null,
      box.width,
      box.height,
      Math.min(box.width - 2 * padding, box.height - 2 * padding) / 2,
    );
  }, [navigationFrame, ringInnerMm, ringOuterMm]);
  const navigation = useViewportNavigation(undefined, navigationFrame, sectorForSize, ringKey(ring));
  // A caller that passes no overlays gets the ones its layer used to stand for.
  const overlayDimensions = overlays ? overlays.dimensions : layer === 'dimensions';
  const overlaySlots = overlays ? overlays.slots : layer === 'slots';
  const overlayTeeth = overlays ? overlays.teeth : false;
  const overlayWindings = overlays ? overlays.windings : layer === 'windings';
  const shownOverlays = useMemo<PublicCanvasOverlays>(
    () => ({ dimensions: overlayDimensions, slots: overlaySlots, teeth: overlayTeeth, windings: overlayWindings }),
    [overlayDimensions, overlaySlots, overlayTeeth, overlayWindings],
  );
  const annotations = useMemo(
    // Measures follow the entered values, so a guide stays on screen while a preview is
    // pending or was refused (an invalid rotor, say). A stale preview only places them
    // around the motor; its measured metadata (air gap, widths) would be out of date.
    () => (config && (overlayDimensions || editingDimension)
      ? buildDimensionAnnotations(config, geometryStale && geometry ? { ...geometry, metadata: {} } : geometry)
      : []),
    [config, geometry, geometryStale, overlayDimensions, editingDimension],
  );

  // The mesh view can carry the Slots or Winding overlay: the geometry is drawn
  // with it, and the mesh's edges go over the top.
  // Tooth poles are drawn by the geometry too, so they bring it in on their own.
  const meshOverlay: PublicCanvasLayer | null = mode === 'mesh' && meshDisplayMode === 'geometry' && geometry
    && (overlaySlots || overlayTeeth || overlayWindings || showToothPoles)
    ? 'none'
    : null;
  // The mesh carries no dimension lines.
  const meshOverlays = useMemo<PublicCanvasOverlays>(() => ({ ...shownOverlays, dimensions: false }), [shownOverlays]);
  const drawMeshOverlayGeometry = (target: CanvasRenderingContext2D, width: number, height: number) => {
    if (!meshOverlay || !geometry) return;
    drawGeometry(
      target, geometry, width, height, meshOverlay, rotorAngleDeg, windingType, [], null, null, null,
      navigation.scale, [navigation.pan.x, navigation.pan.y], (navigation.rotationDeg * Math.PI) / 180,
      [], null, null, [], magnetPolarityView, phaseDrive, showToothPoles, previewRpm, plainWinding, meshOverlays,
    );
  };
  const meshLayersRef = useRef<{
    key: unknown[];
    fixed: HTMLCanvasElement;
    rotor: HTMLCanvasElement;
    /** A turned sector mesh: the same layers dimmed, shown outside the sector solved at the angle on view. */
    fixedDim: HTMLCanvasElement | null;
    rotorDim: HTMLCanvasElement | null;
    rotorSize: number;
    frame: MeshDrawFrame | null;
    hits: MeshTriangleHit[];
  } | null>(null);
  const meshHitRotationRef = useRef<{ origin: [number, number]; angleDeg: number } | null>(null);
  // Hold the last inspected point when the pointer leaves the view; off the motor
  // the magnifier shows slot 1 instead (magnifierView.ts).
  const [loupePoint, setLoupePoint] = useState<{ x: number; y: number } | null>(null);
  const loupeShown = magnifier && mode === 'mesh' && Boolean(mesh);
  const { canvasRef: loupeCanvasRef, width: loupeWidth, height: loupeHeight } = useMagnifierCanvas(loupeShown, magnifierSlot);
  const [loupeAtPointer, setLoupeAtPointer] = useState(false);
  const restingMotor = useMemo(() => magnifierMotor(config), [config]);
  useEffect(() => {
    if (loupeShown) return;
    setLoupePoint(null);
    setLoupeAtPointer(false);
  }, [loupeShown]);
  useEffect(() => {
    const loupe = loupeCanvasRef.current;
    const canvas = canvasRef.current;
    if (!loupeShown || !mesh || !loupe || !canvas) return undefined;
    const animationFrame = window.requestAnimationFrame(() => {
      const rect = canvas.getBoundingClientRect();
      const { map, scale } = fitTransform(
        mesh.nodes_mm, rect.width, rect.height, navigation.scale,
        [navigation.pan.x, navigation.pan.y], undefined, (navigation.rotationDeg * Math.PI) / 180,
      );
      const [centerX, centerY] = map([0, 0]);
      const point = magnifierPoint(
        loupePoint, restingMotor,
        { x: centerX, y: centerY, pixelsPerMm: scale, rotationDeg: navigation.rotationDeg },
        magnifierReachPx(loupeWidth, loupeHeight, MESH_LOUPE_MAGNIFICATION),
      );
      setLoupeAtPointer(point?.atPointer ?? false);
      if (!point) return;
      const { x: loupeX, y: loupeY } = point;
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      const pixelWidth = Math.round(loupeWidth * ratio);
      const pixelHeight = Math.round(loupeHeight * ratio);
      if (loupe.width !== pixelWidth || loupe.height !== pixelHeight) {
        loupe.width = pixelWidth;
        loupe.height = pixelHeight;
      }
      const context = loupe.getContext('2d');
      if (!context) return;
      context.setTransform(1, 0, 0, 1, 0, 0);
      context.fillStyle = '#0b0d12';
      context.fillRect(0, 0, pixelWidth, pixelHeight);
      // The view's own drawing, redrawn larger about that point, so it stays sharp.
      const zoom = MESH_LOUPE_MAGNIFICATION;
      context.setTransform(
        ratio * zoom, 0, 0, ratio * zoom,
        ratio * (loupeWidth / 2 - zoom * loupeX),
        ratio * (loupeHeight / 2 - zoom * loupeY),
      );
      const reachX = loupeWidth / (2 * zoom);
      const reachY = loupeHeight / (2 * zoom);
      if (meshOverlay && geometry) drawMeshOverlayGeometry(context, rect.width, rect.height);
      drawMesh(
        context, mesh, rect.width, rect.height, rotorAngleDeg, navigation.scale,
        [navigation.pan.x, navigation.pan.y], (navigation.rotationDeg * Math.PI) / 180,
        meshDisplayMode, showMeshEdges, meshQualities, meshQualityThreshold, focusedMeshElementIndex, [], meshEdgeColor,
        {
          fill: !meshOverlay,
          coilPhases: geometry && !plainWinding ? meshCoilPhases(mesh, geometry) : null,
          cull: [loupeX - reachX, loupeY - reachY, loupeX + reachX, loupeY + reachY],
          edgeWidthScale: 0.6,
        },
      );
      if (!point.atPointer) return;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.strokeStyle = 'rgba(255, 255, 255, 0.85)';
      context.lineWidth = 1;
      const centreX = loupeWidth / 2;
      const centreY = loupeHeight / 2;
      context.beginPath();
      context.moveTo(centreX - 7, centreY);
      context.lineTo(centreX + 7, centreY);
      context.moveTo(centreX, centreY - 7);
      context.lineTo(centreX, centreY + 7);
      context.stroke();
    });
    return () => window.cancelAnimationFrame(animationFrame);
    // drawMeshOverlayGeometry reads only values listed here.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    focusedMeshElementIndex, geometry, loupeShown, loupePoint, restingMotor, loupeWidth, loupeHeight, magnifierSlot, magnetPolarityView, mesh, meshDisplayMode,
    meshEdgeColor, meshOverlay, meshOverlays, meshQualities, meshQualityThreshold, navigation.pan.x, navigation.pan.y,
    navigation.rotationDeg, navigation.scale, phaseDrive, plainWinding, previewRpm, rotorAngleDeg, showMeshEdges, showToothPoles, windingType,
  ]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const render = () => {
      const rect = canvas.getBoundingClientRect();
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(rect.width * ratio));
      canvas.height = Math.max(1, Math.floor(rect.height * ratio));
      const context = canvas.getContext('2d');
      if (!context) return;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      context.clearRect(0, 0, rect.width, rect.height);

      const gradient = context.createRadialGradient(
        rect.width * 0.5,
        rect.height * 0.45,
        0,
        rect.width * 0.5,
        rect.height * 0.5,
        Math.max(rect.width, rect.height) * 0.7,
      );
      gradient.addColorStop(0, '#171a22');
      gradient.addColorStop(1, '#0b0d12');
      context.fillStyle = gradient;
      context.fillRect(0, 0, rect.width, rect.height);
      hitRegionsRef.current = [];
      dimensionHitsRef.current = [];
      meshHitsRef.current = [];
      meshHitRotationRef.current = null;

      context.strokeStyle = 'rgba(255, 255, 255, 0.035)';
      context.lineWidth = 1;
      const grid = 36;
      for (let x = grid; x < rect.width; x += grid) {
        context.beginPath();
        context.moveTo(x, 0);
        context.lineTo(x, rect.height);
        context.stroke();
      }
      for (let y = grid; y < rect.height; y += grid) {
        context.beginPath();
        context.moveTo(0, y);
        context.lineTo(rect.width, y);
        context.stroke();
      }

      let drawnScale: number | null = null;
      if (mode === 'geometry' && geometry) {
        drawnScale = drawGeometry(
          context,
          geometry,
          rect.width,
          rect.height,
          layer,
          rotorAngleDeg,
          windingType,
          hitRegionsRef.current,
          selectedComponent,
          hoveredComponent,
          highlightComponentKind,
          navigation.scale,
          [navigation.pan.x, navigation.pan.y],
          (navigation.rotationDeg * Math.PI) / 180,
          annotations,
          activeDimension,
          hoveredDimension,
          dimensionHitsRef.current,
          magnetPolarityView,
          phaseDrive,
          showToothPoles,
          previewRpm,
          plainWinding,
          shownOverlays,
          turnDots,
          editingDimension,
          operatingVisual,
        );
      } else if (mode === 'mesh' && mesh) {
        const viewRotationRad = (navigation.rotationDeg * Math.PI) / 180;
        const pan: [number, number] = [navigation.pan.x, navigation.pan.y];
        // A full-rotor bitmap is intentionally bounded in size. At inspection
        // zoom, draw the visible triangles directly so their edges stay sharp.
        const detailZoom = navigation.scale > 8;
        const coilPhases = geometry && !plainWinding ? meshCoilPhases(mesh, geometry) : null;
        if (meshOverlay && geometry) drawMeshOverlayGeometry(context, rect.width, rect.height);
        // A sector mesh is the solved sector at the meshed angle plus its copies. Stopped
        // away from that angle, the bright sector is the one the solver cuts there, at the
        // tooth and pole gap nearest each other. While the rotor turns, or without the
        // backend's table of cuts, the whole motor is drawn bright.
        const sectorRepeats = Number((mesh.mesh_info.sector as { repeats?: number } | undefined)?.repeats ?? 0);
        const turnedSector = rotorAngleDeg !== 0 && sectorRepeats > 1 && solvedSectorTriangleCount(mesh) < mesh.triangles.length;
        const sectorInfo = mesh.mesh_info.sector as { mid_gap_radius_mm?: number } | undefined;
        const midGapMm = Number(sectorInfo?.mid_gap_radius_mm ?? 0);
        const tableCut = turnedSector && !rotorTurning && midGapMm > 0 ? sectorCutAt(mesh.sector_cuts, rotorAngleDeg) : null;
        const shownCut = tableCut ? sectorCutAnglesDeg(tableCut, rotorAngleDeg) : null;
        const sectorShading: 'mesh' | 'bright' = turnedSector && !shownCut ? 'bright' : 'mesh';
        const sectorSpanDeg = sectorRepeats > 1 ? 360 / sectorRepeats : 360;
        let sectorMap: ((point: [number, number]) => [number, number]) | null = null;
        // The part solved at this angle (or the copies outside it), in the stator's frame.
        const sectorClip = (solved: boolean) => {
          sectorMap ??= fitTransform(mesh.nodes_mm, rect.width, rect.height, navigation.scale, pan, undefined, viewRotationRad).map;
          return meshRingSectorsPath(sectorMap, sectorRings(
            shownCut ?? { statorDeg: 0, rotorDeg: 0 },
            sectorSpanDeg,
            midGapMm,
            2 * meshOuterRadiusMm(mesh) + 1,
            mesh.mesh_info.rotor_layout === 'outer',
            solved,
          ));
        };
        const meshPass = (
          target: CanvasRenderingContext2D,
          angleDeg: number,
          hits: MeshTriangleHit[],
          part: 'all' | 'fixed' | 'rotor',
          shading: 'mesh' | 'bright' | 'dim' = sectorShading,
          cull = detailZoom && part === 'all',
        ) => drawMesh(
          target,
          mesh,
          rect.width,
          rect.height,
          angleDeg,
          navigation.scale,
          pan,
          viewRotationRad,
          meshDisplayMode,
          showMeshEdges,
          meshQualities,
          meshQualityThreshold,
          focusedMeshElementIndex,
          hits,
          meshEdgeColor,
          { part, fill: !meshOverlay, coilPhases, cull: cull ? [0, 0, rect.width, rect.height] : undefined, shading },
        );
        let frame: MeshDrawFrame | null;
        if (rotorAngleDeg === 0 || detailZoom) {
          meshLayersRef.current = null;
          if (shownCut) {
            // Every element is drawn turned here: bright inside the part solved at this
            // angle, dimmed outside it.
            context.save();
            context.clip(sectorClip(true));
            frame = meshPass(context, rotorAngleDeg, meshHitsRef.current, 'all', 'bright');
            context.restore();
            context.save();
            context.clip(sectorClip(false));
            meshPass(context, rotorAngleDeg, [], 'all', 'dim');
            context.restore();
          } else {
            frame = meshPass(context, rotorAngleDeg, meshHitsRef.current, 'all');
          }
        } else {
          // A turning rotor: the still part and the rotor are each drawn once, and the
          // rotor's picture is turned for every frame, which is what keeps it smooth. A
          // turned sector mesh also keeps both parts dimmed; each frame shows the bright
          // pictures inside the sector solved at that angle and the dimmed ones outside,
          // so its steps round the motor cost no redrawing.
          const key = [
            mesh, canvas.width, canvas.height, navigation.scale, pan[0], pan[1], viewRotationRad, meshDisplayMode,
            showMeshEdges, meshQualities, meshQualityThreshold, focusedMeshElementIndex, meshEdgeColor, meshOverlay, coilPhases,
            sectorShading, Boolean(shownCut),
          ];
          let layers = meshLayersRef.current;
          if (!layers || layers.key.length !== key.length || layers.key.some((value, index) => value !== key[index])) {
            const fixedHits: MeshTriangleHit[] = [];
            const rotorHits: MeshTriangleHit[] = [];
            const fixedLayer = (shading: 'mesh' | 'bright' | 'dim', hits: MeshTriangleHit[]) => {
              const layer = document.createElement('canvas');
              layer.width = canvas.width;
              layer.height = canvas.height;
              const layerContext = layer.getContext('2d');
              layerContext?.setTransform(ratio, 0, 0, ratio, 0, 0);
              return { layer, drawn: layerContext ? meshPass(layerContext, 0, hits, 'fixed', shading) : null };
            };
            const { layer: fixed, drawn: fixedFrame } = fixedLayer(shownCut ? 'bright' : sectorShading, fixedHits);
            const fixedDim = shownCut ? fixedLayer('dim', []).layer : null;
            const { map, scale } = fitTransform(mesh.nodes_mm, rect.width, rect.height, navigation.scale, pan, undefined, viewRotationRad);
            const origin = map([0, 0]);
            // Centre the entire rotor in its own surface. Viewport-sized layers
            // discard off-screen elements before rotation can bring them back.
            const rotorSize = Math.max(1, 2 * (meshRotorRadiusMm(mesh) * scale + ROTOR_CACHE_PADDING_PX));
            const rotorLayer = (shading: 'mesh' | 'bright' | 'dim', hits: MeshTriangleHit[]) => {
              const layer = document.createElement('canvas');
              layer.width = layer.height = Math.min(MAX_ROTOR_CACHE_SIDE_PX, Math.ceil(rotorSize * ratio));
              const layerContext = layer.getContext('2d');
              const rotorRatio = layer.width / rotorSize;
              layerContext?.setTransform(
                rotorRatio, 0, 0, rotorRatio,
                (rotorSize / 2 - origin[0]) * rotorRatio,
                (rotorSize / 2 - origin[1]) * rotorRatio,
              );
              return { layer, drawn: layerContext ? meshPass(layerContext, 0, hits, 'rotor', shading) : null };
            };
            const { layer: rotor, drawn: rotorFrame } = rotorLayer(shownCut ? 'bright' : sectorShading, rotorHits);
            const rotorDim = shownCut ? rotorLayer('dim', []).layer : null;
            layers = {
              key, fixed, rotor, fixedDim, rotorDim, rotorSize, frame: fixedFrame ?? rotorFrame, hits: [...fixedHits, ...rotorHits],
            };
            meshLayersRef.current = layers;
          }
          frame = layers.frame;
          meshHitsRef.current = layers.hits;
          const { fixed, rotor, fixedDim, rotorDim, rotorSize } = layers;
          // The parts are clipped on screen, before the rotor's picture is turned, so the
          // clip is in the stator's frame with the rotor's cut where the rotor has turned it.
          const solvedClip = shownCut && fixedDim && rotorDim ? sectorClip(true) : null;
          const copiesClip = solvedClip ? sectorClip(false) : null;
          const pieces: Array<[HTMLCanvasElement, HTMLCanvasElement | null]> = [[fixed, fixedDim], [rotor, rotorDim]];
          pieces.forEach(([bright, dim], index) => {
            const isRotor = index === 1;
            if (isRotor && !frame) return;
            const draw = (picture: HTMLCanvasElement, clip: Path2D | null) => {
              context.save();
              if (clip) context.clip(clip);
              if (isRotor && frame) {
                context.translate(frame.origin[0], frame.origin[1]);
                context.rotate((rotorAngleDeg * Math.PI) / 180);
                context.drawImage(picture, -rotorSize / 2, -rotorSize / 2, rotorSize, rotorSize);
              } else {
                context.drawImage(picture, 0, 0, rect.width, rect.height);
              }
              context.restore();
            };
            if (solvedClip && copiesClip && dim) {
              draw(bright, solvedClip);
              draw(dim, copiesClip);
            } else {
              draw(bright, null);
            }
          });
          if (frame) meshHitRotationRef.current = { origin: frame.origin, angleDeg: rotorAngleDeg };
        }
        // The geometry drawn under an overlay has already marked the rotor's place.
        if (frame && !(meshOverlay && geometry)) drawRotorZeroMark(context, frame.origin, frame.radiusPx, rotorAngleDeg, viewRotationRad);
        drawnScale = frame?.scale ?? null;
      }
      // Read the scale from the same fit that draws the motor. ResizeObserver,
      // construction outlines, phase framing and zoom all reach this path.
      // Rotation and hovering keep the same scale and need no React update.
      if (drawnScale !== scaleRef.current) {
        scaleRef.current = drawnScale;
        setPixelsPerMm(drawnScale);
      }
    };

    const observer = new ResizeObserver(render);
    observer.observe(canvas);
    render();
    return () => observer.disconnect();
  }, [
    activeDimension,
    editingDimension,
    annotations,
    geometry,
    highlightComponentKind,
    hoveredDimension,
    hoveredComponent,
    layer,
    mesh,
    meshDisplayMode,
    meshQualities,
    meshQualityThreshold,
    magnetPolarityView,
    mode,
    phaseDrive,
    plainWinding,
    shownOverlays,
    meshOverlays,
    showToothPoles,
    previewRpm,
    navigation.pan.x,
    navigation.pan.y,
    navigation.scale,
    navigation.rotationDeg,
    rotorAngleDeg,
    rotorTurning,
    selectedComponent,
    showMeshEdges,
    meshEdgeColor,
    focusedMeshElementIndex,
    windingType,
    turnDots,
    operatingVisual,
  ]);

  const pointerPoint = (event: MouseEvent<HTMLCanvasElement>): [number, number] => {
    const rect = event.currentTarget.getBoundingClientRect();
    return [event.clientX - rect.left, event.clientY - rect.top];
  };

  const pointWithinMotor = (event: MouseEvent<HTMLCanvasElement>, point: [number, number]) => {
    const rect = event.currentTarget.getBoundingClientRect();
    return viewportFrameContains({ x: point[0], y: point[1] }, navigationFrame(rect.width, rect.height));
  };

  const componentAtPointer = (event: MouseEvent<HTMLCanvasElement>) => {
    const point = pointerPoint(event);
    if (!pointWithinMotor(event, point)) return null;
    for (let index = hitRegionsRef.current.length - 1; index >= 0; index -= 1) {
      const region = hitRegionsRef.current[index];
      if (region && pointInContours(point, region.loops ?? [region.points])) return region.selection;
    }
    return null;
  };

  const meshElementAtPointer = (event: MouseEvent<HTMLCanvasElement>) => {
    const point = pointerPoint(event);
    if (!pointWithinMotor(event, point)) return null;
    const rotation = meshHitRotationRef.current;
    // Unturn the pointer once; the cached rotor hit polygons stay at 0°.
    const rotorPoint = rotation ? rotatePoint(
      [point[0] - rotation.origin[0], point[1] - rotation.origin[1]], -rotation.angleDeg,
    ).map((value, axis) => value + rotation.origin[axis]) as [number, number] : point;
    const rotorElements = mesh ? meshRotorElements(mesh) : null;
    for (let index = meshHitsRef.current.length - 1; index >= 0; index -= 1) {
      const hit = meshHitsRef.current[index];
      if (!hit) continue;
      const turns = rotorElements ? rotorElements[hit.selection.index] === 1 : isRotorRegion(hit.selection.region);
      if (pointInPolygon(turns ? rotorPoint : point, hit.points)) return hit.selection;
    }
    return null;
  };

  /** Nearest dimension line within a finger's width, so 1mm spans stay clickable. */
  const dimensionAtPointer = (event: MouseEvent<HTMLCanvasElement>): DimensionId | null => {
    const [px, py] = pointerPoint(event);
    if (!pointWithinMotor(event, [px, py])) return null;
    const TOLERANCE = 7;
    let best: { id: DimensionId; distance: number } | null = null;
    for (const hit of dimensionHitsRef.current) {
      const [x0, y0] = hit.from;
      const [x1, y1] = hit.to;
      const dx = x1 - x0;
      const dy = y1 - y0;
      const lengthSq = dx * dx + dy * dy;
      // Distance to the segment, clamped to its ends rather than the infinite line.
      const t = lengthSq > 0
        ? Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / lengthSq))
        : 0;
      const distance = Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
      if (distance <= TOLERANCE && (!best || distance < best.distance)) {
        best = { id: hit.id, distance };
      }
    }
    return best?.id ?? null;
  };

  const scaleBar = pixelsPerMm === null ? null : viewportScaleBar(pixelsPerMm);
  const editingAnnotation = editingDimension ? annotations.find(({ id }) => id === editingDimension) : null;
  return (
    <div
      className={`public-viewport-navigation public-motor-navigation${navigation.panEnabled ? ' is-pannable' : ''}${navigation.isDragging ? ' is-dragging' : ''}`}
      ref={navigation.viewportRef}
      {...navigation.bind}
    >
      <canvas
        className="motor-canvas"
        ref={canvasRef}
        data-editing-dimension={editingDimension ?? undefined}
        aria-label={`${mode} motor view, ${layer} layer`}
        onPointerMove={(event) => {
          if (loupeShown) {
            const bounds = event.currentTarget.getBoundingClientRect();
            const x = event.clientX - bounds.left;
            const y = event.clientY - bounds.top;
            setLoupePoint({ x, y });
          }
          if (navigation.panEnabled) {
            setHoveredComponent(null);
            onMeshElementHover?.(null);
            return;
          }
          const component = componentAtPointer(event);
          const meshElement = mode === 'mesh' ? meshElementAtPointer(event) : null;
          const overSomething = Boolean(dimensionAtPointer(event)) || Boolean(component) || Boolean(meshElement);
          setHoveredComponent((current) => current?.id === component?.id ? current : component);
          onMeshElementHover?.(meshElement);
          event.currentTarget.style.cursor = overSomething ? 'pointer' : 'default';
        }}
        onPointerLeave={(event) => {
          setHoveredComponent(null);
          onMeshElementHover?.(null);
          if (!navigation.panEnabled) event.currentTarget.style.cursor = 'default';
        }}
        onClick={(event) => {
          if (navigation.didDragRef.current) {
            navigation.didDragRef.current = false;
            return;
          }
          // A dimension line wins over the region under it: the line is a thin
          // target drawn on top of a large one, so whoever hits it meant it.
          const dimension = dimensionAtPointer(event);
          if (dimension) {
            onDimensionSelect?.(activeDimension === dimension ? null : dimension);
            return;
          }
          if (mode === 'mesh') {
            onMeshElementSelect?.(meshElementAtPointer(event));
            return;
          }
          if (activeDimension) onDimensionSelect?.(null);
          onComponentSelect?.(componentAtPointer(event));
        }}
      />
      {editingAnnotation && <output className="public-visually-hidden" role="status" aria-label="Active geometry dimension">
        {editingAnnotation.label} {editingAnnotation.value}{!editingAnnotation.shapes.length && editingAnnotation.note ? ` · ${editingAnnotation.note}` : ''}
      </output>}
      {scaleBar && <div className="public-viewport-scale" role="img" aria-label={`View scale: ${scaleBar.mm} millimetres`}
        data-mm={scaleBar.mm} data-pixels-per-mm={pixelsPerMm}>
        <div className="public-viewport-scale-label"><span>0</span><span>{scaleBar.mm} mm</span></div>
        <svg width={scaleBar.pixels + 2} height="11" aria-hidden="true">
          <path d={`M 1 1 V 8 H ${scaleBar.pixels + 1} V 1 M ${scaleBar.pixels / 2 + 1} 4 V 8`} />
        </svg>
        <small>{navigation.scale === 1 ? 'Auto-fit' : 'View scale'}</small>
      </div>}
      {loupeShown && (
        <ViewportMagnifier slot={magnifierSlot} canvasRef={loupeCanvasRef} hasPoint={loupeAtPointer || restingMotor !== null} caption={loupeAtPointer ? null : MAGNIFIER_REST_CAPTION} magnification={MESH_LOUPE_MAGNIFICATION} label="Mesh magnifier" />
      )}
      {(() => {
        const zoomControls = (
          <ViewportNavigationControls
            scale={navigation.scale}
            onZoomIn={navigation.zoomIn}
            onZoomOut={navigation.zoomOut}
            onReset={navigation.reset}
            onSector={navigation.sector}
            onSectorStep={navigation.sectorStep}
            onSectorGoTo={navigation.sectorGoTo}
            sectorActive={navigation.sectorActive}
            sectorAngleDeg={navigation.sectorAngleDeg}
            sectorSpanDeg={navigation.sectorSpanDeg}
          />
        );
        return navigationSlot ? createPortal(zoomControls, navigationSlot) : zoomControls;
      })()}
    </div>
  );
}
