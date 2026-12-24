//! magnetomesh: high-performance 2D constrained Delaunay triangular mesher for
//! motor cross-sections.
//!
//! Features:
//! - Points, straight lines, circular arcs, curve loops, plane surfaces with holes
//!   (including touching holes).
//! - Distance-threshold background size fields indexed via flat CSR spatial grids.
//! - 1D periodic curve ties (sector cut edges and mid-gap arcs) and 2D periodic
//!   surface copies (identical stator iron slot pitches).
//! - Parallel 1D curve meshing and LPT-scheduled parallel 2D surface triangulation.
//! - Direct `SolveMeshArtifact` construction and QA in Rust (`artifact` module)
//!   plus a thread-safe C-ABI (`ffi` module) for zero-overhead Python integration.

pub mod artifact;
pub mod cdt;
pub mod curve;
pub mod ffi;
pub mod model;
pub mod predicates;
pub mod size;

use cdt::Cdt;
use curve::{curve_density, dist_sq, mesh_ring, CurveDensity, CurveGeom, RingArc};
use model::{apply_affine, MeshOut, Model, Stats};
use predicates::P;
use size::{SizeField, Threshold};
use std::collections::{HashMap, HashSet};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::Mutex;
use std::time::Instant;

const MAX_POINTS_PER_SURFACE: usize = 20_000_000;

struct MeshedCurve {
    /// Global node indices from start to end.
    nodes: Vec<u32>,
    /// Target size at each of those nodes.
    sizes: Vec<f64>,
}

struct SurfaceMesh {
    /// Interior nodes created by refinement.
    interior: Vec<P>,
    /// Triangles; indices below `boundary.len()` refer to `boundary`,
    /// indices `>= boundary.len()` refer to `interior`.
    triangles: Vec<[u32; 3]>,
    /// Global node indices of this surface's boundary vertices.
    boundary: Vec<u32>,
}

#[inline]
fn compose_affine(outer: &[f64; 6], inner: &[f64; 6]) -> [f64; 6] {
    [
        outer[0] * inner[0] + outer[1] * inner[3],
        outer[0] * inner[1] + outer[1] * inner[4],
        outer[0] * inner[2] + outer[1] * inner[5] + outer[2],
        outer[3] * inner[0] + outer[4] * inner[3],
        outer[3] * inner[1] + outer[4] * inner[4],
        outer[3] * inner[2] + outer[4] * inner[5] + outer[5],
    ]
}

/// Resolve chained periodic dependencies `slave -> master` into root `(root_master, composed_transform)`.
fn resolve_periodic_chains(
    edges: &[(i64, i64, [f64; 6])],
    what: &str,
) -> Result<HashMap<i64, (i64, [f64; 6])>, String> {
    let direct: HashMap<i64, (i64, [f64; 6])> =
        edges.iter().map(|&(s, m, t)| (s, (m, t))).collect();
    let mut resolved: HashMap<i64, (i64, [f64; 6])> = HashMap::with_capacity(direct.len());
    for &slave in direct.keys() {
        let mut cur = slave;
        let mut transform = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0];
        let mut visited: HashSet<i64> = HashSet::new();
        visited.insert(slave);
        while let Some(&(master, t)) = direct.get(&cur) {
            // cur = t(master); so slave = transform(t(master)).
            transform = compose_affine(&transform, &t);
            if !visited.insert(master) {
                return Err(format!("periodic {what} cycle involving id {master}"));
            }
            cur = master;
        }
        resolved.insert(slave, (cur, transform));
    }
    Ok(resolved)
}

/// Space every full circle drawn as equal arcs as one ring (see [`mesh_ring`]).
///
/// Returns the meshes of the rings' arcs by curve id, and where the ring moved
/// the points the arcs meet at. A circle stays as it is when another curve ends
/// on it or a periodic tie copies it, because its points then have to stay put,
/// and when an arc is so coarse beside the others that no segment of the ring
/// falls to it.
fn space_rings(
    model: &Model,
    geoms: &HashMap<i64, CurveGeom>,
    used_curves: &HashSet<i64>,
    periodic_curves: &HashMap<i64, (i64, [f64; 6])>,
    curve_defs: &[&model::CurveDef],
    densities: &[CurveDensity],
) -> (HashMap<i64, curve::CurveMesh>, HashMap<i64, P>) {
    let mut meshes = HashMap::new();
    let mut moved = HashMap::new();
    if model.options.repeats.is_empty() {
        return (meshes, moved);
    }
    let index_of: HashMap<i64, usize> =
        curve_defs.iter().enumerate().map(|(k, c)| (c.id, k)).collect();
    let mut uses: HashMap<i64, usize> = HashMap::new();
    for c in model.curves.iter().filter(|c| used_curves.contains(&c.id)) {
        *uses.entry(c.start).or_default() += 1;
        *uses.entry(c.end).or_default() += 1;
    }
    let tied: HashSet<i64> = periodic_curves
        .iter()
        .flat_map(|(&slave, &(master, _))| [slave, master])
        .collect();

    for l in &model.loops {
        let arcs = l.curves.len();
        let is_ring = arcs >= 2
            && l.curves.iter().all(|signed| {
                let id = signed.abs();
                index_of.get(&id).is_some_and(|&k| {
                    let c = curve_defs[k];
                    !meshes.contains_key(&id)
                        && !tied.contains(&id)
                        && uses[&c.start] == 2
                        && uses[&c.end] == 2
                        && (geoms[&id].turn_fraction() * arcs as f64 - 1.0).abs() < 1.0e-9
                })
            });
        if !is_ring {
            continue;
        }
        let ring: Vec<RingArc> = l
            .curves
            .iter()
            .map(|signed| RingArc {
                geom: &geoms[&signed.abs()],
                density: &densities[index_of[&signed.abs()]],
                backwards: *signed < 0,
            })
            .collect();
        let spaced = mesh_ring(&ring, &model.options.repeats);
        if spaced.iter().any(|nodes| nodes.len() < 2) {
            continue;
        }
        for (signed, nodes) in l.curves.iter().zip(spaced) {
            let c = curve_defs[index_of[&signed.abs()]];
            moved.insert(c.start, nodes[0].0);
            moved.insert(c.end, nodes[nodes.len() - 1].0);
            meshes.insert(
                c.id,
                curve::CurveMesh {
                    interior: nodes[1..nodes.len() - 1].iter().map(|n| n.0).collect(),
                    sizes: nodes.iter().map(|n| n.1).collect(),
                },
            );
        }
    }
    (meshes, moved)
}

/// Extract the unique boundary vertices and directed boundary edges of a surface.
fn surface_boundary_topology(
    s: &model::SurfaceDef,
    loop_by_id: &HashMap<i64, &model::LoopDef>,
    meshed: &HashMap<i64, MeshedCurve>,
) -> Result<(Vec<u32>, Vec<(u32, u32)>), String> {
    let mut local: HashMap<u32, u32> = HashMap::new();
    let mut boundary: Vec<u32> = Vec::new();
    let mut edges: Vec<(u32, u32)> = Vec::new();
    for l in &s.loops {
        let lp = loop_by_id[l];
        let mut first: Option<u32> = None;
        let mut last: Option<u32> = None;
        for &signed in &lp.curves {
            let m = meshed
                .get(&signed.abs())
                .ok_or_else(|| format!("loop {l} refers to unknown curve {signed}"))?;
            let iter_forward = signed >= 0;
            let len = m.nodes.len();
            if len < 2 {
                return Err(format!("curve {} has fewer than two nodes", signed.abs()));
            }
            let head_node = if iter_forward {
                m.nodes[0]
            } else {
                m.nodes[len - 1]
            };
            let tail_node = if iter_forward {
                m.nodes[len - 1]
            } else {
                m.nodes[0]
            };
            if let Some(prev) = last {
                if prev != head_node {
                    return Err(format!("loop {l} is not connected at curve {signed}"));
                }
            }
            first.get_or_insert(head_node);
            last = Some(tail_node);

            let mut map_node = |g: u32| -> u32 {
                *local.entry(g).or_insert_with(|| {
                    let id = boundary.len() as u32;
                    boundary.push(g);
                    id
                })
            };
            if iter_forward {
                for w in m.nodes.windows(2) {
                    let a = map_node(w[0]);
                    let b = map_node(w[1]);
                    edges.push((a, b));
                }
            } else {
                for k in (1..len).rev() {
                    let a = map_node(m.nodes[k]);
                    let b = map_node(m.nodes[k - 1]);
                    edges.push((a, b));
                }
            }
        }
        if first != last {
            return Err(format!("loop {l} is not closed"));
        }
    }
    Ok((boundary, edges))
}

/// Copy a master surface's triangulation onto a periodic slave surface by mapping
/// transformed master boundary vertices onto the slave's boundary vertices.
fn try_copy_periodic_surface(
    master: &SurfaceMesh,
    slave_boundary: Vec<u32>,
    transform: &[f64; 6],
    nodes: &[P],
) -> Option<SurfaceMesh> {
    let nb = master.boundary.len();
    if slave_boundary.len() != nb || nb < 3 {
        return None;
    }

    // Build a small spatial hash over slave boundary coordinates for O(1) matching.
    let mut max_coord = 1.0f64;
    for &g in &slave_boundary {
        let p = nodes[g as usize];
        max_coord = max_coord.max(p[0].abs()).max(p[1].abs());
    }
    let tol = 1.0e-3 * max_coord;
    let inv_bucket = 1.0 / tol;
    let mut grid: HashMap<(i64, i64), Vec<u32>> = HashMap::with_capacity(nb);
    for (local_idx, &g) in slave_boundary.iter().enumerate() {
        let p = nodes[g as usize];
        let bx = (p[0] * inv_bucket).floor() as i64;
        let by = (p[1] * inv_bucket).floor() as i64;
        grid.entry((bx, by)).or_default().push(local_idx as u32);
    }

    let tol_sq = tol * tol;
    let mut map_b = vec![u32::MAX; nb];
    let mut used = vec![false; nb];
    for (m_local, &m_global) in master.boundary.iter().enumerate() {
        let target = apply_affine(transform, nodes[m_global as usize]);
        let bx = (target[0] * inv_bucket).floor() as i64;
        let by = (target[1] * inv_bucket).floor() as i64;
        let mut best_local = u32::MAX;
        let mut best_d2 = tol_sq;
        for dy in -1..=1 {
            for dx in -1..=1 {
                if let Some(bucket) = grid.get(&(bx + dx, by + dy)) {
                    for &s_local in bucket {
                        if used[s_local as usize] {
                            continue;
                        }
                        let sp = nodes[slave_boundary[s_local as usize] as usize];
                        let d2 = dist_sq(sp, target);
                        if d2 <= best_d2 {
                            best_d2 = d2;
                            best_local = s_local;
                        }
                    }
                }
            }
        }
        if best_local == u32::MAX {
            return None;
        }
        used[best_local as usize] = true;
        map_b[m_local] = best_local;
    }

    let interior: Vec<P> = master
        .interior
        .iter()
        .map(|&p| apply_affine(transform, p))
        .collect();
    let det = transform[0] * transform[4] - transform[1] * transform[3];
    let flip_winding = det < 0.0;
    let nb_u32 = nb as u32;
    let triangles: Vec<[u32; 3]> = master
        .triangles
        .iter()
        .map(|&tri| {
            let mut mapped = tri.map(|v| if v < nb_u32 { map_b[v as usize] } else { v });
            if flip_winding {
                mapped.swap(1, 2);
            }
            mapped
        })
        .collect();

    Some(SurfaceMesh {
        interior,
        triangles,
        boundary: slave_boundary,
    })
}

pub fn generate(model: &Model) -> Result<MeshOut, String> {
    let started = Instant::now();
    let opts = &model.options;
    let threads = if opts.threads > 0 {
        opts.threads
    } else {
        std::thread::available_parallelism()
            .map(|n| n.get())
            .unwrap_or(1)
    };

    let point_by_id: HashMap<i64, &model::PointDef> =
        model.points.iter().map(|p| (p.id, p)).collect();
    let point = |id: i64| -> Result<&model::PointDef, String> {
        point_by_id
            .get(&id)
            .copied()
            .ok_or_else(|| format!("unknown point {id}"))
    };

    let mut geoms: HashMap<i64, CurveGeom> = HashMap::with_capacity(model.curves.len());
    for c in &model.curves {
        let (a, b) = (point(c.start)?, point(c.end)?);
        let geom = match c.kind.as_str() {
            "line" => CurveGeom::line([a.x, a.y], [b.x, b.y]),
            "arc" => {
                let centre = point(
                    c.center
                        .ok_or_else(|| format!("arc {} has no center", c.id))?,
                )?;
                CurveGeom::arc([a.x, a.y], [centre.x, centre.y], [b.x, b.y])
            }
            other => return Err(format!("curve {} has unsupported kind '{other}'", c.id)),
        };
        if geoms.insert(c.id, geom).is_some() {
            return Err(format!("duplicate curve id {}", c.id));
        }
    }

    let mut thresholds = Vec::with_capacity(model.fields.len());
    for f in &model.fields {
        let pts = f
            .points
            .iter()
            .map(|&id| point(id).map(|p| [p.x, p.y]))
            .collect::<Result<Vec<P>, String>>()?;
        let curves = f
            .curves
            .iter()
            .map(|id| {
                geoms
                    .get(&id.abs())
                    .copied()
                    .ok_or_else(|| format!("size field refers to unknown curve {id}"))
            })
            .collect::<Result<Vec<CurveGeom>, String>>()?;
        thresholds.push(Threshold::new(
            pts, curves, f.size_min, f.size_max, f.dist_min, f.dist_max,
        ));
    }
    let sf = SizeField::new(thresholds, opts);

    // Only curves that bound a surface (or serve as periodic master of one) are meshed.
    let loop_by_id: HashMap<i64, &model::LoopDef> = model.loops.iter().map(|l| (l.id, l)).collect();
    let mut used_curves: HashSet<i64> = HashSet::with_capacity(model.curves.len());
    for s in &model.surfaces {
        for l in &s.loops {
            let lp = loop_by_id
                .get(l)
                .ok_or_else(|| format!("surface {} refers to unknown loop {l}", s.id))?;
            for c in &lp.curves {
                used_curves.insert(c.abs());
            }
        }
    }

    // Resolve 1D periodic curve chains.
    let pc_edges: Vec<(i64, i64, [f64; 6])> = model
        .periodic_curves
        .iter()
        .map(|pc| (pc.slave.abs(), pc.master.abs(), pc.transform))
        .collect();
    let periodic_curves = resolve_periodic_chains(&pc_edges, "curve")?;
    for &(master, _) in periodic_curves.values() {
        used_curves.insert(master);
    }

    // Partition used curves into independent (master) curves and periodic slaves.
    let mut master_curve_defs: Vec<&model::CurveDef> = Vec::with_capacity(used_curves.len());
    let mut slave_curve_defs: Vec<&model::CurveDef> = Vec::new();
    for c in &model.curves {
        if !used_curves.contains(&c.id) {
            continue;
        }
        if periodic_curves.contains_key(&c.id) {
            slave_curve_defs.push(c);
        } else {
            master_curve_defs.push(c);
        }
    }

    // Mesh independent curves in parallel when worthwhile, preserving deterministic order.
    let fallback_lc = opts.size_max;
    let density_of = |c: &model::CurveDef| -> Result<CurveDensity, String> {
        let a = point(c.start)?;
        let b = point(c.end)?;
        curve_density(
            &geoms[&c.id],
            a.lc.unwrap_or(fallback_lc),
            b.lc.unwrap_or(fallback_lc),
            &sf,
            opts,
        )
        .map_err(|e| format!("curve {}: {e}", c.id))
    };

    let master_results: Vec<Result<CurveDensity, String>> =
        if threads > 1 && master_curve_defs.len() >= 16 {
            let count = master_curve_defs.len();
            let out: Mutex<Vec<Option<Result<CurveDensity, String>>>> =
                Mutex::new((0..count).map(|_| None).collect());
            let next = AtomicUsize::new(0);
            std::thread::scope(|scope| {
                let workers = threads.min(count);
                for _ in 0..workers {
                    scope.spawn(|| loop {
                        let k = next.fetch_add(1, Ordering::Relaxed);
                        if k >= count {
                            break;
                        }
                        let res = density_of(master_curve_defs[k]);
                        out.lock().unwrap()[k] = Some(res);
                    });
                }
            });
            out.into_inner()
                .unwrap()
                .into_iter()
                .map(|r| r.unwrap())
                .collect()
        } else {
            master_curve_defs.iter().map(|c| density_of(c)).collect()
        };

    let densities = master_results
        .into_iter()
        .collect::<Result<Vec<CurveDensity>, String>>()?;
    let (mut ring_curves, ring_points) =
        space_rings(model, &geoms, &used_curves, &periodic_curves, &master_curve_defs, &densities);

    let mut nodes: Vec<P> = Vec::new();
    let mut node_of_point: HashMap<i64, u32> = HashMap::new();
    let mut point_nodes: Vec<(i64, u32)> = Vec::new();
    let mut meshed: HashMap<i64, MeshedCurve> = HashMap::with_capacity(used_curves.len());
    let mut curve_nodes: Vec<(i64, Vec<u32>)> = Vec::with_capacity(used_curves.len());

    let mut get_or_add_point = |p: &model::PointDef, nodes: &mut Vec<P>| -> u32 {
        *node_of_point.entry(p.id).or_insert_with(|| {
            let idx = nodes.len() as u32;
            nodes.push(ring_points.get(&p.id).copied().unwrap_or([p.x, p.y]));
            point_nodes.push((p.id, idx));
            idx
        })
    };

    for (c, density) in master_curve_defs.iter().zip(&densities) {
        let m = ring_curves
            .remove(&c.id)
            .unwrap_or_else(|| density.place(&geoms[&c.id]));
        let (a, b) = (point(c.start)?, point(c.end)?);
        let start = get_or_add_point(a, &mut nodes);
        let end = get_or_add_point(b, &mut nodes);
        let mut ids = Vec::with_capacity(m.interior.len() + 2);
        ids.push(start);
        for p in &m.interior {
            let idx = nodes.len() as u32;
            nodes.push(*p);
            ids.push(idx);
        }
        ids.push(end);
        curve_nodes.push((c.id, ids.clone()));
        meshed.insert(
            c.id,
            MeshedCurve {
                nodes: ids,
                sizes: m.sizes,
            },
        );
    }

    // Generate slave curves by transforming their master curve's interior nodes.
    for c in slave_curve_defs {
        let (master_id, transform) = periodic_curves[&c.id];
        let master_curve = meshed
            .get(&master_id)
            .ok_or_else(|| format!("periodic curve {} refers to unmeshed master {master_id}", c.id))?;
        let (sa, sb) = (point(c.start)?, point(c.end)?);
        let start = get_or_add_point(sa, &mut nodes);
        let end = get_or_add_point(sb, &mut nodes);

        let m_first = apply_affine(&transform, nodes[master_curve.nodes[0] as usize]);
        let m_last = apply_affine(
            &transform,
            nodes[*master_curve.nodes.last().unwrap() as usize],
        );
        let s_start = [sa.x, sa.y];
        let s_end = [sb.x, sb.y];
        let fwd_err = dist_sq(m_first, s_start) + dist_sq(m_last, s_end);
        let rev_err = dist_sq(m_first, s_end) + dist_sq(m_last, s_start);
        let reversed = rev_err < fwd_err;

        let len = master_curve.nodes.len();
        let mut ids = Vec::with_capacity(len);
        let mut sizes = Vec::with_capacity(len);
        ids.push(start);
        if reversed {
            sizes.push(*master_curve.sizes.last().unwrap());
            for k in (1..len - 1).rev() {
                let pt = apply_affine(&transform, nodes[master_curve.nodes[k] as usize]);
                let idx = nodes.len() as u32;
                nodes.push(pt);
                ids.push(idx);
                sizes.push(master_curve.sizes[k]);
            }
            sizes.push(master_curve.sizes[0]);
        } else {
            sizes.push(master_curve.sizes[0]);
            for k in 1..len - 1 {
                let pt = apply_affine(&transform, nodes[master_curve.nodes[k] as usize]);
                let idx = nodes.len() as u32;
                nodes.push(pt);
                ids.push(idx);
                sizes.push(master_curve.sizes[k]);
            }
            sizes.push(*master_curve.sizes.last().unwrap());
        }
        ids.push(end);
        curve_nodes.push((c.id, ids.clone()));
        meshed.insert(c.id, MeshedCurve { nodes: ids, sizes });
    }

    let boundary_nodes = nodes.len();
    let curves_ms = started.elapsed().as_secs_f64() * 1e3;

    // A node shared by multiple curves inherits the smallest target size.
    let mut node_size = vec![f64::INFINITY; nodes.len()];
    for m in meshed.values() {
        for (k, &n) in m.nodes.iter().enumerate() {
            node_size[n as usize] = node_size[n as usize].min(m.sizes[k]);
        }
    }

    // Resolve 2D periodic surface chains (e.g. stator iron slot pitches).
    let surface_started = Instant::now();
    let ps_edges: Vec<(i64, i64, [f64; 6])> = model
        .periodic_surfaces
        .iter()
        .map(|ps| (ps.slave, ps.master, ps.transform))
        .collect();
    let periodic_surfaces = resolve_periodic_chains(&ps_edges, "surface")?;
    let surface_index_by_id: HashMap<i64, usize> = model
        .surfaces
        .iter()
        .enumerate()
        .map(|(idx, s)| (s.id, idx))
        .collect();

    // Extract boundary topology for every surface up front so we know sizes for LPT scheduling.
    let mut topologies: Vec<(Vec<u32>, Vec<(u32, u32)>)> =
        Vec::with_capacity(model.surfaces.len());
    for s in &model.surfaces {
        topologies.push(
            surface_boundary_topology(s, &loop_by_id, &meshed)
                .map_err(|e| format!("surface {}: {e}", s.id))?,
        );
    }

    let mesh_one_surface = |boundary: Vec<u32>, edges: &[(u32, u32)]| -> Result<SurfaceMesh, String> {
        let pts: Vec<P> = boundary.iter().map(|&g| nodes[g as usize]).collect();
        let sizes: Vec<f64> = boundary
            .iter()
            .map(|&g| sf.clamp(node_size[g as usize]))
            .collect();
        let mut cdt = Cdt::build(pts, sizes, edges)?;
        cdt.refine(&sf, opts.extend_from_boundary, MAX_POINTS_PER_SURFACE);
        cdt.smooth(opts.smoothing);
        let nb = cdt.boundary as u32;
        let triangles = cdt
            .triangles()
            .into_iter()
            .map(|t| t.map(|v| if v < nb { v } else { v - 3 }))
            .collect();
        Ok(SurfaceMesh {
            interior: cdt.pts[cdt.boundary + 3..].to_vec(),
            triangles,
            boundary,
        })
    };

    // Separate independent (master) surfaces from periodic slave surfaces.
    let mut master_indices: Vec<usize> = Vec::with_capacity(model.surfaces.len());
    let mut slave_indices: Vec<(usize, usize, [f64; 6])> = Vec::new();
    for (idx, s) in model.surfaces.iter().enumerate() {
        if let Some(&(master_id, transform)) = periodic_surfaces.get(&s.id) {
            if let Some(&master_idx) = surface_index_by_id.get(&master_id) {
                slave_indices.push((idx, master_idx, transform));
                continue;
            }
        }
        master_indices.push(idx);
    }

    // LPT (Longest-Processing-Time-First): mesh surfaces with the most boundary
    // vertices first so large rotor/stator cores start immediately on separate cores.
    master_indices.sort_by(|&a, &b| topologies[b].0.len().cmp(&topologies[a].0.len()));

    let count = model.surfaces.len();
    let mut surface_results: Vec<Option<Result<SurfaceMesh, String>>> =
        (0..count).map(|_| None).collect();

    if threads <= 1 || master_indices.len() <= 1 {
        for &idx in &master_indices {
            let (boundary, edges) = &topologies[idx];
            let r = mesh_one_surface(boundary.clone(), edges)
                .map_err(|e| format!("surface {}: {e}", model.surfaces[idx].id));
            surface_results[idx] = Some(r);
        }
    } else {
        let locked: Mutex<Vec<Option<Result<SurfaceMesh, String>>>> =
            Mutex::new(surface_results);
        let next = AtomicUsize::new(0);
        let mcount = master_indices.len();
        std::thread::scope(|scope| {
            let workers = threads.min(mcount);
            for _ in 0..workers {
                scope.spawn(|| loop {
                    let job = next.fetch_add(1, Ordering::Relaxed);
                    if job >= mcount {
                        break;
                    }
                    let idx = master_indices[job];
                    let (boundary, edges) = &topologies[idx];
                    let r = mesh_one_surface(boundary.clone(), edges)
                        .map_err(|e| format!("surface {}: {e}", model.surfaces[idx].id));
                    locked.lock().unwrap()[idx] = Some(r);
                });
            }
        });
        surface_results = locked.into_inner().unwrap();
    }

    // Copy periodic slave surfaces from their already-meshed root master.
    // Falls back to independent meshing if boundary matching fails.
    let mut fallback_slaves: Vec<usize> = Vec::new();
    for (slave_idx, master_idx, transform) in slave_indices {
        let copied = match surface_results[master_idx].as_ref() {
            Some(Ok(master_sm)) => {
                let slave_boundary = topologies[slave_idx].0.clone();
                try_copy_periodic_surface(master_sm, slave_boundary, &transform, &nodes)
            }
            _ => None,
        };
        if let Some(sm) = copied {
            surface_results[slave_idx] = Some(Ok(sm));
        } else {
            fallback_slaves.push(slave_idx);
        }
    }
    for idx in fallback_slaves {
        let (boundary, edges) = &topologies[idx];
        let r = mesh_one_surface(boundary.clone(), edges)
            .map_err(|e| format!("surface {}: {e}", model.surfaces[idx].id));
        surface_results[idx] = Some(r);
    }

    // Assemble final mesh in deterministic surface order.
    let mut total_tris = 0usize;
    let mut total_interior = 0usize;
    let mut unwrapped: Vec<SurfaceMesh> = Vec::with_capacity(count);
    for r in surface_results {
        let sm = r.expect("every surface is meshed")?;
        total_tris += sm.triangles.len();
        total_interior += sm.interior.len();
        unwrapped.push(sm);
    }

    nodes.reserve(total_interior);
    let mut triangles: Vec<[u32; 3]> = Vec::with_capacity(total_tris);
    let mut triangle_surface: Vec<i64> = Vec::with_capacity(total_tris);
    for (k, sm) in unwrapped.into_iter().enumerate() {
        let base = nodes.len() as u32;
        let nb = sm.boundary.len() as u32;
        let sid = model.surfaces[k].id;
        nodes.extend_from_slice(&sm.interior);
        for t in &sm.triangles {
            triangles.push(t.map(|v| {
                if v < nb {
                    sm.boundary[v as usize]
                } else {
                    base + (v - nb)
                }
            }));
            triangle_surface.push(sid);
        }
    }
    let surfaces_ms = surface_started.elapsed().as_secs_f64() * 1e3;

    let mut min_quality = f64::INFINITY;
    let mut sum_quality = 0.0;
    for t in &triangles {
        let q = cdt::quality(
            nodes[t[0] as usize],
            nodes[t[1] as usize],
            nodes[t[2] as usize],
        );
        min_quality = min_quality.min(q);
        sum_quality += q;
    }
    let stats = Stats {
        nodes: nodes.len(),
        triangles: triangles.len(),
        boundary_nodes,
        min_quality: if triangles.is_empty() {
            0.0
        } else {
            min_quality
        },
        mean_quality: if triangles.is_empty() {
            0.0
        } else {
            sum_quality / triangles.len() as f64
        },
        curves_ms,
        surfaces_ms,
        total_ms: started.elapsed().as_secs_f64() * 1e3,
    };

    Ok(MeshOut {
        nodes,
        triangles,
        triangle_surface,
        curve_nodes,
        point_nodes,
        stats,
    })
}
