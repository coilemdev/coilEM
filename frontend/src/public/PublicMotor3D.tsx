import { ringShape, slotStatorShapes, surfaceRotorShapes, windingWindow } from './ringShape';
import { ReferenceMotor3D } from './ReferenceMotor3D';
import { buildCadCallouts, updateCadCallouts, type CadCalloutNode, type CadCalloutSpec } from './cadCallouts3D';
import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

import { buildConcentratedCoil, buildDistributedCoil, buildWindingHarness } from './coil3d';
import { deriveStatorSectionWidths } from './dimensionAnnotations';
import { publicFlatIpmMagnetCenterRadiusMm } from './flatIpmBurialHealth';
import { magnetPoleCoverage } from './magnetCoverage';
import type { GeometryPreview, MotorConfig, PublicMotorComponentSelection, PublicWindingCoil } from './model';
import type { MotorOperatingVisual } from './MotorCanvas';
import { PUBLIC_MOTOR_COLORS, PUBLIC_PHASE_COLORS, renderTargetColor } from './motorPalette';
import { STRIP_END, phaseCurrents, phaseDriveFrame, phaseStrips, rotorElectricalDeg, slotCurrents, toothPoles, type PhaseDrive, type WindingSide } from './phaseDrive';
import { drawPhaseDriveWired } from './phaseDrivePanel';
import { publishedReference } from './publishedReferences';
import { insulatedDiameterMm } from './windingBuild';
import { readWindingResistance } from './windingResistance';
import { isJointMotor, shoeShoulderFraction, stator3dRadii } from './stator3dRadii';
import { concentratedUsesToothCoils, toothCoilAssignments } from './toothCoils';

interface PublicMotor3DProps {
  config: MotorConfig;
  designName?: string | null;
  geometry?: GeometryPreview | null;
  resetSignal: number;
  rotorAngleDeg: number;
  explodedAmount: number;
  introProgress?: number | null;
  onInteraction?: () => void;
  onComponentSelect?: (component: PublicMotorComponentSelection | null) => void;
  /** Draw every coil in one plain copper instead of its phase colour, as the 2D view does. */
  plainWinding?: boolean;
  /** Tint each stator tooth by its N / S pole as the rotor turns. */
  showToothPoles?: boolean;
  /** Shade each phase's coils by the current it carries as the rotor turns. */
  showPhases?: boolean;
  /** Number chips over the slots, teeth and coil sides. */
  overlays?: Motor3DOverlays;
  /** The preview speed, which sets the frequency the Phases waveforms show. */
  previewRpm?: number;
  /**
   * The part toggles and the peel slider go in the viewport dock instead of over
   * the motor: they are drawn into `dockSlot` once the dock has made it.
   */
  controlsInDock?: boolean;
  dockSlot?: HTMLElement | null;
  /** Optional operating-point visual cues (glowing copper/iron heat, 3D torque ring & stall shaft clamp). */
  operatingVisual?: MotorOperatingVisual | null;
}

export interface Motor3DOverlays { slots: boolean; teeth: boolean; windings: boolean }
const NO_3D_OVERLAYS: Motor3DOverlays = { slots: false, teeth: false, windings: false };

/**
 * Parts the viewer can hide. Hiding one or more is how you look inside the
 * machine without exploding it. Each id maps to one or more scene groups below —
 * `stator` covers the yoke and its teeth, `windings` takes the rear links with
 * it, since neither reads on its own.
 */
type HideablePartId = 'stator' | 'windings' | 'rotor' | 'rotorBell' | 'magnets' | 'airgap' | 'endcaps' | 'bearings' | 'shaft';

const HIDEABLE_PARTS: Array<{ id: HideablePartId; label: string }> = [
  { id: 'endcaps', label: 'End caps' },
  { id: 'rotorBell', label: 'Rotor bell' },
  { id: 'stator', label: 'Stator' },
  { id: 'windings', label: 'Windings' },
  { id: 'airgap', label: 'Air gap' },
  { id: 'magnets', label: 'Magnets' },
  { id: 'rotor', label: 'Rotor' },
  { id: 'bearings', label: 'Bearings' },
  { id: 'shaft', label: 'Shaft' },
];

/**
 * The end caps are off on first view. They are the outermost part, so with them
 * on the opening shot of a new design is two grey discs and a housing — the
 * windings, magnets and rotor that the design actually is stay buried.
 */
const DEFAULT_HIDDEN_PARTS: readonly HideablePartId[] = ['endcaps'];
/**
 * A robot-joint motor opens as the landing page draws it: the open face, with the
 * windings, magnets and bolted stator hub in view. Its housing, cover, shaft and
 * bearings are the joint's own parts, so they are there to add. So is the air gap's
 * tinted film, which would cover the magnets and coil ends.
 */
const JOINT_HIDDEN_PARTS: readonly HideablePartId[] = ['endcaps', 'rotorBell', 'shaft', 'bearings', 'airgap'];

/** A hidden part must not be clickable through, so picks skip it. */
function isVisibleThrough(object: THREE.Object3D): boolean {
  let current: THREE.Object3D | null = object;
  while (current) {
    if (!current.visible) return false;
    current = current.parent;
  }
  return true;
}

function componentSelectionForObject(object: THREE.Object3D): { object: THREE.Object3D; selection: PublicMotorComponentSelection } | null {
  let current: THREE.Object3D | null = object;
  while (current) {
    const selection = current.userData.publicMotorSelection as PublicMotorComponentSelection | undefined;
    if (selection) return { object: current, selection };
    current = current.parent;
  }
  return null;
}

function sectorShape(innerRadius: number, outerRadius: number, halfSpanRad: number): THREE.Shape {
  const shape = new THREE.Shape();
  shape.absarc(0, 0, outerRadius, -halfSpanRad, halfSpanRad, false);
  shape.absarc(0, 0, innerRadius, halfSpanRad, -halfSpanRad, true);
  shape.closePath();
  return shape;
}

function polarPoint(radius: number, angleRad: number): THREE.Vector2 {
  return new THREE.Vector2(
    Math.cos(angleRad) * radius,
    Math.sin(angleRad) * radius,
  );
}

/** The historical four-corner tooth used when no bore shoe is configured. */
function taperedToothShape(
  boreRadius: number,
  yokeInnerRadius: number,
  boreHalfAngleRad: number,
  yokeHalfAngleRad: number,
): THREE.Shape {
  const shape = new THREE.Shape();
  shape.moveTo(...polarPoint(boreRadius, -boreHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(yokeInnerRadius, -yokeHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(yokeInnerRadius, yokeHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(boreRadius, boreHalfAngleRad).toArray());
  shape.closePath();
  return shape;
}

/**
 * Semi-closed stator tooth matching backend.geometry_ir._shoed_annular_loop.
 *
 * The bore tip is wider than the underlying tooth body. It runs radially for
 * the configured shoe height, steps inward at the shoulder, then tapers to the
 * yoke-side body. Keeping the same eight-boundary profile as the solver makes
 * 2D and 3D tell the same geometry story instead of showing a plain trapezoid
 * after a user enables a tooth shoe.
 */
function shoedToothShape(
  boreRadius: number,
  shoulderRadius: number,
  yokeInnerRadius: number,
  tipHalfAngleRad: number,
  shoulderHalfAngleRad: number,
  yokeHalfAngleRad: number,
): THREE.Shape {
  const shape = new THREE.Shape();
  const boreStart = polarPoint(boreRadius, -tipHalfAngleRad);
  shape.moveTo(boreStart.x, boreStart.y);
  shape.absarc(0, 0, boreRadius, -tipHalfAngleRad, tipHalfAngleRad, false);
  shape.lineTo(...polarPoint(shoulderRadius, tipHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(shoulderRadius, shoulderHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(yokeInnerRadius, yokeHalfAngleRad).toArray());
  shape.absarc(0, 0, yokeInnerRadius, yokeHalfAngleRad, -yokeHalfAngleRad, true);
  shape.lineTo(...polarPoint(shoulderRadius, -shoulderHalfAngleRad).toArray());
  shape.lineTo(...polarPoint(shoulderRadius, -tipHalfAngleRad).toArray());
  shape.closePath();
  return shape;
}

const HAND_WOUND_STRANDS = 42;

/** Bare-metal colours of the 3D steel parts, shared with the landing page motor. */
const STEEL_3D = { stator: 0x6d7682, tooth: 0x78818e, rotor: 0x8c939d } as const;

function mutedMagnetColor(hex: string): THREE.Color {
  return new THREE.Color(renderTargetColor(hex)).lerp(new THREE.Color(0x8d939c), 0.22);
}

function enamelledCopperMaterial(phaseColor: number, transparent = false): THREE.MeshPhysicalMaterial {
  return new THREE.MeshPhysicalMaterial({
    // The copper tint is kept so the bundles read as enamelled wire rather than
    // painted plastic, but pulled back from 0.18: at that weight it dragged the
    // green and violet phases toward the amber one, so the three phases were
    // harder to tell apart here than in 2D.
    color: new THREE.Color(phaseColor).lerp(new THREE.Color(0xc9722e), 0.1),
    // Enamelled magnet wire: metal under a glossy coat. The studio rig is dimmer
    // than the warm one this was first tuned for, so the coat can be stronger
    // without whitening the bundles.
    metalness: 0.6,
    roughness: 0.34,
    clearcoat: 0.55,
    clearcoatRoughness: 0.24,
    transparent,
  });
}

/** Slot-pack copper drawn flat, matching the 2D canvas's per-phase slot fills. */
function phaseMaterial(hex: string): THREE.MeshPhysicalMaterial {
  return new THREE.MeshPhysicalMaterial({
    color: renderTargetColor(hex),
    metalness: 0.08,
    roughness: 0.34,
    clearcoat: 0.2,
    clearcoatRoughness: 0.36,
  });
}

/**
 * `bevel` breaks the two end-face edges so they catch a highlight, as a
 * machined or stamped part does. The outline and overall length are unchanged.
 */
function extrude(shape: THREE.Shape, depth: number, bevel = 0): THREE.ExtrudeGeometry {
  const edge = Math.min(bevel, depth * 0.2);
  const geometry = new THREE.ExtrudeGeometry(shape, edge > 0
    ? {
      depth: depth - edge * 2,
      bevelEnabled: true,
      bevelThickness: edge,
      bevelSize: edge,
      bevelOffset: -edge,
      bevelSegments: 2,
      curveSegments: 64,
    }
    : { depth, bevelEnabled: false, curveSegments: 64 });
  geometry.translate(0, 0, -depth / 2 + edge);
  return geometry;
}

/**
 * Flat washer about z = 0 — the housing parts are all stacked annuli. An extrusion
 * shades each step round the circle as its own flat strip, which shows as banding
 * on metal, so the sides take the true round normal instead.
 */
function annulusGeometry(innerRadius: number, outerRadius: number, depth: number, bevel = 0): THREE.ExtrudeGeometry {
  const geometry = extrude(ringShape(outerRadius, innerRadius), depth, bevel);
  const positions = geometry.getAttribute('position');
  const normals = geometry.getAttribute('normal');
  for (let index = 0; index < positions.count; index += 1) {
    const x = positions.getX(index);
    const y = positions.getY(index);
    const radius = Math.hypot(x, y);
    const radial = Math.hypot(normals.getX(index), normals.getY(index));
    if (radius < 1e-9 || radial < 1e-6) continue;
    const outward = normals.getX(index) * x + normals.getY(index) * y < 0 ? -radial : radial;
    normals.setXY(index, (x / radius) * outward, (y / radius) * outward);
  }
  return geometry;
}

/**
 * A part turned on a lathe about the z axis, from its closed [radius, z] outline.
 * The outline runs up the outside, inwards over the top and back down the bore.
 * Its corners stay sharp; the surface is smooth round the axis.
 */
function turnedGeometry(outline: Array<[number, number]>, segments = 144): THREE.LatheGeometry {
  const corners = [...outline, outline[0]].map(([radius, z]) => new THREE.Vector2(radius, z));
  // Each corner is given twice, so the two faces meeting there keep their own normals.
  const points = corners.flatMap((corner, index) => (index === 0 || index === corners.length - 1 ? [corner] : [corner, corner.clone()]));
  const geometry = new THREE.LatheGeometry(points, segments);
  geometry.rotateX(Math.PI / 2);
  return geometry;
}

/**
 * Rotation cue for the rotor end faces. The core is a surface of revolution,
 * so a plain finish renders identically at every angle and the spinning rotor
 * reads as standing still — the same problem the bearing's race mark solves
 * at the drive end. A square grid scribed into a canvas texture gives each end face a
 * visible angular position while staying the same steel colour as the rest of
 * the core. The fine Cartesian pattern reads as a subtle inspection/scribe grid
 * instead of the heavy radial spokes of a polar plot. It goes on the caps only:
 * the cylindrical side keeps its plain laminated finish, which for IPM has to
 * stay translucent so the buried magnets read through.
 */
function makeRotorFaceTexture(): THREE.CanvasTexture {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const context = canvas.getContext('2d');
  if (context) {
    const base = new THREE.Color(STEEL_3D.rotor);
    context.fillStyle = `#${base.getHexString()}`;
    context.fillRect(0, 0, size, size);

    const center = size / 2;
    const gridStep = 24;
    // Scribed a shade darker than the steel, so it stays a faint cue.
    const grid = base.clone().lerp(new THREE.Color(0x2b323c), 0.3);
    context.strokeStyle = `#${grid.getHexString()}`;
    context.lineWidth = 1.15;

    // Anchor the grid on the rotor axis so opposite faces and topology changes
    // keep the same calm, symmetric square pattern.
    for (let offset = 0; offset <= center; offset += gridStep) {
      const positions = offset === 0
        ? [center + 0.5]
        : [center - offset + 0.5, center + offset + 0.5];
      positions.forEach((position) => {
        context.beginPath();
        context.moveTo(position, 0);
        context.lineTo(position, size);
        context.stroke();
        context.beginPath();
        context.moveTo(0, position);
        context.lineTo(size, position);
        context.stroke();
      });
    }
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  return texture;
}

interface VShapeMagnetPlacement3D {
  centerX: number;
  centerY: number;
  axisAngleRad: number;
  effectiveLengthMm: number;
  side: 'left' | 'right';
}

/**
 * Match the backend's V-shape construction: two slabs start on opposite sides
 * of the inner web and open toward the rotor OD. The fit calculation keeps the
 * far corners below the outer bridge, so the 3D representation uses the same
 * valid dimensions as the 2D preview instead of drawing oversized generic
 * boxes through the rotor surface.
 */
function vShapeMagnetPlacement(
  config: MotorConfig,
  poleAngleRad: number,
  sideSign: 1 | -1,
): VShapeMagnetPlacement3D {
  const rotorOuterRadius = config.rotor.OD_mm / 2;
  const magnetLength = config.rotor.magnet_width_mm;
  const magnetThickness = config.rotor.magnet_thickness_mm;
  const pocketClearance = config.rotor.pocket_clearance_mm || 0;
  const innerWeb = config.rotor.inner_web_thickness_mm || 0;
  const outerBridge = config.rotor.outer_bridge_thickness_mm || 0;
  const halfAngle = config.rotor.v_angle_deg * Math.PI / 360;
  const apexRadius = rotorOuterRadius - (config.rotor.v_depth_mm || 0);
  const radialX = Math.cos(poleAngleRad);
  const radialY = Math.sin(poleAngleRad);
  const tangentialX = -radialY;
  const tangentialY = radialX;
  const axisX = Math.cos(halfAngle) * radialX + sideSign * Math.sin(halfAngle) * tangentialX;
  const axisY = Math.cos(halfAngle) * radialY + sideSign * Math.sin(halfAngle) * tangentialY;
  const normalX = Math.sin(halfAngle) * radialX - sideSign * Math.cos(halfAngle) * tangentialX;
  const normalY = Math.sin(halfAngle) * radialY - sideSign * Math.cos(halfAngle) * tangentialY;
  const innerCenterX = apexRadius * radialX + sideSign * (innerWeb / 2) * tangentialX;
  const innerCenterY = apexRadius * radialY + sideSign * (innerWeb / 2) * tangentialY;

  const fitRadius = rotorOuterRadius - outerBridge;
  let effectiveLength = magnetLength;
  if (fitRadius > 0) {
    const pocketHalfThickness = magnetThickness / 2 + pocketClearance;
    let maximumLength = magnetLength;
    for (const cornerSign of [1, -1] as const) {
      const cornerBaseX = innerCenterX
        + pocketClearance * axisX
        + cornerSign * pocketHalfThickness * normalX;
      const cornerBaseY = innerCenterY
        + pocketClearance * axisY
        + cornerSign * pocketHalfThickness * normalY;
      const alongAxis = cornerBaseX * axisX + cornerBaseY * axisY;
      const discriminant = alongAxis * alongAxis
        - (cornerBaseX * cornerBaseX + cornerBaseY * cornerBaseY)
        + fitRadius * fitRadius;
      const root = discriminant > 0 ? -alongAxis + Math.sqrt(discriminant) : 0;
      maximumLength = Math.min(maximumLength, root);
    }
    if (maximumLength < magnetLength - 1e-9) {
      effectiveLength = Math.max(maximumLength, 0.5);
    }
  }

  return {
    centerX: innerCenterX + (effectiveLength / 2) * axisX,
    centerY: innerCenterY + (effectiveLength / 2) * axisY,
    axisAngleRad: Math.atan2(axisY, axisX),
    effectiveLengthMm: effectiveLength,
    side: sideSign > 0 ? 'left' : 'right',
  };
}

/**
 * The IPM drive-end cap stays translucent in the assembled preview. SPM caps
 * are fitted, opaque cups; the parts toggle exposes the windings inside them.
 */
const ENDCAP_ASSEMBLED_OPACITY = 0.42;

interface HousingBuild {
  group: THREE.Group;
  geometries: THREE.BufferGeometry[];
}

interface BearingAnimationRig extends HousingBuild {
  innerRace: THREE.Group;
  cage: THREE.Group;
  ballSpinners: THREE.Group[];
  cageRatio: number;
  ballRollRatio: number;
}

/**
 * Deep-groove ball bearing: two races, a cage, and the ball set between them.
 * Proportions follow a 6900-series section — roughly a third of the radial
 * build per race with the balls filling the middle — rather than any solved
 * dimension. Built about z = 0 and positioned by the caller.
 */
function buildBearing(
  dims: { boreRadius: number; outerRadius: number; width: number },
  materials: {
    race: THREE.Material;
    ball: THREE.Material;
    cage: THREE.Material;
    motionMark: THREE.Material;
    seal: THREE.Material;
    sealLip: THREE.Material;
  },
): BearingAnimationRig {
  const group = new THREE.Group();
  const innerRace = new THREE.Group();
  const outerRace = new THREE.Group();
  const cage = new THREE.Group();
  innerRace.name = 'bearing-inner-race';
  outerRace.name = 'bearing-outer-race-fixed';
  cage.name = 'bearing-cage';
  group.add(innerRace, outerRace, cage);

  const build = dims.outerRadius - dims.boreRadius;
  const innerRaceOuter = dims.boreRadius + build * 0.34;
  const outerRaceInner = dims.boreRadius + build * 0.76;
  const ballPitch = (innerRaceOuter + outerRaceInner) / 2;
  // The balls and cage stay inside the seals. A short, wide bearing (a thin
  // outrunner stack) would otherwise have balls taller than the bearing is
  // wide, poking out through both seal faces.
  const ballRadius = Math.max(0.2, Math.min((outerRaceInner - innerRaceOuter) * 0.62, dims.width * 0.36));

  const raceBevel = dims.width * 0.07;
  const innerRaceGeometry = annulusGeometry(dims.boreRadius, innerRaceOuter, dims.width, raceBevel);
  const outerRaceGeometry = annulusGeometry(outerRaceInner, dims.outerRadius, dims.width, raceBevel);
  // Sealed (2RS-style), as fitted to most motors: a rubber seal just inside
  // each face hides the balls and cage. The seals belong to the outer race,
  // which stays put in its seat; only the inner race turns with the shaft.
  const sealRecess = dims.width * 0.07;
  const sealGap = build * 0.025;
  const sealGeometry = annulusGeometry(innerRaceOuter + sealGap, outerRaceInner - sealGap, dims.width - sealRecess * 2);
  const sealLipGeometry = annulusGeometry(innerRaceOuter, innerRaceOuter + sealGap + build * 0.07, dims.width - sealRecess * 3.2);
  const cageGeometry = annulusGeometry(
    ballPitch - ballRadius * 0.42,
    ballPitch + ballRadius * 0.42,
    dims.width * 0.42,
  );
  // One ball geometry shared across the set — they differ only by position.
  const ballGeometry = new THREE.SphereGeometry(ballRadius, 20, 14);
  const raceMotionMarkGeometry = new THREE.BoxGeometry(
    build * 0.2,
    build * 0.07,
    dims.width * 0.035,
  );
  const cageMotionMarkGeometry = new THREE.BoxGeometry(
    ballRadius * 0.7,
    ballRadius * 0.16,
    dims.width * 0.035,
  );
  const ballMotionMarkGeometry = new THREE.SphereGeometry(ballRadius * 0.12, 10, 7);

  innerRace.add(new THREE.Mesh(innerRaceGeometry, materials.race));
  outerRace.add(
    new THREE.Mesh(outerRaceGeometry, materials.race),
    new THREE.Mesh(sealGeometry, materials.seal),
    new THREE.Mesh(sealLipGeometry, materials.sealLip),
  );
  cage.add(new THREE.Mesh(cageGeometry, materials.cage));

  const raceMotionMark = new THREE.Mesh(raceMotionMarkGeometry, materials.motionMark);
  raceMotionMark.position.set(
    (dims.boreRadius + innerRaceOuter) / 2,
    0,
    dims.width * 0.51,
  );
  innerRace.add(raceMotionMark);
  const cageMotionMark = new THREE.Mesh(cageMotionMarkGeometry, materials.motionMark);
  cageMotionMark.position.set(ballPitch, 0, dims.width * 0.23);
  cage.add(cageMotionMark);

  const ballCount = 9;
  const ballSpinners: THREE.Group[] = [];
  for (let index = 0; index < ballCount; index += 1) {
    const angle = (index / ballCount) * Math.PI * 2;
    const ballSpinner = new THREE.Group();
    ballSpinner.name = `bearing-ball-${index + 1}`;
    ballSpinner.position.set(ballPitch * Math.cos(angle), ballPitch * Math.sin(angle), 0);
    const ball = new THREE.Mesh(ballGeometry, materials.ball);
    const motionMark = new THREE.Mesh(ballMotionMarkGeometry, materials.motionMark);
    motionMark.position.set(ballRadius * 0.92, 0, 0);
    ballSpinner.add(ball, motionMark);
    cage.add(ballSpinner);
    ballSpinners.push(ballSpinner);
  }

  const ballToPitchRatio = ballRadius / ballPitch;
  const cageRatio = 0.5 * (1 - ballToPitchRatio);
  const ballRollRatio = 0.5 * ((1 / ballToPitchRatio) - ballToPitchRatio);

  return {
    group,
    geometries: [
      innerRaceGeometry,
      outerRaceGeometry,
      sealGeometry,
      sealLipGeometry,
      cageGeometry,
      ballGeometry,
      raceMotionMarkGeometry,
      cageMotionMarkGeometry,
      ballMotionMarkGeometry,
    ],
    innerRace,
    cage,
    ballSpinners,
    cageRatio,
    ballRollRatio,
  };
}

function syncBearingKinematics(bearings: readonly BearingAnimationRig[], shaftAngle: number) {
  bearings.forEach((bearing) => {
    bearing.innerRace.rotation.z = shaftAngle;
    bearing.cage.rotation.z = shaftAngle * bearing.cageRatio;
    bearing.ballSpinners.forEach((ballSpinner) => {
      ballSpinner.rotation.z = -shaftAngle * bearing.ballRollRatio;
    });
  });
}

/**
 * End cap / bell housing: a stepped casting — outer flange, a thinner web, and
 * a hub that reaches back inboard to hold the bearing's outer race, tied
 * together by radial ribs. Built about z = 0 and positioned by the caller.
 */
function buildEndCap(
  dims: { boreRadius: number; outerRadius: number; thickness: number; hubDepth: number },
  material: THREE.Material,
): HousingBuild {
  const group = new THREE.Group();
  const hubOuterRadius = Math.max(dims.boreRadius * 1.5, dims.boreRadius + dims.thickness * 0.7);
  const webOuterRadius = Math.max(hubOuterRadius + dims.thickness, dims.outerRadius * 0.82);

  const flangeGeometry = annulusGeometry(webOuterRadius * 0.98, dims.outerRadius, dims.thickness);
  group.add(new THREE.Mesh(flangeGeometry, material));

  const webGeometry = annulusGeometry(hubOuterRadius * 0.98, webOuterRadius, dims.thickness * 0.52);
  const web = new THREE.Mesh(webGeometry, material);
  web.position.z = dims.thickness * 0.24;
  group.add(web);

  // The hub runs inboard from the outer face so the bearing nests *inside* the
  // cap rather than hanging off the shaft beyond it.
  const hubLength = dims.thickness + dims.hubDepth;
  const hubGeometry = annulusGeometry(dims.boreRadius, hubOuterRadius, hubLength);
  const hub = new THREE.Mesh(hubGeometry, material);
  hub.position.z = (dims.thickness - hubLength) / 2 + dims.thickness / 2;
  group.add(hub);

  const ribCount = 6;
  const ribLength = Math.max(0.1, webOuterRadius - hubOuterRadius);
  const ribGeometry = new THREE.BoxGeometry(ribLength, dims.thickness * 0.34, dims.thickness * 0.5);
  for (let index = 0; index < ribCount; index += 1) {
    const angle = (index / ribCount) * Math.PI * 2 + Math.PI / ribCount;
    const rib = new THREE.Mesh(ribGeometry, material);
    rib.position.set(
      ((hubOuterRadius + webOuterRadius) / 2) * Math.cos(angle),
      ((hubOuterRadius + webOuterRadius) / 2) * Math.sin(angle),
      -dims.thickness * 0.02,
    );
    rib.rotation.z = angle;
    group.add(rib);
  }

  return { group, geometries: [flangeGeometry, webGeometry, hubGeometry, ribGeometry] };
}

/**
 * An outer rotor's end bell: the drive-end plate closing its can, clamped to the
 * shaft so the shaft turns with the rotor. Open between spokes, as on a drone
 * motor, so the windings stay in view. The spokes slope up from the rim to a
 * raised hub, leaving room over the end turns. Built with the rim's inner face
 * at z = 0 and positioned by the caller.
 */
function buildRotorBell(
  dims: { shaftRadius: number; rimInnerRadius: number; outerRadius: number; thickness: number; rise: number },
  material: THREE.Material,
): HousingBuild {
  const group = new THREE.Group();
  const hubOuterRadius = Math.max(dims.shaftRadius * 2.1, dims.shaftRadius + dims.thickness);

  const bevel = Math.min(dims.thickness * 0.12, (dims.outerRadius - dims.rimInnerRadius) * 0.12);
  const rimGeometry = annulusGeometry(dims.rimInnerRadius, dims.outerRadius, dims.thickness, bevel);
  const rim = new THREE.Mesh(rimGeometry, material);
  rim.position.z = dims.thickness / 2;
  group.add(rim);

  // The clamp hub stands proud of the plate on both faces, gripping the shaft.
  const hubGeometry = annulusGeometry(dims.shaftRadius, hubOuterRadius, dims.thickness * 1.8);
  const hub = new THREE.Mesh(hubGeometry, material);
  hub.position.z = dims.rise + dims.thickness / 2;
  group.add(hub);

  const spokeCount = 5;
  const spokeWidth = Math.max(dims.thickness, ((2 * Math.PI * dims.rimInnerRadius) / spokeCount) * 0.2);
  const spokeRoot = hubOuterRadius * 0.85;
  const spokeTip = dims.rimInnerRadius + dims.thickness * 0.4;
  const spokeShape = new THREE.Shape();
  spokeShape.moveTo(spokeRoot, -spokeWidth * 0.32);
  spokeShape.lineTo(spokeTip, -spokeWidth / 2);
  spokeShape.lineTo(spokeTip, spokeWidth / 2);
  spokeShape.lineTo(spokeRoot, spokeWidth * 0.32);
  spokeShape.closePath();
  const spokeGeometry = extrude(spokeShape, dims.thickness, bevel);
  spokeGeometry.translate(0, 0, dims.thickness / 2);
  // Lift the inner end without rotating a thick box into the hub or rim.
  const positions = spokeGeometry.getAttribute('position');
  for (let index = 0; index < positions.count; index += 1) {
    const lift = THREE.MathUtils.clamp(
      (dims.rimInnerRadius - positions.getX(index)) / (dims.rimInnerRadius - hubOuterRadius), 0, 1,
    ) * dims.rise;
    positions.setZ(index, positions.getZ(index) + lift);
  }
  spokeGeometry.computeVertexNormals();
  for (let index = 0; index < spokeCount; index += 1) {
    const angle = (index / spokeCount) * Math.PI * 2;
    const spoke = new THREE.Mesh(spokeGeometry, material);
    spoke.rotation.z = angle;
    group.add(spoke);
  }

  return { group, geometries: [rimGeometry, hubGeometry, spokeGeometry] };
}

/**
 * Copies of one small part in a ring about the z axis, each turned to face
 * outwards, as a single geometry so a bolt circle draws in one go. Takes over `part`.
 */
function ringOf(part: THREE.BufferGeometry, angles: number[], radius: number, z: number): THREE.BufferGeometry {
  const copies = angles.map((angle) => part.clone().translate(radius, 0, z).rotateZ(angle));
  const ring = mergeGeometries(copies, false);
  [part, ...copies].forEach((geometry) => geometry.dispose());
  return ring;
}

const evenAngles = (count: number, offset = 0) => Array.from({ length: count }, (_, index) => ((index + offset) / count) * Math.PI * 2);

/** Socket-head screws in a circle, heads up from `z`. */
function buildScrewCircle(
  dims: { count: number; radius: number; z: number; headRadius: number },
  materials: { screw: THREE.Material; socket: THREE.Material },
): { meshes: THREE.Mesh[]; geometries: THREE.BufferGeometry[] } {
  const { headRadius: head, z } = dims;
  const headDepth = head * 0.7;
  const edge = head * 0.14;
  const angles = evenAngles(dims.count, 0.5);
  const heads = ringOf(turnedGeometry([
    [head, 0], [head, headDepth - edge], [head - edge, headDepth], [head * 0.52, headDepth], [head * 0.52, 0],
  ], 24), angles, dims.radius, z);
  const socket = new THREE.CylinderGeometry(head * 0.56, head * 0.56, headDepth * 0.5, 6);
  socket.rotateX(Math.PI / 2);
  const sockets = ringOf(socket, angles, dims.radius, z + headDepth * 0.25);
  return {
    meshes: [new THREE.Mesh(heads, materials.screw), new THREE.Mesh(sockets, materials.socket)],
    geometries: [heads, sockets],
  };
}

/**
 * A robot-joint motor's rotor cover: a closed, low plate screwed to the can, with
 * a raised output flange the next link bolts to and a bore for the hollow shaft.
 * Built with its inner face at z = 0 and positioned by the caller; `height` is
 * the flange's outer face.
 */
function buildJointCover(
  dims: { boreRadius: number; outerRadius: number; thickness: number },
  materials: { cover: THREE.Material; flange: THREE.Material; screw: THREE.Material; socket: THREE.Material },
): HousingBuild & { height: number } {
  const { boreRadius, outerRadius, thickness } = dims;
  const group = new THREE.Group();
  const bevel = thickness * 0.18;
  const rimInnerRadius = outerRadius * 0.86;
  const flangeRadius = boreRadius + (outerRadius - boreRadius) * 0.38;
  const webDepth = thickness * 0.6;
  const height = thickness * 1.5;

  // The rim lands on the can; the web between it and the flange sits lower.
  const rimGeometry = annulusGeometry(rimInnerRadius, outerRadius, thickness, bevel);
  const rim = new THREE.Mesh(rimGeometry, materials.flange);
  rim.position.z = thickness / 2;
  const webGeometry = annulusGeometry(boreRadius, rimInnerRadius * 1.01, webDepth);
  const web = new THREE.Mesh(webGeometry, materials.cover);
  web.position.z = webDepth / 2;

  // The output bolt circle: eight tapped holes and two dowel holes between them.
  const boltCircle = boreRadius + (flangeRadius - boreRadius) * 0.56;
  const boltRadius = outerRadius * 0.034;
  const flangeShape = ringShape(flangeRadius, boreRadius);
  const holes = [
    ...Array.from({ length: 8 }, (_, index) => ({ angle: (index * Math.PI) / 4, radius: boltRadius })),
    ...[1, 5].map((index) => ({ angle: ((index + 0.5) * Math.PI) / 4, radius: boltRadius * 0.62 })),
  ];
  holes.forEach(({ angle, radius }) => {
    const hole = new THREE.Path();
    hole.absarc(Math.cos(angle) * boltCircle, Math.sin(angle) * boltCircle, radius, 0, Math.PI * 2, true);
    flangeShape.holes.push(hole);
  });
  const flangeDepth = height - webDepth;
  const flangeGeometry = extrude(flangeShape, flangeDepth, bevel);
  const flange = new THREE.Mesh(flangeGeometry, materials.flange);
  flange.position.z = webDepth + flangeDepth / 2;
  // A dark ring under the flange is the bottom of its holes.
  const floorGeometry = annulusGeometry(boltCircle - boltRadius * 1.2, boltCircle + boltRadius * 1.2, webDepth * 0.1);
  const floor = new THREE.Mesh(floorGeometry, materials.socket);
  floor.position.z = webDepth + webDepth * 0.05;

  const screws = buildScrewCircle(
    { count: 12, radius: (rimInnerRadius + outerRadius) / 2, z: thickness, headRadius: outerRadius * 0.024 },
    materials,
  );
  group.add(rim, web, flange, floor, ...screws.meshes);
  return { group, height, geometries: [rimGeometry, webGeometry, flangeGeometry, floorGeometry, ...screws.geometries] };
}

/** A turned ring centred on z = 0, with its edges broken by `chamfer`. */
function turnedRing(innerRadius: number, outerRadius: number, depth: number, chamfer: number): THREE.LatheGeometry {
  const half = depth / 2;
  return turnedGeometry([
    [outerRadius, chamfer - half], [outerRadius, half - chamfer], [outerRadius - chamfer, half], [innerRadius + chamfer, half],
    [innerRadius, half - chamfer], [innerRadius, chamfer - half], [innerRadius + chamfer, -half], [outerRadius - chamfer, -half],
  ]);
}

/**
 * Where a robot-joint motor's parts meet round its open middle, in the landing page
 * motor's proportions. From the shaft out: the shaft, the housing's fixed sleeve, the
 * rear bell's bore, then the bearings in the stator hub's flange.
 */
function jointRadii(statorBoreRadius: number) {
  const bellBore = statorBoreRadius * 0.546;
  return {
    shaft: bellBore * 0.87,
    sleeveInner: bellBore * 0.9,
    sleeveOuter: bellBore * 0.97,
    bellBore,
    bellLip: statorBoreRadius * 0.62,
    flangeInner: statorBoreRadius * 0.735,
    hubInner: statorBoreRadius * 0.81,
    hubScrews: statorBoreRadius * 0.905,
  };
}

/**
 * A robot-joint motor's rear bell: it carries the rotor ring from behind, clear of the
 * end turns, with swept vents and an open centre. Matches the landing page motor.
 * Built with the rotor ring's back face at z = 0, reaching towards -z; `depth` is its length.
 */
function buildJointRearBell(
  dims: { outerRadius: number; skirtInnerRadius: number; boreRadius: number; lipRadius: number; skirtDepth: number },
  materials: { bell: THREE.Material; accent: THREE.Material },
): HousingBuild & { depth: number } {
  const { outerRadius: size, skirtInnerRadius, boreRadius, lipRadius, skirtDepth } = dims;
  const group = new THREE.Group();
  const accentDepth = size * 0.014;
  const plateDepth = size * 0.044;
  const lipDepth = plateDepth + size * 0.032;
  const accentGeometry = turnedRing(skirtInnerRadius, size * 1.001, accentDepth, size * 0.0016);
  const accent = new THREE.Mesh(accentGeometry, materials.accent);
  accent.position.z = -accentDepth / 2;
  const skirtGeometry = turnedRing(skirtInnerRadius, size, skirtDepth - accentDepth, size * 0.0024);
  const skirt = new THREE.Mesh(skirtGeometry, materials.bell);
  skirt.position.z = -(skirtDepth + accentDepth) / 2;

  const vents = 9;
  const pitch = (Math.PI * 2) / vents;
  const ventOuter = Math.min(size * 0.87, skirtInnerRadius * 0.94);
  const ventInner = Math.max(size * 0.5, lipRadius * 1.1);
  const plateShape = ringShape(size, boreRadius);
  for (let vent = 0; vent < vents; vent += 1) {
    const start = vent * pitch;
    const sweep = pitch * 0.5;
    const hole = new THREE.Path();
    hole.absarc(0, 0, ventOuter, start, start + pitch * 0.74, false);
    hole.absarc(0, 0, ventInner, start + sweep + pitch * 0.58, start + sweep, true);
    hole.closePath();
    plateShape.holes.push(hole);
  }
  const plateGeometry = extrude(plateShape, plateDepth, size * 0.008);
  const plate = new THREE.Mesh(plateGeometry, materials.bell);
  plate.position.z = -(skirtDepth + plateDepth / 2);
  const lipGeometry = turnedRing(boreRadius, lipRadius, lipDepth, size * 0.006);
  const lip = new THREE.Mesh(lipGeometry, materials.bell);
  lip.position.z = plate.position.z;
  group.add(accent, skirt, plate, lip);
  return {
    group,
    depth: skirtDepth + (plateDepth + lipDepth) / 2,
    geometries: [accentGeometry, skirtGeometry, plateGeometry, lipGeometry],
  };
}

/**
 * A robot-joint motor's stator hub: the ring the stator is pressed onto, with its
 * mounting bolt circle on the front face and a flange inside for the bearings.
 * Matches the landing page motor. Centred on the stack; `depth` is its length.
 */
function buildJointHub(
  dims: { boreRadius: number; radii: ReturnType<typeof jointRadii>; motorRadius: number; depth: number },
  materials: { hub: THREE.Material; screw: THREE.Material; socket: THREE.Material },
): HousingBuild & { flangeZ: number; flangeDepth: number } {
  const { boreRadius, radii, motorRadius: size, depth } = dims;
  const group = new THREE.Group();
  const flangeDepth = depth * 0.42;
  const flangeZ = -depth * 0.2;
  const ringGeometry = turnedRing(radii.hubInner, boreRadius, depth, size * 0.009);
  const flangeGeometry = turnedRing(radii.flangeInner, radii.hubInner * 1.008, flangeDepth, size * 0.006);
  const flange = new THREE.Mesh(flangeGeometry, materials.hub);
  flange.position.z = flangeZ;
  const face = depth / 2;
  const angles = evenAngles(12, 0.5);
  const headGeometry = new THREE.CylinderGeometry(size * 0.023, size * 0.023, size * 0.014, 24);
  headGeometry.rotateX(Math.PI / 2);
  const heads = ringOf(headGeometry, angles, radii.hubScrews, face);
  // The dark ring round each head is its counterbore, lifted enough not to flicker against the face on a large motor.
  const counterbores = ringOf(new THREE.RingGeometry(size * 0.022, size * 0.033, 28), angles, radii.hubScrews, face + size * 0.0025);
  const sockets = ringOf(new THREE.CircleGeometry(size * 0.0116, 6), angles, radii.hubScrews, face + size * 0.0095);
  group.add(
    new THREE.Mesh(ringGeometry, materials.hub),
    flange,
    new THREE.Mesh(counterbores, materials.screw),
    new THREE.Mesh(heads, materials.screw),
    new THREE.Mesh(sockets, materials.socket),
  );
  return { group, flangeZ, flangeDepth, geometries: [ringGeometry, flangeGeometry, heads, counterbores, sockets] };
}

/**
 * A robot-joint motor's rear housing: the fixed cup behind the rear bell, flush with
 * the rotor, whose sleeve reaches through the bell to carry the stator hub. It has
 * cooling fins round its side. The back steps down between a
 * bolted rim and the bearing boss, stiffened by ribs, and holds the phase connector.
 * Built with its open edge at z = 0 and its back towards +z.
 */
function buildJointHousing(
  dims: { boreRadius: number; sleeveRadius: number; outerRadius: number; innerDepth: number; sleeveReach: number; connectorAngle: number },
  materials: {
    body: THREE.Material; machined: THREE.Material; screw: THREE.Material; socket: THREE.Material;
    accent: THREE.Material; connector: THREE.Material; contact: THREE.Material;
  },
): HousingBuild & { connector: THREE.Group } {
  const { boreRadius, sleeveRadius, outerRadius: size } = dims;
  // The cup only has to clear the rear bell's lip; keep it deep enough for the fins.
  const innerDepth = Math.max(dims.innerDepth, size * 0.12);
  const group = new THREE.Group();
  const geometries: THREE.BufferGeometry[] = [];
  const add = (geometry: THREE.BufferGeometry, material: THREE.Material, z = 0) => {
    geometries.push(geometry);
    const mesh = new THREE.Mesh(geometry, material);
    mesh.position.z = z;
    group.add(mesh);
    return mesh;
  };
  const wall = size * 0.05;
  const pocketDepth = size * 0.05;
  const floorZ = innerDepth + size * 0.03;
  const depth = floorZ + pocketDepth;
  const chamfer = size * 0.022;
  const rimRadius = size * 0.8;
  const bossRadius = Math.max(sleeveRadius * 1.16, size * 0.5);
  const bossZ = depth + size * 0.012;

  // Cooling fins: grooves turned into the side, between two plain lands.
  const accentDepth = size * 0.022;
  const finFrom = accentDepth + size * 0.045;
  const finTo = depth - chamfer - size * 0.045;
  const finCount = Math.max(2, Math.round((finTo - finFrom) / (size * 0.052)));
  const finPitch = (finTo - finFrom) / finCount;
  const grooveDepth = size * 0.026;
  const fins = Array.from({ length: finCount }, (_, index): Array<[number, number]> => {
    const z = finFrom + index * finPitch;
    return [
      [size, z + finPitch * 0.24],
      [size - grooveDepth, z + finPitch * 0.34],
      [size - grooveDepth, z + finPitch * 0.7],
      [size, z + finPitch * 0.8],
    ];
  }).flat();
  add(turnedGeometry([
    [size, accentDepth],
    ...fins,
    [size, depth - chamfer],
    [size - chamfer, depth],
    [rimRadius, depth],
    [rimRadius - size * 0.012, floorZ],
    [bossRadius, floorZ],
    [bossRadius, depth],
    [boreRadius, depth],
    [boreRadius, -dims.sleeveReach],
    [sleeveRadius, -dims.sleeveReach],
    [sleeveRadius, innerDepth],
    [size - wall, innerDepth],
    [size - wall, accentDepth],
  ]), materials.body);
  // A coloured ring marks the joint between the turning rotor and the fixed housing.
  add(turnedGeometry([
    [size - chamfer * 0.4, 0], [size, chamfer * 0.4], [size, accentDepth], [size - wall, accentDepth], [size - wall, 0],
  ]), materials.accent);

  // The rim and the boss are machined back to bare metal after anodising.
  const skin = size * 0.006;
  add(turnedGeometry([
    [size - chamfer * 1.1, depth], [size - chamfer * 1.1 - skin, depth + skin], [rimRadius + skin, depth + skin], [rimRadius, depth],
  ]), materials.machined);
  const bossChamfer = (bossZ - depth) * 0.7;
  add(turnedGeometry([
    [bossRadius, depth], [bossRadius, bossZ - bossChamfer], [bossRadius - bossChamfer, bossZ],
    [boreRadius + bossChamfer, bossZ], [boreRadius, bossZ - bossChamfer], [boreRadius, depth],
  ]), materials.machined);

  // Ribs across the pocket, leaving a gap for the connector.
  const ribCount = 18;
  const ribAngles = evenAngles(ribCount).filter((angle) => (
    Math.abs(THREE.MathUtils.euclideanModulo(angle - dims.connectorAngle + Math.PI, Math.PI * 2) - Math.PI) > 0.3
  ));
  add(ringOf(
    new THREE.BoxGeometry(rimRadius - bossRadius, size * 0.022, pocketDepth * 0.72),
    ribAngles, (rimRadius + bossRadius) / 2, floorZ + pocketDepth * 0.36,
  ), materials.body);

  const rimScrews = buildScrewCircle({
    count: 12, radius: (rimRadius + size - chamfer) / 2, z: depth + skin, headRadius: size * 0.03,
  }, materials);
  const bossScrews = buildScrewCircle({
    count: 8, radius: (bossRadius + boreRadius) / 2, z: bossZ, headRadius: Math.min(size * 0.022, (bossRadius - boreRadius) * 0.24),
  }, materials);
  group.add(...rimScrews.meshes, ...bossScrews.meshes);
  geometries.push(...rimScrews.geometries, ...bossScrews.geometries);

  // The three-pin phase connector, over the leads it takes.
  const connector = new THREE.Group();
  const plugLength = size * 0.36;
  const plugWidth = (rimRadius - bossRadius) * 0.62;
  const plugShape = new THREE.Shape();
  const corner = plugWidth * 0.24;
  const [halfX, halfY] = [plugWidth / 2, plugLength / 2];
  plugShape.absarc(halfX - corner, halfY - corner, corner, 0, Math.PI / 2, false);
  plugShape.absarc(-halfX + corner, halfY - corner, corner, Math.PI / 2, Math.PI, false);
  plugShape.absarc(-halfX + corner, -halfY + corner, corner, Math.PI, Math.PI * 1.5, false);
  plugShape.absarc(halfX - corner, -halfY + corner, corner, Math.PI * 1.5, Math.PI * 2, false);
  plugShape.closePath();
  const pinRadius = plugWidth * 0.24;
  const pinOffsets = [-1, 0, 1].map((step) => step * plugLength * 0.29);
  pinOffsets.forEach((y) => {
    const hole = new THREE.Path();
    hole.absarc(0, y, pinRadius, 0, Math.PI * 2, true);
    plugShape.holes.push(hole);
  });
  const plugDepth = pocketDepth + size * 0.045;
  const plugGeometry = extrude(plugShape, plugDepth, size * 0.008);
  const pinGeometry = new THREE.CylinderGeometry(pinRadius * 0.56, pinRadius * 0.56, plugDepth * 0.8, 24);
  pinGeometry.rotateX(Math.PI / 2);
  geometries.push(plugGeometry, pinGeometry);
  const plug = new THREE.Mesh(plugGeometry, materials.connector);
  plug.position.z = plugDepth / 2;
  connector.add(plug, ...pinOffsets.map((y) => {
    const pin = new THREE.Mesh(pinGeometry, materials.contact);
    pin.position.set(0, y, plugDepth * 0.4);
    return pin;
  }));
  const plugRadius = (rimRadius + bossRadius) / 2;
  connector.position.set(Math.cos(dims.connectorAngle) * plugRadius, Math.sin(dims.connectorAngle) * plugRadius, floorZ);
  connector.rotation.z = dims.connectorAngle;
  group.add(connector);

  return { group, connector, geometries };
}

/**
 * Illustrative carrier and hollow mounting flanges for the Accord IMA.
 * ORNL/TM-2006/535, Fig. 2.4 and section 3.1.1: the production rotor bolts to
 * the engine and torque converter, with no separate motor shaft or bearings.
 * Flange details follow the photographs; the solved EM dimensions stay fixed.
 */
function buildImaMount(
  dims: { rotorBoreRadius: number; motorRadius: number; stackDepth: number },
  carrierMaterial: THREE.Material,
  machinedMaterial: THREE.Material,
): HousingBuild {
  const group = new THREE.Group();
  const hubRadius = Math.min(dims.rotorBoreRadius * 0.64, dims.motorRadius * 0.32);
  const boreRadius = dims.motorRadius * 0.07;
  const bossRadius = dims.motorRadius * 0.15;
  const webThickness = dims.stackDepth * 0.14;
  const flangeDepth = dims.stackDepth * 0.65;
  const hubGeometry = annulusGeometry(boreRadius, hubRadius, flangeDepth, webThickness * 0.1);
  group.add(new THREE.Mesh(hubGeometry, carrierMaterial));
  const rimGeometry = annulusGeometry(dims.rotorBoreRadius * 0.96, dims.rotorBoreRadius * 1.02, webThickness);
  group.add(new THREE.Mesh(rimGeometry, carrierMaterial));
  const spokeRoot = hubRadius * 0.9;
  const spokeTip = dims.rotorBoreRadius * 1.01;
  const spokeGeometry = new THREE.BoxGeometry(spokeTip - spokeRoot, hubRadius * 0.23, webThickness);
  for (let index = 0; index < 8; index += 1) {
    const angle = index * Math.PI / 4;
    const spoke = new THREE.Mesh(spokeGeometry, carrierMaterial);
    spoke.position.set((spokeRoot + spokeTip) / 2 * Math.cos(angle), (spokeRoot + spokeTip) / 2 * Math.sin(angle), 0);
    spoke.rotation.z = angle;
    group.add(spoke);
  }
  const bossDepth = dims.stackDepth * 0.3;
  const bossGeometry = annulusGeometry(boreRadius, bossRadius, bossDepth, webThickness * 0.1);
  const boltRadius = hubRadius * 0.068;
  const boltDepth = webThickness * 0.6;
  const boltGeometry = new THREE.CylinderGeometry(boltRadius, boltRadius, boltDepth, 6);
  boltGeometry.rotateX(Math.PI / 2);
  const washerGeometry = annulusGeometry(boltRadius * 0.65, boltRadius * 1.3, boltDepth * 0.2);
  for (const side of [-1, 1]) {
    const boss = new THREE.Mesh(bossGeometry, machinedMaterial);
    boss.position.z = side * (flangeDepth / 2 + bossDepth / 2);
    group.add(boss);
    for (let index = 0; index < 8; index += 1) {
      const angle = index * Math.PI / 4 + Math.PI / 8;
      const x = hubRadius * 0.83 * Math.cos(angle);
      const y = hubRadius * 0.83 * Math.sin(angle);
      const washer = new THREE.Mesh(washerGeometry, machinedMaterial);
      washer.position.set(x, y, side * (flangeDepth / 2 + boltDepth * 0.1));
      const bolt = new THREE.Mesh(boltGeometry, machinedMaterial);
      bolt.position.set(x, y, side * (flangeDepth / 2 + boltDepth * 0.7));
      bolt.rotation.z = angle;
      group.add(washer, bolt);
    }
  }
  return { group, geometries: [hubGeometry, rimGeometry, spokeGeometry, bossGeometry, boltGeometry, washerGeometry] };
}

/**
 * Floating part label for the exploded view: a rounded chip drawn to a canvas
 * and hung off a sprite, so it stays screen-facing and legible from any orbit
 * angle. The texture comes back alongside the sprite because only the caller
 * knows when the scene is torn down.
 */
function makeChipSprite(text: string, stroke = 'rgba(103, 232, 249, 0.34)'): { sprite: THREE.Sprite; texture: THREE.CanvasTexture | null } {
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
  const fontPx = 44;
  const padX = 26;
  const padY = 14;
  const font = `700 ${fontPx}px "Inter", "SF Pro Text", system-ui, sans-serif`;

  const measureContext = document.createElement('canvas').getContext('2d');
  let textWidth = fontPx * text.length * 0.62;
  if (measureContext) {
    measureContext.font = font;
    textWidth = measureContext.measureText(text).width;
  }

  const width = Math.ceil((textWidth + padX * 2) * pixelRatio);
  const height = Math.ceil((fontPx + padY * 2) * pixelRatio);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext('2d');

  let texture: THREE.CanvasTexture | null = null;
  if (context) {
    const chipWidth = width / pixelRatio;
    const chipHeight = height / pixelRatio;
    const radius = chipHeight / 2;
    context.scale(pixelRatio, pixelRatio);
    context.beginPath();
    context.moveTo(radius, 0);
    context.arcTo(chipWidth, 0, chipWidth, chipHeight, radius);
    context.arcTo(chipWidth, chipHeight, 0, chipHeight, radius);
    context.arcTo(0, chipHeight, 0, 0, radius);
    context.arcTo(0, 0, chipWidth, 0, radius);
    context.closePath();
    context.fillStyle = 'rgba(9, 13, 22, 0.86)';
    context.fill();
    context.strokeStyle = stroke;
    context.lineWidth = 2;
    context.stroke();
    context.font = font;
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillStyle = '#dbe6f6';
    context.fillText(text, chipWidth / 2, chipHeight / 2 + 1);

    texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
  }

  const material = new THREE.SpriteMaterial({ transparent: true, depthTest: false, opacity: 0 });
  if (texture) material.map = texture;
  const sprite = new THREE.Sprite(material);
  sprite.renderOrder = 12;
  sprite.userData.aspect = width / height;
  return { sprite, texture };
}

export function PublicMotor3D(props: PublicMotor3DProps) {
  // The parametric build draws inner and outer rotors; published references extrude their preview regions.
  return props.config.geometry_reference
    ? <ReferenceMotor3D {...props} /> : <ParametricMotor3D {...props} />;
}

function ParametricMotor3D({
  config,
  designName = null,
  resetSignal,
  rotorAngleDeg,
  explodedAmount,
  introProgress = null,
  onInteraction,
  onComponentSelect,
  geometry,
  plainWinding = false,
  showToothPoles = false,
  showPhases = false,
  overlays = NO_3D_OVERLAYS,
  previewRpm = 20,
  controlsInDock = false,
  dockSlot = null,
  operatingVisual = null,
}: PublicMotor3DProps) {
  // The named vehicle example supplies the mechanical arrangement; a large
  // rotor bore alone does not imply either a large shaft or a crank mounting.
  const hondaIma = /honda.*accord/i.test(designName ?? '')
    && config.topology === 'IPM' && config.rotor_layout !== 'outer'
    && config.rotor.pole_count === 16 && config.stator.slot_count === 24
    && (config.rotor.ID_mm ?? 0) > config.rotor.OD_mm * 0.5;
  // The same phase drive the 2D view shades by: the solve's own terminal currents.
  const solveParams = config.solve_params;
  const metadataAxis = Number(geometry?.metadata.phase_axis_offset_elec_deg);
  const metadataPoles = Number(geometry?.metadata.pole_count);
  const pyleecanAxis = geometry?.metadata.phase_current_convention === 'pyleecan_d_axis'
    || publishedReference(config)?.phaseCurrentConvention === 'pyleecan_d_axis';
  const phaseDrive = useMemo<PhaseDrive | null>(() => (solveParams
    ? {
      mode: solveParams.excitation_mode,
      currentAngleDeg: solveParams.current_angle_deg,
      currentAngleReference: pyleecanAxis ? 'pyleecan_d_axis' : 'q_axis',
      currentAmplitudeA: solveParams.current_amplitude_A,
      commutationAdvanceDeg: solveParams.commutation_advance_deg,
      axisOffsetDeg: Number.isFinite(metadataAxis) ? metadataAxis : 0,
      poleCount: Number.isFinite(metadataPoles) && metadataPoles > 0 ? metadataPoles : config.rotor.pole_count,
    }
    : null), [
    solveParams?.excitation_mode,
    solveParams?.current_angle_deg,
    solveParams?.current_amplitude_A,
    solveParams?.commutation_advance_deg,
    pyleecanAxis,
    metadataAxis,
    metadataPoles,
    config.rotor.pole_count,
  ]);
  const windingLayout: WindingSide[] | null = geometry?.winding_layout ?? null;
  const windingCoils: PublicWindingCoil[] | null = geometry?.winding_coils ?? null;
  // One turn's conductor as the preview sizes it: the insulated wire, or the bundle its strands in hand make.
  const wireRecord = readWindingResistance(geometry?.metadata?.winding_resistance);
  const strandsInHand = wireRecord?.wire_source === 'specified' ? Math.max(1, Math.round(wireRecord.strands_in_hand)) : 1;
  const turnDiameter = wireRecord
    ? Number((insulatedDiameterMm(wireRecord.strand_diameter_mm) * Math.sqrt(wireRecord.strands_in_hand)).toFixed(3))
    : null;
  // What the scene shows now. It is built once per design, so the toggles reach it through this.
  const displayRef = useRef({ plainWinding, showToothPoles, showPhases, overlays, rotorAngleDeg, phaseDrive, windingLayout, windingCoils, turnDiameter, strandsInHand, previewRpm, operatingVisual });
  displayRef.current = { plainWinding, showToothPoles, showPhases, overlays, rotorAngleDeg, phaseDrive, windingLayout, windingCoils, turnDiameter, strandsInHand, previewRpm, operatingVisual };
  // The Phases waveforms are drawn on a flat canvas: under the 3D one while the
  // drive leads are on the far side of the motor, so the wires pass behind it, and
  // over it once the view is turned to the back and the leads are in sight.
  const driveUnderRef = useRef<HTMLCanvasElement>(null);
  const driveOverRef = useRef<HTMLCanvasElement>(null);
  const applyDisplayRef = useRef<(() => void) | null>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const calloutSvgRef = useRef<SVGSVGElement>(null);
  const rotorRef = useRef<THREE.Group | null>(null);
  const bearingRigsRef = useRef<BearingAnimationRig[]>([]);
  const resetCameraRef = useRef<(() => void) | null>(null);
  // The view the user left, kept across a scene rebuild: a change to the winding or
  // the wire redraws the motor where it was, turned and zoomed as before. A change to
  // the machine's size or layout frames it afresh.
  const keptViewRef = useRef<{ frame: string; position: THREE.Vector3; target: THREE.Vector3 } | null>(null);
  const requestRenderRef = useRef<(() => void) | null>(null);
  const explodedAmountRef = useRef(explodedAmount);
  const introProgressRef = useRef(introProgress);
  const onInteractionRef = useRef(onInteraction);
  const onComponentSelectRef = useRef(onComponentSelect);
  const [failed, setFailed] = useState(false);
  const jointMotor = isJointMotor(config);
  const [hiddenParts, setHiddenParts] = useState<ReadonlySet<HideablePartId>>(
    () => new Set<HideablePartId>(jointMotor ? JOINT_HIDDEN_PARTS : DEFAULT_HIDDEN_PARTS),
  );
  // Loading a different kind of motor starts from that kind's own opening view.
  const [hiddenForJoint, setHiddenForJoint] = useState(jointMotor);
  if (hiddenForJoint !== jointMotor) {
    setHiddenForJoint(jointMotor);
    setHiddenParts(new Set<HideablePartId>(jointMotor ? JOINT_HIDDEN_PARTS : DEFAULT_HIDDEN_PARTS));
  }
  // Mirrored into a ref so a scene rebuild (config change) can restore whatever
  // the user had hidden instead of snapping everything back on.
  const hiddenPartsRef = useRef(hiddenParts);
  const applyPartVisibilityRef = useRef<((hidden: ReadonlySet<HideablePartId>) => void) | null>(null);

  const togglePart = (part: HideablePartId) => {
    setHiddenParts((current) => {
      const next = new Set(current);
      if (!next.delete(part)) next.add(part);
      return next;
    });
  };

  // The parts from the outside in, for the slider that peels the motor: on an
  // outer-rotor machine the rotor and magnets are outside the stator.
  const outerRotor = config.rotor_layout === 'outer';
  const availableParts = useMemo(() => HIDEABLE_PARTS
    .filter(({ id }) => (outerRotor || id !== 'rotorBell') && (!hondaIma || (id !== 'bearings' && id !== 'endcaps')))
    .map((part) => hondaIma && part.id === 'shaft' ? { ...part, label: 'Mounting hub' }
      : jointMotor && part.id === 'shaft' ? { ...part, label: 'Hollow shaft' }
      : jointMotor && part.id === 'rotorBell' ? { ...part, label: 'Rotor cover' }
      : jointMotor && part.id === 'endcaps' ? { ...part, label: 'Rear housing' } : part), [outerRotor, hondaIma, jointMotor]);
  const shownPartCount = availableParts.filter(({ id }) => !hiddenParts.has(id)).length;
  const peelOrder = useMemo<HideablePartId[]>(() => (hondaIma
    ? ['stator', 'windings', 'airgap', 'magnets', 'rotor', 'shaft']
    // A joint motor is built outwards from its stator: the shaft and bearings are added with the joint's own parts.
    : jointMotor
    ? ['endcaps', 'rotorBell', 'shaft', 'bearings', 'rotor', 'magnets', 'airgap', 'windings', 'stator']
    : outerRotor
    ? ['endcaps', 'rotorBell', 'rotor', 'magnets', 'airgap', 'windings', 'stator', 'bearings', 'shaft']
    : ['endcaps', 'stator', 'windings', 'airgap', 'magnets', 'rotor', 'bearings', 'shaft']), [outerRotor, hondaIma, jointMotor]);
  const innermostPart = jointMotor ? 'stator' : 'shaft';
  // How many parts are left, counted from the innermost outwards: every part up to the first one still shown is peeled.
  const firstShown = peelOrder.findIndex((part) => !hiddenParts.has(part));
  const partsLeft = firstShown < 0 ? 0 : peelOrder.length - firstShown;
  const peelTo = (left: number) => {
    setHiddenParts(new Set(peelOrder.slice(0, peelOrder.length - left)));
  };
  const outermostShown = firstShown < 0 ? null : availableParts.find(({ id }) => id === peelOrder[firstShown])?.label ?? null;

  useEffect(() => {
    hiddenPartsRef.current = hiddenParts;
    applyPartVisibilityRef.current?.(hiddenParts);
    requestRenderRef.current?.();
  }, [hiddenParts]);

  useEffect(() => {
    onComponentSelectRef.current = onComponentSelect;
  }, [onComponentSelect]);

  useEffect(() => {
    onInteractionRef.current = onInteraction;
  }, [onInteraction]);

  useEffect(() => {
    introProgressRef.current = introProgress;
    requestRenderRef.current?.();
  }, [introProgress]);

  // Inset magnets, like the flat-backed shapes, take the rotor outline from the preview.
  const inset = config.topology === 'SPM' && config.rotor.magnet_mounting === 'inset';
  const profile = config.topology === 'SPM' ? (inset ? 'inset' : config.rotor.magnet_shape ?? 'arc') : 'arc';
  const slotProfile = config.stator.slot_shape ?? 'parallel_tooth';
  const slotPreview = slotProfile !== 'parallel_tooth' && geometry?.metadata.slot_shape === slotProfile ? geometry : null;
  const surfacePreview = profile !== 'arc'
    && (inset ? geometry?.metadata.magnet_mounting === 'inset' : geometry?.metadata.magnet_shape === profile) ? geometry : null;
  useEffect(() => {
    const slotted = slotPreview && slotStatorShapes(slotPreview);
    if (slotProfile !== 'parallel_tooth' && !slotted) return undefined;
    const surface = surfacePreview && surfaceRotorShapes(surfacePreview);
    if (profile !== 'arc' && !surface) return undefined;
    const host = hostRef.current;
    const canvas = canvasRef.current;
    if (!host || !canvas) return undefined;

    let animationFrame = 0;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    } catch {
      setFailed(true);
      return undefined;
    }
    setFailed(false);
    const gl = renderer.getContext();
    const rendererInfo = gl.getExtension('WEBGL_debug_renderer_info');
    const softwareRendering = rendererInfo !== null && /swiftshader|llvmpipe|softpipe|software/i.test(
      gl.getParameter(rendererInfo.UNMASKED_RENDERER_WEBGL) as string,
    );
    // Idle software WebGL redraws can stall input when this scene mounts.
    // Render changes on demand while preserving animation on hardware GPUs.
    const renderContinuously = !softwareRendering
      && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, 1, 0.1, 5_000);
    const controls = new OrbitControls(camera, canvas);
    controls.enableDamping = renderContinuously;
    controls.dampingFactor = 0.07;
    controls.enablePan = false;
    const raycaster = new THREE.Raycaster();
    const pointer = new THREE.Vector2();
    let pointerDownPosition: [number, number] = [0, 0];
    let selectionHelper: THREE.BoxHelper | null = null;

    // An outer rotor turns the machine inside out: the stator's yoke sits on its
    // hub with the teeth pointing out to the air gap at its OD, and the rotor is
    // a ring round it with the magnets on its inner face. Radii are named by role
    // so one build serves both (stator3dRadii.ts).
    const {
      outerRotor,
      outerRadius,
      statorInnerRadius,
      yokeInnerRadius,
      yokeOuterRadius,
      coilRootRadius,
    } = stator3dRadii(config);
    const rotorRadius = config.rotor.OD_mm / 2;
    // An outer rotor's magnets sit on its inner face, the rotor ID.
    // (An outer rotor always has an ID; the schema requires it.)
    const magnetSeatRadius = outerRotor ? (config.rotor.ID_mm ?? 0) / 2 : rotorRadius;
    // An outer rotor's shaft runs through the stator hub. Size it off the machine,
    // not the hub bore: a drone motor's hub can be most of its stator.
    // A joint motor's is a wide tube instead, open through the middle for the cables.
    const joint = jointMotor ? jointRadii(yokeOuterRadius) : null;
    const shaftRadius = hondaIma ? outerRadius * 0.07 : joint ? joint.shaft : outerRotor
      ? Math.min(yokeOuterRadius * 0.42, Math.max(0.6, outerRadius * 0.08))
      : surface ? (config.rotor.ID_mm ?? config.rotor.OD_mm * 0.2) / 2
      : Math.max(outerRadius * 0.055, (config.rotor.ID_mm || outerRadius * 0.12) / 2);
    const stackDepth = surface || slotted ? config.stator.stack_length_mm : Math.max(8, config.stator.stack_length_mm);
    const coilDepth = stackDepth * 0.82;
    // Housing proportions. Both parts are illustrative, so every number here is
    // taken off the solved radii rather than from a solved dimension. The cap
    // stands clear of the stack ends and the bearing seats inside its bore.
    const capBoreRadius = Math.max(shaftRadius * 1.95, outerRadius * 0.16);
    const capThickness = stackDepth * 0.115;
    const defaultCapCenterZ = stackDepth / 2 + stackDepth * 0.13 + capThickness / 2;
    const fittedEndcaps = outerRotor || config.topology === 'SPM';
    const assembledEndcapOpacity = fittedEndcaps ? 1 : ENDCAP_ASSEMBLED_OPACITY;
    // Frame off whichever dimension actually drives the silhouette. Keying the
    // camera off the radius alone puts a long-stack machine half outside the
    // view before the explode even starts, and the max() only ever pulls back,
    // so nothing shorter than a 2.4:1 stack-to-radius machine moves at all.
    // The inrunner's two fitted cups extend beyond both stack faces and its
    // diameter. Leave room for their rims and the longer drive shaft as well.
    const housingFrameScale = fittedEndcaps && !outerRotor ? 1.16 : 1;
    const framingRadius = Math.max(outerRadius, stackDepth * 0.42) * housingFrameScale;
    // A joint motor opens at the landing page's angle, from the same distance as the others: its face is the interesting side.
    const assembledCameraPosition = (jointMotor ? new THREE.Vector3(2.07, 1.36, 3.22) : new THREE.Vector3(2.45, 1.8, 2.7))
      .multiplyScalar(framingRadius);
    // The exploded row reaches far past the old fixed far plane on a long stack.
    camera.far = Math.max(5_000, stackDepth * 45);
    camera.updateProjectionMatrix();
    // How far back the explode has to dolly to hold the whole teardown. The
    // drive end travels TOWARD the camera, so perspective magnifies it and
    // pushes it off-frame well before the rear end runs out of room — this has
    // to clear the near end, not the row's half-length.
    const explodedFitDistance = Math.max(outerRadius * 7.6, stackDepth * 12);
    const crossSectionCameraPosition = new THREE.Vector3(0, 0, outerRadius * 3.45);

    const resetCamera = () => {
      camera.position.copy(assembledCameraPosition);
      camera.lookAt(0, 0, 0);
      controls.target.set(0, 0, 0);
      controls.minDistance = outerRadius * 1.3;
      // The explode lays its row out in stack lengths, so a long-stack machine
      // needs to dolly much further back than its radius alone would suggest.
      // A radius-only ceiling clamps the exploded pull-back below and leaves the
      // camera buried inside the stator.
      controls.maxDistance = Math.max(outerRadius * 10, stackDepth * 13);
      controls.update();
    };
    resetCameraRef.current = resetCamera;
    resetCamera();
    const viewFrame = `${outerRotor}:${outerRadius}:${stackDepth}`;
    if (keptViewRef.current?.frame === viewFrame && introProgressRef.current === null) {
      camera.position.copy(keptViewRef.current.position);
      controls.target.copy(keptViewRef.current.target);
      controls.update();
    }

    const pmrem = new THREE.PMREMGenerator(renderer);
    const environmentTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
    scene.environment = environmentTarget.texture;
    scene.environmentIntensity = 0.8;
    pmrem.dispose();

    // Studio lighting, shared with the landing page motor: a near-white key
    // with soft shadows, a cool fill, and two faint coloured rims that keep the
    // part edges off the dark page.
    scene.add(new THREE.AmbientLight(0xffffff, 0.12));
    scene.add(new THREE.HemisphereLight(0xe8eef7, 0x15171c, 0.35));
    const key = new THREE.DirectionalLight(0xfff1de, 1.75);
    key.position.set(outerRadius * 2, outerRadius * 2.4, outerRadius * 2.6);
    key.castShadow = true;
    key.shadow.mapSize.set(2_048, 2_048);
    key.shadow.camera.left = -outerRadius * 2.4;
    key.shadow.camera.right = outerRadius * 2.4;
    key.shadow.camera.top = outerRadius * 2.4;
    key.shadow.camera.bottom = -outerRadius * 2.4;
    key.shadow.camera.near = 1;
    key.shadow.camera.far = outerRadius * 8;
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.6;
    key.shadow.radius = 4;
    key.shadow.intensity = 0.6;
    scene.add(key);
    const fill = new THREE.DirectionalLight(0xc7d7ee, 0.45);
    fill.position.set(-outerRadius * 2.2, outerRadius * 0.8, outerRadius * 1.4);
    scene.add(fill);
    const rim = new THREE.DirectionalLight(0x8fdcf0, 0.4);
    rim.position.set(-outerRadius * 2, -outerRadius, outerRadius * 1.2);
    scene.add(rim);
    const warmRim = new THREE.DirectionalLight(0xffb866, 0.3);
    warmRim.position.set(outerRadius * 0.8, -outerRadius * 2.1, -outerRadius);
    scene.add(warmRim);

    const materials = {
      stator: new THREE.MeshPhysicalMaterial({
        // Electrical-steel laminations, drawn as the neutral grey metal they are
        // (as on the landing page motor) rather than tinted to the 2D fill.
        color: STEEL_3D.stator,
        metalness: 0.85,
        roughness: 0.46,
      }),
      tooth: new THREE.MeshPhysicalMaterial({
        color: STEEL_3D.tooth,
        metalness: 0.85,
        roughness: 0.44,
      }),
      rotor: new THREE.MeshPhysicalMaterial({
        color: STEEL_3D.rotor,
        metalness: 0.9,
        roughness: 0.36,
        transparent: config.topology === 'IPM' && !hondaIma,
        opacity: config.topology === 'IPM' && !hondaIma ? 0.68 : 1,
        depthWrite: config.topology !== 'IPM' || hondaIma,
      }),
      // End-cap faces of the rotor core: same steel, but the fine square
      // grid makes the spin visible. White base colour so the map carries the tint.
      rotorFace: new THREE.MeshPhysicalMaterial({
        color: 0xffffff,
        map: makeRotorFaceTexture(),
        metalness: 0.9,
        roughness: 0.36,
        transparent: config.topology === 'IPM',
        opacity: config.topology === 'IPM' ? 0.68 : 1,
        depthWrite: config.topology !== 'IPM',
      }),
      shaft: new THREE.MeshPhysicalMaterial({
        // Was 0.96 metal at 0.16 roughness with a 0.45 coat — a mirror, which
        // clipped to pure white in the middle of the face-on view. Machined steel,
        // not chrome.
        color: 0xc9d0d9,
        metalness: 0.95,
        roughness: 0.24,
        envMapIntensity: 0.8,
      }),
      imaCarrier: new THREE.MeshPhysicalMaterial({ color: 0x484a4c, metalness: 0.82, roughness: 0.5 }),
      // Coated magnets, each one piece coloured by the pole it presents to the
      // stator: red north, blue south. The colours are muted towards the steel
      // around them, as on the landing page motor, so the magnets read as coated
      // metal and do not outshout the copper.
      magnetNorth: new THREE.MeshPhysicalMaterial({
        color: mutedMagnetColor(PUBLIC_MOTOR_COLORS.magnetNorth),
        emissive: 0x120304,
        metalness: 0.62,
        roughness: 0.3,
        clearcoat: 0.5,
        clearcoatRoughness: 0.25,
      }),
      magnetSouth: new THREE.MeshPhysicalMaterial({
        color: mutedMagnetColor(PUBLIC_MOTOR_COLORS.magnetSouth),
        emissive: 0x030a18,
        metalness: 0.62,
        roughness: 0.3,
        clearcoat: 0.5,
        clearcoatRoughness: 0.25,
      }),
      // Render only the inward-facing walls of the slightly oversized box.
      // From outside this reads as a hollow lamination pocket rather than a
      // second solid laid over the translucent rotor.
      pocket: new THREE.MeshPhysicalMaterial({
        color: 0x101722,
        emissive: 0x02060b,
        metalness: 0.04,
        roughness: 0.84,
        transparent: true,
        opacity: 0.88,
        depthWrite: false,
        side: THREE.BackSide,
      }),
      phaseA: phaseMaterial(PUBLIC_PHASE_COLORS.A),
      phaseB: phaseMaterial(PUBLIC_PHASE_COLORS.B),
      phaseC: phaseMaterial(PUBLIC_PHASE_COLORS.C),
      coilA: enamelledCopperMaterial(renderTargetColor(PUBLIC_PHASE_COLORS.A)),
      coilB: enamelledCopperMaterial(renderTargetColor(PUBLIC_PHASE_COLORS.B)),
      coilC: enamelledCopperMaterial(renderTargetColor(PUBLIC_PHASE_COLORS.C)),
      liner: new THREE.MeshPhysicalMaterial({
        color: jointMotor ? 0x23272f : 0xf1ead8,
        metalness: 0.02,
        roughness: 0.72,
        clearcoat: 0.06,
        clearcoatRoughness: 0.5,
      }),
      // Cast housing — deliberately lighter and flatter than the stator
      // lamination above. Exploded, the caps join a row of grey discs, and a
      // dark casting just reads as more anonymous steel; the lift is what tells
      // an aluminium cap apart at a glance. `transparent` is pinned on so
      // applyExplosion can ramp opacity every frame without a shader recompile.
      endcap: new THREE.MeshPhysicalMaterial({
        color: 0x8b95a3,
        metalness: 0.7,
        roughness: 0.52,
        envMapIntensity: 0.5,
        transparent: true,
        opacity: assembledEndcapOpacity,
      }),
      // The rear cap is solid, as are the fitted SPM drive-end cups. The IPM
      // drive-end cap keeps its translucent assembled preview above.
      endcapRear: new THREE.MeshPhysicalMaterial({
        color: 0x8b95a3,
        metalness: 0.7,
        roughness: 0.52,
        envMapIntensity: 0.5,
      }),
      // Machined metallic aluminium on the outrunner's open, raised end bell.
      rotorBell: new THREE.MeshPhysicalMaterial({
        color: 0x9aa3b0,
        metalness: 0.88,
        roughness: 0.34,
        clearcoat: 0.1,
        clearcoatRoughness: 0.35,
        envMapIntensity: 0.72,
      }),
      // A joint motor's own finishes, as on the landing page: a black-oxide rotor ring,
      // an anodised rear bell with a gold line, and a machined stator hub.
      jointRotor: new THREE.MeshPhysicalMaterial({ color: 0x4a515c, metalness: 0.92, roughness: 0.3, envMapIntensity: 0.8 }),
      jointBell: new THREE.MeshPhysicalMaterial({ color: 0x59616f, metalness: 0.78, roughness: 0.42, clearcoat: 0.3, clearcoatRoughness: 0.4, envMapIntensity: 0.8 }),
      jointGold: new THREE.MeshPhysicalMaterial({ color: 0xf59e0b, metalness: 0.72, roughness: 0.28, emissive: 0x5a2c00, envMapIntensity: 0.8 }),
      jointHub: new THREE.MeshPhysicalMaterial({ color: 0xb9c0ca, metalness: 0.92, roughness: 0.27, envMapIntensity: 0.8 }),
      jointHubScrew: new THREE.MeshPhysicalMaterial({ color: 0x1a1e25, metalness: 0.75, roughness: 0.36, envMapIntensity: 0.8 }),
      // A joint motor's cover: dark anodised between its bare machined faces.
      jointCover: new THREE.MeshPhysicalMaterial({
        color: 0x49515d,
        metalness: 0.7,
        roughness: 0.46,
        clearcoat: 0.12,
        clearcoatRoughness: 0.5,
        envMapIntensity: 0.7,
      }),
      // The rear housing faces away from the main light, so its finishes are lighter to keep the ribs and fins readable.
      jointHousing: new THREE.MeshPhysicalMaterial({
        color: 0x727c8a, metalness: 0.5, roughness: 0.48, clearcoat: 0.12, clearcoatRoughness: 0.5, envMapIntensity: 1,
      }),
      jointMachined: new THREE.MeshPhysicalMaterial({ color: 0xc9d0da, metalness: 0.62, roughness: 0.36, envMapIntensity: 1.1 }),
      jointAccent: new THREE.MeshPhysicalMaterial({ color: 0xd9822b, metalness: 0.72, roughness: 0.34, clearcoat: 0.25, envMapIntensity: 0.8 }),
      connector: new THREE.MeshPhysicalMaterial({ color: 0x151a22, metalness: 0.1, roughness: 0.5, clearcoat: 0.35, clearcoatRoughness: 0.4 }),
      contact: new THREE.MeshPhysicalMaterial({ color: 0xe0b35a, metalness: 0.92, roughness: 0.26, envMapIntensity: 0.9 }),
      screw: new THREE.MeshPhysicalMaterial({ color: 0x3a414b, metalness: 0.85, roughness: 0.36, envMapIntensity: 0.8 }),
      screwSocket: new THREE.MeshStandardMaterial({ color: 0x0b1018, metalness: 0.2, roughness: 0.85 }),
      bearingRace: new THREE.MeshPhysicalMaterial({
        color: 0xbfc7d2,
        metalness: 0.95,
        roughness: 0.2,
        envMapIntensity: 0.8,
      }),
      bearingBall: new THREE.MeshPhysicalMaterial({
        // A near-white mirror ball reads as a light bulb at this scale.
        color: 0xccd5e1,
        metalness: 0.88,
        roughness: 0.22,
        clearcoat: 0.14,
        clearcoatRoughness: 0.28,
        envMapIntensity: 0.5,
      }),
      bearingCage: new THREE.MeshPhysicalMaterial({
        color: 0xd0a557,
        metalness: 0.7,
        roughness: 0.36,
        clearcoat: 0.2,
      }),
      bearingSeal: new THREE.MeshPhysicalMaterial({
        color: 0x1b1f27,
        metalness: 0.08,
        roughness: 0.58,
        clearcoat: 0.22,
        clearcoatRoughness: 0.42,
        envMapIntensity: 0.35,
      }),
      bearingSealLip: new THREE.MeshPhysicalMaterial({ color: 0x0f1218, metalness: 0.05, roughness: 0.7 }),
      bearingMotionMark: new THREE.MeshPhysicalMaterial({
        color: 0x263241,
        metalness: 0.58,
        roughness: 0.5,
        clearcoat: 0.08,
      }),
    };
    const geometries: THREE.BufferGeometry[] = [];

    const makeSelectable = (object: THREE.Object3D, selection: PublicMotorComponentSelection) => {
      object.userData.publicMotorSelection = selection;
    };

    const addEdges = (mesh: THREE.Mesh, color = 0x202938) => {
      const edgeGeometry = new THREE.EdgesGeometry(mesh.geometry, 22);
      geometries.push(edgeGeometry);
      const edges = new THREE.LineSegments(
        edgeGeometry,
        new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.3 }),
      );
      mesh.add(edges);
    };

    interface RadialExplodable {
      object: THREE.Object3D;
      basePosition: THREE.Vector3;
      direction: THREE.Vector3;
      distance: number;
    }
    const radialExplodables: RadialExplodable[] = [];
    const registerRadialExplosion = (
      object: THREE.Object3D,
      angle: number,
      distance: number,
    ) => {
      radialExplodables.push({
        object,
        basePosition: object.position.clone(),
        direction: new THREE.Vector3(Math.cos(angle), Math.sin(angle), 0),
        distance,
      });
    };

    const statorGroup = new THREE.Group();
    const teethGroup = new THREE.Group();
    const windingsGroup = new THREE.Group();
    // Break the end-face edges of the laminations so they catch the light.
    const edgeBevel = outerRadius * 0.0045;
    const yokeGeometry = extrude(
      slotted?.steel ?? ringShape(Math.max(yokeOuterRadius, yokeInnerRadius), Math.min(yokeOuterRadius, yokeInnerRadius)),
      stackDepth,
      slotted ? 0 : edgeBevel,
    );
    geometries.push(yokeGeometry);
    const yoke = new THREE.Mesh(yokeGeometry, materials.stator);
    makeSelectable(yoke, { id: '3d-stator-yoke', kind: 'stator', label: 'Stator yoke', role: 'Stationary magnetic flux path' });
    addEdges(yoke);
    statorGroup.add(yoke);

    const slotPitch = (Math.PI * 2) / Math.max(1, config.stator.slot_count);
    const statorWidths = deriveStatorSectionWidths(config);
    const toothHalfInner = Math.min(
      slotPitch * 0.499,
      statorWidths.boreToothWidthMm / Math.max(statorInnerRadius, 1) / 2,
    );
    const toothHalfOuter = Math.min(
      slotPitch * 0.499,
      statorWidths.toothWidthAtYokeMm / Math.max(yokeInnerRadius, 1) / 2,
    );
    let coilBoreRadius = statorInnerRadius;
    let coilToothHalfInner = toothHalfInner;
    let toothShape: THREE.Shape;
    if (config.stator.tooth_shoe_enabled) {
      const shoeHeight = Math.max(0.5, config.stator.tooth_shoe_height_mm ?? 1.5);
      const shoulderRadius = outerRotor
        ? Math.max(statorInnerRadius - shoeHeight, yokeInnerRadius + 1e-4)
        : Math.min(
          statorInnerRadius + shoeHeight,
          yokeInnerRadius - 1e-4,
        );
      const shoeOverhang = Math.max(0, config.stator.tooth_shoe_overhang_mm ?? 0);
      const bodyToothWidthAtBore = Math.max(
        0,
        statorWidths.boreToothWidthMm - 2 * shoeOverhang,
      );
      const bodyHalfInner = Math.min(
        slotPitch * 0.499,
        bodyToothWidthAtBore / Math.max(statorInnerRadius, 1) / 2,
      );
      const shoulderFraction = shoeShoulderFraction(statorInnerRadius, shoulderRadius, yokeInnerRadius);
      const shoulderHalf = THREE.MathUtils.lerp(
        bodyHalfInner,
        toothHalfOuter,
        shoulderFraction,
      );
      toothShape = shoedToothShape(
        statorInnerRadius,
        shoulderRadius,
        yokeInnerRadius,
        toothHalfInner,
        shoulderHalf,
        toothHalfOuter,
      );
      // A real concentrated coil sits behind the shoe rather than wrapping its
      // widened tip. Start the racetrack bundle at the body shoulder so copper
      // and slot liner do not intersect the new ledge.
      coilBoreRadius = shoulderRadius;
      coilToothHalfInner = shoulderHalf;
    } else {
      toothShape = taperedToothShape(
        statorInnerRadius,
        yokeInnerRadius,
        toothHalfInner,
        toothHalfOuter,
      );
    }
    const toothGeometry = extrude(slotted?.tooth ?? toothShape, stackDepth, slotted ? 0 : edgeBevel);
    geometries.push(toothGeometry);

    // The coil builder winds from the tooth's inner radius out; an outer
    // stator's tooth runs from the yoke out to the shoe, so its ends swap.
    // Draw the coil as wound magnet wire, one loop for each turn: a one-turn coil
    // is one loop round the tooth. Coils with more turns than the limit draw the
    // limit, and machines with many teeth get a lower one to stay light to render.
    const handWound = {
      strands: Math.min(
        Math.max(1, Math.round(config.winding.turns_per_coil) || 1),
        config.stator.slot_count > 24 ? 24 : HAND_WOUND_STRANDS,
      ),
      endTurnRoundness: 0.5,
      irregularity: 0.14,
    };
    // A wire the designer has set is drawn at its own size; without one the loops fill the slot.
    const setWire = config.winding.wire;
    const specifiedTurnDiameter = setWire
      ? insulatedDiameterMm(setWire.wire_bare_diameter_mm) * Math.sqrt(Math.max(1, setWire.strands_in_hand ?? 1))
      : undefined;
    const slotWindow = slotted ? windingWindow(
      slotted.slots.filter(pack => pack.index === 0).map(pack => pack.shape.getPoints()),
      coilBoreRadius, outerRotor,
    ) : undefined;
    const concentratedCoil = (!slotted || slotWindow) && config.winding.type === 'concentrated'
      ? buildConcentratedCoil(outerRotor
        ? {
            slotWindow,
            boreRadius: coilRootRadius,
            yokeInnerRadius: coilBoreRadius,
            toothHalfAngleInnerRad: toothHalfOuter,
            toothHalfAngleOuterRad: coilToothHalfInner,
            slotPitchRad: slotPitch,
            stackLength: stackDepth,
            turnsPerCoil: config.winding.turns_per_coil,
            turnDiameter: specifiedTurnDiameter,
            handWound,
          }
        : {
            slotWindow,
            boreRadius: coilBoreRadius,
            yokeInnerRadius,
            toothHalfAngleInnerRad: coilToothHalfInner,
            toothHalfAngleOuterRad: toothHalfOuter,
            slotPitchRad: slotPitch,
            stackLength: stackDepth,
            turnsPerCoil: config.winding.turns_per_coil,
            turnDiameter: specifiedTurnDiameter,
            handWound,
          })
      : null;
    let coilModelNote = '';
    if (concentratedCoil) {
      geometries.push(concentratedCoil.geometry, concentratedCoil.linerGeometry);
      // The loops are illustrative; the turn count is the design's.
      // A turn of several strands in hand is one loop here: say so, so loops are not read as wires.
      const strandsInHand = Math.max(1, Math.round(setWire?.strands_in_hand ?? 1));
      const turnsNote = `${concentratedCoil.turnsRepresented} turns per coil · drawn as ${concentratedCoil.strandCount} wire loops${strandsInHand > 1 ? ` · each turn is ${strandsInHand} strands in hand` : ''}`;
      const bundleNote = concentratedCoil.wireLayers === 1
        ? `single wire layer × ${concentratedCoil.turnsPerLayer}`
        : `${concentratedCoil.wireLayers} wire layers × ${concentratedCoil.turnsPerLayer} per layer`;
      coilModelNote = `${turnsNote} · ${bundleNote}${slotWindow ? ' · schematic wire size fitted to the slot' : ''}`;
    }

    // Tooth coils (#91) follow the backend's layout: alternate teeth with one
    // layer, every tooth with two, each with its own phase and sign.
    const toothCoilByTooth = config.winding.type === 'concentrated'
      && concentratedUsesToothCoils(config.stator.slot_count, config.rotor.pole_count)
      ? new Map(
        toothCoilAssignments(config.stator.slot_count, config.rotor.pole_count, config.winding.layers)
          .map((coil) => [coil.tooth, coil] as const),
      )
      : null;
    const toothMaterials: THREE.MeshPhysicalMaterial[] = [];
    // A distributed winding's plain slot blocks, shown only until the preview brings its coils.
    const slotBlocks: THREE.Mesh[] = [];
    for (let slot = 0; slot < config.stator.slot_count; slot += 1) {
      // The backend centres slot k at k slot pitches and tooth k between slots
      // k and k + 1, the frame the 2D view and the tooth-coil rules use.
      const angle = (slot + 0.5) * slotPitch;
      const slotAngle = slot * slotPitch;
      // Its own material, so Tooth poles can tint each tooth by itself.
      const toothMaterial = materials.tooth.clone();
      toothMaterials.push(toothMaterial);
      const tooth = new THREE.Mesh(toothGeometry, toothMaterial);
      tooth.rotation.z = slotted ? slotAngle : angle;
      makeSelectable(tooth, { id: `3d-stator-tooth-${slot + 1}`, kind: 'stator', label: `Stator tooth ${slot + 1}`, role: 'Stationary magnetic flux path', slotIndex: slot + 1 });
      teethGroup.add(tooth);
      registerRadialExplosion(tooth, angle, outerRadius * 0.075);

      // Keep the exact layer packs as a fallback for missing coil data.
      if (slotted && !concentratedCoil) {
        slotted.slots.filter(pack => pack.index === slot).forEach(({ shape, phase, direction }, layer) => {
          const pack = extrude(shape, stackDepth);
          geometries.push(pack);
          const material = { A: materials.phaseA, B: materials.phaseB, C: materials.phaseC }[phase];
          const coil = new THREE.Mesh(pack, material);
          slotBlocks.push(coil);
          makeSelectable(coil, { id: `3d-winding-${slot + 1}-${layer}`, kind: 'winding', label: `Slot ${slot + 1} · phase ${phase}${direction}`,
            role: 'Slot winding pack', slotIndex: slot + 1, phase, direction });
          windingsGroup.add(coil);
          registerRadialExplosion(coil, slotAngle, outerRadius * 0.16);
        });
        continue;
      }
      const toothCoil = toothCoilByTooth?.get(slot);
      const phase = toothCoil?.phase ?? (['A', 'C', 'B'] as const)[slot % 3];
      const direction = toothCoil ? (toothCoil.direction === 'in' ? '+' : '-') : slot % 2 === 0 ? '+' : '-';
      if (concentratedCoil) {
        if (toothCoilByTooth && !toothCoil) continue;
        const coilMaterial = { A: materials.coilA, B: materials.coilB, C: materials.coilC }[phase];
        const coilAssembly = new THREE.Group();
        coilAssembly.add(
          new THREE.Mesh(concentratedCoil.linerGeometry, materials.liner),
          new THREE.Mesh(concentratedCoil.geometry, coilMaterial),
        );
        coilAssembly.rotation.z = angle;
        makeSelectable(coilAssembly, {
          id: `3d-winding-${slot + 1}`,
          kind: 'winding',
          label: `Tooth ${slot + 1} coil · phase ${phase}${direction}`,
          role: 'Concentrated coil wound around the stator tooth',
          slotIndex: slot + 1,
          phase,
          direction,
          windingModel: coilModelNote,
        });
        windingsGroup.add(coilAssembly);
        registerRadialExplosion(coilAssembly, angle, outerRadius * 0.16);
      } else {
        const coilHalfSpan = Math.max(0.04, slotPitch * 0.18);
        const coilGeometry = extrude(
          outerRotor
            ? sectorShape(Math.min(statorInnerRadius - 2, yokeInnerRadius + 1), statorInnerRadius - 1.2, coilHalfSpan)
            : sectorShape(statorInnerRadius + 1.2, Math.max(statorInnerRadius + 2, yokeInnerRadius - 1), coilHalfSpan),
          coilDepth,
        );
        geometries.push(coilGeometry);
        const phaseMaterial = { A: materials.phaseA, B: materials.phaseB, C: materials.phaseC }[phase];
        const coil = new THREE.Mesh(coilGeometry, phaseMaterial);
        slotBlocks.push(coil);
        coil.rotation.z = slotAngle;
        makeSelectable(coil, { id: `3d-winding-${slot + 1}`, kind: 'winding', label: `Slot ${slot + 1} · phase ${phase}${direction}`, role: 'Current-carrying stator winding', slotIndex: slot + 1, phase, direction });
        windingsGroup.add(coil);
        registerRadialExplosion(coil, slotAngle, outerRadius * 0.16);
      }
    }
    scene.add(statorGroup, teethGroup, windingsGroup);

    let harnessGroup: THREE.Group | null = null;
    const harnessMaterials: THREE.MeshPhysicalMaterial[] = [];
    const harnessByPhase: Partial<Record<'A' | 'B' | 'C', THREE.MeshPhysicalMaterial>> = {};
    const leadLandings: Partial<Record<'A' | 'B' | 'C', THREE.Vector3>> = {};
    if (concentratedCoil) {
      const harness = buildWindingHarness({
        slotCount: config.stator.slot_count,
        slotPitchRad: slotPitch,
        toothAngleOffsetRad: slotPitch / 2,
        phaseOfSlot: (slot) => (
          toothCoilByTooth ? toothCoilByTooth.get(slot)?.phase ?? null : (['A', 'C', 'B'] as const)[slot % 3]
        ),
        bundleCenterRadius: concentratedCoil.bundleCenterRadius,
        coilLeads: { start: concentratedCoil.startLead, finish: concentratedCoil.finishLead },
        stackHalf: stackDepth / 2,
        axialOverhang: concentratedCoil.axialOverhang,
        wireRadius: concentratedCoil.wireRadius,
        yokeInnerRadius: outerRotor ? yokeOuterRadius : yokeInnerRadius,
        outerRadius: outerRotor ? yokeInnerRadius : outerRadius,
        // A joint motor is flat, so its links keep to their wire's own thickness and the rear bell stays close behind them.
        blockScale: (outerRotor ? THREE.MathUtils.clamp(statorInnerRadius / 40, 0.25, 1) : 1) * (jointMotor ? 0.3 : 1),
      });
      harnessGroup = new THREE.Group();
      (['A', 'B', 'C'] as const).forEach((phase) => {
        const geometry = harness.phaseGeometries[phase];
        if (!geometry) return;
        geometries.push(geometry);
        const material = enamelledCopperMaterial(
          renderTargetColor(PUBLIC_PHASE_COLORS[phase]),
          true,
        );
        harnessMaterials.push(material);
        harnessByPhase[phase] = material;
        if (harness.leadLandings[phase]) leadLandings[phase] = harness.leadLandings[phase];
        const mesh = new THREE.Mesh(geometry, material);
        makeSelectable(mesh, {
          id: `3d-harness-${phase}`,
          kind: 'harness',
          label: `Phase ${phase} wire · crossovers and drive lead`,
          role: 'One continuous wire: each coil’s finish crosses behind the stack to the next coil’s start, from the drive lead to the star point',
          phase,
        });
        harnessGroup?.add(mesh);
      });
      if (harness.neutralGeometry) {
        geometries.push(harness.neutralGeometry);
        const neutralMaterial = new THREE.MeshPhysicalMaterial({
          color: 0xdfe5ec,
          metalness: 0.35,
          roughness: 0.42,
          clearcoat: 0.3,
          transparent: true,
        });
        harnessMaterials.push(neutralMaterial);
        const neutral = new THREE.Mesh(harness.neutralGeometry, neutralMaterial);
        makeSelectable(neutral, {
          id: '3d-harness-star',
          kind: 'harness',
          label: 'Star point (wye)',
          role: 'Neutral junction tying the three phase tails together inside the motor',
        });
        harnessGroup.add(neutral);
      }
      geometries.push(harness.terminalGeometry);
      const terminalMaterial = new THREE.MeshPhysicalMaterial({
        color: 0x2b3442,
        metalness: 0.5,
        roughness: 0.4,
        clearcoat: 0.2,
        transparent: true,
      });
      harnessMaterials.push(terminalMaterial);
      const terminal = new THREE.Mesh(harness.terminalGeometry, terminalMaterial);
      makeSelectable(terminal, {
        id: '3d-harness-terminal',
        kind: 'harness',
        label: 'Drive lead terminal',
        role: 'Phase leads U · V · W exit here toward the motor drive',
      });
      harnessGroup.add(terminal);
      scene.add(harnessGroup);
    }

    const rotorGroup = new THREE.Group();
    const rotorCoreGroup = new THREE.Group();
    const rotorBellGroup = new THREE.Group();
    const pocketsGroup = new THREE.Group();
    const magnetsGroup = new THREE.Group();
    const shaftGroup = new THREE.Group();
    rotorCoreGroup.add(pocketsGroup);
    rotorGroup.add(rotorCoreGroup, rotorBellGroup, magnetsGroup, shaftGroup);
    rotorRef.current = rotorGroup;
    const outerRingMaterials = jointMotor ? [materials.jointRotor, materials.jointRotor] : [materials.rotorFace, materials.rotor];
    let core: THREE.Mesh;
    if (surface) {
      const coreGeometry = extrude(surface.steel, stackDepth, jointMotor ? rotorRadius * 0.006 : 0);
      geometries.push(coreGeometry);
      core = new THREE.Mesh(coreGeometry, outerRingMaterials);
    } else if (hondaIma) {
      const coreGeometry = annulusGeometry((config.rotor.ID_mm ?? 0) / 2, rotorRadius, stackDepth);
      geometries.push(coreGeometry);
      core = new THREE.Mesh(coreGeometry, materials.rotor);
    } else if (jointMotor) {
      // Its rim is in full view, so the edges are turned to catch the light, as on the landing page.
      const coreGeometry = turnedRing(magnetSeatRadius, rotorRadius, stackDepth, Math.min(rotorRadius * 0.006, (rotorRadius - magnetSeatRadius) * 0.25));
      geometries.push(coreGeometry);
      core = new THREE.Mesh(coreGeometry, materials.jointRotor);
    } else if (outerRotor) {
      // The back-iron ring round the stator. Extrude groups are the end faces
      // then the sides, so the grid again sits only on the end faces.
      const coreGeometry = annulusGeometry(magnetSeatRadius, rotorRadius, stackDepth);
      geometries.push(coreGeometry);
      core = new THREE.Mesh(coreGeometry, outerRingMaterials);
    } else {
      const coreGeometry = new THREE.CylinderGeometry(rotorRadius, rotorRadius, stackDepth, 96);
      coreGeometry.rotateX(Math.PI / 2);
      geometries.push(coreGeometry);
      // Material array: CylinderGeometry groups are side, top cap, bottom cap.
      // Only the caps carry the grid so the spin reads on the end faces while
      // the side keeps the plain (and for IPM, translucent) lamination finish.
      core = new THREE.Mesh(coreGeometry, [materials.rotor, materials.rotorFace, materials.rotorFace]);
    }
    makeSelectable(core, { id: '3d-rotor-core', kind: 'rotor', label: 'Rotor core', role: 'Rotating magnetic flux path' });
    if (!jointMotor) addEdges(core);
    rotorCoreGroup.add(core);

    const windingBounds = new THREE.Box3().setFromObject(windingsGroup);
    if (harnessGroup) windingBounds.union(new THREE.Box3().setFromObject(harnessGroup));
    // A joint motor's rotor is carried from behind instead, by a bell that clears the
    // rear wiring, so its stator, hub and windings show from the front.
    let rearBellDepth = 0;
    if (joint) {
      const rearBell = buildJointRearBell({
        outerRadius: rotorRadius,
        skirtInnerRadius: Number(surfacePreview?.metadata.magnet_iron_radius_mm ?? magnetSeatRadius),
        boreRadius: joint.bellBore,
        lipRadius: joint.bellLip,
        skirtDepth: Math.max(rotorRadius * 0.06, -windingBounds.min.z - stackDepth / 2 + rotorRadius * 0.014),
      }, { bell: materials.jointBell, accent: materials.jointGold });
      rearBellDepth = rearBell.depth;
      geometries.push(...rearBell.geometries);
      rearBell.group.position.z = -stackDepth / 2;
      makeSelectable(rearBell.group, {
        id: '3d-rear-bell',
        kind: 'rotor',
        label: 'Rear bell',
        role: 'Carries the rotor ring from behind and turns with it · vented · illustrative · not part of the EM model',
      });
      rotorCoreGroup.add(rearBell.group);
    }

    // An outer rotor is a cup: its can runs on past the stack and the coils' end
    // turns to an end bell clamped to the shaft, which is how the shaft turns
    // with it. The bell spins and explodes with the rotor core, with a separate
    // visibility toggle so the windings can be inspected through the open can.
    let bellOuterFaceZ = 0;
    if (outerRotor) {
      const bellThickness = jointMotor ? Math.max(0.8, rotorRadius * 0.045) : Math.max(0.6, capThickness);
      const bellRise = Math.max(bellThickness * 1.5, rotorRadius * 0.11);
      const bellInnerFaceZ = stackDepth / 2
        + (concentratedCoil?.axialOverhang ?? stackDepth * 0.08)
        + (jointMotor ? Math.max(0.5, rotorRadius * 0.018) : Math.max(0.8, rotorRadius * 0.045, bellThickness * 0.9));
      const canGeometry = annulusGeometry(Number(surfacePreview?.metadata.magnet_iron_radius_mm ?? magnetSeatRadius), rotorRadius, bellInnerFaceZ - stackDepth / 2);
      geometries.push(canGeometry);
      const can = new THREE.Mesh(canGeometry, outerRingMaterials);
      can.position.z = (stackDepth / 2 + bellInnerFaceZ) / 2;
      makeSelectable(can, { id: '3d-rotor-can', kind: 'rotor', label: 'Rotor can', role: 'The rotor ring carried on past the stack to its end bell' });
      addEdges(can);
      // On a joint motor it comes with the cover: without it, the rotor ends at the stack.
      (jointMotor ? rotorBellGroup : rotorCoreGroup).add(can);
      let bell: HousingBuild;
      if (jointMotor) {
        const cover = buildJointCover(
          { boreRadius: shaftRadius, outerRadius: rotorRadius, thickness: bellThickness },
          { cover: materials.jointCover, flange: materials.rotorBell, screw: materials.screw, socket: materials.screwSocket },
        );
        bellOuterFaceZ = bellInnerFaceZ + cover.height;
        bell = cover;
      } else {
        // Include the raised clamp hub when sizing the visible shaft extension.
        bellOuterFaceZ = bellInnerFaceZ + bellRise + bellThickness * 1.4;
        bell = buildRotorBell(
          { shaftRadius, rimInnerRadius: magnetSeatRadius * 0.86, outerRadius: rotorRadius, thickness: bellThickness, rise: bellRise },
          materials.rotorBell,
        );
      }
      geometries.push(...bell.geometries);
      bell.group.position.z = bellInnerFaceZ;
      makeSelectable(bell.group, {
        id: '3d-rotor-bell',
        kind: 'rotor',
        label: jointMotor ? 'Rotor cover · output flange' : 'Rotor bell',
        role: jointMotor
          ? 'Closes the outer rotor and turns with it; the driven link bolts to the raised flange · illustrative · not part of the EM model'
          : 'Closes the outer rotor and is clamped to the shaft, so the shaft turns with it · illustrative · not part of the EM model',
      });
      rotorBellGroup.add(bell.group);
    }

    // Fit each cup behind the actual end turns and crossovers. Rear wiring can
    // project further than the front windings, so each end has its own depth.
    const capClearance = Math.max(0.6, capThickness * 0.8);
    const driveCapCenterZ = fittedEndcaps && !outerRotor
      ? Math.max(stackDepth / 2, windingBounds.max.z) + capClearance + capThickness / 2
      : defaultCapCenterZ;
    const rearCapCenterZ = fittedEndcaps
      ? Math.max(stackDepth / 2, -windingBounds.min.z) + capClearance + capThickness / 2
      : defaultCapCenterZ;

    // Drive-end convention: the shaft runs long out the front face toward the
    // load, with only a short stub behind the rear bearing plane. Both ends are
    // measured off the cap's outer face so the shaft always passes through both
    // castings — a visible drive stub at the front, just enough to read as
    // supported at the rear.
    const shaftCapClearance = driveCapCenterZ + capThickness / 2 - stackDepth / 2;
    // A joint motor's tube stops at its output flange, just proud of it to centre the driven link.
    const shaftFrontOverhang = jointMotor ? bellOuterFaceZ - stackDepth / 2 + rotorRadius * 0.012 : Math.max(
      stackDepth * 0.34,
      shaftRadius * 1.6,
      shaftCapClearance + stackDepth * 0.28,
      outerRotor ? bellOuterFaceZ - stackDepth / 2 + stackDepth * 0.3 : 0,
    );
    // At the back it ends in the rear bell's bore, inside the housing's sleeve.
    const shaftRearStub = jointMotor
      ? rearBellDepth
      : rearCapCenterZ + capThickness / 2 - stackDepth / 2 + stackDepth * 0.06;
    if (hondaIma) {
      const mount = buildImaMount({
        rotorBoreRadius: (config.rotor.ID_mm ?? 0) / 2,
        motorRadius: outerRadius,
        stackDepth,
      }, materials.imaCarrier, materials.shaft);
      geometries.push(...mount.geometries);
      makeSelectable(mount.group, {
        id: '3d-ima-mount', kind: 'shaft', label: 'IMA mounting hub',
        role: 'Engine and torque-converter mounting flanges · no separate motor shaft or bearings · illustrative from ORNL Fig. 2.4',
      });
      shaftGroup.add(mount.group);
    } else {
      const shaftLength = stackDepth + shaftFrontOverhang + shaftRearStub;
      let shaftGeometry: THREE.BufferGeometry;
      if (jointMotor) {
        shaftGeometry = annulusGeometry(shaftRadius * 0.84, shaftRadius, shaftLength, shaftRadius * 0.03);
      } else {
        shaftGeometry = new THREE.CylinderGeometry(shaftRadius, shaftRadius, shaftLength, 64);
        shaftGeometry.rotateX(Math.PI / 2);
      }
      shaftGeometry.translate(0, 0, (shaftFrontOverhang - shaftRearStub) / 2);
      geometries.push(shaftGeometry);
      const shaft = new THREE.Mesh(shaftGeometry, materials.shaft);
      makeSelectable(shaft, {
        id: '3d-shaft',
        kind: 'shaft',
        label: jointMotor ? 'Hollow shaft' : 'Shaft',
        role: jointMotor ? 'Mechanical rotor support, open through the middle for the joint’s cables · illustrative' : 'Mechanical rotor support',
      });
      shaftGroup.add(shaft);
    }

    // The shaft carries no key: the mark on the drive-end bearing's turning race shows the rotation.

    const polePitch = (Math.PI * 2) / Math.max(1, config.rotor.pole_count);
    if (config.topology === 'SPM') {
      const magnetInnerRadius = outerRotor ? magnetSeatRadius - config.rotor.magnet_thickness_mm : rotorRadius;
      const magnetOuterRadius = outerRotor ? magnetSeatRadius : rotorRadius + config.rotor.magnet_thickness_mm;
      const magnetHalfSpan = Math.max(0.04, polePitch * Math.min(1, magnetPoleCoverage(config)) / 2);
      // One piece per pole, coloured by the pole it presents to the stator.
      const magnetGeometry = surface ? extrude(surface.magnet, stackDepth) : extrude(
        sectorShape(magnetInnerRadius, magnetOuterRadius, magnetHalfSpan),
        stackDepth * 0.91,
        Math.min(edgeBevel, config.rotor.magnet_thickness_mm * 0.12),
      );
      geometries.push(magnetGeometry);
      for (let pole = 0; pole < config.rotor.pole_count; pole += 1) {
        const northAtAirgap = pole % 2 === 0;
        const magnetUnit = new THREE.Group();
        const magnet = new THREE.Mesh(
          magnetGeometry,
          northAtAirgap ? materials.magnetNorth : materials.magnetSouth,
        );
        magnetUnit.rotation.z = pole * polePitch;
        makeSelectable(magnetUnit, {
          id: `3d-magnet-${pole + 1}`,
          kind: 'magnet',
          label: `Magnet ${northAtAirgap ? 'N' : 'S'} · pole ${pole + 1}`,
          role: `Permanent magnet · ${northAtAirgap ? 'north' : 'south'} pole faces the air gap`,
          poleIndex: pole + 1,
        });
        magnetUnit.add(magnet);
        magnetsGroup.add(magnetUnit);
        registerRadialExplosion(magnetUnit, pole * polePitch, (outerRotor ? -0.1 : 0.14) * rotorRadius);
      }
    } else if (config.rotor.ipm_topology === 'pyleecan_holem50') {
      // Experimental HoleM50 pockets have no parametric 3D model; the 2D
      // cross-section shows the solved geometry. The rotor core still renders.
    } else if (config.rotor.ipm_topology === 'v_shape') {
      const magnetDepth = Math.max(1, config.rotor.magnet_thickness_mm);
      const magnetAxialDepth = stackDepth * 0.92;
      const pocketAxialDepth = stackDepth * 0.98;
      const pocketClearance = Math.max(0.25, config.rotor.pocket_clearance_mm || 0);
      const angleOffset = config.rotor.magnet_angle_deg * Math.PI / 180;
      for (let pole = 0; pole < config.rotor.pole_count; pole += 1) {
        const poleAngle = pole * polePitch + angleOffset;
        for (const sideSign of [1, -1] as const) {
          const placement = vShapeMagnetPlacement(config, poleAngle, sideSign);
          const pocketGeometry = new THREE.BoxGeometry(
            placement.effectiveLengthMm + pocketClearance * 2,
            magnetDepth + pocketClearance * 2,
            pocketAxialDepth,
          );
          const magnetGeometry = new THREE.BoxGeometry(
            placement.effectiveLengthMm,
            magnetDepth,
            magnetAxialDepth,
          );
          geometries.push(pocketGeometry, magnetGeometry);
          const northAtAirgap = pole % 2 === 0;
          const pocket = new THREE.Mesh(pocketGeometry, materials.pocket);
          const magnetUnit = new THREE.Group();
          const magnet = new THREE.Mesh(
            magnetGeometry,
            northAtAirgap ? materials.magnetNorth : materials.magnetSouth,
          );
          pocket.position.set(placement.centerX, placement.centerY, 0);
          pocket.rotation.z = placement.axisAngleRad;
          pocket.renderOrder = 2;
          magnetUnit.position.set(placement.centerX, placement.centerY, 0);
          magnetUnit.rotation.z = placement.axisAngleRad;
          makeSelectable(pocket, {
            id: `3d-magnet-pocket-${pole + 1}-${placement.side}`,
            kind: 'rotor',
            label: `V magnet pocket ${placement.side} · pole ${pole + 1}`,
            role: 'Lamination cavity and insertion clearance around the buried magnet',
            poleIndex: pole + 1,
          });
          makeSelectable(magnetUnit, {
            id: `3d-magnet-${pole + 1}-${placement.side}`,
            kind: 'magnet',
            label: `V magnet ${placement.side} · ${northAtAirgap ? 'N' : 'S'} · pole ${pole + 1}`,
            role: `Buried permanent magnet · ${northAtAirgap ? 'north' : 'south'} pole faces the air gap`,
            poleIndex: pole + 1,
          });
          addEdges(pocket, 0x0b1220);
          addEdges(magnet, northAtAirgap ? 0x7f1d1d : 0x1e3a8a);
          pocketsGroup.add(pocket);
          magnetUnit.add(magnet);
          magnetsGroup.add(magnetUnit);
          registerRadialExplosion(magnetUnit, poleAngle, rotorRadius * 0.16);
        }
      }
    } else if (config.rotor.flat_buried_magnet_shape === 'legacy_arc') {
      const magnetCenterRadius = publicFlatIpmMagnetCenterRadiusMm(config);
      const magnetInnerRadius = magnetCenterRadius - config.rotor.magnet_thickness_mm / 2;
      const magnetOuterRadius = magnetCenterRadius + config.rotor.magnet_thickness_mm / 2;
      const magnetHalfSpan = magnetCenterRadius > 0
        ? config.rotor.magnet_width_mm / (2 * magnetCenterRadius)
        : 0;
      const magnetGeometry = extrude(
        sectorShape(magnetInnerRadius, magnetOuterRadius, magnetHalfSpan),
        stackDepth * 0.92,
      );
      geometries.push(magnetGeometry);
      const angleOffset = config.rotor.magnet_angle_deg * Math.PI / 180;
      for (let pole = 0; pole < config.rotor.pole_count; pole += 1) {
        const angle = pole * polePitch + angleOffset;
        const magnet = new THREE.Mesh(
          magnetGeometry,
          pole % 2 === 0 ? materials.magnetNorth : materials.magnetSouth,
        );
        magnet.rotation.z = angle;
        makeSelectable(magnet, {
          id: `3d-magnet-${pole + 1}`,
          kind: 'magnet',
          label: `Legacy curved magnet ${pole % 2 === 0 ? 'N' : 'S'} · pole ${pole + 1}`,
          role: 'Compatibility geometry retained from a pre-v4 project',
          poleIndex: pole + 1,
        });
        addEdges(magnet, pole % 2 === 0 ? 0x7f1d1d : 0x1e3a8a);
        magnetsGroup.add(magnet);
        registerRadialExplosion(magnet, angle, rotorRadius * 0.16);
      }
    } else {
      const magnetWidth = config.rotor.magnet_width_mm;
      const magnetDepth = config.rotor.magnet_thickness_mm;
      const pocketClearance = config.rotor.pocket_clearance_mm ?? 0;
      const magnetCenterRadius = publicFlatIpmMagnetCenterRadiusMm(config);
      const magnetGeometry = new THREE.BoxGeometry(magnetWidth, magnetDepth, stackDepth * 0.92);
      const pocketGeometry = new THREE.BoxGeometry(
        magnetWidth + pocketClearance * 2,
        magnetDepth + pocketClearance * 2,
        stackDepth * 0.98,
      );
      geometries.push(magnetGeometry, pocketGeometry);
      const angleOffset = config.rotor.magnet_angle_deg * Math.PI / 180;
      for (let pole = 0; pole < config.rotor.pole_count; pole += 1) {
        const angle = pole * polePitch + angleOffset;
        const magnet = new THREE.Mesh(magnetGeometry, pole % 2 === 0 ? materials.magnetNorth : materials.magnetSouth);
        const pocket = new THREE.Mesh(pocketGeometry, materials.pocket);
        magnet.position.set(
          Math.cos(angle) * magnetCenterRadius,
          Math.sin(angle) * magnetCenterRadius,
          0,
        );
        magnet.rotation.z = angle + Math.PI / 2;
        pocket.position.copy(magnet.position);
        pocket.rotation.copy(magnet.rotation);
        pocket.renderOrder = 2;
        makeSelectable(pocket, {
          id: `3d-magnet-pocket-${pole + 1}`,
          kind: 'rotor',
          label: `Buried magnet pocket · pole ${pole + 1}`,
          role: 'Lamination cavity and insertion clearance around the buried magnet',
          poleIndex: pole + 1,
        });
        makeSelectable(magnet, { id: `3d-magnet-${pole + 1}`, kind: 'magnet', label: `Buried magnet ${pole % 2 === 0 ? 'N' : 'S'} · pole ${pole + 1}`, role: 'Permanent-magnet field source', poleIndex: pole + 1 });
        addEdges(pocket, 0x0b1220);
        addEdges(magnet, pole % 2 === 0 ? 0x7f1d1d : 0x1e3a8a);
        pocketsGroup.add(pocket);
        magnetsGroup.add(magnet);
        registerRadialExplosion(magnet, angle, rotorRadius * 0.16);
      }
    }
    scene.add(rotorGroup);

    // Bearings and end caps — illustrative housing, not solved geometry. Every
    // group hangs off the scene rather than rotorGroup: a bolted cap and a
    // stationary outer race do not turn with the rotor. Each END gets its own
    // pair of groups so the drive-end cap and bearing come off the front with
    // the shaft while the rear pair comes off the back — a teardown pulls each
    // cap off its own end rather than stacking both behind the stator.
    const driveBearingGroup = new THREE.Group();
    const driveEndcapGroup = new THREE.Group();
    const rearBearingGroup = new THREE.Group();
    const rearEndcapGroup = new THREE.Group();
    const statorMountGroup = new THREE.Group();
    const bearingRigs: BearingAnimationRig[] = [];
    const jointHub = joint && buildJointHub(
      { boreRadius: yokeOuterRadius, radii: joint, motorRadius: rotorRadius, depth: stackDepth + rotorRadius * 0.028 },
      { hub: materials.jointHub, screw: materials.jointHubScrew, socket: materials.jointHub },
    );
    // A joint motor's bearings sit side by side in its hub's flange.
    const bearingWidth = jointHub ? jointHub.flangeDepth * 0.44 : stackDepth * 0.13;
    const bearingZ = (zSign: number) => (jointHub
      ? jointHub.flangeZ + zSign * jointHub.flangeDepth * 0.25
      : zSign * (outerRotor ? stackDepth / 2 - bearingWidth * 0.7 : zSign > 0 ? driveCapCenterZ : rearCapCenterZ));
    const hubBearingOuterRadius = joint ? joint.flangeInner : Math.min(yokeOuterRadius * 0.98, shaftRadius * 2.4);
    // Cups lap the stack's edge: the stator on an inrunner, or the rotating can
    // on an outrunner. A small radial gap keeps the skirt clear of that body.
    const capRadialClearance = Math.max(0.3, outerRadius * 0.018);
    const capWallThickness = Math.max(0.6, outerRadius * 0.035);
    const capSkirtInnerRadius = outerRadius + capRadialClearance;
    const fittedCapRadius = capSkirtInnerRadius + capWallThickness;
    (hondaIma ? [] : [1, -1]).forEach((zSign) => {
      const isDriveEnd = zSign > 0;
      const end = isDriveEnd ? 'drive' : 'non-drive';
      const endCapCenterZ = isDriveEnd ? driveCapCenterZ : rearCapCenterZ;

      const bearing = buildBearing(
        outerRotor
          ? { boreRadius: shaftRadius, outerRadius: hubBearingOuterRadius, width: bearingWidth }
          : { boreRadius: shaftRadius, outerRadius: capBoreRadius, width: bearingWidth },
        {
          race: materials.bearingRace,
          ball: materials.bearingBall,
          cage: materials.bearingCage,
          motionMark: materials.bearingMotionMark,
          seal: materials.bearingSeal,
          sealLip: materials.bearingSealLip,
        },
      );
      geometries.push(...bearing.geometries);
      bearingRigs.push(bearing);
      // Seated in the cap bore, inboard of the cap's outer face — the bearing
      // never hangs off the shaft outside the casting. An outer rotor's shaft
      // runs through the stator hub, so its bearings sit in the hub bore.
      bearing.group.position.z = bearingZ(zSign);
      makeSelectable(bearing.group, {
        id: `3d-bearing-${end}`,
        kind: 'bearing',
        label: `Bearing · ${end} end`,
        role: outerRotor
          ? 'Outer race fixed in the stator hub · inner race follows shaft · balls roll in a slower cage · illustrative'
          : 'Outer race fixed to end cap · inner race follows shaft · balls roll in a slower cage · illustrative',
      });
      (isDriveEnd ? driveBearingGroup : rearBearingGroup).add(bearing.group);

      if (outerRotor && isDriveEnd) return;
      if (joint) {
        // The housing starts behind the rear bell. Its sleeve runs on through the bell's
        // bore to a ring bolted behind the stator hub, which is how the stator stays still.
        const gap = rotorRadius * 0.012;
        const openEdge = stackDepth / 2 + rearBellDepth + gap;
        const mountDepth = rotorRadius * 0.022;
        const mountFront = stackDepth / 2 + rotorRadius * 0.014;
        const lead = leadLandings.B ?? leadLandings.A ?? new THREE.Vector3(-1, 0, 0);
        const mountGeometry = turnedRing(joint.sleeveInner, joint.hubScrews, mountDepth, rotorRadius * 0.003);
        geometries.push(mountGeometry);
        const mount = new THREE.Mesh(mountGeometry, materials.jointMachined);
        mount.position.z = -(mountFront + mountDepth / 2);
        makeSelectable(mount, {
          id: '3d-stator-mount',
          kind: 'endcap',
          label: 'Stator mount ring',
          role: 'Joins the stator hub to the rear housing’s sleeve · illustrative · not part of the EM model',
        });
        statorMountGroup.add(mount);
        const housing = buildJointHousing({
          boreRadius: joint.sleeveInner,
          sleeveRadius: joint.sleeveOuter,
          outerRadius: rotorRadius,
          innerDepth: 0,
          sleeveReach: openEdge - mountFront - mountDepth,
          connectorAngle: Math.atan2(lead.y, lead.x),
        }, {
          body: materials.jointHousing, machined: materials.jointMachined, screw: materials.screw, socket: materials.screwSocket,
          accent: materials.jointAccent, connector: materials.connector, contact: materials.contact,
        });
        geometries.push(...housing.geometries);
        // Mirrored, so its back faces away from the stack.
        housing.group.scale.z = -1;
        housing.group.position.z = -openEdge;
        makeSelectable(housing.group, {
          id: '3d-endcap-non-drive',
          kind: 'endcap',
          label: 'Rear housing · stator mount',
          role: 'Fixes the stator to the joint, closes the back and carries the phase connector · illustrative · not part of the EM model',
        });
        makeSelectable(housing.connector, {
          id: '3d-phase-connector',
          kind: 'harness',
          label: 'Phase connector · U V W',
          role: 'One pin for each motor phase, where the cable from the motor drive plugs in · illustrative · not part of the EM model',
        });
        rearEndcapGroup.add(housing.group);
        return;
      }
      const capMaterial = isDriveEnd ? materials.endcap : materials.endcapRear;
      const cap = buildEndCap({
        boreRadius: outerRotor ? shaftRadius * 1.3 : capBoreRadius,
        outerRadius: fittedEndcaps ? fittedCapRadius : outerRadius,
        thickness: capThickness,
        hubDepth: outerRotor ? rearCapCenterZ - stackDepth / 2 : stackDepth * 0.1,
      }, capMaterial);
      if (fittedEndcaps) {
        const skirtOverlap = Math.min(capThickness * 0.4, stackDepth * 0.04);
        const skirtDepth = endCapCenterZ - capThickness / 2 - stackDepth / 2 + skirtOverlap;
        const skirtGeometry = annulusGeometry(
          capSkirtInnerRadius, fittedCapRadius, skirtDepth,
          Math.min(capThickness * 0.1, capWallThickness * 0.2),
        );
        cap.geometries.push(skirtGeometry);
        const skirt = new THREE.Mesh(skirtGeometry, capMaterial);
        // Local -z is inboard; the rear cap is mirrored below, as is its hub.
        skirt.position.z = -capThickness / 2 - skirtDepth / 2;
        addEdges(skirt);
        cap.group.add(skirt);
      }
      if (outerRotor) {
        // Bolt holes through the stator mount, where it fixes to the frame.
        const holeRadius = Math.max(0.3, fittedCapRadius * 0.035);
        const holeGeometry = new THREE.CylinderGeometry(holeRadius, holeRadius, capThickness * 1.04, 20);
        holeGeometry.rotateX(Math.PI / 2);
        cap.geometries.push(holeGeometry);
        // Disposed with the rest when the scene is torn down (scene.traverse).
        const holeMaterial = new THREE.MeshStandardMaterial({ color: 0x0b1220, roughness: 0.9 });
        const holeRadiusPosition = (hubBearingOuterRadius + fittedCapRadius) / 2 + fittedCapRadius * 0.12;
        for (let hole = 0; hole < 4; hole += 1) {
          const angle = Math.PI / 4 + (hole * Math.PI) / 2;
          const mesh = new THREE.Mesh(holeGeometry, holeMaterial);
          mesh.position.set(holeRadiusPosition * Math.cos(angle), holeRadiusPosition * Math.sin(angle), 0);
          cap.group.add(mesh);
        }
      }
      geometries.push(...cap.geometries);
      // Mirror the casting so both hubs reach inboard toward the stack.
      cap.group.scale.z = zSign;
      cap.group.position.z = zSign * endCapCenterZ;
      makeSelectable(cap.group, {
        id: `3d-endcap-${end}`,
        kind: 'endcap',
        label: outerRotor ? 'Stator mount · non-drive end' : `End cap · ${end} end`,
        role: outerRotor
          ? 'Bolts the stator hub to the frame · illustrative · not part of the EM model'
          : 'Bolted end housing carrying the bearing · illustrative · not part of the EM model',
      });
      (isDriveEnd ? driveEndcapGroup : rearEndcapGroup).add(cap.group);
    });
    bearingRigsRef.current = bearingRigs;
    scene.add(driveBearingGroup, driveEndcapGroup, rearBearingGroup, rearEndcapGroup, statorMountGroup);
    if (jointHub) {
      geometries.push(...jointHub.geometries);
      makeSelectable(jointHub.group, {
        id: '3d-stator-hub',
        kind: 'stator',
        label: 'Stator hub',
        role: 'Fixed ring the stator is pressed onto, bolted to the joint; its flange holds the shaft bearings · illustrative',
      });
      statorGroup.add(jointHub.group);
    } else if (outerRotor && yokeOuterRadius - hubBearingOuterRadius > 0.2) {
      // The stator is pressed onto a fixed tube that carries both bearings, so
      // the shaft turns inside a stationary stator.
      const tubeGeometry = annulusGeometry(hubBearingOuterRadius, yokeOuterRadius, stackDepth);
      geometries.push(tubeGeometry);
      const tube = new THREE.Mesh(tubeGeometry, materials.endcapRear);
      makeSelectable(tube, {
        id: '3d-stator-hub',
        kind: 'stator',
        label: 'Stator hub · bearing tube',
        role: 'Fixed sleeve the stator is pressed onto; it holds both shaft bearings · illustrative',
      });
      addEdges(tube);
      statorGroup.add(tube);
    }

    // The air gap is a volume between two coaxial cylindrical surfaces, not a
    // single circular wire. Draw the complete annular sleeve across the stack.
    const airgapGeometry = outerRotor
      ? annulusGeometry(
        statorInnerRadius,
        magnetSeatRadius - (config.topology === 'SPM' ? config.rotor.magnet_thickness_mm : 0),
        stackDepth * 0.96,
      )
      : annulusGeometry(
        rotorRadius + (config.topology === 'SPM' ? config.rotor.magnet_thickness_mm : 0),
        statorInnerRadius,
        stackDepth * 0.96,
      );
    geometries.push(airgapGeometry);
    const airgapMaterial = new THREE.MeshPhysicalMaterial({
      color: 0x5ee7f7,
      emissive: 0x063a42,
      metalness: 0,
      roughness: 0.18,
      transparent: true,
      opacity: 0.14,
      clearcoat: 0.8,
      clearcoatRoughness: 0.1,
      depthWrite: false,
      side: THREE.DoubleSide,
    });
    const airgap = new THREE.Mesh(airgapGeometry, airgapMaterial);
    makeSelectable(airgap, { id: '3d-airgap', kind: 'airgap', label: 'Air gap', role: 'Magnetic clearance region' });
    addEdges(airgap, 0x5ee7f7);
    scene.add(airgap);

    // Optional tutorial operating-point 3D visual (curved torque push ring + stall hold jaws on the front shaft).
    const operatingGroup = new THREE.Group();
    operatingGroup.visible = false;
    // On the shaft's front end, or just clear of a joint motor's closed cover.
    const opZ = stackDepth / 2 + (jointMotor ? shaftFrontOverhang + outerRadius * 0.04 : shaftFrontOverhang * 0.86);
    const torqueRingR = Math.max(shaftRadius * 1.85, Math.min(rotorRadius * 0.56, shaftRadius * 2.25));
    const torqueTubeR = Math.max(0.7, outerRadius * 0.015);
    const opArcSpan = Math.PI * 0.56;
    const torqueArcMaterial = new THREE.MeshStandardMaterial({
      color: 0xfbbf24,
      emissive: 0xf59e0b,
      emissiveIntensity: 0.55,
      roughness: 0.25,
      metalness: 0.15,
    });
    const torqueArcGeo = extrude(
      sectorShape(torqueRingR - torqueTubeR, torqueRingR + torqueTubeR, opArcSpan / 2),
      torqueTubeR * 1.9,
      torqueTubeR * 0.25,
    );
    const torqueConeGeo = new THREE.ConeGeometry(torqueTubeR * 2.6, torqueTubeR * 6.2, 16);
    geometries.push(torqueArcGeo, torqueConeGeo);
    for (const startRad of [Math.PI * 0.22, Math.PI * 1.22]) {
      // Clockwise when viewed from +Z: startRad -> startRad - opArcSpan (sectorShape is centered on 0).
      const arcCenter = startRad - opArcSpan / 2;
      const arcMesh = new THREE.Mesh(torqueArcGeo, torqueArcMaterial);
      arcMesh.position.z = opZ;
      arcMesh.rotation.z = arcCenter;
      arcMesh.raycast = () => {};
      operatingGroup.add(arcMesh);

      const tipAngle = startRad - opArcSpan;
      const cone = new THREE.Mesh(torqueConeGeo, torqueArcMaterial);
      cone.position.set(Math.cos(tipAngle) * torqueRingR, Math.sin(tipAngle) * torqueRingR, opZ);
      // Cone points along +Y locally; clockwise tangent at angle θ is (sin θ, -cos θ), i.e., rotation.z = θ - π.
      cone.rotation.z = tipAngle - Math.PI;
      cone.raycast = () => {};
      operatingGroup.add(cone);
    }
    const clampGroup = new THREE.Group();
    const clampMaterial = new THREE.MeshStandardMaterial({
      color: 0x67e8f9,
      emissive: 0x22d3ee,
      emissiveIntensity: 0.55,
      roughness: 0.28,
      metalness: 0.2,
    });
    const clampR = Math.max(shaftRadius * 1.14, shaftRadius + torqueTubeR * 1.2);
    const clampArcGeo = extrude(
      sectorShape(clampR - torqueTubeR * 0.75, clampR + torqueTubeR * 0.75, Math.PI * 0.2),
      torqueTubeR * 1.9,
      torqueTubeR * 0.2,
    );
    const clampLugGeo = new THREE.BoxGeometry(torqueTubeR * 3.6, torqueTubeR * 1.6, torqueTubeR * 1.6);
    geometries.push(clampArcGeo, clampLugGeo);
    for (const centerRad of [0, Math.PI]) {
      const jaw = new THREE.Mesh(clampArcGeo, clampMaterial);
      jaw.position.z = opZ;
      jaw.rotation.z = centerRad;
      jaw.raycast = () => {};
      clampGroup.add(jaw);

      const lug = new THREE.Mesh(clampLugGeo, clampMaterial);
      lug.position.set(Math.cos(centerRad) * (clampR + torqueTubeR * 2.4), Math.sin(centerRad) * (clampR + torqueTubeR * 2.4), opZ);
      lug.rotation.z = centerRad;
      lug.raycast = () => {};
      clampGroup.add(lug);
    }
    operatingGroup.add(clampGroup);
    scene.add(operatingGroup);

    scene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      object.castShadow = true;
      object.receiveShadow = true;
    });

    const chipTextures: THREE.CanvasTexture[] = [];

    // Sleek Retina vector CAD callouts for the exploded view (replaces bulky
    // 3D sprite pills with crisp hairline leader lines & zero-overlap rails).
    let currentExplodeEased = 0;
    const bearingOuterR = outerRotor ? hubBearingOuterRadius : capBoreRadius;
    const endcapOuterR = fittedEndcaps && !jointMotor ? fittedCapRadius : outerRadius;
    const statorOuterR = outerRotor ? statorInnerRadius : outerRadius;
    const airgapOuterR = outerRotor ? magnetSeatRadius : statorInnerRadius;
    const rearBearingLocalZ = bearingZ(-1);
    const driveBearingLocalZ = bearingZ(1);
    const magnetBaseOuterR = config.topology === 'SPM'
      ? (outerRotor ? magnetSeatRadius : rotorRadius + config.rotor.magnet_thickness_mm)
      : rotorRadius * 0.92;
    const magnetRadialSpread = config.topology === 'SPM'
      ? (outerRotor ? -0.1 : 0.14) * rotorRadius
      : 0.16 * rotorRadius;
    const windingBaseOuterR = outerRotor ? statorInnerRadius : yokeInnerRadius;
    const shaftAnchorR = hondaIma
      ? Math.min(((config.rotor.ID_mm ?? 0) / 2) * 0.98, outerRadius * 0.85)
      : shaftRadius;

    // How many station steps each part of a joint motor moves when it is taken apart.
    // It comes apart as it is built: the stator with its windings out of the open
    // front, the rotor off the back with its bell. The cover and shaft leave ahead of
    // the stator, and the housing draws its sleeve out through the bell.
    const jointStations: ReadonlyArray<[THREE.Object3D, number]> = [
      [rearEndcapGroup, -5], [rotorCoreGroup, -2.6], [magnetsGroup, -1.35], [airgap, 0], [windingsGroup, 1.5],
      ...(harnessGroup ? [[harnessGroup, 1.5] as [THREE.Object3D, number]] : []), [statorMountGroup, 2.3], [rearBearingGroup, 2.6],
      [statorGroup, 3.2], [teethGroup, 3.2], [driveBearingGroup, 4], [rotorBellGroup, 4.8], [shaftGroup, 7],
    ];
    const explodedStation = (part: THREE.Object3D) => jointStations.find(([group]) => group === part)?.[1] ?? 0;

    // Declare parts in strict rear (-Z) to front (+Z) order so lanes strictly
    // alternate top / bottom with zero crossed leader lines on any motor layout.
    type MotorCalloutEntry = {
      text: string;
      tone: 'amber' | 'cyan';
      follows: THREE.Object3D;
      baseZ: number;
      getRadius: () => number;
    };
    const rawCalloutEntries: MotorCalloutEntry[] = [];
    if (!hondaIma) {
      rawCalloutEntries.push(
        { text: jointMotor ? 'Rear housing' : outerRotor ? 'Stator mount' : 'End cap', tone: 'cyan', follows: rearEndcapGroup, baseZ: jointMotor ? -(stackDepth / 2 + rearBellDepth) : -rearCapCenterZ, getRadius: () => endcapOuterR },
        { text: 'Bearing', tone: 'cyan', follows: rearBearingGroup, baseZ: rearBearingLocalZ, getRadius: () => bearingOuterR },
      );
    }
    rawCalloutEntries.push({ text: 'Stator', tone: 'amber', follows: statorGroup, baseZ: 0, getRadius: () => statorOuterR });
    if (harnessGroup) {
      const harnessLocalZ = -(stackDepth / 2 + (concentratedCoil?.axialOverhang ?? stackDepth * 0.14) * 1.12);
      const harnessRadius = outerRotor ? yokeOuterRadius : (yokeInnerRadius + outerRadius) * 0.52;
      rawCalloutEntries.push({ text: 'Phase links', tone: 'amber', follows: harnessGroup, baseZ: harnessLocalZ, getRadius: () => harnessRadius });
    }
    rawCalloutEntries.push(
      {
        text: 'Windings',
        tone: 'amber',
        follows: windingsGroup,
        baseZ: 0,
        getRadius: () => (!concentratedCoil && slotBlocks.length > 0 && !slotBlocks[0].visible
          ? windingBaseOuterR
          : windingBaseOuterR + outerRadius * 0.14 * currentExplodeEased),
      },
      { text: 'Air gap', tone: 'cyan', follows: airgap, baseZ: 0, getRadius: () => airgapOuterR },
      {
        text: 'Magnets',
        tone: 'amber',
        follows: magnetsGroup,
        baseZ: 0,
        getRadius: () => Math.max(shaftRadius, magnetBaseOuterR + magnetRadialSpread * currentExplodeEased),
      },
      { text: jointMotor ? 'Rotor + rear bell' : outerRotor ? 'Rotor can' : 'Rotor core', tone: 'amber', follows: rotorCoreGroup, baseZ: 0, getRadius: () => rotorRadius },
    );
    if (outerRotor) {
      rawCalloutEntries.push({ text: jointMotor ? 'Rotor cover' : 'Rotor bell', tone: 'cyan', follows: rotorBellGroup, baseZ: bellOuterFaceZ, getRadius: () => rotorRadius });
    }
    rawCalloutEntries.push({ text: hondaIma ? 'Mounting hub' : jointMotor ? 'Hollow shaft' : 'Shaft', tone: 'cyan', follows: shaftGroup, baseZ: 0, getRadius: () => shaftAnchorR });
    if (!hondaIma) {
      rawCalloutEntries.push({ text: 'Bearing', tone: 'cyan', follows: driveBearingGroup, baseZ: driveBearingLocalZ, getRadius: () => bearingOuterR });
      if (!outerRotor) {
        rawCalloutEntries.push({ text: 'End cap', tone: 'cyan', follows: driveEndcapGroup, baseZ: driveCapCenterZ, getRadius: () => endcapOuterR });
      }
    }

    if (jointMotor) rawCalloutEntries.sort((a, b) => explodedStation(a.follows) - explodedStation(b.follows));

    const cadCalloutSpecs: CadCalloutSpec[] = rawCalloutEntries.map((entry, idx) => {
      const lane: 'top' | 'bottom' = idx % 2 === 0 ? 'top' : 'bottom';
      const ySign = lane === 'top' ? 1 : -1;
      return {
        text: entry.text,
        lane,
        tone: entry.tone,
        getAnchor: (out) => {
          if (!isVisibleThrough(entry.follows)) return false;
          out.set(0, ySign * entry.getRadius(), entry.baseZ + entry.follows.position.z);
          return true;
        },
      };
    });
    const cadCalloutNodes: CadCalloutNode[] = calloutSvgRef.current
      ? buildCadCallouts(calloutSvgRef.current, cadCalloutSpecs)
      : [];

    // Slot, tooth and coil-side chips on the stack's end face, for the Overlay toggles.
    const overlayLabels: Array<{ sprite: THREE.Sprite; kind: keyof Motor3DOverlays }> = [];
    const slotTotal = Math.max(1, config.stator.slot_count);
    const slotBackRadius = outerRotor ? yokeOuterRadius : yokeInnerRadius;
    const yokeFarRadius = outerRotor ? yokeInnerRadius : outerRadius;
    const along = (from: number, to: number, share: number) => from + (to - from) * share;
    const labelHeight = THREE.MathUtils.clamp(
      (Math.PI * 2 * along(statorInnerRadius, slotBackRadius, 0.5)) / slotTotal * 0.42,
      outerRadius * 0.03,
      outerRadius * 0.07,
    );
    const addOverlayLabel = (kind: keyof Motor3DOverlays, text: string, angle: number, radius: number, stroke?: string) => {
      const { sprite, texture } = makeChipSprite(text, stroke);
      if (texture) chipTextures.push(texture);
      sprite.material.opacity = 1;
      sprite.scale.set(labelHeight * (sprite.userData.aspect as number), labelHeight, 1);
      sprite.position.set(Math.cos(angle) * radius, Math.sin(angle) * radius, stackDepth / 2);
      sprite.visible = false;
      sprite.raycast = () => {};
      scene.add(sprite);
      overlayLabels.push({ sprite, kind });
    };
    for (let slot = 0; slot < config.stator.slot_count; slot += 1) {
      addOverlayLabel('slots', String(slot + 1), slot * slotPitch, along(statorInnerRadius, slotBackRadius, 0.5), 'rgba(255, 255, 255, 0.34)');
      addOverlayLabel('teeth', `T${slot + 1}`, (slot + 0.5) * slotPitch, along(statorInnerRadius, slotBackRadius, 0.8), 'rgba(255, 255, 255, 0.34)');
    }
    // Coil sides sit on the yoke behind their slot; a second side in the slot steps further back.
    // The layout comes with the preview, after the scene is built, so its chips are made when it arrives.
    let labelledLayout: WindingSide[] | null = null;
    const syncWindingLabels = (layout: WindingSide[] | null) => {
      if (layout === labelledLayout) return;
      labelledLayout = layout;
      for (let index = overlayLabels.length - 1; index >= 0; index -= 1) {
        const { sprite, kind } = overlayLabels[index];
        if (kind !== 'windings') continue;
        scene.remove(sprite);
        sprite.material.map?.dispose();
        sprite.material.dispose();
        overlayLabels.splice(index, 1);
      }
      const sidesPlaced = new Map<number, number>();
      (layout ?? []).forEach((side) => {
        const placed = sidesPlaced.get(side.slot_index) ?? 0;
        sidesPlaced.set(side.slot_index, placed + 1);
        addOverlayLabel(
          'windings',
          `${side.phase}${side.direction === 'in' ? '+' : '\u2212'}`,
          side.slot_index * slotPitch,
          along(slotBackRadius, yokeFarRadius, Math.min(0.9, 0.3 + placed * 0.45)),
          PUBLIC_PHASE_COLORS[side.phase],
        );
      });
    };

    // A distributed winding drawn coil by coil, as the backend lays it out: each coil
    // is a wound loop through its two slots with an end turn over each end of the stack.
    // The coil list comes with the preview, after the scene is built.
    let builtCoils = '';
    const distributedCoils: THREE.Mesh[] = [];
    const syncDistributedCoils = (coils: PublicWindingCoil[] | null, wireDiameter: number | null, strandsInHand: number) => {
      if (concentratedCoil || (slotted && !slotWindow)) return;
      const spanning = (coils ?? []).filter((coil) => !coil.tooth_wound && coil.slot_in !== coil.slot_out);
      const signature = JSON.stringify([spanning, wireDiameter, strandsInHand]);
      if (signature === builtCoils) return;
      builtCoils = signature;
      distributedCoils.splice(0).forEach((mesh) => {
        windingsGroup.remove(mesh);
        mesh.geometry.dispose();
      });
      slotBlocks.forEach((block) => { block.visible = spanning.length === 0; });
      if (spanning.length === 0) return;
      const boreEnd = slotWindow ? (outerRotor ? slotWindow.end : slotWindow.start)
        : outerRotor ? statorInnerRadius - 1.2 : statorInnerRadius + 1.2;
      const yokeEnd = slotWindow ? (outerRotor ? slotWindow.start : slotWindow.end) : outerRotor
        ? Math.min(statorInnerRadius - 2, yokeInnerRadius + 1)
        : Math.max(statorInnerRadius + 2, yokeInnerRadius - 1);
      const middle = (boreEnd + yokeEnd) / 2;
      // Two coil sides share a slot in a two-layer winding: the side going in takes the yoke half, the one coming out the bore half.
      const sidesInSlot = new Map<number, number>();
      spanning.forEach((coil) => [coil.slot_in, coil.slot_out].forEach((slot) => sidesInSlot.set(slot, (sidesInSlot.get(slot) ?? 0) + 1)));
      const twoLayer = Math.max(...sidesInSlot.values()) > 1;
      const coilMaterials = { A: materials.coilA, B: materials.coilB, C: materials.coilC };
      // With two coil sides in a slot, each side holds half the slot's turns (backend/gmsh_solver.py
      // _coil_side_turn_fraction), so each drawn coil carries half of Turns / Coil.
      const turnsPerDrawnCoil = Math.max(1, Math.round(config.winding.turns_per_coil / (twoLayer ? 2 : 1)));
      spanning.forEach((coil) => {
        const { geometry: coilGeometry, strandCount } = buildDistributedCoil({
          slotInAngle: coil.slot_in * slotPitch,
          slotOutAngle: coil.slot_out * slotPitch,
          inBand: twoLayer ? [middle, yokeEnd] : [boreEnd, yokeEnd],
          outBand: twoLayer ? [boreEnd, middle] : [boreEnd, yokeEnd],
          slotHalfWidth: slotWindow?.halfWidth,
          slotHalfAngle: Math.max(0.04, slotPitch * 0.18),
          stackHalf: stackDepth / 2,
          yokeSide: outerRotor ? -1 : 1,
          turns: turnsPerDrawnCoil,
          turnDiameter: wireDiameter ?? undefined,
          yokeRoom: Math.abs(yokeFarRadius - yokeEnd) - 2,
          // About 800 loops over the whole winding, at most 24 a coil as the tooth coils draw.
          maxStrands: Math.max(6, Math.min(24, Math.floor(800 / spanning.length))),
        });
        const mesh = new THREE.Mesh(coilGeometry, coilMaterials[coil.phase]);
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        makeSelectable(mesh, {
          id: `3d-winding-coil-${coil.coil_index + 1}`,
          kind: 'winding',
          label: `Coil ${coil.coil_index + 1} · phase ${coil.phase} · slots ${coil.slot_in + 1} to ${coil.slot_out + 1}`,
          role: 'Distributed coil: two slot sides joined by an end turn at each end of the stack',
          slotIndex: coil.slot_in + 1,
          phase: coil.phase,
          windingModel: `${turnsPerDrawnCoil} turns in this coil${twoLayer ? ' (half the slot)' : ''} · drawn as ${strandCount} wire loops${strandsInHand > 1 ? ` · each turn is ${strandsInHand} strands in hand` : ''}${slotWindow ? ' · schematic wire size fitted to the slot' : ''}`,
        });
        windingsGroup.add(mesh);
        distributedCoils.push(mesh);
      });
    };

    // Coil colours, Phases and Tooth poles recolour materials in place, so no toggle rebuilds the scene.
    const plainCoil = new THREE.Color(renderTargetColor(PUBLIC_MOTOR_COLORS.winding));
    const toothBase = materials.tooth.color.clone();
    const northPole = new THREE.Color(renderTargetColor(PUBLIC_MOTOR_COLORS.magnetNorth));
    const southPole = new THREE.Color(renderTargetColor(PUBLIC_MOTOR_COLORS.magnetSouth));
    const phaseTints = (['A', 'B', 'C'] as const).map((phase) => (
      [materials[`coil${phase}`], materials[`phase${phase}`], harnessByPhase[phase]]
        .filter((material): material is THREE.MeshPhysicalMaterial => Boolean(material))
        .map((material) => ({ material, base: material.color.clone() }))
    ));
    const applyDisplay = () => {
      const shown = displayRef.current;
      syncWindingLabels(shown.windingLayout);
      syncDistributedCoils(shown.windingCoils, shown.turnDiameter, shown.strandsInHand);
      const drive = shown.phaseDrive;
      const currents = (shown.showPhases || shown.showToothPoles) && drive
        ? phaseCurrents(drive, rotorElectricalDeg(shown.rotorAngleDeg, drive.poleCount))
        : null;
      const opVisual = shown.operatingVisual;
      const copperGlow = opVisual ? Math.min(1, Math.max(0, opVisual.copperGlow)) : 0;
      const ironGlow = opVisual ? Math.min(1, Math.max(0, opVisual.ironGlow)) : 0;
      phaseTints.forEach((tints) => {
        // The coils hold a steady colour under Phases, as in 2D: phase colours, or copper with Coil colors off.
        const strength = 1;
        tints.forEach(({ material, base }) => {
          material.color.copy(shown.plainWinding ? plainCoil : base).multiplyScalar(strength);
          if (copperGlow > 0.02) {
            material.emissive.setHex(0xf97316);
            material.emissiveIntensity = 0.16 + copperGlow * 0.62;
          } else {
            material.emissive.setHex(0x000000);
            material.emissiveIntensity = 0;
          }
        });
      });
      const poles = shown.showToothPoles && currents && shown.windingLayout?.length
        ? toothPoles(slotCurrents(shown.windingLayout, config.stator.slot_count, currents), outerRotor ? 'outward' : 'inward')
        : null;
      toothMaterials.forEach((material, tooth) => {
        const strength = poles?.[tooth] ?? 0;
        material.color.copy(toothBase);
        if (Math.abs(strength) > 0.06) material.color.lerp(strength > 0 ? northPole : southPole, 0.25 + 0.6 * Math.abs(strength));
        if (ironGlow > 0.02) {
          material.emissive.setHex(0x38bdf8);
          material.emissiveIntensity = 0.08 + ironGlow * 0.34;
        } else {
          material.emissive.setHex(0x000000);
          material.emissiveIntensity = 0;
        }
      });
      if (opVisual) {
        const stalled = opVisual.speedRpm <= 0.5;
        operatingGroup.visible = true;
        clampGroup.visible = stalled;
        torqueArcMaterial.color.setHex(stalled ? 0xfbbf24 : 0x34d399);
        torqueArcMaterial.emissive.setHex(stalled ? 0xf59e0b : 0x10b981);
      } else {
        operatingGroup.visible = false;
      }
    };
    applyDisplayRef.current = applyDisplay;
    applyDisplay();

    // Phases in 3D: the 2D view's waveforms, wired to where the drive leads come in
    // at the back of the motor. A machine drawn without its leads takes three points
    // on the rear face of the yoke instead.
    const rearYokeRadius = (slotBackRadius + yokeFarRadius) / 2;
    const leadEntries = (['A', 'B', 'C'] as const).map((phase, index) => leadLandings[phase]
      ?? new THREE.Vector3(Math.cos(Math.PI + (index - 1) * 0.12) * rearYokeRadius, Math.sin(Math.PI + (index - 1) * 0.12) * rearYokeRadius, -stackDepth / 2));
    let viewShift = 0;
    let viewShiftSize = '';
    /** Moves the motor right to make room for the waveforms; null when they are not shown. */
    const phaseDrivePanel = () => {
      const shown = displayRef.current;
      const width = host.clientWidth;
      const height = host.clientHeight;
      const frame = shown.showPhases && shown.phaseDrive && introProgressRef.current === null ? phaseDriveFrame(width, height) : null;
      const shift = frame ? Math.round((frame.panel.x + frame.panel.width) / 2) : 0;
      // The motor is drawn below the part toggles and the peel slider, a little smaller, so it never runs behind them.
      const peel = host.querySelector<HTMLElement>('.public-3d-peel');
      const top = peel && peel.offsetParent !== null && introProgressRef.current === null
        ? Math.round(peel.getBoundingClientRect().bottom - host.getBoundingClientRect().top + 6)
        : 0;
      const size = `${width}x${height}x${top}`;
      if (shift !== viewShift || size !== viewShiftSize) {
        viewShift = shift;
        viewShiftSize = size;
        if (shift > 0 || top > 0) {
          const scale = Math.max(0.5, (height - top) / height);
          camera.setViewOffset(width * scale, height * scale, -(width * (1 - scale)) / 2 - shift, -top, width, height);
        } else camera.clearViewOffset();
      }
      if (!frame) return null;
      // Below the part toggles and the peel slider at the top left.
      const panel = { ...frame.panel };
      // Below the bars over the motor where there are any; otherwise just below the design's name chip.
      panel.y = Math.max(panel.y, top > 0 ? 104 : 56);
      panel.height = Math.max(110, Math.min(panel.height, height - 28 - panel.y));
      return { panel, width, height };
    };
    const drawPhaseDriveOverlay = (layout: ReturnType<typeof phaseDrivePanel>) => {
      const shown = displayRef.current;
      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);
      const width = host.clientWidth;
      const height = host.clientHeight;
      const canvases = [driveUnderRef.current, driveOverRef.current];
      const contexts = canvases.map((overlay) => {
        if (!overlay) return null;
        if (overlay.width !== Math.round(width * pixelRatio) || overlay.height !== Math.round(height * pixelRatio)) {
          overlay.width = Math.round(width * pixelRatio);
          overlay.height = Math.round(height * pixelRatio);
        }
        const context = overlay.getContext('2d');
        context?.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
        context?.clearRect(0, 0, width, height);
        return context ?? null;
      });
      const drive = shown.phaseDrive;
      if (!layout || !drive) return;
      const carrier = harnessGroup ?? statorGroup;
      const ends = leadEntries.map((entry) => {
        const point = entry.clone().add(carrier.position).project(camera);
        return [(point.x + 1) / 2 * width, (1 - point.y) / 2 * height] as [number, number];
      });
      // One right-angle turn each, staggered as in 2D so the wires do not cross on the way down or up.
      const strips = phaseStrips(layout.panel);
      const stripRight = layout.panel.x + layout.panel.width;
      const nearest = Math.min(...ends.map(([x]) => x));
      const lane = Math.max(6, Math.min(16, (nearest - stripRight) / 5));
      const wiresDrop = strips[1].y + strips[1].height / 2 <= ends[1][1];
      const leads = ends.map((end, index) => ({
        terminal: [Math.max(stripRight + STRIP_END + 4, nearest - lane * (wiresDrop ? index + 1 : 3 - index)), end[1]] as [number, number],
        motor: end,
      }));
      const rotorElecDeg = rotorElectricalDeg(shown.rotorAngleDeg, drive.poleCount);
      // Looking at the front, the leads are behind the motor: draw under it.
      const leadsInSight = camera.position.z < leadEntries[1].z + carrier.position.z;
      const context = contexts[leadsInSight ? 1 : 0];
      if (context) drawPhaseDriveWired(context, layout.panel, drive, rotorElecDeg, phaseCurrents(drive, rotorElecDeg), leads, shown.previewRpm);
    };

    // Show/hide plumbing. Each toggle owns the groups that only read as a part
    // together — hiding the stator without its teeth, or the coils without
    // their rear links, would just leave a fragment floating in the bore.
    const hideableGroups: Record<HideablePartId, THREE.Object3D[]> = {
      stator: [statorGroup, teethGroup],
      windings: harnessGroup ? [windingsGroup, harnessGroup] : [windingsGroup],
      rotor: [rotorCoreGroup],
      rotorBell: [rotorBellGroup],
      magnets: [magnetsGroup],
      airgap: [airgap],
      endcaps: [driveEndcapGroup, rearEndcapGroup, statorMountGroup],
      bearings: [driveBearingGroup, rearBearingGroup],
      shaft: [shaftGroup],
    };
    const applyPartVisibility = (hidden: ReadonlySet<HideablePartId>) => {
      (Object.keys(hideableGroups) as HideablePartId[]).forEach((part) => {
        hideableGroups[part].forEach((object) => {
          object.visible = !hidden.has(part);
        });
      });
    };
    let fullExplosionAutoFitApplied = false;
    let hiddenCount = hiddenPartsRef.current.size;
    applyPartVisibilityRef.current = (hidden) => {
      applyPartVisibility(hidden);
      if (jointMotor && hidden.size < hiddenCount) fullExplosionAutoFitApplied = false;
      hiddenCount = hidden.size;
    };
    applyPartVisibility(hiddenPartsRef.current);

    const applyExplosion = (amount: number) => {
      const normalized = THREE.MathUtils.clamp(amount, 0, 1);
      const eased = normalized * normalized * (3 - 2 * normalized);
      currentExplodeEased = eased;
      // At 70% the smoothstep easing is only ~78% complete. A 0.72-stack
      // station therefore left the nearly full-depth air-gap sleeve intersecting
      // the magnets until the slider was close to 100%. This larger base step
      // leaves enough travel for clearly separated component silhouettes at
      // 70%, while still converging to the exact assembled geometry at zero.
      const station = stackDepth * 1.12 * eased;
      statorGroup.position.z = -4.25 * station;
      // Teeth ride the yoke's station: they are one lamination in the real
      // machine, and giving them a station of their own both crowded the
      // windings and buried the rear links inside the teeth's axial span.
      teethGroup.position.z = statorGroup.position.z;
      // These four parts all span most of the stack depth. One station step is
      // therefore slightly larger than a full stack so the translucent air-gap
      // sleeve does not intersect the windings or magnets in the teardown.
      windingsGroup.position.z = -2.75 * station;
      // The sleeve gets a complete rearward station of its own. Its radial
      // silhouette is nearly as large as the rotor, so a merely non-intersecting
      // axial gap still looks overlapped from the default oblique camera.
      airgap.position.z = -1.25 * station;
      magnetsGroup.position.z = 1.25 * station;
      rotorCoreGroup.position.z = 2.55 * station;
      rotorBellGroup.position.z = rotorCoreGroup.position.z;
      shaftGroup.position.z = 4.25 * station;
      // Each end's housing continues past the outermost part on ITS side: the
      // rear pair beyond the stator, the drive pair beyond the shaft. The
      // bearing comes out of its cap just ahead of the cap, which is the last
      // thing off that end of the machine in a teardown.
      // The bearing stays close behind its own cap — it lifts out of that cap's
      // bore, so it reads as belonging to the cap rather than as one more disc
      // spaced evenly along the row.
      rearBearingGroup.position.z = -5.6 * station;
      rearEndcapGroup.position.z = -6.4 * station;
      driveBearingGroup.position.z = 5.45 * station;
      driveEndcapGroup.position.z = 6.1 * station;
      if (jointMotor) {
        // A joint motor is a pancake: steps of its short stack alone would leave the parts overlapping.
        const jointStep = Math.max(stackDepth * 1.12, rotorRadius * 0.27) * eased;
        jointStations.forEach(([part, steps]) => { part.position.z = steps * jointStep; });
      }
      airgapMaterial.opacity = 0.14 - eased * 0.035;
      // IPM's translucent drive-end preview becomes solid during the explode.
      // Fitted SPM cups stay opaque; `transparent` stays pinned to avoid a
      // shader recompile. The rear cap is opaque throughout and needs no ramp.
      materials.endcap.opacity = THREE.MathUtils.lerp(
        assembledEndcapOpacity,
        1,
        THREE.MathUtils.smoothstep(normalized, 0.05, 0.4),
      );
      // The number chips belong to the assembled stator: they go while it is hidden or taken apart.
      overlayLabels.forEach(({ sprite, kind }) => {
        sprite.visible = displayRef.current.overlays[kind] && normalized < 0.05 && statorGroup.visible;
      });
      radialExplodables.forEach(({ object, basePosition, direction, distance }) => {
        object.position.copy(basePosition).addScaledVector(direction, distance * eased);
      });
      if (harnessGroup) {
        harnessGroup.position.z = windingsGroup.position.z;
        // The rear links stay on show through the whole explode — they are the
        // part of the winding you cannot see in the assembled machine. They
        // only ghost back, because the coils they join fan outward radially
        // while the links do not, so a solid harness would read as broken wire.
        const harnessOpacity = THREE.MathUtils.lerp(1, 0.8, THREE.MathUtils.smoothstep(eased, 0.05, 0.45));
        // Visibility belongs to the part toggles now — setting it here would
        // reinstate the harness every frame the user tried to hide it.
        harnessMaterials.forEach((material) => {
          material.opacity = harnessOpacity;
        });
      }
      if (normalized < 0.9) {
        fullExplosionAutoFitApplied = false;
      }
      if (normalized > 0.92 && !fullExplosionAutoFitApplied) {
        const cameraOffset = camera.position.clone().sub(controls.target);
        // The exploded row is laid out in stack lengths, but the rest of the
        // camera framing keys off the outer radius. A long-stack machine walks
        // its end caps clean out of a radius-only fit distance, so the pull-back
        // has to track whichever dimension is actually driving the spread. Do
        // this once when the slider enters its fully exploded range: repeating
        // the fit every render frame would undo every user wheel-zoom at 100%.
        let fitDistance = jointMotor ? 0 : explodedFitDistance;
        if (jointMotor || (fittedEndcaps && !outerRotor)) {
          // The deeper cups and their bearing seats extend the row. Fit its
          // actual corners in the current viewing direction, including parts
          // the user may reveal later, instead of clipping the near end cap.
          // A joint motor hides four parts at first, so it fits those shown and
          // again when one is added.
          const bounds = new THREE.Box3();
          Object.values(hideableGroups).flat().filter((part) => !jointMotor || part.visible).forEach((part) => {
            bounds.union(new THREE.Box3().setFromObject(part));
          });
          const back = cameraOffset.clone().normalize();
          const right = new THREE.Vector3().crossVectors(camera.up, back).normalize();
          const up = new THREE.Vector3().crossVectors(back, right);
          const verticalTan = Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * (jointMotor ? 0.8 / camera.zoom : 0.9);
          for (const x of [bounds.min.x, bounds.max.x]) {
            for (const y of [bounds.min.y, bounds.max.y]) {
              for (const z of [bounds.min.z, bounds.max.z]) {
                const corner = new THREE.Vector3(x, y, z).sub(controls.target);
                fitDistance = Math.max(fitDistance, corner.dot(back) + Math.max(
                  Math.abs(corner.dot(right)) / (verticalTan * camera.aspect),
                  Math.abs(corner.dot(up)) / verticalTan,
                ));
              }
            }
          }
          controls.maxDistance = Math.max(controls.maxDistance, fitDistance * 1.1);
        }
        if (cameraOffset.length() < fitDistance) {
          camera.position.copy(controls.target).add(cameraOffset.setLength(fitDistance));
          controls.update();
        }
        fullExplosionAutoFitApplied = true;
      }
    };
    let displayedExplosion = explodedAmountRef.current;
    applyExplosion(displayedExplosion);

    const onPointerDown = (event: PointerEvent) => {
      onInteractionRef.current?.();
      pointerDownPosition = [event.clientX, event.clientY];
    };
    const onWheel = () => onInteractionRef.current?.();
    const onPointerUp = (event: PointerEvent) => {
      if (Math.hypot(event.clientX - pointerDownPosition[0], event.clientY - pointerDownPosition[1]) > 5) return;
      const rect = canvas.getBoundingClientRect();
      pointer.set(
        ((event.clientX - rect.left) / rect.width) * 2 - 1,
        -((event.clientY - rect.top) / rect.height) * 2 + 1,
      );
      raycaster.setFromCamera(pointer, camera);
      const selected = raycaster.intersectObjects(scene.children, true)
        .filter((intersection) => isVisibleThrough(intersection.object))
        .map((intersection) => componentSelectionForObject(intersection.object))
        .find((candidate) => candidate !== null) ?? null;
      if (selectionHelper) {
        scene.remove(selectionHelper);
        selectionHelper.geometry.dispose();
        selectionHelper.material.dispose();
        selectionHelper = null;
      }
      if (selected) {
        selectionHelper = new THREE.BoxHelper(selected.object, 0x22d3ee);
        scene.add(selectionHelper);
      }
      requestRenderRef.current?.();
      onComponentSelectRef.current?.(selected?.selection ?? null);
    };
    canvas.addEventListener('pointerdown', onPointerDown);
    canvas.addEventListener('pointerup', onPointerUp);
    canvas.addEventListener('wheel', onWheel, { passive: true });

    const resize = () => {
      const width = host.clientWidth;
      const height = host.clientHeight;
      if (width < 1 || height < 1) return;
      renderer.setSize(width, height, false);
      camera.aspect = width / height;
      // In a view narrower than it is tall, draw a joint motor smaller so its wide ring stays inside.
      camera.zoom = jointMotor ? Math.min(1, camera.aspect) : 1;
      camera.updateProjectionMatrix();
      requestRenderRef.current?.();
    };
    const resizeObserver = new ResizeObserver(resize);
    resizeObserver.observe(host);
    resize();

    const inWorkspaceViewport = host.closest('.public-motor-viewport') !== null;
    const render = () => {
      animationFrame = renderContinuously ? window.requestAnimationFrame(render) : 0;
      displayedExplosion = THREE.MathUtils.lerp(
        displayedExplosion,
        explodedAmountRef.current,
        renderContinuously ? 0.095 : 1,
      );
      if (Math.abs(displayedExplosion - explodedAmountRef.current) < 0.001) {
        displayedExplosion = explodedAmountRef.current;
      }
      applyExplosion(displayedExplosion);
      const intro = introProgressRef.current;
      if (intro === null) {
        controls.update();
      } else {
        const clamped = THREE.MathUtils.clamp(intro, 0, 1);
        const eased = clamped * clamped * (3 - 2 * clamped);
        camera.position.lerpVectors(assembledCameraPosition, crossSectionCameraPosition, eased);
        controls.target.set(0, 0, 0);
        camera.lookAt(controls.target);
      }
      syncBearingKinematics(bearingRigs, rotorGroup.rotation.z);
      selectionHelper?.update();
      const driveLayout = phaseDrivePanel();
      renderer.render(scene, camera);
      drawPhaseDriveOverlay(driveLayout);
      updateCadCallouts(
        calloutSvgRef.current,
        host,
        camera,
        controls.target,
        cadCalloutNodes,
        intro === null ? displayedExplosion : 0,
        {
          fadeStart: 0.22,
          fadeEnd: 0.6,
          topClearance: inWorkspaceViewport ? 56 : 52,
          bottomClearance: 32,
        },
      );
    };
    const requestRender = () => {
      if (!animationFrame) animationFrame = window.requestAnimationFrame(render);
    };
    requestRenderRef.current = requestRender;
    controls.addEventListener('change', requestRender);
    requestRender();

    return () => {
      window.cancelAnimationFrame(animationFrame);
      requestRenderRef.current = null;
      resizeObserver.disconnect();
      controls.removeEventListener('change', requestRender);
      controls.dispose();
      canvas.removeEventListener('pointerdown', onPointerDown);
      canvas.removeEventListener('pointerup', onPointerUp);
      canvas.removeEventListener('wheel', onWheel);
      if (selectionHelper) {
        selectionHelper.geometry.dispose();
        selectionHelper.material.dispose();
      }
      keptViewRef.current = { frame: viewFrame, position: camera.position.clone(), target: controls.target.clone() };
      resetCameraRef.current = null;
      rotorRef.current = null;
      bearingRigsRef.current = [];
      applyPartVisibilityRef.current = null;
      applyDisplayRef.current = null;
      distributedCoils.forEach((mesh) => mesh.geometry.dispose());
      scene.traverse((object) => {
        const material = 'material' in object ? object.material as THREE.Material | THREE.Material[] : null;
        (Array.isArray(material) ? material : material ? [material] : []).forEach((item) => item.dispose());
      });
      geometries.forEach((geometry) => geometry.dispose());
      // The traverse above disposes each chip's SpriteMaterial but not the
      // canvas texture hanging off it.
      chipTextures.forEach((texture) => texture.dispose());
      // The material disposes above do not touch the map hanging off rotorFace.
      materials.rotorFace.map?.dispose();
      Object.values(materials).forEach((material) => material.dispose());
      environmentTarget.dispose();
      renderer.dispose();
      if (calloutSvgRef.current) {
        calloutSvgRef.current.replaceChildren();
        calloutSvgRef.current.style.opacity = '0';
      }
    };
  }, [config, hondaIma, profile, surfacePreview, slotProfile, slotPreview]);

  useEffect(() => {
    applyDisplayRef.current?.();
    requestRenderRef.current?.();
  }, [plainWinding, showToothPoles, showPhases, overlays, phaseDrive, rotorAngleDeg, windingLayout, windingCoils, turnDiameter, strandsInHand, previewRpm, operatingVisual]);

  useEffect(() => {
    if (!rotorRef.current) return;
    rotorRef.current.rotation.z = -rotorAngleDeg * Math.PI / 180;
    syncBearingKinematics(bearingRigsRef.current, rotorRef.current.rotation.z);
    requestRenderRef.current?.();
  }, [rotorAngleDeg]);

  useEffect(() => {
    explodedAmountRef.current = explodedAmount;
    requestRenderRef.current?.();
  }, [explodedAmount]);

  useEffect(() => {
    if (resetSignal > 0) {
      resetCameraRef.current?.();
      requestRenderRef.current?.();
    }
  }, [resetSignal]);

  return (
    <div
      className={`public-motor-3d-stage${introProgress !== null ? ' is-intro' : ''}`}
      ref={hostRef}
      aria-label="Interactive 3D motor view"
    >
      <canvas className="public-3d-drive is-under" ref={driveUnderRef} aria-hidden="true" />
      <canvas ref={canvasRef} />
      <canvas className="public-3d-drive is-over" ref={driveOverRef} aria-hidden="true" />
      <svg className="cad-callouts" ref={calloutSvgRef} aria-hidden="true" />
      {introProgress === null && !controlsInDock && (
        <div className="public-3d-part-toggles" role="group" aria-label="Show or hide motor parts">
          {availableParts.map(({ id, label }) => {
              const shown = !hiddenParts.has(id);
              return (
                <button
                  key={id}
                  type="button"
                  className={`public-3d-part-toggle${shown ? '' : ' is-off'}`}
                  aria-pressed={shown}
                  title={shown ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
                  onClick={() => togglePart(id)}
                >
                  {label}
                </button>
              );
            })}
        </div>
      )}
      {introProgress === null && !controlsInDock && (
        <label className="public-3d-peel" title="Slide left to take the motor apart from the outside in; all the way right shows every part">
          <span>Outside in</span>
          <input
            type="range"
            min={0}
            max={peelOrder.length}
            step={1}
            value={partsLeft}
            aria-label={`Parts shown, from the ${innermostPart} outwards`}
            aria-valuetext={outermostShown ? `Out to the ${outermostShown.toLowerCase()}` : 'No parts'}
            onChange={(event) => peelTo(Number(event.target.value))}
          />
          <em>{outermostShown ?? 'None'}</em>
        </label>
      )}
      {controlsInDock && dockSlot && createPortal(
        <>
          <span className="vc-group public-dock-peel" role="group" aria-label="Peel the motor from the outside in" title="Slide left to take the motor apart from the outside in; all the way right shows every part">
            <span className="public-dock-group-label" aria-hidden="true">Outside in</span>
            <input
              type="range"
              min={0}
              max={peelOrder.length}
              step={1}
              value={partsLeft}
              aria-label={`Parts shown, from the ${innermostPart} outwards`}
              aria-valuetext={outermostShown ? `Out to the ${outermostShown.toLowerCase()}` : 'No parts'}
              onChange={(event) => peelTo(Number(event.target.value))}
            />
            <output aria-live="polite">{outermostShown ?? 'None'}</output>
          </span>
          <span className="vc-group public-dock-parts" role="group" aria-label="Motor parts">
            <span className="public-dock-group-label" aria-hidden="true">Parts</span>
            <details
              className="public-field-layer-menu public-dock-more"
              // Opens above the dock, lined up with its button, as More does on the Mesh tab.
              onToggle={(event) => {
                const menu = event.currentTarget;
                const dock = menu.closest('.viewport-bottom-bar, .lesson-lab-dock');
                const panel = menu.querySelector<HTMLElement>('.public-field-layer-controls');
                // The list is placed against whatever positions it, so it is measured from there: clear of the whole dock, tab row included.
                const anchor = panel?.offsetParent?.getBoundingClientRect();
                if (dock && panel && anchor) {
                  const desiredLeft = menu.getBoundingClientRect().left - anchor.left;
                  const maxLeft = Math.max(8, anchor.width - panel.offsetWidth - 8);
                  panel.style.left = `${Math.min(maxLeft, Math.max(8, desiredLeft))}px`;
                  panel.style.bottom = `${anchor.bottom - dock.getBoundingClientRect().top + 6}px`;
                }
              }}
            >
              <summary>Shown<em>{shownPartCount} of {availableParts.length}</em></summary>
              <div className="public-field-layer-controls" role="group" aria-label="Show or hide motor parts">
                {availableParts.map(({ id, label }) => {
                  const shown = !hiddenParts.has(id);
                  return (
                    <button
                      key={id}
                      type="button"
                      aria-pressed={shown}
                      title={shown ? `Hide ${label.toLowerCase()}` : `Show ${label.toLowerCase()}`}
                      onClick={() => togglePart(id)}
                    >
                      <i aria-hidden="true" />{label}
                    </button>
                  );
                })}
              </div>
            </details>
          </span>
        </>,
        dockSlot,
      )}
      {introProgress !== null && <div className="public-3d-hint">Assembly view · turning to engineering cross-section</div>}
      {failed && <div className="public-viewport-message">3D preview is unavailable on this graphics device.</div>}
    </div>
  );
}
