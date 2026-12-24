//! Build a complete coilEM `SolveMeshArtifact` and QA report directly in Rust
//! from a compact geometry + size-field `MeshRequest`.
//!
//! Shared by both the C-ABI library (`libmagnetomesh`) and the `magneto2d`
//! solver binary so Python never walks the triangle list and `magneto2d` can
//! mesh and solve in memory without a JSON round-trip.

use std::collections::{HashMap, HashSet};
use std::time::Instant;

use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};

use crate::model::Model;

pub const MESH_REQUEST_VERSION_V1: &str = "magneto2d_mesh_request/v1";
pub const MESH_REQUEST_VERSION_V2: &str = "magneto2d_mesh_request/v2";

#[derive(Deserialize, Clone, Debug)]
pub struct MeshRequest {
    pub version: String,
    /// Points, curves, loops, surfaces, periodic ties, and size fields.
    pub model: Model,
    /// `(surface_id, region_id)` for every surface.
    pub surface_regions: Vec<(i64, String)>,
    /// Per-region area checks and winding excitation metadata.
    pub regions: Vec<RegionRequest>,
    pub boundary: BoundaryRequest,
    /// Optional sector symmetry metadata (edge curve pairs, frame turn-back, cut lines).
    #[serde(default)]
    pub sector: Option<SectorRequest>,
    /// Smallest acceptable triangle quality (1 is equilateral).
    #[serde(default = "default_min_quality")]
    pub min_quality: f64,
    /// The `SolveMeshArtifact` template with all non-mesh fields pre-populated.
    pub artifact: Value,
}

fn default_min_quality() -> f64 {
    0.01
}

#[derive(Deserialize, Clone, Debug)]
pub struct RegionRequest {
    pub id: String,
    #[serde(default)]
    pub expected_area_mm2: Option<f64>,
    #[serde(default)]
    pub ampere_turns_a: Option<f64>,
    #[serde(default)]
    pub direction: Option<String>,
    #[serde(default)]
    pub turn_fraction: Option<f64>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct BoundaryRequest {
    /// A = 0 on every node at or beyond this radius (inner-rotor motors).
    #[serde(default)]
    pub outer_radius_mm: Option<f64>,
    /// A = 0 on every node of these curves (outer-rotor motors).
    #[serde(default)]
    pub curves: Vec<i64>,
}

#[derive(Deserialize, Clone, Debug)]
pub struct SectorCurvePairReq {
    pub master_curve: i64,
    pub slave_curve: i64,
    /// Rotation [rad] that maps `master_curve` onto `slave_curve`.
    pub rotation_rad: f64,
}

#[derive(Deserialize, Clone, Debug)]
pub struct SectorRequest {
    pub curve_pairs: Vec<SectorCurvePairReq>,
    /// Angle [rad] to rotate the mesh back from the mesh frame to the physical frame.
    #[serde(default)]
    pub turn_back_rad: f64,
    /// Cut ray angles [rad] in the physical frame; nodes within 1e-6 mm are snapped onto them.
    #[serde(default)]
    pub cut_angles_rad: Vec<f64>,
}

/// How a magnet region is magnetized.
#[derive(Clone, Copy, Debug)]
enum MagnetField {
    /// One direction [deg] for the whole magnet.
    Uniform(f64),
    /// Along the radius at every point: +1 outward, -1 inward.
    Radial(f64),
}

impl MagnetField {
    /// Read a magnet's contract entry. A field this mesher does not know is an
    /// error: guessing a direction would solve a different motor.
    fn from_contract(id: &str, region: &Value) -> Result<Self, String> {
        match region.get("magnetization_kind").and_then(Value::as_str) {
            Some("radial") => match region.get("magnetization_radial_sign").and_then(Value::as_i64) {
                Some(sign @ (1 | -1)) => Ok(Self::Radial(sign as f64)),
                _ => Err(format!(
                    "radial magnet region '{id}' needs magnetization_radial_sign 1 or -1"
                )),
            },
            None | Some("uniform") => region
                .get("magnetization_angle_deg")
                .and_then(Value::as_f64)
                .map(Self::Uniform)
                .ok_or_else(|| format!("magnet region '{id}' lacks magnetization_angle_deg")),
            Some(other) => Err(format!(
                "magnet region '{id}' has unknown magnetization_kind '{other}'"
            )),
        }
    }

    /// Direction [deg] in an element, from its corners in the physical frame.
    fn angle_deg(self, corners: [[f64; 2]; 3]) -> f64 {
        match self {
            Self::Uniform(angle) => angle,
            Self::Radial(sign) => {
                let x = corners[0][0] + corners[1][0] + corners[2][0];
                let y = corners[0][1] + corners[1][1] + corners[2][1];
                (sign * y).atan2(sign * x).to_degrees().rem_euclid(360.0)
            }
        }
    }
}

/// Complete meshed output ready either for JSON emission or direct in-memory
/// consumption by `magneto2d`.
#[derive(Debug, Clone)]
pub struct BuiltMeshArtifact {
    pub nodes: Vec<[f64; 2]>,
    pub triangles: Vec<[usize; 3]>,
    pub solve_regions: Vec<String>,
    pub boundary_nodes: Vec<usize>,
    pub sector_edge_pairs: Vec<[usize; 2]>,
    pub element_region_ids: Vec<String>,
    pub element_magnetization: Vec<Option<f64>>,
    pub element_current_density_a_per_m2: Vec<Option<f64>>,
    /// The template artifact with metadata/contracts updated (without the huge
    /// mesh arrays yet; call `into_json_artifact()` to assemble the full JSON).
    pub artifact_shell: Value,
    pub mesh_qa: Value,
    pub generation_ms: f64,
    pub mesh_core_ms: f64,
}

#[derive(Serialize)]
pub struct ArtifactResponse {
    pub solve_mesh_artifact: Value,
    pub mesh_qa: Value,
    pub generation_ms: f64,
    pub mesh_core_ms: f64,
}

fn object<'a>(value: &'a mut Value, what: &str) -> Result<&'a mut Map<String, Value>, String> {
    value
        .as_object_mut()
        .ok_or_else(|| format!("mesh request artifact: {what} must be an object"))
}

fn text(value: &Value, key: &str) -> String {
    value
        .get(key)
        .and_then(Value::as_str)
        .unwrap_or_default()
        .to_string()
}

fn find_root(parent: &mut [u32], mut x: u32) -> u32 {
    while parent[x as usize] != x {
        parent[x as usize] = parent[parent[x as usize] as usize];
        x = parent[x as usize];
    }
    x
}

/// Mesh the request, run full QA, compute boundary/sector pairs and coil currents,
/// and return the typed `BuiltMeshArtifact`.
pub fn build_artifact(request: MeshRequest) -> Result<BuiltMeshArtifact, String> {
    let total_started = Instant::now();
    if request.version != MESH_REQUEST_VERSION_V1 && request.version != MESH_REQUEST_VERSION_V2 {
        return Err(format!(
            "unsupported mesh request version '{}' (expected {MESH_REQUEST_VERSION_V2})",
            request.version
        ));
    }

    let mesh = crate::generate(&request.model).map_err(|e| format!("magnetomesh: {e}"))?;
    let mesh_core_ms = mesh.stats.total_ms;
    if mesh.triangles.is_empty() {
        return Err("magnetomesh generated no triangles".to_string());
    }

    // Compact nodes so unreferenced geometry points (e.g. circle centers) are dropped.
    let mut used = vec![false; mesh.nodes.len()];
    for tri in &mesh.triangles {
        used[tri[0] as usize] = true;
        used[tri[1] as usize] = true;
        used[tri[2] as usize] = true;
    }
    let mut remap = vec![u32::MAX; mesh.nodes.len()];
    let mut nodes: Vec<[f64; 2]> = Vec::with_capacity(mesh.nodes.len());
    for (old_idx, &is_used) in used.iter().enumerate() {
        if is_used {
            remap[old_idx] = nodes.len() as u32;
            nodes.push(mesh.nodes[old_idx]);
        }
    }
    let triangles: Vec<[usize; 3]> = mesh
        .triangles
        .iter()
        .map(|tri| {
            [
                remap[tri[0] as usize] as usize,
                remap[tri[1] as usize] as usize,
                remap[tri[2] as usize] as usize,
            ]
        })
        .collect();

    // Map curve_id -> compacted node indices.
    let mut curve_nodes_map: HashMap<i64, Vec<usize>> = HashMap::with_capacity(mesh.curve_nodes.len());
    for (cid, raw_nodes) in &mesh.curve_nodes {
        let mut mapped = Vec::with_capacity(raw_nodes.len());
        for &old_n in raw_nodes {
            let new_n = remap[old_n as usize];
            if new_n != u32::MAX {
                mapped.push(new_n as usize);
            }
        }
        curve_nodes_map.insert(*cid, mapped);
    }

    // Sector edge pairing (in the mesh frame, before turning back) + frame turn-back & cut-line snap.
    let mut sector_edge_pairs: Vec<[usize; 2]> = Vec::new();
    if let Some(sector) = &request.sector {
        let mut pairs: HashMap<usize, usize> = HashMap::new();
        for pair in &sector.curve_pairs {
            let master_nodes = curve_nodes_map
                .get(&pair.master_curve.abs())
                .ok_or_else(|| format!("sector master curve {} is missing", pair.master_curve))?;
            let slave_nodes = curve_nodes_map
                .get(&pair.slave_curve.abs())
                .ok_or_else(|| format!("sector slave curve {} is missing", pair.slave_curve))?;
            if master_nodes.len() != slave_nodes.len() {
                return Err(format!(
                    "sector edge curves {} and {} carry different node counts ({} vs {})",
                    pair.master_curve,
                    pair.slave_curve,
                    master_nodes.len(),
                    slave_nodes.len()
                ));
            }
            let (sin_a, cos_a) = pair.rotation_rad.sin_cos();
            let mut remaining: Vec<usize> = slave_nodes.clone();
            for &node in master_nodes {
                let [x, y] = nodes[node];
                let tx = x * cos_a - y * sin_a;
                let ty = x * sin_a + y * cos_a;
                let mut best_pos = 0usize;
                let mut best_d2 = f64::INFINITY;
                for (pos, &cand) in remaining.iter().enumerate() {
                    let [cx, cy] = nodes[cand];
                    let d2 = (cx - tx).powi(2) + (cy - ty).powi(2);
                    if d2 < best_d2 {
                        best_d2 = d2;
                        best_pos = pos;
                    }
                }
                let partner = remaining.swap_remove(best_pos);
                if best_d2.sqrt() > 1.0e-4 {
                    return Err("sector edge nodes do not match one sector apart".to_string());
                }
                if partner != node {
                    nodes[partner] = [tx, ty];
                }
                for (one, other) in [(node, partner), (partner, node)] {
                    if let Some(&known) = pairs.get(&one) {
                        if known != other {
                            return Err("a sector edge node has two different partners".to_string());
                        }
                    } else {
                        pairs.insert(one, other);
                    }
                }
            }
        }
        if pairs.is_empty() {
            return Err("the sector edges carry no mesh nodes".to_string());
        }
        let mut sorted_pairs: Vec<[usize; 2]> = pairs
            .into_iter()
            .filter(|&(a, b)| a <= b)
            .map(|(a, b)| [a, b])
            .collect();
        sorted_pairs.sort_unstable();
        sector_edge_pairs = sorted_pairs;

        // Turn back from mesh frame and snap cut-line nodes onto exact rays.
        if sector.turn_back_rad != 0.0 {
            let (sin_t, cos_t) = sector.turn_back_rad.sin_cos();
            for p in &mut nodes {
                let x = p[0] * cos_t - p[1] * sin_t;
                let y = p[0] * sin_t + p[1] * cos_t;
                *p = [x, y];
            }
        }
        for &angle in &sector.cut_angles_rad {
            let (sin_a, cos_a) = angle.sin_cos();
            for p in &mut nodes {
                let across = (p[0] * sin_a - p[1] * cos_a).abs();
                let along = p[0] * cos_a + p[1] * sin_a;
                if across < 1.0e-6 && along > 0.0 {
                    let r = p[0].hypot(p[1]);
                    *p = [r * cos_a, r * sin_a];
                }
            }
        }
    }

    // Dirichlet boundary nodes.
    let boundary_nodes: Vec<usize> = if !request.boundary.curves.is_empty() {
        let mut bset: HashSet<usize> = HashSet::new();
        for &cid in &request.boundary.curves {
            let cnodes = curve_nodes_map
                .get(&cid.abs())
                .ok_or_else(|| format!("an A=0 boundary curve ({cid}) is missing from the mesh"))?;
            bset.extend(cnodes.iter().copied());
        }
        if bset.is_empty() {
            return Err("the A=0 boundary curves carry no mesh nodes".to_string());
        }
        let mut sorted: Vec<usize> = bset.into_iter().collect();
        sorted.sort_unstable();
        sorted
    } else if let Some(outer_r) = request.boundary.outer_radius_mm {
        let tol = (outer_r * 1.0e-6).max(1.0e-3);
        let thresh = outer_r - tol;
        nodes
            .iter()
            .enumerate()
            .filter_map(|(i, p)| (p[0].hypot(p[1]) >= thresh).then_some(i))
            .collect()
    } else {
        Vec::new()
    };

    let mut artifact = request.artifact;
    let contract_regions: Vec<Value> = artifact
        .pointer("/physics_contract/regions")
        .and_then(Value::as_array)
        .cloned()
        .ok_or("mesh request artifact has no physics_contract.regions")?;
    let index_of: HashMap<String, usize> = contract_regions
        .iter()
        .enumerate()
        .map(|(i, region)| (text(region, "id"), i))
        .collect();
    let surface_region: HashMap<i64, usize> = request
        .surface_regions
        .iter()
        .map(|(surface, id)| {
            index_of
                .get(id)
                .map(|&i| (*surface, i))
                .ok_or_else(|| format!("surface {surface} refers to unknown region '{id}'"))
        })
        .collect::<Result<_, String>>()?;

    // Per-element region, area, and quality QA.
    let n_tris = triangles.len();
    let mut element_region = Vec::with_capacity(n_tris);
    let mut region_area = vec![0.0f64; contract_regions.len()];
    let mut min_quality = f64::INFINITY;
    const QUAL_SCALE: f64 = 3.464_101_615_137_754_4; // 2 * sqrt(3)
    for (k, tri) in triangles.iter().enumerate() {
        let region = *surface_region
            .get(&mesh.triangle_surface[k])
            .ok_or_else(|| format!("surface {} has no region", mesh.triangle_surface[k]))?;
        let a = nodes[tri[0]];
        let b = nodes[tri[1]];
        let c = nodes[tri[2]];
        let twice = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
        if !twice.is_finite() || twice <= 0.0 {
            return Err(format!("triangle {k} is not counter-clockwise (area2={twice})"));
        }
        let sides = (b[0] - c[0]).powi(2)
            + (b[1] - c[1]).powi(2)
            + (a[0] - c[0]).powi(2)
            + (a[1] - c[1]).powi(2)
            + (a[0] - b[0]).powi(2)
            + (a[1] - b[1]).powi(2);
        let quality = if sides <= 1.0e-18 {
            0.0
        } else {
            QUAL_SCALE * twice / sides
        };
        if quality < min_quality {
            min_quality = quality;
        }
        region_area[region] += 0.5 * twice;
        element_region.push(region);
    }
    if min_quality < request.min_quality {
        return Err(format!(
            "mesh quality below threshold: min={min_quality:.5}, threshold={:.5}",
            request.min_quality
        ));
    }

    // Connected components check via union-find.
    let mut parent: Vec<u32> = (0..nodes.len() as u32).collect();
    for tri in &triangles {
        let r0 = find_root(&mut parent, tri[0] as u32);
        let r1 = find_root(&mut parent, tri[1] as u32);
        parent[r1 as usize] = r0;
        let r2 = find_root(&mut parent, tri[2] as u32);
        parent[r2 as usize] = r0;
    }
    let mut component_size: HashMap<u32, usize> = HashMap::new();
    for v in 0..nodes.len() as u32 {
        *component_size.entry(find_root(&mut parent, v)).or_default() += 1;
    }
    let mut component_sizes: Vec<usize> = component_size.into_values().collect();
    component_sizes.sort_unstable_by(|a, b| b.cmp(a));
    if component_sizes.len() != 1 {
        return Err(format!(
            "mesh is disconnected: components={component_sizes:?}"
        ));
    }

    // Region counts, area deltas, coil-side current densities, and magnetizations.
    let request_by_id: HashMap<&str, &RegionRequest> =
        request.regions.iter().map(|r| (r.id.as_str(), r)).collect();
    let mut region_counts: HashMap<String, usize> = HashMap::new();
    for &region in &element_region {
        *region_counts
            .entry(text(&contract_regions[region], "geometry_ir_kind"))
            .or_default() += 1;
    }
    let missing: Vec<&str> = ["Airgap", "Magnet", "RotorCore", "SlotWinding", "StatorYoke"]
        .into_iter()
        .filter(|kind| region_counts.get(*kind).copied().unwrap_or(0) == 0)
        .collect();
    if !missing.is_empty() {
        return Err(format!(
            "mesh is missing required region kinds: {missing:?}"
        ));
    }

    let mut area_delta = Map::new();
    let mut max_delta = 0.0f64;
    let mut current_density: Vec<Option<f64>> = vec![None; contract_regions.len()];
    let mut magnetization: Vec<Option<MagnetField>> = vec![None; contract_regions.len()];
    let mut updated_contract_regions = contract_regions.clone();

    for (i, region) in updated_contract_regions.iter_mut().enumerate() {
        let id = text(region, "id");
        let kind = text(region, "geometry_ir_kind");
        let spec = request_by_id.get(id.as_str());
        if let Some(expected) = spec
            .and_then(|s| s.expected_area_mm2)
            .filter(|a| *a > 1.0e-9)
        {
            let diff = (region_area[i] - expected).abs();
            let delta_pct = diff / expected * 100.0;
            if delta_pct > 5.0 && diff > 0.5 {
                return Err(format!(
                    "mesh region area mismatch for {id}: expected={expected:.6}mm^2 actual={:.6}mm^2 delta={delta_pct:.3}%",
                    region_area[i]
                ));
            }
            max_delta = max_delta.max(delta_pct);
            area_delta.insert(id.clone(), json!(delta_pct));
        }
        if kind == "Magnet" {
            magnetization[i] = Some(MagnetField::from_contract(&id, region)?);
        }
        if kind == "SlotWinding" {
            let j_val = if let Some(s) = spec {
                let amp_turns = s.ampere_turns_a.unwrap_or(0.0);
                let turn_frac = s.turn_fraction.unwrap_or(1.0);
                let area = region_area[i];
                if area <= 0.0 {
                    0.0
                } else {
                    let mag = amp_turns * turn_frac / area * 1.0e6;
                    if s.direction.as_deref() == Some("out") {
                        -mag
                    } else {
                        mag
                    }
                }
            } else {
                region
                    .get("current_density_a_per_m2")
                    .and_then(Value::as_f64)
                    .unwrap_or(0.0)
            };
            current_density[i] = Some(j_val);
            if let Some(obj) = region.as_object_mut() {
                obj.insert("current_density_a_per_m2".to_string(), json!(j_val));
                if let Some(winding) = obj.get_mut("winding").and_then(Value::as_object_mut) {
                    winding.insert("current_density_a_per_m2".to_string(), json!(j_val));
                    winding.insert("area_mm2".to_string(), json!(region_area[i]));
                }
            }
        }
    }

    let region_ids_by_idx: Vec<String> = updated_contract_regions
        .iter()
        .map(|r| text(r, "id"))
        .collect();
    let solve_kinds_by_idx: Vec<String> = updated_contract_regions
        .iter()
        .map(|r| text(r, "kind"))
        .collect();
    let ir_kinds_by_idx: Vec<String> = updated_contract_regions
        .iter()
        .map(|r| text(r, "geometry_ir_kind"))
        .collect();

    let mut solve_regions = Vec::with_capacity(n_tris);
    let mut element_region_ids = Vec::with_capacity(n_tris);
    let mut element_magnetization = Vec::with_capacity(n_tris);
    let mut element_current_density_a_per_m2 = Vec::with_capacity(n_tris);
    let mut element_current_density_sources = Vec::with_capacity(n_tris);
    let mut element_magnetization_sources = Vec::with_capacity(n_tris);

    for (triangle, &ridx) in triangles.iter().zip(&element_region) {
        solve_regions.push(solve_kinds_by_idx[ridx].clone());
        element_region_ids.push(region_ids_by_idx[ridx].clone());
        element_magnetization.push(magnetization[ridx].map(|field| field.angle_deg(triangle.map(|node| nodes[node]))));
        element_current_density_a_per_m2.push(current_density[ridx]);
        element_current_density_sources.push(if ir_kinds_by_idx[ridx] == "SlotWinding" {
            "geometry_ir_winding_table"
        } else {
            "none"
        });
        element_magnetization_sources.push(if ir_kinds_by_idx[ridx] == "Magnet" {
            "geometry_ir"
        } else {
            "none"
        });
    }

    // Update artifact shell metadata & physics contract provenance.
    {
        let art_obj = object(&mut artifact, "root")?;
        if let Some(mesh_val) = art_obj.get_mut("mesh") {
            let mesh_obj = object(mesh_val, "mesh")?;
            if let Some(info_val) = mesh_obj.get_mut("info") {
                let info_obj = object(info_val, "mesh.info")?;
                info_obj.insert("num_nodes".to_string(), json!(nodes.len()));
                info_obj.insert("num_triangles".to_string(), json!(n_tris));
            }
        }
        if let Some(pc_val) = art_obj.get_mut("physics_contract") {
            let pc_obj = object(pc_val, "physics_contract")?;
            pc_obj.insert("regions".to_string(), Value::Array(updated_contract_regions));
            if let Some(prov_val) = pc_obj.get_mut("provenance") {
                let prov_obj = object(prov_val, "physics_contract.provenance")?;
                prov_obj.insert(
                    "element_region_sources".to_string(),
                    json!(vec!["magnetomesh_surface"; n_tris]),
                );
                prov_obj.insert(
                    "element_current_density_sources".to_string(),
                    json!(element_current_density_sources),
                );
                prov_obj.insert(
                    "element_magnetization_sources".to_string(),
                    json!(element_magnetization_sources),
                );
                prov_obj.insert(
                    "element_material_sources".to_string(),
                    json!(vec!["geometry_ir"; n_tris]),
                );
            }
        }
    }

    let mesh_qa = json!({
        "status": "pass",
        "min_triangle_quality": min_quality,
        "min_quality_threshold": request.min_quality,
        "connected_components": component_sizes.len(),
        "component_sizes": component_sizes,
        "region_counts": region_counts,
        "max_region_area_delta_pct": max_delta,
        "region_area_delta_pct": area_delta,
    });

    Ok(BuiltMeshArtifact {
        nodes,
        triangles,
        solve_regions,
        boundary_nodes,
        sector_edge_pairs,
        element_region_ids,
        element_magnetization,
        element_current_density_a_per_m2,
        artifact_shell: artifact,
        mesh_qa,
        generation_ms: total_started.elapsed().as_secs_f64() * 1e3,
        mesh_core_ms,
    })
}

impl BuiltMeshArtifact {
    /// Materialize the full JSON `ArtifactResponse` (used by `--mesh-output` and C-ABI).
    pub fn into_response(mut self) -> Result<ArtifactResponse, String> {
        let art_obj = object(&mut self.artifact_shell, "root")?;
        if let Some(mesh_val) = art_obj.get_mut("mesh") {
            let mesh_obj = object(mesh_val, "mesh")?;
            mesh_obj.insert("nodes".to_string(), json!(self.nodes));
            mesh_obj.insert("triangles".to_string(), json!(self.triangles));
            mesh_obj.insert("regions".to_string(), json!(self.solve_regions));
            mesh_obj.insert("boundary_nodes".to_string(), json!(self.boundary_nodes));
            mesh_obj.insert(
                "sector_edge_pairs".to_string(),
                json!(self.sector_edge_pairs),
            );
        }
        art_obj.insert(
            "element_region_ids".to_string(),
            json!(self.element_region_ids),
        );
        art_obj.insert(
            "element_magnetization".to_string(),
            json!(self.element_magnetization),
        );
        art_obj.insert(
            "element_current_density_a_per_m2".to_string(),
            json!(self.element_current_density_a_per_m2),
        );
        Ok(ArtifactResponse {
            solve_mesh_artifact: self.artifact_shell,
            mesh_qa: self.mesh_qa,
            generation_ms: self.generation_ms,
            mesh_core_ms: self.mesh_core_ms,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn radial_magnets_point_along_the_radius_of_each_element() {
        // Elements centred on the axes at radius 3, then one at 45 degrees.
        let at = |x: f64, y: f64| [[x - 0.1, y], [x + 0.1, y - 0.1], [x, y + 0.1]];
        let entry = |sign: i64| json!({"magnetization_kind": "radial", "magnetization_radial_sign": sign});
        let outward = MagnetField::from_contract("m", &entry(1)).unwrap();
        let inward = MagnetField::from_contract("m", &entry(-1)).unwrap();
        for (x, y, angle) in [(3.0, 0.0, 0.0), (0.0, 3.0, 90.0), (-3.0, 0.0, 180.0), (2.0, 2.0, 45.0)] {
            assert!((outward.angle_deg(at(x, y)) - angle).abs() < 1e-9);
            assert!((inward.angle_deg(at(x, y)) - (angle + 180.0) % 360.0).abs() < 1e-9);
        }
    }

    #[test]
    fn a_uniform_magnet_keeps_its_own_angle() {
        let field = MagnetField::from_contract("m", &json!({"magnetization_angle_deg": 45.0})).unwrap();
        assert_eq!(field.angle_deg([[1.0, 2.0], [3.0, 4.0], [5.0, 7.0]]), 45.0);
    }

    #[test]
    fn a_magnet_without_a_known_field_is_refused() {
        for (entry, message) in [
            (json!({}), "lacks magnetization_angle_deg"),
            (json!({"magnetization_kind": "radial"}), "needs magnetization_radial_sign"),
            (json!({"magnetization_kind": "radial", "magnetization_radial_sign": 0}), "needs magnetization_radial_sign"),
            (json!({"magnetization_kind": "halbach", "magnetization_angle_deg": 1.0}), "unknown magnetization_kind"),
        ] {
            let error = MagnetField::from_contract("m", &entry).unwrap_err();
            assert!(error.contains(message), "{error}");
        }
    }
}
