use std::f64::consts::PI;

use magnetomesh::artifact::{
    build_artifact, BoundaryRequest, MeshRequest, RegionRequest, SectorCurvePairReq, SectorRequest,
    MESH_REQUEST_VERSION_V2,
};
use magnetomesh::model::{
    CurveDef, FieldDef, LoopDef, Model, Options, PeriodicCurveDef, PeriodicSurfaceDef, PointDef,
    SurfaceDef,
};
use serde_json::json;

fn tri_area2(a: [f64; 2], b: [f64; 2], c: [f64; 2]) -> f64 {
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
}

fn tri_quality(a: [f64; 2], b: [f64; 2], c: [f64; 2]) -> f64 {
    let twice = tri_area2(a, b, c);
    let sides = (b[0] - c[0]).powi(2)
        + (b[1] - c[1]).powi(2)
        + (a[0] - c[0]).powi(2)
        + (a[1] - c[1]).powi(2)
        + (a[0] - b[0]).powi(2)
        + (a[1] - b[1]).powi(2);
    2.0 * 3.0_f64.sqrt() * twice / sides
}

#[test]
fn rectangle_with_touching_holes_is_valid_and_exact_area() {
    // Outer square [0, 10] x [0, 10] with two holes touching at (5, 5):
    // Hole 1: [2, 5] x [2, 5] (area 9)
    // Hole 2: [5, 8] x [5, 8] (area 9)
    // Remaining area = 100 - 18 = 82.
    let model = Model {
        points: vec![
            PointDef { id: 1, x: 0.0, y: 0.0, lc: Some(1.0) },
            PointDef { id: 2, x: 10.0, y: 0.0, lc: Some(1.0) },
            PointDef { id: 3, x: 10.0, y: 10.0, lc: Some(1.0) },
            PointDef { id: 4, x: 0.0, y: 10.0, lc: Some(1.0) },
            // Shared vertex at (5, 5)
            PointDef { id: 5, x: 5.0, y: 5.0, lc: Some(0.5) },
            // Hole 1
            PointDef { id: 6, x: 2.0, y: 2.0, lc: Some(0.5) },
            PointDef { id: 7, x: 5.0, y: 2.0, lc: Some(0.5) },
            PointDef { id: 8, x: 2.0, y: 5.0, lc: Some(0.5) },
            // Hole 2
            PointDef { id: 9, x: 8.0, y: 5.0, lc: Some(0.5) },
            PointDef { id: 10, x: 8.0, y: 8.0, lc: Some(0.5) },
            PointDef { id: 11, x: 5.0, y: 8.0, lc: Some(0.5) },
        ],
        curves: vec![
            // Outer CCW
            CurveDef { id: 1, kind: "line".into(), start: 1, end: 2, center: None },
            CurveDef { id: 2, kind: "line".into(), start: 2, end: 3, center: None },
            CurveDef { id: 3, kind: "line".into(), start: 3, end: 4, center: None },
            CurveDef { id: 4, kind: "line".into(), start: 4, end: 1, center: None },
            // Hole 1
            CurveDef { id: 5, kind: "line".into(), start: 6, end: 7, center: None },
            CurveDef { id: 6, kind: "line".into(), start: 7, end: 5, center: None },
            CurveDef { id: 7, kind: "line".into(), start: 5, end: 8, center: None },
            CurveDef { id: 8, kind: "line".into(), start: 8, end: 6, center: None },
            // Hole 2
            CurveDef { id: 9, kind: "line".into(), start: 5, end: 9, center: None },
            CurveDef { id: 10, kind: "line".into(), start: 9, end: 10, center: None },
            CurveDef { id: 11, kind: "line".into(), start: 10, end: 11, center: None },
            CurveDef { id: 12, kind: "line".into(), start: 11, end: 5, center: None },
        ],
        loops: vec![
            LoopDef { id: 1, curves: vec![1, 2, 3, 4] },
            LoopDef { id: 2, curves: vec![-8, -7, -6, -5] },
            LoopDef { id: 3, curves: vec![-12, -11, -10, -9] },
        ],
        surfaces: vec![SurfaceDef { id: 1, loops: vec![1, 2, 3] }],
        fields: vec![],
        periodic_curves: vec![],
        periodic_surfaces: vec![],
        options: Options::default(),
    };

    let out = magnetomesh::generate(&model).expect("meshing touching holes must succeed");
    assert!(!out.triangles.is_empty());
    let mut area = 0.0;
    let mut min_q = f64::INFINITY;
    for &[i, j, k] in &out.triangles {
        let a = out.nodes[i as usize];
        let b = out.nodes[j as usize];
        let c = out.nodes[k as usize];
        let a2 = tri_area2(a, b, c);
        assert!(a2 > 0.0, "triangle must be strictly CCW");
        area += 0.5 * a2;
        min_q = min_q.min(tri_quality(a, b, c));
    }
    assert!((area - 82.0).abs() < 1e-6, "expected area 82.0, got {area}");
    assert!(min_q > 0.5, "expected high triangle quality, got {min_q}");
}

#[test]
fn periodic_curves_and_surfaces_copy_nodes_and_triangulation_exactly() {
    // Two 45-degree annular sectors side by side: [0, 45 deg] (master) and [45, 90 deg] (slave).
    let r_in = 10.0;
    let r_out = 20.0;
    let a0 = 0.0_f64;
    let a1 = PI / 4.0;
    let a2 = PI / 2.0;
    let (s1, c1) = a1.sin_cos();
    let rot45 = [c1, -s1, 0.0, s1, c1, 0.0];

    let model = Model {
        points: vec![
            PointDef { id: 100, x: 0.0, y: 0.0, lc: Some(2.0) },
            PointDef { id: 1, x: r_in * a0.cos(), y: r_in * a0.sin(), lc: Some(1.5) },
            PointDef { id: 2, x: r_out * a0.cos(), y: r_out * a0.sin(), lc: Some(1.5) },
            PointDef { id: 3, x: r_in * a1.cos(), y: r_in * a1.sin(), lc: Some(1.5) },
            PointDef { id: 4, x: r_out * a1.cos(), y: r_out * a1.sin(), lc: Some(1.5) },
            PointDef { id: 5, x: r_in * a2.cos(), y: r_in * a2.sin(), lc: Some(1.5) },
            PointDef { id: 6, x: r_out * a2.cos(), y: r_out * a2.sin(), lc: Some(1.5) },
        ],
        curves: vec![
            // Radial edges
            CurveDef { id: 1, kind: "line".into(), start: 1, end: 2, center: None },
            CurveDef { id: 2, kind: "line".into(), start: 3, end: 4, center: None },
            CurveDef { id: 3, kind: "line".into(), start: 5, end: 6, center: None },
            // Inner arcs
            CurveDef { id: 4, kind: "arc".into(), start: 1, end: 3, center: Some(100) },
            CurveDef { id: 5, kind: "arc".into(), start: 3, end: 5, center: Some(100) },
            // Outer arcs
            CurveDef { id: 6, kind: "arc".into(), start: 2, end: 4, center: Some(100) },
            CurveDef { id: 7, kind: "arc".into(), start: 4, end: 6, center: Some(100) },
        ],
        loops: vec![
            LoopDef { id: 1, curves: vec![1, 6, -2, -4] },
            LoopDef { id: 2, curves: vec![2, 7, -3, -5] },
        ],
        surfaces: vec![
            SurfaceDef { id: 1, loops: vec![1] },
            SurfaceDef { id: 2, loops: vec![2] },
        ],
        fields: vec![FieldDef {
            points: vec![1, 3, 5],
            curves: vec![],
            size_min: 0.6,
            size_max: 2.0,
            dist_min: 1.0,
            dist_max: 5.0,
        }],
        periodic_curves: vec![
            // Chain: curve 3 copies curve 2 which copies curve 1!
            PeriodicCurveDef { slave: 2, master: 1, transform: rot45 },
            PeriodicCurveDef { slave: 3, master: 2, transform: rot45 },
        ],
        periodic_surfaces: vec![
            PeriodicSurfaceDef { slave: 2, master: 1, transform: rot45 },
        ],
        options: Options::default(),
    };

    let out = magnetomesh::generate(&model).expect("periodic mesh must succeed");
    let mut s1_tris = 0usize;
    let mut s2_tris = 0usize;
    for &sid in &out.triangle_surface {
        if sid == 1 {
            s1_tris += 1;
        } else if sid == 2 {
            s2_tris += 1;
        }
    }
    assert_eq!(s1_tris, s2_tris, "copied periodic surface must have identical triangle count");
    assert!(s1_tris > 10);

    // Verify curve 3 nodes equal curve 1 nodes rotated by 90 degrees.
    let c1 = out.curve_nodes.iter().find(|(id, _)| *id == 1).unwrap().1.clone();
    let c3 = out.curve_nodes.iter().find(|(id, _)| *id == 3).unwrap().1.clone();
    assert_eq!(c1.len(), c3.len());
    for (&u, &v) in c1.iter().zip(c3.iter()) {
        let p = out.nodes[u as usize];
        let q = out.nodes[v as usize];
        let expected = [-p[1], p[0]]; // +90 deg
        let err = (q[0] - expected[0]).hypot(q[1] - expected[1]);
        assert!(err < 1e-9, "periodic chain node mismatch: err={err}");
    }
}

#[test]
fn artifact_builder_handles_sector_symmetry_and_qa() {
    // Minimal 5-region quarter-sector stack (r = 5..10..15..20..25..30) with periodic edges.
    let radii = [5.0, 10.0, 15.0, 20.0, 25.0, 30.0];
    let kinds = ["RotorCore", "Magnet", "Airgap", "SlotWinding", "StatorYoke"];
    let mut points = vec![PointDef { id: 100, x: 0.0, y: 0.0, lc: Some(2.0) }];
    let mut pid = 1i64;
    let mut p0 = vec![];
    let mut p90 = vec![];
    for &r in &radii {
        points.push(PointDef { id: pid, x: r, y: 0.0, lc: Some(2.0) });
        p0.push(pid);
        pid += 1;
        points.push(PointDef { id: pid, x: 0.0, y: r, lc: Some(2.0) });
        p90.push(pid);
        pid += 1;
    }
    let mut curves = vec![];
    let mut cid = 1i64;
    let mut arc_ids = vec![];
    for i in 0..radii.len() {
        curves.push(CurveDef { id: cid, kind: "arc".into(), start: p0[i], end: p90[i], center: Some(100) });
        arc_ids.push(cid);
        cid += 1;
    }
    let mut rad0 = vec![];
    let mut rad90 = vec![];
    for i in 0..kinds.len() {
        curves.push(CurveDef { id: cid, kind: "line".into(), start: p0[i], end: p0[i + 1], center: None });
        rad0.push(cid);
        cid += 1;
        curves.push(CurveDef { id: cid, kind: "line".into(), start: p90[i], end: p90[i + 1], center: None });
        rad90.push(cid);
        cid += 1;
    }
    let mut loops = vec![];
    let mut surfaces = vec![];
    let mut surface_regions = vec![];
    let mut regions_req = vec![];
    let mut contract_regions = vec![];
    let mut periodic_curves = vec![];
    let mut curve_pairs = vec![];
    let rot90 = [0.0, -1.0, 0.0, 1.0, 0.0, 0.0];

    for i in 0..kinds.len() {
        let lid = (i + 1) as i64;
        let sid = (i + 1) as i64;
        loops.push(LoopDef { id: lid, curves: vec![rad0[i], arc_ids[i + 1], -rad90[i], -arc_ids[i]] });
        surfaces.push(SurfaceDef { id: sid, loops: vec![lid] });
        let rid = format!("reg_{i}");
        surface_regions.push((sid, rid.clone()));
        let expected_area = 0.25 * PI * (radii[i + 1].powi(2) - radii[i].powi(2));
        regions_req.push(RegionRequest {
            id: rid.clone(),
            expected_area_mm2: Some(expected_area),
            ampere_turns_a: if kinds[i] == "SlotWinding" { Some(100.0) } else { None },
            direction: if kinds[i] == "SlotWinding" { Some("in".into()) } else { None },
            turn_fraction: if kinds[i] == "SlotWinding" { Some(1.0) } else { None },
        });
        let mut entry = json!({
            "id": rid,
            "kind": kinds[i],
            "geometry_ir_kind": kinds[i],
            "material": "air",
            "motion_group": "stator"
        });
        if kinds[i] == "Magnet" {
            entry["magnetization_angle_deg"] = json!(45.0);
        }
        if kinds[i] == "SlotWinding" {
            entry["winding"] = json!({"phase": "A", "direction": "in"});
        }
        contract_regions.push(entry);
        periodic_curves.push(PeriodicCurveDef {
            slave: rad90[i],
            master: rad0[i],
            transform: rot90,
        });
        curve_pairs.push(SectorCurvePairReq {
            master_curve: rad0[i],
            slave_curve: rad90[i],
            rotation_rad: PI / 2.0,
        });
    }

    let req = MeshRequest {
        version: MESH_REQUEST_VERSION_V2.to_string(),
        model: Model {
            points,
            curves,
            loops,
            surfaces,
            fields: vec![],
            periodic_curves,
            periodic_surfaces: vec![],
            options: Options::default(),
        },
        surface_regions,
        regions: regions_req,
        boundary: BoundaryRequest {
            outer_radius_mm: None,
            curves: vec![*arc_ids.last().unwrap()],
        },
        sector: Some(SectorRequest {
            curve_pairs,
            turn_back_rad: 0.25,
            cut_angles_rad: vec![0.25, 0.25 + PI / 2.0],
        }),
        min_quality: 0.01,
        artifact: json!({
            "mesh": {
                "nodes": [],
                "triangles": [],
                "regions": [],
                "boundary_nodes": [],
                "sector_edge_pairs": [],
                "info": {
                    "num_nodes": 0,
                    "num_triangles": 0
                }
            },
            "physics_contract": {
                "version": "magneto2d_imported_physics/v0",
                "regions": contract_regions,
                "provenance": {}
            }
        }),
    };

    let built = build_artifact(req).expect("sector artifact build must succeed");
    assert!(!built.triangles.is_empty());
    assert!(!built.boundary_nodes.is_empty());
    assert!(!built.sector_edge_pairs.is_empty());
    // Every paired sector edge node must sit exactly 90 degrees apart after turn_back!
    for &[u, v] in &built.sector_edge_pairs {
        let p = built.nodes[u];
        let q = built.nodes[v];
        let err_fwd = (q[0] - (-p[1])).hypot(q[1] - p[0]);
        let err_rev = (p[0] - (-q[1])).hypot(p[1] - q[0]);
        assert!(err_fwd.min(err_rev) < 1e-6, "sector pair ({u},{v}) mismatch: {p:?} vs {q:?}");
    }
    let resp = built.into_response().expect("into_response must succeed");
    assert_eq!(resp.mesh_qa["status"], "pass");
    assert_eq!(resp.mesh_qa["connected_components"], 1);
}

#[test]
fn c_abi_round_trip_and_error_handling() {
    use magnetomesh::ffi::{
        magnetomesh_free_buffer, magnetomesh_generate_json,
    };
    let model = Model {
        points: vec![
            PointDef { id: 1, x: 0.0, y: 0.0, lc: Some(2.0) },
            PointDef { id: 2, x: 4.0, y: 0.0, lc: Some(2.0) },
            PointDef { id: 3, x: 4.0, y: 4.0, lc: Some(2.0) },
            PointDef { id: 4, x: 0.0, y: 4.0, lc: Some(2.0) },
        ],
        curves: vec![
            CurveDef { id: 1, kind: "line".into(), start: 1, end: 2, center: None },
            CurveDef { id: 2, kind: "line".into(), start: 2, end: 3, center: None },
            CurveDef { id: 3, kind: "line".into(), start: 3, end: 4, center: None },
            CurveDef { id: 4, kind: "line".into(), start: 4, end: 1, center: None },
        ],
        loops: vec![LoopDef { id: 1, curves: vec![1, 2, 3, 4] }],
        surfaces: vec![SurfaceDef { id: 1, loops: vec![1] }],
        ..Model::default()
    };
    let payload = serde_json::to_vec(&model).unwrap();
    let mut out_ptr = std::ptr::null_mut();
    let mut out_len = 0usize;
    let mut err_ptr = std::ptr::null_mut();
    let mut err_len = 0usize;
    let rc = unsafe {
        magnetomesh_generate_json(
            payload.as_ptr(),
            payload.len(),
            &mut out_ptr,
            &mut out_len,
            &mut err_ptr,
            &mut err_len,
        )
    };
    assert_eq!(rc, 0);
    assert!(!out_ptr.is_null());
    assert!(out_len > 0);
    let out_bytes = unsafe { std::slice::from_raw_parts(out_ptr, out_len) };
    let mesh: magnetomesh::model::MeshOut = serde_json::from_slice(out_bytes).unwrap();
    assert!(!mesh.triangles.is_empty());
    unsafe { magnetomesh_free_buffer(out_ptr, out_len) };

    // Invalid JSON must return non-zero and populate error buffer.
    let bad = b"{not json";
    let mut out_ptr = std::ptr::null_mut();
    let mut out_len = 0usize;
    let mut err_ptr = std::ptr::null_mut();
    let mut err_len = 0usize;
    let rc = unsafe {
        magnetomesh_generate_json(
            bad.as_ptr(),
            bad.len(),
            &mut out_ptr,
            &mut out_len,
            &mut err_ptr,
            &mut err_len,
        )
    };
    assert_ne!(rc, 0);
    assert!(!err_ptr.is_null());
    let err_str = unsafe {
        std::str::from_utf8(std::slice::from_raw_parts(err_ptr, err_len)).unwrap()
    };
    assert!(err_str.contains("invalid model JSON"));
    unsafe { magnetomesh_free_buffer(err_ptr, err_len) };
}

#[test]
fn a_circle_with_one_far_coarser_arc_is_meshed_arc_by_arc() {
    // Shared out by density, the ring's nodes leave no segment for an arc between the two coarse points.
    let point = |id, x, y, lc| PointDef { id, x, y, lc: Some(lc) };
    let arc = |id, start, end| CurveDef { id, kind: "arc".into(), start, end, center: Some(1) };
    let model = Model {
        points: vec![
            point(1, 0.0, 0.0, 1000.0),
            point(2, 10.0, 0.0, 3.0),
            point(3, 0.0, 10.0, 3.0),
            point(4, -10.0, 0.0, 1000.0),
            point(5, 0.0, -10.0, 1000.0),
        ],
        curves: vec![arc(1, 2, 3), arc(2, 3, 4), arc(3, 4, 5), arc(4, 5, 2)],
        loops: vec![LoopDef { id: 1, curves: vec![1, 2, 3, 4] }],
        surfaces: vec![SurfaceDef { id: 1, loops: vec![1] }],
        options: Options { size_max: 1000.0, min_circle_nodes: 0, repeats: vec![3, 4], ..Options::default() },
        ..Model::default()
    };
    let mesh = magnetomesh::generate(&model).expect("the circle must mesh");
    let nodes_on = |curve: i64| mesh.curve_nodes.iter().find(|(id, _)| *id == curve).unwrap().1.len();
    assert!(nodes_on(1) > nodes_on(3));
    assert!((1..=4).all(|curve| nodes_on(curve) >= 2));
    for (id, corner) in [(2usize, [10.0, 0.0]), (4, [-10.0, 0.0])] {
        assert!(mesh.nodes.iter().any(|p| dist2(*p, corner) < 1.0e-18), "point {id} stays where it is");
    }
}

fn dist2(a: [f64; 2], b: [f64; 2]) -> f64 {
    (a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2)
}
