//! Planar geometry and sizing model for 2D motor cross-section meshing.

use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct PointDef {
    pub id: i64,
    pub x: f64,
    pub y: f64,
    /// Target element size at this point. Used only with `size_from_points`.
    #[serde(default)]
    pub lc: Option<f64>,
}

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct CurveDef {
    pub id: i64,
    /// "line" or "arc". An arc runs the short way round from start to end.
    pub kind: String,
    pub start: i64,
    pub end: i64,
    #[serde(default)]
    pub center: Option<i64>,
}

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct LoopDef {
    pub id: i64,
    /// Curve ids; a negative id walks the curve backwards.
    pub curves: Vec<i64>,
}

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct SurfaceDef {
    pub id: i64,
    /// First loop is the outer boundary, the rest are holes.
    pub loops: Vec<i64>,
}

/// Size that grows linearly with distance from a set of points and curves:
/// `size_min` up to `dist_min`, `size_max` beyond `dist_max`.
#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct FieldDef {
    #[serde(default)]
    pub points: Vec<i64>,
    #[serde(default)]
    pub curves: Vec<i64>,
    pub size_min: f64,
    pub size_max: f64,
    pub dist_min: f64,
    pub dist_max: f64,
}

/// Periodic 1D curve tie: slave curve inherits master curve's nodes under a 2D affine map.
/// `transform` is `[a00, a01, tx, a10, a11, ty]` mapping master -> slave.
#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct PeriodicCurveDef {
    pub slave: i64,
    pub master: i64,
    pub transform: [f64; 6],
}

/// Periodic 2D surface copy: slave surface copies master surface's triangulation
/// under a 2D affine map `[a00, a01, tx, a10, a11, ty]` mapping master -> slave.
#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct PeriodicSurfaceDef {
    pub slave: i64,
    pub master: i64,
    pub transform: [f64; 6],
}

#[inline(always)]
pub fn apply_affine(m: &[f64; 6], p: [f64; 2]) -> [f64; 2] {
    [
        m[0] * p[0] + m[1] * p[1] + m[2],
        m[3] * p[0] + m[4] * p[1] + m[5],
    ]
}

fn default_size_max() -> f64 {
    1.0e22
}
fn default_true() -> bool {
    true
}
fn default_smoothing() -> u32 {
    2
}
fn default_max_growth() -> f64 {
    0.5
}
fn default_min_circle_nodes() -> u32 {
    7
}

#[derive(Deserialize, Serialize, Clone, Debug)]
pub struct Options {
    #[serde(default)]
    pub size_min: f64,
    #[serde(default = "default_size_max")]
    pub size_max: f64,
    /// Interpolate the point sizes along each curve.
    #[serde(default = "default_true")]
    pub size_from_points: bool,
    /// Carry boundary sizes into the surface interior.
    #[serde(default = "default_true")]
    pub extend_from_boundary: bool,
    /// Smoothing passes after refinement.
    #[serde(default = "default_smoothing")]
    pub smoothing: u32,
    /// Fewest nodes a full circle may be meshed with.
    #[serde(default = "default_min_circle_nodes")]
    pub min_circle_nodes: u32,
    /// Most the target size may grow per unit length along a curve.
    #[serde(default = "default_max_growth")]
    pub max_growth: f64,
    /// How often the drawing repeats in a full turn: the pole and slot counts.
    /// Full circles drawn as equal arcs get a node count that shares no factor
    /// with any of these. Empty meshes such circles arc by arc.
    #[serde(default)]
    pub repeats: Vec<u32>,
    /// Worker threads; 0 picks the machine's parallelism.
    #[serde(default)]
    pub threads: usize,
}

impl Default for Options {
    fn default() -> Self {
        Options {
            size_min: 0.0,
            size_max: default_size_max(),
            size_from_points: true,
            extend_from_boundary: true,
            smoothing: default_smoothing(),
            min_circle_nodes: default_min_circle_nodes(),
            max_growth: default_max_growth(),
            repeats: Vec::new(),
            threads: 0,
        }
    }
}

#[derive(Deserialize, Serialize, Clone, Debug, Default)]
pub struct Model {
    pub points: Vec<PointDef>,
    pub curves: Vec<CurveDef>,
    pub loops: Vec<LoopDef>,
    pub surfaces: Vec<SurfaceDef>,
    /// The background size is the smallest of these fields.
    #[serde(default)]
    pub fields: Vec<FieldDef>,
    /// 1D periodic ties (e.g. sector cut edges and mid-gap arcs).
    #[serde(default)]
    pub periodic_curves: Vec<PeriodicCurveDef>,
    /// 2D periodic surface copies (e.g. stator iron slot pitches).
    #[serde(default)]
    pub periodic_surfaces: Vec<PeriodicSurfaceDef>,
    #[serde(default)]
    pub options: Options,
}

#[derive(Serialize, Deserialize, Clone, Debug, Default)]
pub struct Stats {
    pub nodes: usize,
    pub triangles: usize,
    pub boundary_nodes: usize,
    pub min_quality: f64,
    pub mean_quality: f64,
    pub curves_ms: f64,
    pub surfaces_ms: f64,
    pub total_ms: f64,
}

#[derive(Serialize, Deserialize, Clone, Debug, Default)]
pub struct MeshOut {
    pub nodes: Vec<[f64; 2]>,
    /// Counter-clockwise node indices.
    pub triangles: Vec<[u32; 3]>,
    /// Surface id of each triangle.
    pub triangle_surface: Vec<i64>,
    /// Node indices along each curve, start to end, as (curve id, nodes).
    pub curve_nodes: Vec<(i64, Vec<u32>)>,
    /// Node index of each geometry point that lies on a meshed curve.
    pub point_nodes: Vec<(i64, u32)>,
    pub stats: Stats,
}
