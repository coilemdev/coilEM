import React from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';
import {
  LandingPreviewModeControl,
  type LandingPreviewMode,
} from './LandingPreviewModeControl';
import { resolveLandingSolvedPlayback } from './solvedPlayback';
import { buildConcentratedCoil } from '../../public/coil3d';
import { buildCadCallouts, updateCadCallouts, type CadCalloutSpec } from '../../public/cadCallouts3D';

const DESIGN_MAGNET_N_FILL = '#e53e3e';
const DESIGN_MAGNET_S_FILL = '#3182ce';
// Match `.public-field-result-line` in the product solve view.
const SOLVED_FIELD_LINE_COLOR = 0xffd166;

const IDLE_ORBIT_LIMIT_RAD = THREE.MathUtils.degToRad(55);
// Left alone, the motor sways about its opening view (33 degrees) and always shows the
// same side: the one Design's 3D view opens on. Dragging still reaches both limits.
const IDLE_SWAY_MIN_RAD = THREE.MathUtils.degToRad(12);
const IDLE_SWAY_MAX_RAD = THREE.MathUtils.degToRad(50);
const IDLE_ORBIT_SPEED = 0.42;
const ROTOR_SPIN_RADIANS_PER_SECOND = 0.15;
const IMMERSIVE_PORTRAIT_MAX_DISTANCE = 420;

// The robot-joint outrunner that ships with coilEM as an example
// (joint_outrunner_36s40p.coilem), drawn to scale. The Mesh and Field fixtures
// are solves of the same design; see tools/build_hero_fixtures.py.
const MOTOR_R = 50;
const MM = MOTOR_R / 42;
const STACK = 7 * MM;
const ROTOR_YOKE_IN_R = 40.5 * MM;
const MAGNET_IN_R = 38.7 * MM;
const AIRGAP_R = 38.45 * MM;
const TOOTH_TIP_R = 38.2 * MM;
const TOOTH_SHOULDER_R = 37.5 * MM;
const STATOR_YOKE_R = 30.75 * MM;
const STATOR_BORE_R = 29.25 * MM;
const TOOTH_HALF_WIDTH = 1 * MM;
const TOOTH_TIP_HALF_WIDTH = 2.085 * MM;
const POLES = 40;
const SLOTS = 36;
const SLOT_PITCH_RAD = (Math.PI * 2) / SLOTS;
const MAGNET_HALF_SPAN_RAD = (Math.PI / POLES) * 0.88;
// The coil builder is tuned for larger parts: wind at twice the size, then halve.
const COIL_SCALE = 0.5;
const SOLVED_HEATMAP_PALETTE = [
  0x102a56,
  0x175d9f,
  0x18a6c9,
  0x45d483,
  0xf1dc43,
  0xf59e0b,
  0xef4444,
] as const;

interface MeshFixture {
  source: string;
  nodes: number;
  triangles: number;
  edges: number;
  coordinateScale: number;
  outerRadius: number;
  coordinates: string;
  edgeIndices: string;
}

type QuantizedPoint = [number, number];

interface FieldFixture {
  periodMechanicalDeg: number;
  frameStepMechanicalDeg: number;
  /** The motor repeats this many times per turn; the fixture holds one sector. */
  sectors: number;
  coordinateScale: number;
  outerRadius: number;
  frames: Array<{
    angleMechanicalDeg: number;
    levels: QuantizedPoint[][][];
  }>;
}

/** |B| over one sector: columns run round the motor, rows from the bore outwards. */
interface HeatmapFixture {
  schemaVersion: 'coilem.landing_b_heatmap.v3';
  source: string;
  solver: string;
  periodMechanicalDeg: number;
  frameStepMechanicalDeg: number;
  sectors: number;
  width: number;
  height: number;
  innerRadius: number;
  outerRadius: number;
  displayMaxTesla: number;
  frames: Array<{
    angleMechanicalDeg: number;
    values: string;
  }>;
}

interface ViewState {
  solid: number;
  wire: number;
  mesh: number;
  airgap: number;
  flux: number;
  heatmap: number;
}

const VIEW_STATES: ViewState[] = [
  { solid: 1, wire: 0.10, mesh: 0, airgap: 0.46, flux: 0, heatmap: 0 },
  { solid: 0.26, wire: 0.18, mesh: 0.42, airgap: 0.10, flux: 0, heatmap: 0 },
  { solid: 0.56, wire: 0.04, mesh: 0.13, airgap: 0.14, flux: 1, heatmap: 1 },
];
const PREVIEW_MODES = ['geometry', 'mesh', 'field'] as const satisfies readonly LandingPreviewMode[];
// The preview opens on the mesh, then steps through the views until the visitor
// picks one.
const VIEW_CYCLE: readonly LandingPreviewMode[] = ['mesh', 'field', 'geometry'];
const VIEW_CYCLE_SECONDS = 5;
const OPENING_STEP = PREVIEW_MODES.indexOf(VIEW_CYCLE[0]);
const MOTOR_VIEW_DISTANCE_SCALE = 0.98;
const MOTOR_PORTRAIT_DISTANCE_SCALE = 1.3;
// Keep the engineering overlays just ahead of the exploded stator face.
const ANALYSIS_LAYER_EXPLODED_OFFSET_Z = 84;
const EXPLODED_SCENE_OFFSET_Z = -20;
const EXPLODED_ASSEMBLY_SCALE = 0.64;

type LandingPartId = 'bell' | 'rotor' | 'magnets' | 'airgap' | 'windings' | 'stator' | 'hub';

const LANDING_PARTS: ReadonlyArray<{ id: LandingPartId; label: string }> = [
  { id: 'bell', label: 'Bell' },
  { id: 'rotor', label: 'Rotor' },
  { id: 'magnets', label: 'Magnets' },
  { id: 'airgap', label: 'Air gap' },
  { id: 'windings', label: 'Windings' },
  { id: 'stator', label: 'Stator' },
  { id: 'hub', label: 'Hub' },
];

const MODE_HIDDEN_PARTS: Record<LandingPreviewMode, readonly LandingPartId[]> = {
  geometry: [],
  mesh: ['bell', 'windings', 'hub'],
  field: ['bell', 'windings', 'hub', 'rotor'],
};

// The stator side comes off the front, then the rotor side off the back.
const EXPLODE_PHASES: Record<LandingPartId, readonly [number, number]> = {
  stator: [0, 0.2],
  windings: [0.2, 0.38],
  hub: [0.38, 0.54],
  bell: [0.54, 0.7],
  rotor: [0.7, 0.84],
  magnets: [0.84, 0.94],
  airgap: [0.94, 1],
};

// Axial stations of the fully exploded motor, front to back.
const EXPLODED_OFFSET_Z: Record<LandingPartId, number> = {
  stator: 84,
  windings: 58,
  hub: 32,
  airgap: 9,
  magnets: -12,
  rotor: -36,
  bell: -58,
};

const createDefaultPartVisibility = (): Record<LandingPartId, boolean> => ({
  bell: true,
  rotor: true,
  magnets: true,
  airgap: true,
  windings: true,
  stator: true,
  hub: true,
});

const renderTargetColor = (hex: string, scale = 0.72) => {
  const value = hex.replace('#', '');
  const channel = (offset: number) => Math.max(
    0,
    Math.min(255, Math.round(Number.parseInt(value.slice(offset, offset + 2), 16) * scale)),
  );
  return (channel(0) << 16) | (channel(2) << 8) | channel(4);
};

const MIN_VIEW_DISTANCE = 72;
/** Keeps the larger hero drawing smooth on high-resolution screens. */
const MAX_DRAWN_PIXELS = 4_000_000;

interface Landing3DPreviewProps {
  /** Called once the opening view is on the canvas, or cannot be drawn. */
  onReady?: () => void;
}

export const Landing3DPreview: React.FC<Landing3DPreviewProps> = ({ onReady }) => {
  const onReadyRef = React.useRef(onReady);
  onReadyRef.current = onReady;
  const canvasRef = React.useRef<HTMLCanvasElement | null>(null);
  const stageRef = React.useRef<HTMLDivElement | null>(null);
  const dragAreaRef = React.useRef<HTMLDivElement | null>(null);
  const calloutSvgRef = React.useRef<SVGSVGElement | null>(null);
  const fullscreenButtonRef = React.useRef<HTMLButtonElement | null>(null);
  const immersiveRef = React.useRef(false);
  const explodeAmountRef = React.useRef(0);
  const touchStartRef = React.useRef<{ pointerId: number; x: number; y: number } | null>(null);
  const lastTouchTapRef = React.useRef(0);
  const suppressDoubleClickUntilRef = React.useRef(0);
  const activeStepRef = React.useRef(OPENING_STEP);
  const autoCycleRef = React.useRef(true);
  const requestRenderRef = React.useRef<(() => void) | null>(null);
  const partVisibilityRef = React.useRef<Record<LandingPartId, boolean>>(createDefaultPartVisibility());
  const assetLoaderRef = React.useRef<{
    mesh: () => void;
    field: () => void;
  } | null>(null);
  const sceneStateRef = React.useRef<{
    rotorGroup: THREE.Group;
    wireRotorGroup: THREE.Group;
  } | null>(null);
  const [activeStep, setActiveStep] = React.useState(OPENING_STEP);
  const [partVisibility, setPartVisibility] = React.useState<Record<LandingPartId, boolean>>(
    createDefaultPartVisibility,
  );
  const [loadError, setLoadError] = React.useState(false);
  const [isImmersive, setIsImmersive] = React.useState(false);
  const [explodeAmount, setExplodeAmount] = React.useState(0);

  React.useEffect(() => {
    activeStepRef.current = activeStep;
    requestRenderRef.current?.();
  }, [activeStep]);

  React.useEffect(() => {
    partVisibilityRef.current = partVisibility;
    requestRenderRef.current?.();
  }, [partVisibility]);

  React.useEffect(() => {
    immersiveRef.current = isImmersive;
    requestRenderRef.current?.();
  }, [isImmersive]);

  React.useEffect(() => {
    explodeAmountRef.current = explodeAmount;
    requestRenderRef.current?.();
  }, [explodeAmount]);

  React.useEffect(() => {
    if (activeStep === 1) assetLoaderRef.current?.mesh();
    if (activeStep === 2) assetLoaderRef.current?.field();
  }, [activeStep]);

  const activeMode = PREVIEW_MODES[activeStep];
  const selectMode = (mode: LandingPreviewMode) => {
    const nextIndex = PREVIEW_MODES.indexOf(mode);
    if (nextIndex < 0) return;
    autoCycleRef.current = false;
    setActiveStep(nextIndex);
  };

  const togglePart = (partId: LandingPartId) => {
    setPartVisibility((current) => ({ ...current, [partId]: !current[partId] }));
  };

  const enterImmersive = React.useCallback(() => {
    const stage = stageRef.current;
    setIsImmersive(true);
    if (!stage || document.fullscreenElement === stage || !stage.requestFullscreen) return;
    void stage.requestFullscreen({ navigationUI: 'hide' }).catch(() => {
      // CSS fullscreen remains available when the browser declines the native API.
    });
  }, []);

  // The explode slider and part switches exist only in fullscreen, so leaving it
  // puts the whole motor back.
  const resetFullscreenControls = React.useCallback(() => {
    setExplodeAmount(0);
    setPartVisibility(createDefaultPartVisibility());
  }, []);

  const exitImmersive = React.useCallback(() => {
    const stage = stageRef.current;
    if (stage && document.fullscreenElement === stage && document.exitFullscreen) {
      void document.exitFullscreen().finally(() => {
        setIsImmersive(false);
        resetFullscreenControls();
      });
      return;
    }
    setIsImmersive(false);
    resetFullscreenControls();
  }, [resetFullscreenControls]);

  const toggleImmersive = React.useCallback(() => {
    if (immersiveRef.current) exitImmersive();
    else enterImmersive();
  }, [enterImmersive, exitImmersive]);

  React.useEffect(() => {
    const handleFullscreenChange = () => {
      const stage = stageRef.current;
      if (stage && document.fullscreenElement === stage) {
        setIsImmersive(true);
      } else if (immersiveRef.current && document.fullscreenElement === null) {
        setIsImmersive(false);
        resetFullscreenControls();
      }
    };
    document.addEventListener('fullscreenchange', handleFullscreenChange);
    return () => document.removeEventListener('fullscreenchange', handleFullscreenChange);
  }, [resetFullscreenControls]);

  React.useEffect(() => {
    if (!isImmersive) return undefined;
    const previousBodyOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') exitImmersive();
    };
    window.addEventListener('keydown', handleKeyDown);
    window.requestAnimationFrame(() => fullscreenButtonRef.current?.focus());
    return () => {
      document.body.style.overflow = previousBodyOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [exitImmersive, isImmersive]);

  const handleStagePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (event.pointerType !== 'touch' || (event.target as HTMLElement).closest('button')) return;
    touchStartRef.current = { pointerId: event.pointerId, x: event.clientX, y: event.clientY };
  };

  const handleStagePointerUp = (event: React.PointerEvent<HTMLDivElement>) => {
    const start = touchStartRef.current;
    touchStartRef.current = null;
    if (!start || start.pointerId !== event.pointerId) return;
    const deltaX = event.clientX - start.x;
    const deltaY = event.clientY - start.y;
    if (Math.abs(deltaX) >= 24 && Math.abs(deltaX) > Math.abs(deltaY) * 1.2) {
      stageRef.current?.dispatchEvent(new CustomEvent('coilem:landing-orbit-started', { bubbles: true }));
      return;
    }
    if (Math.hypot(deltaX, deltaY) > 14) return;
    const now = performance.now();
    if (now - lastTouchTapRef.current <= 360) {
      lastTouchTapRef.current = 0;
      suppressDoubleClickUntilRef.current = now + 500;
      toggleImmersive();
      return;
    }
    lastTouchTapRef.current = now;
  };

  const handleStageDoubleClick = (event: React.MouseEvent<HTMLDivElement>) => {
    if ((event.target as HTMLElement).closest('button')) return;
    if (performance.now() < suppressDoubleClickUntilRef.current) return;
    toggleImmersive();
  };

  React.useEffect(() => {
    const canvas = canvasRef.current;
    const stage = stageRef.current;
    const dragArea = dragAreaRef.current;
    if (!canvas || !stage || !dragArea) return undefined;

    let cancelled = false;
    let disposeScene = () => {};

    const initialize = async () => {
      const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
      const gl = renderer.getContext();
      const rendererInfo = gl.getExtension('WEBGL_debug_renderer_info');
      const softwareRendering = rendererInfo !== null && /swiftshader|llvmpipe|softpipe|software/i.test(
        gl.getParameter(rendererInfo.UNMASKED_RENDERER_WEBGL) as string,
      );
      // Software WebGL redraws can stall the entire browser, including input.
      // Keep that preview interactive on demand; animate on hardware GPUs only.
      const renderContinuously = !reducedMotion && !softwareRendering;
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.0;
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;

      const scene = new THREE.Scene();
      const pmrem = new THREE.PMREMGenerator(renderer);
      const environmentTarget = pmrem.fromScene(new RoomEnvironment(), 0.04);
      scene.environment = environmentTarget.texture;
      // Bare metal reads as metal only with something to reflect.
      scene.environmentIntensity = 0.8;

      const cameraFitScale = MOTOR_VIEW_DISTANCE_SCALE
        * (stage.clientHeight > stage.clientWidth ? MOTOR_PORTRAIT_DISTANCE_SCALE : 1);
      const camera = new THREE.PerspectiveCamera(36, 1, 1, 2_000);
      camera.position.set(
        MOTOR_R * 2.05 * cameraFitScale,
        MOTOR_R * 1.35 * cameraFitScale,
        MOTOR_R * 3.2 * cameraFitScale,
      );

      const controls = new OrbitControls(camera, dragArea);
      controls.enableDamping = renderContinuously;
      controls.dampingFactor = 0.06;
      controls.enablePan = false;
      controls.minDistance = MIN_VIEW_DISTANCE;
      controls.maxDistance = 280;
      controls.minAzimuthAngle = -IDLE_ORBIT_LIMIT_RAD;
      controls.maxAzimuthAngle = IDLE_ORBIT_LIMIT_RAD;
      controls.autoRotate = renderContinuously;
      controls.autoRotateSpeed = IDLE_ORBIT_SPEED;

      // Studio lighting: a near-white key with soft shadows, a cool fill, and
      // two faint coloured rims that keep the part edges off the dark page.
      scene.add(new THREE.AmbientLight(0xffffff, 0.12));
      scene.add(new THREE.HemisphereLight(0xe8eef7, 0x15171c, 0.35));
      const key = new THREE.DirectionalLight(0xfff1de, 1.75);
      key.position.set(MOTOR_R * 2, MOTOR_R * 2.4, MOTOR_R * 2.6);
      key.castShadow = true;
      key.shadow.mapSize.set(2_048, 2_048);
      key.shadow.camera.left = -MOTOR_R * 2.4;
      key.shadow.camera.right = MOTOR_R * 2.4;
      key.shadow.camera.top = MOTOR_R * 2.4;
      key.shadow.camera.bottom = -MOTOR_R * 2.4;
      key.shadow.camera.near = 1;
      key.shadow.camera.far = MOTOR_R * 8;
      key.shadow.bias = -0.0004;
      key.shadow.normalBias = 0.6;
      key.shadow.radius = 4;
      key.shadow.intensity = 0.6;
      scene.add(key);
      const fill = new THREE.DirectionalLight(0xc7d7ee, 0.45);
      fill.position.set(-MOTOR_R * 2.2, MOTOR_R * 0.8, MOTOR_R * 1.4);
      scene.add(fill);
      const rim = new THREE.DirectionalLight(0x8fdcf0, 0.4);
      rim.position.set(-MOTOR_R * 2, -MOTOR_R, MOTOR_R * 1.2);
      scene.add(rim);
      const warmRim = new THREE.DirectionalLight(0xffb866, 0.3);
      warmRim.position.set(MOTOR_R * 0.8, -MOTOR_R * 2.1, -MOTOR_R);
      scene.add(warmRim);

      const solidMats: Array<THREE.MeshStandardMaterial | THREE.MeshBasicMaterial> = [];
      const wireMats: THREE.LineBasicMaterial[] = [];
      const airgapMats: THREE.MeshBasicMaterial[] = [];
      const meshMats: THREE.LineBasicMaterial[] = [];
      const meshLineObjects: THREE.LineSegments[] = [];
      const heatmapMats: THREE.MeshBasicMaterial[] = [];
      const heatmapFrameMeshes: THREE.Mesh[] = [];
      const fieldFrameMaterials: THREE.LineBasicMaterial[] = [];
      const fieldFrameMeshes: THREE.LineSegments[] = [];
      const textures: THREE.Texture[] = [];
      const femGroup = new THREE.Group();
      const rotorFemGroup = new THREE.Group();
      const heatmapGroup = new THREE.Group();
      const fluxGroup = new THREE.Group();
      femGroup.add(rotorFemGroup);

      // `bevel` breaks the two end-face edges so they catch a highlight, as a
      // machined or stamped part does. The outline and overall length are
      // unchanged; pass 0 for the sharp outline that wireframes are built from.
      const extrude = (shape: THREE.Shape, depth = STACK, bevel = 0) => {
        const geometry = new THREE.ExtrudeGeometry(shape, bevel > 0
          ? {
            depth: depth - bevel * 2,
            bevelEnabled: true,
            bevelThickness: bevel,
            bevelSize: bevel,
            bevelOffset: -bevel,
            bevelSegments: 2,
            curveSegments: 72,
          }
          : { depth, bevelEnabled: false, curveSegments: 72 });
        geometry.translate(0, 0, -depth / 2 + bevel);
        return geometry;
      };
      const EDGE_BEVEL = 0.16;
      const edgesOf = (sharpGeometry: THREE.BufferGeometry) => {
        const edges = new THREE.EdgesGeometry(sharpGeometry, 18);
        sharpGeometry.dispose();
        return edges;
      };

      const ringShape = (outerRadius: number, innerRadius: number) => {
        const shape = new THREE.Shape();
        shape.absarc(0, 0, outerRadius, 0, Math.PI * 2, false);
        const hole = new THREE.Path();
        hole.absarc(0, 0, innerRadius, 0, Math.PI * 2, true);
        shape.holes.push(hole);
        return shape;
      };

      // Turned parts: smooth round the axis, with crisp chamfered edges.
      const turnedRing = (outerRadius: number, innerRadius: number, depth: number, chamfer = 0.25) => {
        const half = depth / 2;
        const profile = [
          [innerRadius, chamfer - half],
          [innerRadius + chamfer, -half],
          [outerRadius - chamfer, -half],
          [outerRadius, chamfer - half],
          [outerRadius, half - chamfer],
          [outerRadius - chamfer, half],
          [innerRadius + chamfer, half],
          [innerRadius, half - chamfer],
          [innerRadius, chamfer - half],
        ];
        // Each corner is listed twice so its two faces keep their own normals.
        const points = profile
          .flatMap(([radius, z]) => [new THREE.Vector2(radius, z), new THREE.Vector2(radius, z)])
          .slice(1, -1);
        const geometry = new THREE.LatheGeometry(points, 180);
        geometry.rotateX(Math.PI / 2);
        return geometry;
      };

      // One lamination outline: the yoke ring with its shoed, parallel-sided teeth.
      const statorGeometry = (bevel = 0) => {
        const shape = new THREE.Shape();
        const rootHalfAngle = Math.asin(TOOTH_HALF_WIDTH / STATOR_YOKE_R);
        const shoulderHalfAngle = Math.asin(TOOTH_HALF_WIDTH / TOOTH_SHOULDER_R);
        const tipHalfAngle = Math.asin(TOOTH_TIP_HALF_WIDTH / TOOTH_TIP_R);
        const lineTo = (radius: number, angle: number) => {
          shape.lineTo(Math.cos(angle) * radius, Math.sin(angle) * radius);
        };
        for (let slot = 0; slot < SLOTS; slot += 1) {
          const center = (slot + 0.5) * SLOT_PITCH_RAD;
          if (slot === 0) {
            shape.moveTo(
              Math.cos(center - rootHalfAngle) * STATOR_YOKE_R,
              Math.sin(center - rootHalfAngle) * STATOR_YOKE_R,
            );
          }
          lineTo(TOOTH_SHOULDER_R, center - shoulderHalfAngle);
          lineTo(TOOTH_SHOULDER_R, center - tipHalfAngle);
          for (let step = 0; step <= 6; step += 1) {
            lineTo(TOOTH_TIP_R, center + tipHalfAngle * (step / 3 - 1));
          }
          lineTo(TOOTH_SHOULDER_R, center + tipHalfAngle);
          lineTo(TOOTH_SHOULDER_R, center + shoulderHalfAngle);
          const slotSpan = SLOT_PITCH_RAD - rootHalfAngle * 2;
          for (let step = 0; step <= 4; step += 1) {
            lineTo(STATOR_YOKE_R, center + rootHalfAngle + slotSpan * (step / 4));
          }
        }
        const bore = new THREE.Path();
        bore.absarc(0, 0, STATOR_BORE_R, 0, Math.PI * 2, true);
        shape.holes.push(bore);
        return extrude(shape, STACK, bevel);
      };

      const magnetGeometry = (bevel = 0) => {
        const shape = new THREE.Shape();
        shape.absarc(0, 0, ROTOR_YOKE_IN_R, -MAGNET_HALF_SPAN_RAD, MAGNET_HALF_SPAN_RAD, false);
        shape.absarc(0, 0, MAGNET_IN_R, MAGNET_HALF_SPAN_RAD, -MAGNET_HALF_SPAN_RAD, true);
        shape.closePath();
        return extrude(shape, STACK, bevel);
      };

      const physical = (options: THREE.MeshPhysicalMaterialParameters, fieldOpacityScale = 1) => {
        const material = new THREE.MeshPhysicalMaterial({ transparent: true, ...options });
        material.userData.baseOpacity = options.opacity ?? 1;
        material.userData.fieldOpacityScale = fieldOpacityScale;
        solidMats.push(material);
        return material;
      };

      const wire = (color: THREE.ColorRepresentation, baseOpacity = 1) => {
        const material = new THREE.LineBasicMaterial({ transparent: true, opacity: 0, color });
        material.userData.baseOpacity = baseOpacity;
        wireMats.push(material);
        return material;
      };

      const materials = {
        // Electrical-steel laminations.
        stator: physical({ color: 0x828b98, metalness: 0.85, roughness: 0.4 }, 0.38),
        copper: physical({
          color: new THREE.Color(renderTargetColor('#c77b30')).lerp(new THREE.Color(0xa85a22), 0.38),
          metalness: 0.68,
          roughness: 0.34,
          clearcoat: 0.6,
          clearcoatRoughness: 0.22,
        }, 0.4),
        liner: physical({ color: 0x23272f, metalness: 0.02, roughness: 0.62 }, 0.26),
        // Black-oxide steel ring that closes the magnets' flux path.
        rotor: physical({ color: 0x4a515c, metalness: 0.92, roughness: 0.3 }, 0.7),
        // Anodised aluminium.
        bell: physical({ color: 0x59616f, metalness: 0.78, roughness: 0.42, clearcoat: 0.3, clearcoatRoughness: 0.4 }),
        accent: physical({ color: 0xf59e0b, metalness: 0.72, roughness: 0.28, emissive: 0x5a2c00 }),
        hub: physical({ color: 0xb9c0ca, metalness: 0.92, roughness: 0.27 }),
        screw: physical({ color: 0x1a1e25, metalness: 0.75, roughness: 0.36 }),
        // Coated magnets, each coloured by the pole it presents to the stator:
        // red north, blue south, as in the Design view.
        magN: physical({ color: renderTargetColor('#ef4444'), emissive: 0x120304, metalness: 0.62, roughness: 0.3, clearcoat: 0.5, clearcoatRoughness: 0.25 }, 0.88),
        magS: physical({ color: renderTargetColor('#3b82f6'), emissive: 0x030a18, metalness: 0.62, roughness: 0.3, clearcoat: 0.5, clearcoatRoughness: 0.25 }, 0.88),
      };
      // Mute the pole colours towards the steel around them, so the magnets
      // read as coated metal and do not outshout the copper.
      [materials.magN, materials.magS].forEach((material) => {
        material.color.lerp(new THREE.Color(0x8d939c), 0.22);
      });
      const tagMaterials = (partId: LandingPartId, taggedMaterials: THREE.Material[]) => {
        taggedMaterials.forEach((material) => {
          material.userData.landingPart = partId;
        });
      };
      tagMaterials('stator', [materials.stator]);
      tagMaterials('windings', [materials.copper, materials.liner]);
      tagMaterials('magnets', [materials.magN, materials.magS]);
      tagMaterials('rotor', [materials.rotor]);
      tagMaterials('bell', [materials.bell, materials.accent]);
      tagMaterials('hub', [materials.hub, materials.screw]);

      const motorGroup = new THREE.Group();
      const rotorGroup = new THREE.Group();
      const wireGroup = new THREE.Group();
      const wireRotorGroup = new THREE.Group();

      const addPart = (
        geometry: THREE.BufferGeometry,
        material: THREE.Material,
        wireColor: THREE.ColorRepresentation,
        parent: THREE.Group,
        wireParent: THREE.Group,
        edgeGeometry: THREE.BufferGeometry = new THREE.EdgesGeometry(geometry, 18),
      ) => {
        parent.add(new THREE.Mesh(geometry, material));
        const edgeMaterial = wire(wireColor);
        edgeMaterial.userData.landingPart = material.userData.landingPart;
        wireParent.add(new THREE.LineSegments(edgeGeometry, edgeMaterial));
      };

      const statorSolid = statorGeometry(EDGE_BEVEL);
      addPart(statorSolid, materials.stator, 0x7dd3fc, motorGroup, wireGroup, edgesOf(statorGeometry()));
      // Mesh and Field turn the stator translucent. Lay down its depth first, or
      // stray triangles of its far side show through the bore.
      const statorDepth = physical({ colorWrite: false });
      tagMaterials('stator', [statorDepth]);
      const statorDepthMesh = new THREE.Mesh(statorSolid, statorDepth);
      statorDepthMesh.renderOrder = -0.5;
      motorGroup.add(statorDepthMesh);
      const toothCoil = buildConcentratedCoil({
        boreRadius: STATOR_YOKE_R / COIL_SCALE,
        yokeInnerRadius: TOOTH_SHOULDER_R / COIL_SCALE,
        toothHalfAngleInnerRad: Math.asin(TOOTH_HALF_WIDTH / STATOR_YOKE_R),
        toothHalfAngleOuterRad: Math.asin(TOOTH_HALF_WIDTH / TOOTH_SHOULDER_R),
        slotPitchRad: SLOT_PITCH_RAD,
        stackLength: STACK / COIL_SCALE,
        turnsPerCoil: 13,
        handWound: { strands: 13, endTurnRoundness: 0.6, irregularity: 0.06 },
      });
      for (let slot = 0; slot < SLOTS; slot += 1) {
        const coil = new THREE.Group();
        coil.add(
          new THREE.Mesh(toothCoil.linerGeometry, materials.liner),
          new THREE.Mesh(toothCoil.geometry, materials.copper),
        );
        coil.scale.setScalar(COIL_SCALE);
        coil.rotation.z = (slot + 0.5) * SLOT_PITCH_RAD;
        motorGroup.add(coil);
      }

      addPart(turnedRing(MOTOR_R, ROTOR_YOKE_IN_R, STACK, 0.3), materials.rotor, 0x94a3b8, rotorGroup, wireRotorGroup);

      const magnetGeo = magnetGeometry(EDGE_BEVEL * 0.6);
      const magnetEdgeGeo = edgesOf(magnetGeometry());
      for (let pole = 0; pole < POLES; pole += 1) {
        const isNorth = pole % 2 === 0;
        const magnet = new THREE.Mesh(magnetGeo, isNorth ? materials.magN : materials.magS);
        magnet.rotation.z = (pole * Math.PI * 2) / POLES;
        rotorGroup.add(magnet);
        const magnetEdges = new THREE.LineSegments(
          magnetEdgeGeo,
          wire(isNorth ? DESIGN_MAGNET_N_FILL : DESIGN_MAGNET_S_FILL),
        );
        (magnetEdges.material as THREE.Material).userData.landingPart = 'magnets';
        magnetEdges.rotation.z = magnet.rotation.z;
        wireRotorGroup.add(magnetEdges);
      }

      // The hub and bell are styled parts, not solved ones. The bell carries the
      // rotor ring from behind, clear of the end turns, with swept vents and an
      // open centre. The front stays uncovered.
      const buildRotorBell = () => {
        const group = new THREE.Group();
        const skirtDepth = toothCoil.axialOverhang * COIL_SCALE + 0.9;
        const plateDepth = 2.2;
        const rearFace = -STACK / 2;
        const accentDepth = 0.7;
        const accent = new THREE.Mesh(turnedRing(MOTOR_R + 0.05, ROTOR_YOKE_IN_R, accentDepth, 0.08), materials.accent);
        accent.position.z = rearFace - accentDepth / 2;
        const skirt = new THREE.Mesh(turnedRing(MOTOR_R, ROTOR_YOKE_IN_R, skirtDepth - accentDepth, 0.12), materials.bell);
        skirt.position.z = rearFace - (skirtDepth + accentDepth) / 2;

        const boreRadius = 19;
        const vents = 9;
        const ventPitch = (Math.PI * 2) / vents;
        const plate = ringShape(MOTOR_R, boreRadius);
        for (let vent = 0; vent < vents; vent += 1) {
          const start = vent * ventPitch;
          const outerSpan = ventPitch * 0.74;
          const innerSpan = ventPitch * 0.58;
          const sweep = ventPitch * 0.5;
          const hole = new THREE.Path();
          hole.absarc(0, 0, 43.5, start, start + outerSpan, false);
          hole.absarc(0, 0, 25, start + sweep + innerSpan, start + sweep, true);
          hole.closePath();
          plate.holes.push(hole);
        }
        const back = new THREE.Mesh(extrude(plate, plateDepth, 0.4), materials.bell);
        back.position.z = rearFace - skirtDepth - plateDepth / 2;
        const lip = new THREE.Mesh(turnedRing(boreRadius + 2.6, boreRadius, plateDepth + 1.6, 0.3), materials.bell);
        lip.position.z = back.position.z;
        group.add(accent, skirt, back, lip);
        return group;
      };
      rotorGroup.add(buildRotorBell());

      const buildStatorHub = () => {
        const group = new THREE.Group();
        const depth = STACK + 1.4;
        const face = depth / 2;
        group.add(new THREE.Mesh(turnedRing(STATOR_BORE_R, 28.2, depth, 0.45), materials.hub));
        const flange = new THREE.Mesh(turnedRing(28.4, 25.6, depth * 0.42, 0.3), materials.hub);
        flange.position.z = -depth * 0.2;
        group.add(flange);
        const headGeometry = new THREE.CylinderGeometry(1.15, 1.15, 0.5, 28);
        headGeometry.rotateX(Math.PI / 2);
        const counterboreGeometry = new THREE.RingGeometry(1.1, 1.65, 32);
        const socketGeometry = new THREE.CircleGeometry(0.58, 6);
        const socketMaterial = materials.hub;
        for (let screw = 0; screw < 12; screw += 1) {
          const angle = ((screw + 0.5) * Math.PI * 2) / 12;
          const place = (mesh: THREE.Mesh, z: number) => {
            mesh.position.set(Math.cos(angle) * 31.5, Math.sin(angle) * 31.5, z);
            group.add(mesh);
          };
          place(new THREE.Mesh(counterboreGeometry, materials.screw), face + 0.02);
          place(new THREE.Mesh(headGeometry, materials.screw), face);
          place(new THREE.Mesh(socketGeometry, socketMaterial), face + 0.27);
        }
        return group;
      };
      motorGroup.add(buildStatorHub());

      const airgapMaterial = new THREE.MeshBasicMaterial({
        color: 0x72c7ff,
        transparent: true,
        opacity: 0.12,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      airgapMaterial.userData.baseOpacity = 0.28;
      airgapMaterial.userData.landingPart = 'airgap';
      airgapMats.push(airgapMaterial);
      const airgapEdgeMaterial = new THREE.MeshBasicMaterial({
        color: 0x3b82f6,
        transparent: true,
        opacity: 0.44,
        depthWrite: false,
      });
      airgapEdgeMaterial.userData.baseOpacity = 0.72;
      airgapEdgeMaterial.userData.landingPart = 'airgap';
      airgapMats.push(airgapEdgeMaterial);
      const airgapCylinder = new THREE.Mesh(
        new THREE.CylinderGeometry(AIRGAP_R, AIRGAP_R, STACK * 1.025, 160, 1, true),
        airgapMaterial,
      );
      airgapCylinder.rotation.x = Math.PI / 2;
      const airgapEdge = new THREE.Mesh(new THREE.TorusGeometry(AIRGAP_R, 0.14, 8, 160), airgapEdgeMaterial);
      airgapEdge.position.z = STACK / 2 + 0.35;
      motorGroup.add(airgapCylinder, airgapEdge, rotorGroup);
      wireGroup.add(wireRotorGroup);
      wireGroup.visible = false;

      const decodeBase64 = (base64: string) => {
        const binary = window.atob(base64);
        const bytes = new Uint8Array(binary.length);
        for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
        return bytes;
      };
      let updateSolvedFieldPlayback = (rotorAngleRad: number) => {
        void rotorAngleRad;
      };
      const markAssetLoadError = () => {
        if (cancelled) return;
        autoCycleRef.current = false;
        setLoadError(true);
        setActiveStep(0);
      };
      const loadJsonFixture = async <Fixture,>(url: URL) => {
        const response = await window.fetch(url);
        if (!response.ok) throw new Error(`landing preview asset failed with ${response.status}`);
        return response.json() as Promise<Fixture>;
      };

      let meshAssetsPromise: Promise<void> | null = null;
      const ensureMeshAssets = () => {
        if (meshAssetsPromise) return meshAssetsPromise;
        meshAssetsPromise = loadJsonFixture<MeshFixture>(
          new URL('./hero_mesh_36s40p.compact.json', import.meta.url),
        )
          .then((meshFixture) => {
            if (cancelled) return;
            const coordinates = new Int16Array(decodeBase64(meshFixture.coordinates).buffer);
            const edgeIndices = new Uint16Array(decodeBase64(meshFixture.edgeIndices).buffer);
            const fixtureScale = meshFixture.coordinateScale * MOTOR_R / meshFixture.outerRadius;
            const statorMeshVertices: number[] = [];
            const rotorMeshVertices: number[] = [];
            const meshZ = STACK / 2 + 0.72;
            const rotorMeshRadius = MAGNET_IN_R - 0.05;
            for (let index = 0; index < edgeIndices.length; index += 2) {
              const firstSourceOffset = edgeIndices[index] * 2;
              const secondSourceOffset = edgeIndices[index + 1] * 2;
              const x1 = coordinates[firstSourceOffset] * fixtureScale;
              const y1 = coordinates[firstSourceOffset + 1] * fixtureScale;
              const x2 = coordinates[secondSourceOffset] * fixtureScale;
              const y2 = coordinates[secondSourceOffset + 1] * fixtureScale;
              const isRotorEdge = Math.min(Math.hypot(x1, y1), Math.hypot(x2, y2)) >= rotorMeshRadius;
              const targetVertices = isRotorEdge ? rotorMeshVertices : statorMeshVertices;
              targetVertices.push(x1, y1, meshZ, x2, y2, meshZ);
            }
            const meshLineMaterial = new THREE.LineBasicMaterial({
              color: 0xcbd5e1,
              transparent: true,
              opacity: 0,
              depthTest: false,
              depthWrite: false,
              toneMapped: false,
            });
            meshLineMaterial.userData.baseOpacity = 1;
            meshMats.push(meshLineMaterial);
            const createMeshEdges = (vertices: number[]) => {
              const geometry = new THREE.BufferGeometry();
              geometry.setAttribute('position', new THREE.Float32BufferAttribute(vertices, 3));
              const edges = new THREE.LineSegments(geometry, meshLineMaterial);
              edges.renderOrder = 11;
              meshLineObjects.push(edges);
              return edges;
            };
            femGroup.add(createMeshEdges(statorMeshVertices));
            rotorFemGroup.add(createMeshEdges(rotorMeshVertices));
            requestRenderRef.current?.();
          })
          .catch(markAssetLoadError);
        return meshAssetsPromise;
      };

      let fieldAssetsPromise: Promise<void> | null = null;
      let fieldAssetsReady = false;
      const ensureFieldAssets = () => {
        if (fieldAssetsPromise) return fieldAssetsPromise;
        fieldAssetsPromise = Promise.all([
          loadJsonFixture<FieldFixture>(new URL('./hero_field_36s40p.compact.json', import.meta.url)),
          loadJsonFixture<HeatmapFixture>(new URL('./hero_b_heatmap_36s40p.compact.json', import.meta.url)),
        ])
          .then(([solvedFieldFixture, solvedHeatmapFixture]) => {
            if (cancelled) return;

            // The heatmap is generated from the same solved sweep as the contours.
            // Two texture planes crossfade between adjacent mechanical-angle frames,
            // so |B|, orange field lines, and rotor motion share one playback clock.
            if (
              solvedHeatmapFixture.schemaVersion !== 'coilem.landing_b_heatmap.v3'
              || solvedHeatmapFixture.sectors !== solvedFieldFixture.sectors
              || solvedHeatmapFixture.frames.length !== solvedFieldFixture.frames.length
              || Math.abs(solvedHeatmapFixture.periodMechanicalDeg - solvedFieldFixture.periodMechanicalDeg) > 1e-6
              || Math.abs(solvedHeatmapFixture.frameStepMechanicalDeg - solvedFieldFixture.frameStepMechanicalDeg) > 1e-6
            ) {
              throw new Error('landing heatmap playback does not match the solved field sweep');
            }
            const paletteLut = new Uint8Array(256 * 3);
            for (let value = 0; value < 256; value += 1) {
              const palettePosition = (value / 255) * (SOLVED_HEATMAP_PALETTE.length - 1);
              const paletteStart = Math.min(SOLVED_HEATMAP_PALETTE.length - 1, Math.floor(palettePosition));
              const paletteEnd = Math.min(SOLVED_HEATMAP_PALETTE.length - 1, paletteStart + 1);
              const blend = palettePosition - paletteStart;
              const start = SOLVED_HEATMAP_PALETTE[paletteStart];
              const end = SOLVED_HEATMAP_PALETTE[paletteEnd];
              for (let channel = 0; channel < 3; channel += 1) {
                const shift = (2 - channel) * 8;
                const startChannel = (start >> shift) & 0xff;
                const endChannel = (end >> shift) & 0xff;
                paletteLut[value * 3 + channel] = Math.round(startChannel + (endChannel - startChannel) * blend);
              }
            }
            const heatmapTextures = solvedHeatmapFixture.frames.map((frame) => {
              const values = decodeBase64(frame.values);
              const expectedLength = solvedHeatmapFixture.width * solvedHeatmapFixture.height;
              if (values.length !== expectedLength) {
                throw new Error('landing heatmap frame has an invalid raster size');
              }
              const pixels = new Uint8Array(expectedLength * 4);
              for (let pixel = 0; pixel < expectedLength; pixel += 1) {
                const value = values[pixel];
                const target = pixel * 4;
                pixels[target] = paletteLut[value * 3];
                pixels[target + 1] = paletteLut[value * 3 + 1];
                pixels[target + 2] = paletteLut[value * 3 + 2];
                pixels[target + 3] = 255;
              }
              const texture = new THREE.DataTexture(
                pixels,
                solvedHeatmapFixture.width,
                solvedHeatmapFixture.height,
                THREE.RGBAFormat,
                THREE.UnsignedByteType,
              );
              texture.colorSpace = THREE.SRGBColorSpace;
              texture.wrapS = THREE.RepeatWrapping;
              texture.flipY = false;
              texture.magFilter = THREE.LinearFilter;
              texture.minFilter = THREE.LinearFilter;
              texture.generateMipmaps = false;
              texture.needsUpdate = true;
              textures.push(texture);
              return texture;
            });
            const heatmapZ = STACK / 2 + 1.02;
            const heatmapGeometry = new THREE.RingGeometry(
              solvedHeatmapFixture.innerRadius * MM,
              solvedHeatmapFixture.outerRadius * MM,
              192,
              1,
            );
            // Unroll the ring onto the raster: once round the motor is `sectors` repeats.
            const heatmapUv = heatmapGeometry.getAttribute('uv');
            for (let vertex = 0; vertex < heatmapUv.count; vertex += 1) {
              const column = vertex % 193;
              heatmapUv.setXY(vertex, (column / 192) * solvedHeatmapFixture.sectors, vertex < 193 ? 0 : 1);
            }
            for (let index = 0; index < 2; index += 1) {
              const material = new THREE.MeshBasicMaterial({
                map: heatmapTextures[0],
                transparent: true,
                opacity: 0,
                side: THREE.DoubleSide,
                depthTest: false,
                depthWrite: false,
                toneMapped: false,
              });
              material.userData.baseOpacity = 0.46;
              material.userData.frameWeight = 0;
              material.userData.frameIndex = 0;
              heatmapMats.push(material);
              const mesh = new THREE.Mesh(heatmapGeometry, material);
              mesh.position.z = heatmapZ;
              mesh.renderOrder = 8;
              heatmapFrameMeshes.push(mesh);
              heatmapGroup.add(mesh);
            }

            const zFront = STACK / 2 + 1.32;
            const fieldLineColor = new THREE.Color(SOLVED_FIELD_LINE_COLOR);
            solvedFieldFixture.frames.forEach((fieldFrame) => {
              const positions: number[] = [];
              const colors: number[] = [];
              const lineScale = solvedFieldFixture.coordinateScale * MM;
              for (let sector = 0; sector < solvedFieldFixture.sectors; sector += 1) {
                const angle = (sector * Math.PI * 2) / solvedFieldFixture.sectors;
                const cos = Math.cos(angle) * lineScale;
                const sin = Math.sin(angle) * lineScale;
                fieldFrame.levels.flat().forEach((polyline) => {
                  for (let pointIndex = 1; pointIndex < polyline.length; pointIndex += 1) {
                    [polyline[pointIndex - 1], polyline[pointIndex]].forEach(([x, y]) => {
                      positions.push(x * cos - y * sin, x * sin + y * cos, zFront);
                      colors.push(fieldLineColor.r, fieldLineColor.g, fieldLineColor.b);
                    });
                  }
                });
              }
              const geometry = new THREE.BufferGeometry();
              geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
              geometry.setAttribute('color', new THREE.Float32BufferAttribute(colors, 3));
              const material = new THREE.LineBasicMaterial({
                vertexColors: true,
                transparent: true,
                opacity: 0,
                blending: THREE.NormalBlending,
                depthTest: false,
                depthWrite: false,
              });
              material.userData.frameWeight = 0;
              material.userData.baseOpacity = 0.9;
              fieldFrameMaterials.push(material);
              const lines = new THREE.LineSegments(geometry, material);
              lines.visible = false;
              lines.renderOrder = 10;
              fieldFrameMeshes.push(lines);
              fluxGroup.add(lines);
            });

            updateSolvedFieldPlayback = (rotorAngleRad: number) => {
              // The rotor, field contours, and |B| heatmap all represent the same
              // solved mechanical angle. Keep them on one playback clock so the
              // raster cannot counter-rotate relative to the magnets.
              const solvedPlayback = resolveLandingSolvedPlayback(
                rotorAngleRad,
                solvedFieldFixture.periodMechanicalDeg,
                solvedFieldFixture.frameStepMechanicalDeg,
                solvedFieldFixture.frames.length,
              );
              [solvedPlayback.frameA, solvedPlayback.frameB].forEach((frameIndex, layerIndex) => {
                const material = heatmapMats[layerIndex];
                if (material.userData.frameIndex !== frameIndex) {
                  material.map = heatmapTextures[frameIndex];
                  material.userData.frameIndex = frameIndex;
                  material.needsUpdate = true;
                }
                material.userData.frameWeight = layerIndex === 0
                  ? 1 - solvedPlayback.blend
                  : solvedPlayback.blend;
              });
              fieldFrameMaterials.forEach((material, index) => {
                material.userData.frameWeight = index === solvedPlayback.frameA
                  ? 1 - solvedPlayback.blend
                  : index === solvedPlayback.frameB
                    ? solvedPlayback.blend
                    : 0;
              });
            };
            updateSolvedFieldPlayback(rotorGroup.rotation.z);
            fieldAssetsReady = true;
            requestRenderRef.current?.();
          })
          .catch(() => {
            // The view cycle loads this in the background. If that fails, keep the
            // working view and stop the cycle; picking Field tries again.
            fieldAssetsPromise = null;
            if (activeStepRef.current === PREVIEW_MODES.indexOf('field')) markAssetLoadError();
            else autoCycleRef.current = false;
          });
        return fieldAssetsPromise;
      };

      motorGroup.add(heatmapGroup, fluxGroup);
      assetLoaderRef.current = {
        mesh: () => { void ensureMeshAssets(); },
        field: () => { void ensureFieldAssets(); },
      };
      let openingAssetsSettled = false;
      void ensureMeshAssets().then(() => {
        openingAssetsSettled = true;
        requestRenderRef.current?.();
      });

      // Opaque solids shade each other; see-through layers (the sleeve, the air
      // gap) and parts faded or switched off must not leave a shadow behind.
      const shadowCasters: Array<{ mesh: THREE.Mesh; material: THREE.Material }> = [];
      motorGroup.traverse((object) => {
        if (!(object instanceof THREE.Mesh)) return;
        const material = object.material as THREE.Material;
        if (!(material instanceof THREE.MeshPhysicalMaterial)) return;
        if ((material.userData.baseOpacity ?? 1) < 0.9) return;
        object.receiveShadow = true;
        shadowCasters.push({ mesh: object, material });
      });
      const updateShadowCasters = () => {
        shadowCasters.forEach(({ mesh, material }) => {
          mesh.castShadow = material.visible && material.opacity > 0.6;
        });
      };

      // A soft contact shadow under the stator, so the motor sits on something.
      const makeContactShadowTexture = () => {
        const textureCanvas = document.createElement('canvas');
        textureCanvas.width = textureCanvas.height = 128;
        const context = textureCanvas.getContext('2d');
        if (context) {
          const gradient = context.createRadialGradient(64, 64, 4, 64, 64, 64);
          gradient.addColorStop(0, 'rgba(0, 0, 0, 0.9)');
          gradient.addColorStop(0.45, 'rgba(0, 0, 0, 0.42)');
          gradient.addColorStop(1, 'rgba(0, 0, 0, 0)');
          context.fillStyle = gradient;
          context.fillRect(0, 0, 128, 128);
        }
        const texture = new THREE.CanvasTexture(textureCanvas);
        textures.push(texture);
        return texture;
      };
      const contactShadowMaterial = new THREE.MeshBasicMaterial({
        map: makeContactShadowTexture(),
        transparent: true,
        opacity: 0.55,
        depthWrite: false,
      });
      contactShadowMaterial.userData.baseOpacity = 0.55;
      contactShadowMaterial.userData.fieldOpacityScale = 0.3;
      solidMats.push(contactShadowMaterial);
      const contactShadow = new THREE.Mesh(
        new THREE.PlaneGeometry(MOTOR_R * 3.1, STACK * 2.6),
        contactShadowMaterial,
      );
      contactShadow.rotation.x = -Math.PI / 2;
      contactShadow.position.y = -MOTOR_R * 1.03;
      contactShadow.renderOrder = -1;

      scene.add(contactShadow, motorGroup, wireGroup, femGroup);
      sceneStateRef.current = { rotorGroup, wireRotorGroup };
      const explodeTargets: Array<{
        object: THREE.Object3D;
        baseZ: number;
        targetOffsetZ: number;
        phaseStart: number;
        phaseEnd: number;
      }> = [];
      const explodePartRefs = new Map<LandingPartId, THREE.Object3D>();
      const registerExplodeTargets = (root: THREE.Object3D, captureAnchors = false) => {
        root.traverse((object) => {
          if (!('material' in object)) return;
          const objectMaterial = object.material as THREE.Material | THREE.Material[];
          const partId = (Array.isArray(objectMaterial) ? objectMaterial : [objectMaterial])
            .map((material) => material.userData.landingPart as LandingPartId | undefined)
            .find(Boolean);
          if (!partId) return;
          // Full explode uses non-overlapping axial stations. The coils live in a
          // scaled parent, so their local offset is enlarged to match.
          const targetOffsetZ = EXPLODED_OFFSET_Z[partId] / (partId === 'windings' ? COIL_SCALE : 1);
          if (targetOffsetZ !== 0) {
            if (captureAnchors && !explodePartRefs.has(partId)) {
              explodePartRefs.set(partId, object);
            }
            const [phaseStart, phaseEnd] = EXPLODE_PHASES[partId];
            explodeTargets.push({
              object,
              baseZ: object.position.z,
              targetOffsetZ,
              phaseStart,
              phaseEnd,
            });
          }
        });
      };
      registerExplodeTargets(motorGroup, true);
      registerExplodeTargets(wireGroup);

      const _anchorWorld = new THREE.Vector3();
      const _anchorBox = new THREE.Box3();
      const landingCalloutDefs: ReadonlyArray<{
        id: LandingPartId;
        text: string;
        tone: 'amber' | 'cyan';
        radius: number;
      }> = [
        { id: 'bell', text: 'Rotor bell', tone: 'cyan', radius: MOTOR_R },
        { id: 'rotor', text: 'Rotor ring', tone: 'amber', radius: MOTOR_R },
        { id: 'magnets', text: 'Magnets', tone: 'amber', radius: ROTOR_YOKE_IN_R },
        { id: 'airgap', text: 'Air gap', tone: 'cyan', radius: AIRGAP_R },
        { id: 'hub', text: 'Stator hub', tone: 'cyan', radius: STATOR_BORE_R },
        { id: 'windings', text: 'Windings', tone: 'amber', radius: TOOTH_SHOULDER_R },
        { id: 'stator', text: 'Stator', tone: 'amber', radius: TOOTH_TIP_R },
      ];
      const landingCalloutSpecs: CadCalloutSpec[] = landingCalloutDefs.map((item, idx) => {
        const lane: 'top' | 'bottom' = idx % 2 === 0 ? 'top' : 'bottom';
        const ySign = lane === 'top' ? 1 : -1;
        return {
          text: item.text,
          lane,
          tone: item.tone,
          getAnchor: (out) => {
            const activeMode = PREVIEW_MODES[activeStepRef.current];
            if (!partVisibilityRef.current[item.id] || MODE_HIDDEN_PARTS[activeMode].includes(item.id)) return false;
            const rep = explodePartRefs.get(item.id);
            if (!rep) return false;
            _anchorBox.setFromObject(rep).getCenter(_anchorWorld);
            out.set(0, ySign * item.radius * motorGroup.scale.x, _anchorWorld.z);
            return true;
          },
        };
      });
      const landingCalloutNodes = calloutSvgRef.current
        ? buildCadCallouts(calloutSvgRef.current, landingCalloutSpecs)
        : [];

      const resize = () => {
        const width = stage.clientWidth;
        const height = stage.clientHeight;
        if (width <= 0 || height <= 0) return;
        // The motor is drawn past the stage, up behind the navigation and left
        // behind the headline. styles.css sets how big it is and where it sits;
        // fullscreen and narrow screens leave these unset and fill the stage.
        const style = window.getComputedStyle(stage);
        const setting = (name: string, fallback: number) => {
          const value = Number.parseFloat(style.getPropertyValue(name));
          return Number.isFinite(value) ? value : fallback;
        };
        const hero = stage.closest('.hero');
        const spill = { left: 0, top: 0, right: 0, bottom: 0 };
        if (hero && setting('--motor-spill', 0) > 0) {
          const stageBox = stage.getBoundingClientRect();
          const heroBox = hero.getBoundingClientRect();
          spill.left = Math.round(width * setting('--motor-spill', 0) / 100);
          spill.top = Math.max(0, Math.round(stageBox.top + window.scrollY));
          spill.right = Math.max(0, Math.round(document.documentElement.clientWidth - stageBox.right));
          spill.bottom = Math.max(0, Math.round(heroBox.bottom - stageBox.bottom));
        }
        const drawnWidth = width + spill.left + spill.right;
        const drawnHeight = height + spill.top + spill.bottom;
        canvas.style.left = `${-spill.left}px`;
        canvas.style.top = `${-spill.top}px`;
        canvas.style.width = `${drawnWidth}px`;
        canvas.style.height = `${drawnHeight}px`;
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2, Math.sqrt(MAX_DRAWN_PIXELS / (drawnWidth * drawnHeight))));
        renderer.setSize(drawnWidth, drawnHeight, false);
        camera.aspect = width / height;
        camera.zoom = setting('--motor-scale', 1);
        // An enlarged motor would leave the picture if it could be zoomed as far again.
        controls.minDistance = MIN_VIEW_DISTANCE * camera.zoom;
        camera.setViewOffset(
          width,
          height,
          -spill.left - width * setting('--motor-shift-x', 0) / 100,
          -spill.top - height * setting('--motor-shift-y', 0) / 100,
          drawnWidth,
          drawnHeight,
        );
        camera.updateProjectionMatrix();
        requestRenderRef.current?.();
      };
      const resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(stage);
      resizeObserver.observe(document.body); // The stage can move down the page without changing size.
      resize();

      // Views fade into each other, except the opening one: the still image gives
      // way to the finished mesh.
      let openingDrawn = false;
      const lerp = (current: number, target: number, factor: number) => (
        renderContinuously && openingDrawn ? current + (target - current) * factor : target
      );
      const timer = new THREE.Timer();
      timer.connect(document);
      let idleOrbitDirection = 1;
      let animationFrame = 0;
      let isStageVisible = true;
      let isDragging = false;
      let viewSeconds = 0;
      const handleDragStart = () => { isDragging = true; };
      const handleDragEnd = () => { isDragging = false; };
      controls.addEventListener('start', handleDragStart);
      controls.addEventListener('end', handleDragEnd);
      // This runs only while the motor is on screen, so the clock pauses with it.
      const advanceViewCycle = (elapsedSeconds: number) => {
        if (!autoCycleRef.current || !renderContinuously || immersiveRef.current || isDragging) {
          viewSeconds = 0;
          return;
        }
        viewSeconds += elapsedSeconds;
        if (viewSeconds < VIEW_CYCLE_SECONDS || !fieldAssetsReady) return;
        viewSeconds = 0;
        const position = VIEW_CYCLE.indexOf(PREVIEW_MODES[activeStepRef.current]);
        setActiveStep(PREVIEW_MODES.indexOf(VIEW_CYCLE[(position + 1) % VIEW_CYCLE.length]));
      };
      const materialVisibilityScale = (material: THREE.Material) => {
        const partId = material.userData.landingPart as LandingPartId | undefined;
        if (!partId) return 1;
        const activeMode = PREVIEW_MODES[activeStepRef.current];
        return partVisibilityRef.current[partId] && !MODE_HIDDEN_PARTS[activeMode].includes(partId) ? 1 : 0;
      };
      const applyMaterialVisibility = (material: THREE.Material) => {
        const visibilityScale = materialVisibilityScale(material);
        // Opacity alone does not stop a transparent Three.js material from
        // writing to the depth buffer and masking components behind it.
        material.visible = visibilityScale > 0;
        return visibilityScale;
      };
      const renderFrame = (timestamp?: number) => {
        animationFrame = 0;
        if (!isStageVisible || document.visibilityState !== 'visible') return;
        if (renderContinuously) animationFrame = window.requestAnimationFrame(renderFrame);
        timer.update(timestamp);
        const deltaSeconds = Math.min(timer.getDelta(), 0.04);
        const target = VIEW_STATES[activeStepRef.current];
        solidMats.forEach((material) => {
          const visibilityScale = applyMaterialVisibility(material);
          const fieldOpacityScale = activeStepRef.current === 2
            ? (material.userData.fieldOpacityScale ?? 1)
            : 1;
          material.opacity = lerp(
            material.opacity,
            target.solid
              * (material.userData.baseOpacity ?? 1)
              * fieldOpacityScale
              * visibilityScale,
            0.1,
          );
        });
        wireMats.forEach((material) => {
          const visibilityScale = applyMaterialVisibility(material);
          material.opacity = lerp(
            material.opacity,
            target.wire * (material.userData.baseOpacity ?? 1) * visibilityScale,
            0.1,
          );
        });
        meshMats.forEach((material) => {
          material.opacity = lerp(material.opacity, target.mesh * (material.userData.baseOpacity ?? 1), 0.1);
        });
        meshLineObjects.forEach((edges) => {
          edges.renderOrder = activeStepRef.current === 2 ? 7 : 11;
        });
        airgapMats.forEach((material) => {
          const visibilityScale = applyMaterialVisibility(material);
          material.opacity = lerp(
            material.opacity,
            target.airgap * (material.userData.baseOpacity ?? 1) * visibilityScale,
            0.1,
          );
        });
        updateShadowCasters();
        wireGroup.visible = wireMats.some((material) => material.visible && material.opacity > 0.02);
        femGroup.visible = (meshMats[0]?.opacity ?? 0) > 0.02;

        if (renderContinuously) {
          rotorGroup.rotation.z -= ROTOR_SPIN_RADIANS_PER_SECOND * deltaSeconds;
        }
        wireRotorGroup.rotation.z = rotorGroup.rotation.z;
        rotorFemGroup.rotation.z = rotorGroup.rotation.z;
        updateSolvedFieldPlayback(rotorGroup.rotation.z);
        fieldFrameMaterials.forEach((material, index) => {
          const frameOpacity = target.flux * material.userData.baseOpacity * material.userData.frameWeight;
          material.opacity = lerp(material.opacity, frameOpacity, 0.18);
          fieldFrameMeshes[index].visible = material.opacity > 0.008 || material.userData.frameWeight > 0;
        });
        heatmapMats.forEach((material, index) => {
          const frameOpacity = target.heatmap * material.userData.baseOpacity * material.userData.frameWeight;
          material.opacity = lerp(material.opacity, frameOpacity, 0.18);
          heatmapFrameMeshes[index].visible = material.opacity > 0.008 || material.userData.frameWeight > 0;
        });
        const explodeProgress = (immersiveRef.current ? explodeAmountRef.current : 0) / 100;
        explodeTargets.forEach(({ object, baseZ, targetOffsetZ, phaseStart, phaseEnd }) => {
          const phaseProgress = THREE.MathUtils.clamp(
            (explodeProgress - phaseStart) / (phaseEnd - phaseStart),
            0,
            1,
          );
          object.position.z = lerp(object.position.z, baseZ + phaseProgress * targetOffsetZ, 0.14);
        });
        // The stations fan out sideways, so upright phone screens need a smaller motor.
        const fullyExplodedScale = EXPLODED_ASSEMBLY_SCALE * (camera.aspect < 0.8 ? 0.88 : 1);
        const explodedAssemblyScale = 1 - explodeProgress * (1 - fullyExplodedScale);
        const assemblyScale = lerp(motorGroup.scale.x, explodedAssemblyScale, 0.14);
        motorGroup.scale.setScalar(assemblyScale);
        wireGroup.scale.setScalar(assemblyScale);
        const explodedSceneOffsetZ = lerp(
          motorGroup.position.z,
          EXPLODED_SCENE_OFFSET_Z * explodeProgress,
          0.14,
        );
        motorGroup.position.z = explodedSceneOffsetZ;
        wireGroup.position.z = explodedSceneOffsetZ;
        const analysisLayerProgress = THREE.MathUtils.clamp(
          explodeProgress / EXPLODE_PHASES.stator[1],
          0,
          1,
        );
        const analysisLayerOffsetZ = lerp(
          heatmapGroup.position.z,
          ANALYSIS_LAYER_EXPLODED_OFFSET_Z * analysisLayerProgress,
          0.14,
        );
        // Mesh mode and Field mode share one front-most axial station. The
        // FEA mesh is scene-level, so mirror the motor assembly's scale and
        // convert the child-local offset into world space.
        heatmapGroup.position.z = analysisLayerOffsetZ;
        fluxGroup.position.z = analysisLayerOffsetZ;
        femGroup.position.z = explodedSceneOffsetZ + analysisLayerOffsetZ * assemblyScale;
        femGroup.scale.setScalar(assemblyScale);
        controls.maxDistance = immersiveRef.current && stage.clientHeight > stage.clientWidth
          ? IMMERSIVE_PORTRAIT_MAX_DISTANCE
          : 280;
        controls.minAzimuthAngle = immersiveRef.current ? -Infinity : -IDLE_ORBIT_LIMIT_RAD;
        controls.maxAzimuthAngle = immersiveRef.current ? Infinity : IDLE_ORBIT_LIMIT_RAD;
        controls.autoRotate = renderContinuously && !immersiveRef.current;
        if (controls.autoRotate) {
          const azimuthAngle = controls.getAzimuthalAngle();
          if (azimuthAngle <= IDLE_SWAY_MIN_RAD) {
            idleOrbitDirection = -1;
          } else if (azimuthAngle >= IDLE_SWAY_MAX_RAD) {
            idleOrbitDirection = 1;
          }
          controls.autoRotateSpeed = IDLE_ORBIT_SPEED * idleOrbitDirection;
        }
        controls.update(deltaSeconds);
        renderer.render(scene, camera);
        if (openingAssetsSettled && !openingDrawn) {
          openingDrawn = true;
          onReadyRef.current?.();
          if (renderContinuously && autoCycleRef.current) void ensureFieldAssets();
        } else if (openingDrawn) {
          advanceViewCycle(Math.min(timer.getDelta(), 0.25));
        }
        updateCadCallouts(
          calloutSvgRef.current,
          stage,
          camera,
          controls.target,
          landingCalloutNodes,
          explodeProgress,
          {
            fadeStart: 0.18,
            fadeEnd: 0.45,
            topClearance: 108,
            bottomClearance: 78,
          },
        );
      };
      const resumeRendering = () => {
        if (animationFrame || !isStageVisible || document.visibilityState !== 'visible') return;
        animationFrame = window.requestAnimationFrame(renderFrame);
      };
      requestRenderRef.current = resumeRendering;
      controls.addEventListener('change', resumeRendering);
      const visibilityObserver = new IntersectionObserver(([entry]) => {
        isStageVisible = entry?.isIntersecting ?? false;
        if (isStageVisible) {
          resumeRendering();
        } else if (animationFrame) {
          window.cancelAnimationFrame(animationFrame);
          animationFrame = 0;
        }
      }, { rootMargin: '120px' });
      const handleVisibilityChange = () => {
        if (document.visibilityState === 'visible') {
          resumeRendering();
        } else if (animationFrame) {
          window.cancelAnimationFrame(animationFrame);
          animationFrame = 0;
        }
      };
      visibilityObserver.observe(stage);
      document.addEventListener('visibilitychange', handleVisibilityChange);
      resumeRendering();

      disposeScene = () => {
        if (animationFrame) window.cancelAnimationFrame(animationFrame);
        requestRenderRef.current = null;
        controls.removeEventListener('change', resumeRendering);
        controls.removeEventListener('start', handleDragStart);
        controls.removeEventListener('end', handleDragEnd);
        visibilityObserver.disconnect();
        document.removeEventListener('visibilitychange', handleVisibilityChange);
        resizeObserver.disconnect();
        controls.dispose();
        timer.dispose();
        assetLoaderRef.current = null;
        sceneStateRef.current = null;
        const geometries = new Set<THREE.BufferGeometry>();
        const sceneMaterials = new Set<THREE.Material>();
        scene.traverse((object) => {
          if ('geometry' in object && object.geometry instanceof THREE.BufferGeometry) geometries.add(object.geometry);
          if ('material' in object) {
            const objectMaterial = object.material as THREE.Material | THREE.Material[];
            (Array.isArray(objectMaterial) ? objectMaterial : [objectMaterial]).forEach((material) => sceneMaterials.add(material));
          }
        });
        geometries.forEach((geometry) => geometry.dispose());
        sceneMaterials.forEach((material) => material.dispose());
        textures.forEach((texture) => texture.dispose());
        environmentTarget.dispose();
        pmrem.dispose();
        renderer.dispose();
        if (calloutSvgRef.current) {
          calloutSvgRef.current.replaceChildren();
          calloutSvgRef.current.style.opacity = '0';
        }
      };
    };

    initialize().catch(() => {
      if (!cancelled) {
        setLoadError(true);
        setActiveStep(0);
        onReadyRef.current?.();
      }
    });

    return () => {
      cancelled = true;
      disposeScene();
    };
  }, []);

  return (
    <div
      className={`landing-3d-preview${isImmersive ? ' is-immersive' : ''}`}
      role={isImmersive ? 'dialog' : undefined}
      aria-modal={isImmersive || undefined}
      aria-label="Interactive robot-joint outrunner preview, 40 poles and 36 slots"
    >
      <p className="landing-3d-model-label">40-pole, 36-slot outrunner</p>
      <div className="landing-3d-body">
        <div
          ref={stageRef}
          className="landing-3d-stage"
          onDoubleClick={handleStageDoubleClick}
          onPointerDown={handleStagePointerDown}
          onPointerUp={handleStagePointerUp}
          onPointerCancel={() => { touchStartRef.current = null; }}
        >
          <canvas ref={canvasRef} aria-hidden="true" />
          <div ref={dragAreaRef} className="landing-3d-drag-area" aria-hidden="true" />
          <svg className="cad-callouts" ref={calloutSvgRef} aria-hidden="true" />
          {loadError && <div className="landing-3d-error">3D preview unavailable</div>}
          <button
            ref={fullscreenButtonRef}
            type="button"
            className="landing-fullscreen-button"
            aria-label={isImmersive ? 'Exit fullscreen motor view' : 'Open fullscreen motor view'}
            aria-keyshortcuts={isImmersive ? 'Escape' : undefined}
            title={isImmersive ? 'Exit fullscreen' : 'View motor fullscreen'}
            onPointerDown={(event) => event.stopPropagation()}
            onPointerUp={(event) => event.stopPropagation()}
            onClick={toggleImmersive}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              {isImmersive ? (
                <path d="M9 3v6H3M15 3v6h6M9 21v-6H3M15 21v-6h6" />
              ) : (
                <path d="M9 3H3v6M15 3h6v6M9 21H3v-6M15 21h6v-6" />
              )}
            </svg>
          </button>
          {isImmersive && (
            <label
              className="landing-explode-control"
              onPointerDown={(event) => event.stopPropagation()}
              onPointerUp={(event) => event.stopPropagation()}
              onDoubleClick={(event) => event.stopPropagation()}
            >
              <span>Explode</span>
              <input
                type="range"
                min="0"
                max="100"
                step="1"
                value={explodeAmount}
                aria-label="Explode motor assembly"
                onChange={(event) => setExplodeAmount(Number(event.target.value))}
              />
              <output>{explodeAmount}%</output>
            </label>
          )}
          {isImmersive && (
            <div
              className="landing-part-visibility-control"
              role="group"
              aria-label="Motor component visibility"
              onPointerDown={(event) => event.stopPropagation()}
              onPointerUp={(event) => event.stopPropagation()}
              onPointerCancel={(event) => event.stopPropagation()}
            >
              {LANDING_PARTS.map((part) => {
                const hiddenByMode = MODE_HIDDEN_PARTS[activeMode].includes(part.id);
                const visible = partVisibility[part.id] && !hiddenByMode;
                return (
                  <button
                    key={part.id}
                    type="button"
                    className={visible ? 'is-visible' : ''}
                    aria-pressed={visible}
                    disabled={hiddenByMode}
                    title={hiddenByMode ? `${part.label} hidden in ${activeMode} view` : `Toggle ${part.label}`}
                    onClick={() => togglePart(part.id)}
                  >
                    <span aria-hidden="true" />
                    {part.label}
                  </button>
                );
              })}
            </div>
          )}
          <LandingPreviewModeControl
            activeMode={activeMode}
            ariaLabel="Motor preview view"
            onSelect={selectMode}
            disabledModes={loadError ? ['mesh', 'field'] : []}
          />
        </div>
      </div>
    </div>
  );
};
