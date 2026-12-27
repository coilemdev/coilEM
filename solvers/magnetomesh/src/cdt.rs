//! Fast 2D Constrained Delaunay Triangulation, quality/size refinement, and smart smoothing.
//!
//! Key algorithmic choices for speed & mesh quality on motor cross-sections:
//! - Boundary vertices are inserted in Morton (Z-order) spatial order so point
//!   location walks average ~2-3 triangles even on 48-slot stators / 16-pocket rotors.
//! - Cavity fan stitching is O(k) via a timestamped vertex-rim table (with an
//!   automatic fallback for pinched hole vertices).
//! - Refinement respects both vertex-carried sizes and the exact local background
//!   size field at triangle centroids/circumcenters, with centroid fallback for
//!   skinny/oversized triangles whose circumcenters lie outside curved boundaries.
//! - Smoothing uses localized dirty-triangle Delaunay restoration instead of
//!   global full-mesh passes.

use crate::predicates::{incircle, orient2d, P};
use crate::size::SizeField;
use std::cmp::Ordering;
use std::collections::{BinaryHeap, HashMap, VecDeque};

pub const NONE: u32 = u32::MAX;

/// Refine while circumradius / target size exceeds this ratio.
/// An equilateral triangle of edge `h` has circumradius `h / sqrt(3) ≈ 0.57735 h`.
const RADIUS_LIMIT: f64 = std::f64::consts::FRAC_1_SQRT_2;

/// A new point must not see a rim edge under more than 175 degrees. The triangle on that
/// edge would have a quality of about 0.05 at best, and the finished mesh is refused
/// below 0.01. Looser than that, a point a micrometre off a boundary slips through.
const FLAT_COS_SQ: f64 = 0.9924;

/// Shape-quality threshold: refine triangles with `R / l_min > SHAPE_RATIO_LIMIT`
/// (minimum angle < ~19.5 degrees) when not already finer than `0.45 * target`.
const SHAPE_RATIO_LIMIT_SQ: f64 = 2.25;

#[derive(Clone, Copy)]
pub struct Tri {
    pub v: [u32; 3],
    /// Neighbour across the edge opposite vertex i.
    pub n: [u32; 3],
    /// Whether the edge opposite vertex i is a constrained boundary edge.
    pub c: [bool; 3],
    pub alive: bool,
}

#[derive(Clone, Copy)]
struct ShellEdge {
    a: u32,
    b: u32,
    outside: u32,
    outside_edge: u8,
    constrained: bool,
}

#[derive(PartialEq)]
struct Candidate {
    ratio: f64,
    tri: u32,
    generation: u32,
    center: P,
    radius: f64,
}
impl Eq for Candidate {}
impl PartialOrd for Candidate {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for Candidate {
    fn cmp(&self, other: &Self) -> Ordering {
        self.ratio
            .total_cmp(&other.ratio)
            .then(other.tri.cmp(&self.tri))
    }
}

pub struct Cdt {
    pub pts: Vec<P>,
    pub size: Vec<f64>,
    pub tris: Vec<Tri>,
    /// Number of boundary nodes; they occupy `pts[0..boundary]`.
    pub boundary: usize,
    free: Vec<u32>,
    generation: Vec<u32>,
    /// One alive triangle incident to each vertex.
    vertex_tri: Vec<u32>,
    hint: u32,
    mark: Vec<u32>,
    stamp: u32,
    cavity: Vec<u32>,
    shell: Vec<ShellEdge>,
    created: Vec<u32>,
    /// Reusable scratch buffer for 1-ring traversals (zero heap allocs).
    ring_buf: Vec<(u32, usize)>,
    /// O(k) cavity rim stitching tables indexed by vertex id.
    rim_tri: Vec<u32>,
    rim_stamp: Vec<u32>,
    rim_gen: u32,
}

/// Exact triangle quality: 1 for equilateral, 0 for degenerate, negative if inverted.
#[inline]
pub fn quality(a: P, b: P, c: P) -> f64 {
    let abx = b[0] - a[0];
    let aby = b[1] - a[1];
    let bcx = c[0] - b[0];
    let bcy = c[1] - b[1];
    let cax = a[0] - c[0];
    let cay = a[1] - c[1];
    let area2 = abx * (c[1] - a[1]) - aby * (c[0] - a[0]);
    let l2 = abx * abx + aby * aby + bcx * bcx + bcy * bcy + cax * cax + cay * cay;
    if l2 <= 0.0 {
        return 0.0;
    }
    const SCALE: f64 = 3.464_101_615_137_754_4; // 2 * sqrt(3)
    SCALE * area2 / l2
}

/// Unscaled quality metric `area2 / l2` (monotonic with `quality`, no constant multiply).
#[inline(always)]
fn quality_metric(a: P, b: P, c: P) -> f64 {
    let abx = b[0] - a[0];
    let aby = b[1] - a[1];
    let bcx = c[0] - b[0];
    let bcy = c[1] - b[1];
    let cax = a[0] - c[0];
    let cay = a[1] - c[1];
    let area2 = abx * (c[1] - a[1]) - aby * (c[0] - a[0]);
    let l2 = abx * abx + aby * aby + bcx * bcx + bcy * bcy + cax * cax + cay * cay;
    if l2 <= 0.0 {
        return -1.0;
    }
    area2 / l2
}

#[inline]
fn circumcircle(a: P, b: P, c: P) -> (P, f64, f64) {
    let bx = b[0] - a[0];
    let by = b[1] - a[1];
    let cx = c[0] - a[0];
    let cy = c[1] - a[1];
    let d = 2.0 * (bx * cy - by * cx);
    let b2 = bx * bx + by * by;
    let c2 = cx * cx + cy * cy;
    let inv_d = 1.0 / d;
    let ux = (cy * b2 - by * c2) * inv_d;
    let uy = (bx * c2 - cx * b2) * inv_d;
    let r2 = ux * ux + uy * uy;
    ([a[0] + ux, a[1] + uy], r2.sqrt(), r2)
}

#[inline(always)]
fn part1by1(mut x: u32) -> u32 {
    x &= 0x0000_ffff;
    x = (x | (x << 8)) & 0x00ff_00ff;
    x = (x | (x << 4)) & 0x0f0f_0f0f;
    x = (x | (x << 2)) & 0x3333_3333;
    x = (x | (x << 1)) & 0x5555_5555;
    x
}

#[inline(always)]
fn morton2d(x: u32, y: u32) -> u32 {
    part1by1(x) | (part1by1(y) << 1)
}

impl Cdt {
    /// Triangulate the boundary nodes, recover every boundary edge, and carve
    /// out triangles outside the surface (including holes).
    pub fn build(points: Vec<P>, sizes: Vec<f64>, edges: &[(u32, u32)]) -> Result<Cdt, String> {
        let n = points.len();
        if n < 3 {
            return Err("surface boundary has fewer than three nodes".to_string());
        }
        let mut bb = [
            f64::INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NEG_INFINITY,
        ];
        for p in &points {
            bb[0] = bb[0].min(p[0]);
            bb[1] = bb[1].min(p[1]);
            bb[2] = bb[2].max(p[0]);
            bb[3] = bb[3].max(p[1]);
        }
        let cx = 0.5 * (bb[0] + bb[2]);
        let cy = 0.5 * (bb[1] + bb[3]);
        let s = (bb[2] - bb[0]).max(bb[3] - bb[1]).max(1.0e-9);

        // Sort boundary vertex indices in Morton (Z-order) space-filling order
        // so point location walks stay O(1) while preserving original vertex IDs.
        let inv_s = 65535.0 / s;
        let mut order: Vec<(u32, u32)> = (0..n as u32)
            .map(|i| {
                let p = points[i as usize];
                let ix = ((p[0] - bb[0]) * inv_s).clamp(0.0, 65535.0) as u32;
                let iy = ((p[1] - bb[1]) * inv_s).clamp(0.0, 65535.0) as u32;
                (morton2d(ix, iy), i)
            })
            .collect();
        order.sort_unstable();

        let est_tris = 2 * n + 64;
        let mut cdt = Cdt {
            pts: points,
            size: sizes,
            tris: Vec::with_capacity(est_tris),
            boundary: n,
            free: Vec::with_capacity(64),
            generation: Vec::with_capacity(est_tris),
            vertex_tri: vec![NONE; n + 3],
            hint: 0,
            mark: Vec::with_capacity(est_tris),
            stamp: 0,
            cavity: Vec::with_capacity(64),
            shell: Vec::with_capacity(64),
            created: Vec::with_capacity(64),
            ring_buf: Vec::with_capacity(32),
            rim_tri: vec![NONE; n + 3],
            rim_stamp: vec![0; n + 3],
            rim_gen: 0,
        };
        // Enclosing super-triangle vertices.
        cdt.pts.push([cx - 30.0 * s, cy - 15.0 * s]);
        cdt.pts.push([cx + 30.0 * s, cy - 15.0 * s]);
        cdt.pts.push([cx, cy + 30.0 * s]);
        cdt.size.extend([f64::INFINITY; 3]);
        let (s0, s1, s2) = (n as u32, n as u32 + 1, n as u32 + 2);
        cdt.new_tri(Tri {
            v: [s0, s1, s2],
            n: [NONE; 3],
            c: [false; 3],
            alive: true,
        });

        for &(_, i) in &order {
            let start = cdt.hint;
            let home = cdt
                .locate(cdt.pts[i as usize], start, false)
                .ok_or("point location failed while triangulating the boundary")?;
            if !cdt.insert(i, home, None) {
                return Err(format!(
                    "could not insert boundary node at ({}, {}); two boundary nodes may coincide",
                    cdt.pts[i as usize][0], cdt.pts[i as usize][1]
                ));
            }
        }

        // Two holes that touch share an edge listed twice; track edge multiplicity
        // so parity carving handles touching holes cleanly.
        let mut crossings: HashMap<(u32, u32), i32> = HashMap::with_capacity(edges.len());
        for &(a, b) in edges {
            *crossings.entry((a.min(b), a.max(b))).or_insert(0) += 1;
            cdt.recover_edge(a, b)?;
        }
        for &(a, b) in edges {
            let (t, i) = cdt
                .find_edge(a, b)
                .ok_or("boundary edge lost during recovery")?;
            cdt.tris[t as usize].c[i] = true;
            let nb = cdt.tris[t as usize].n[i];
            if nb != NONE {
                let j = cdt.back_index(nb, t);
                cdt.tris[nb as usize].c[j] = true;
            }
        }
        cdt.carve(s0, &crossings)?;
        Ok(cdt)
    }

    #[inline]
    fn new_tri(&mut self, tri: Tri) -> u32 {
        let index = if let Some(index) = self.free.pop() {
            self.tris[index as usize] = tri;
            self.generation[index as usize] += 1;
            index
        } else {
            self.tris.push(tri);
            self.generation.push(0);
            self.mark.push(0);
            (self.tris.len() - 1) as u32
        };
        self.vertex_tri[tri.v[0] as usize] = index;
        self.vertex_tri[tri.v[1] as usize] = index;
        self.vertex_tri[tri.v[2] as usize] = index;
        index
    }

    #[inline(always)]
    fn kill(&mut self, t: u32) {
        self.tris[t as usize].alive = false;
        self.free.push(t);
    }

    /// Edge index in `t` shared with `other`.
    #[inline(always)]
    fn back_index(&self, t: u32, other: u32) -> usize {
        let n = &self.tris[t as usize].n;
        if n[0] == other {
            0
        } else if n[1] == other {
            1
        } else {
            2
        }
    }

    /// Stochastic visibility walk from `start` to the triangle containing `p`.
    /// When `stay_inside` is true, hitting a constrained boundary edge returns `None`.
    fn locate(&self, p: P, start: u32, stay_inside: bool) -> Option<u32> {
        let mut t = start;
        if t == NONE || !self.tris[t as usize].alive {
            t = self.tris.iter().position(|tri| tri.alive)? as u32;
        }
        let mut prev = NONE;
        let mut turn = 0usize;
        let limit = self.tris.len() + 16;
        for _ in 0..limit {
            let tri = &self.tris[t as usize];
            let mut moved = false;
            for k in 0..3 {
                let i = (k + turn) % 3;
                let nb = tri.n[i];
                if nb == prev && prev != NONE {
                    continue;
                }
                let a = self.pts[tri.v[(i + 1) % 3] as usize];
                let b = self.pts[tri.v[(i + 2) % 3] as usize];
                if orient2d(a, b, p) < 0.0 {
                    if nb == NONE || (stay_inside && tri.c[i]) {
                        return None;
                    }
                    prev = t;
                    t = nb;
                    moved = true;
                    break;
                }
            }
            if !moved {
                return Some(t);
            }
            turn = (turn + 1) % 3;
        }
        None
    }

    /// Bowyer-Watson insertion of vertex `pi` located in `home`.
    /// If `min_gap` is set, rejects insertions that fall closer than `min_gap`
    /// to any cavity rim vertex or collinear with a rim edge.
    fn insert(&mut self, pi: u32, home: u32, min_gap: Option<f64>) -> bool {
        let p = self.pts[pi as usize];
        self.stamp = self.stamp.wrapping_add(1);
        if self.stamp == 0 {
            self.mark.fill(0);
            self.stamp = 1;
        }
        let stamp = self.stamp;
        self.cavity.clear();
        self.shell.clear();
        self.cavity.push(home);
        self.mark[home as usize] = stamp;

        let mut head = 0;
        while head < self.cavity.len() {
            let t = self.cavity[head];
            head += 1;
            let tri = self.tris[t as usize];
            for i in 0..3 {
                let nb = tri.n[i];
                let a = tri.v[(i + 1) % 3];
                let b = tri.v[(i + 2) % 3];
                if nb != NONE && !tri.c[i] {
                    if self.mark[nb as usize] == stamp {
                        continue;
                    }
                    let other = &self.tris[nb as usize];
                    if incircle(
                        self.pts[other.v[0] as usize],
                        self.pts[other.v[1] as usize],
                        self.pts[other.v[2] as usize],
                        p,
                    ) > 0.0
                    {
                        self.mark[nb as usize] = stamp;
                        self.cavity.push(nb);
                        continue;
                    }
                }
                let outside_edge = if nb != NONE {
                    self.back_index(nb, t) as u8
                } else {
                    0
                };
                self.shell.push(ShellEdge {
                    a,
                    b,
                    outside: nb,
                    outside_edge,
                    constrained: tri.c[i],
                });
            }
        }

        let gap_sq = min_gap.map(|g| g * g);
        for edge in &self.shell {
            let a = self.pts[edge.a as usize];
            let b = self.pts[edge.b as usize];
            if orient2d(a, b, p) <= 0.0 {
                return false;
            }
            if let Some(g2) = gap_sq {
                let ax = a[0] - p[0];
                let ay = a[1] - p[1];
                let bx = b[0] - p[0];
                let by = b[1] - p[1];
                let da2 = ax * ax + ay * ay;
                let db2 = bx * bx + by * by;
                if da2 < g2 || db2 < g2 {
                    return false;
                }
                let dot = ax * bx + ay * by;
                if dot < 0.0 && dot * dot > FLAT_COS_SQ * da2 * db2 {
                    return false;
                }
            }
        }

        for k in 0..self.cavity.len() {
            let t = self.cavity[k];
            self.kill(t);
        }

        self.created.clear();
        self.rim_gen = self.rim_gen.wrapping_add(1);
        if self.rim_gen == 0 {
            self.rim_stamp.fill(0);
            self.rim_gen = 1;
        }
        let rg = self.rim_gen;
        let mut has_pinch = false;

        for k in 0..self.shell.len() {
            let e = self.shell[k];
            let t = self.new_tri(Tri {
                v: [pi, e.a, e.b],
                n: [e.outside, NONE, NONE],
                c: [e.constrained, false, false],
                alive: true,
            });
            if e.outside != NONE && self.tris[e.outside as usize].alive {
                self.tris[e.outside as usize].n[e.outside_edge as usize] = t;
            }
            if self.rim_stamp[e.a as usize] == rg {
                has_pinch = true;
            } else {
                self.rim_stamp[e.a as usize] = rg;
                self.rim_tri[e.a as usize] = t;
            }
            self.created.push(t);
        }

        if !has_pinch {
            // O(k) cavity fan stitching: `t` with edge (a, b) links to `u` starting at `b`.
            for k in 0..self.created.len() {
                let t = self.created[k];
                let b = self.tris[t as usize].v[2];
                if self.rim_stamp[b as usize] == rg {
                    let u = self.rim_tri[b as usize];
                    self.tris[t as usize].n[1] = u;
                    self.tris[u as usize].n[2] = t;
                }
            }
        } else {
            // Exact fallback when a pinched boundary vertex appears twice on the rim.
            for k in 0..self.created.len() {
                let t = self.created[k];
                let a = self.tris[t as usize].v[1];
                let b = self.tris[t as usize].v[2];
                for m in 0..self.created.len() {
                    let u = self.created[m];
                    let ua = self.tris[u as usize].v[1];
                    let ub = self.tris[u as usize].v[2];
                    if ua == b {
                        self.tris[t as usize].n[1] = u;
                    }
                    if ub == a {
                        self.tris[t as usize].n[2] = u;
                    }
                }
            }
        }

        self.hint = *self.created.last().unwrap();
        true
    }

    /// Triangles around vertex `v` in counter-clockwise order as `(tri, local_index_of_v)`.
    fn fill_ring(&self, v: u32, out: &mut Vec<(u32, usize)>) {
        out.clear();
        let start = self.vertex_tri[v as usize];
        if start == NONE || !self.tris[start as usize].alive {
            return;
        }
        let mut t = start;
        loop {
            let tri = &self.tris[t as usize];
            let k = if tri.v[0] == v {
                0
            } else if tri.v[1] == v {
                1
            } else {
                2
            };
            out.push((t, k));
            t = tri.n[(k + 1) % 3];
            if t == NONE || t == start {
                break;
            }
        }
        // If `v` sits on a boundary and the CCW walk hit NONE before completing,
        // also walk CW from `start` so boundary vertices see their entire fan.
        if t == NONE {
            let mut cw = self.tris[start as usize].n[(out[0].1 + 2) % 3];
            while cw != NONE && cw != start {
                let tri = &self.tris[cw as usize];
                let k = if tri.v[0] == v {
                    0
                } else if tri.v[1] == v {
                    1
                } else {
                    2
                };
                out.push((cw, k));
                cw = tri.n[(k + 2) % 3];
            }
        }
    }

    /// Triangle and opposite-vertex index whose CCW edge runs `a -> b`.
    fn find_edge(&mut self, a: u32, b: u32) -> Option<(u32, usize)> {
        let mut buf = std::mem::take(&mut self.ring_buf);
        self.fill_ring(a, &mut buf);
        let mut found = None;
        for &(t, k) in &buf {
            if self.tris[t as usize].v[(k + 1) % 3] == b {
                found = Some((t, (k + 2) % 3));
                break;
            }
        }
        self.ring_buf = buf;
        found
    }

    /// Flip the interior edge opposite vertex `i` of triangle `t`.
    #[inline]
    fn flip(&mut self, t: u32, i: usize) -> u32 {
        let t2 = self.tris[t as usize].n[i];
        let j = self.back_index(t2, t);
        let a = self.tris[t as usize];
        let b = self.tris[t2 as usize];
        let (p, u, w, q) = (a.v[i], a.v[(i + 1) % 3], a.v[(i + 2) % 3], b.v[j]);
        let (na, ca) = (b.n[(j + 1) % 3], b.c[(j + 1) % 3]);
        let (nb, cb) = (a.n[(i + 2) % 3], a.c[(i + 2) % 3]);
        let (nc, cc) = (a.n[(i + 1) % 3], a.c[(i + 1) % 3]);
        let (nd, cd) = (b.n[(j + 2) % 3], b.c[(j + 2) % 3]);
        self.tris[t as usize] = Tri {
            v: [p, u, q],
            n: [na, t2, nb],
            c: [ca, false, cb],
            alive: true,
        };
        self.tris[t2 as usize] = Tri {
            v: [q, w, p],
            n: [nc, t, nd],
            c: [cc, false, cd],
            alive: true,
        };
        if na != NONE {
            let k = self.back_index(na, t2);
            self.tris[na as usize].n[k] = t;
        }
        if nc != NONE {
            let k = self.back_index(nc, t);
            self.tris[nc as usize].n[k] = t2;
        }
        self.generation[t as usize] += 1;
        self.generation[t2 as usize] += 1;
        self.vertex_tri[p as usize] = t;
        self.vertex_tri[u as usize] = t;
        self.vertex_tri[q as usize] = t2;
        self.vertex_tri[w as usize] = t2;
        t2
    }

    /// Recover straight boundary edge `a -> b` via convex-quad flips.
    fn recover_edge(&mut self, a: u32, b: u32) -> Result<(), String> {
        if self.find_edge(a, b).is_some() {
            return Ok(());
        }
        let (pa, pb) = (self.pts[a as usize], self.pts[b as usize]);
        let describe = |what: &str| {
            format!(
                "{what} between ({}, {}) and ({}, {})",
                pa[0], pa[1], pb[0], pb[1]
            )
        };
        let mut buf = std::mem::take(&mut self.ring_buf);
        self.fill_ring(a, &mut buf);
        let mut crossing: VecDeque<(u32, u32)> = VecDeque::new();
        let mut right = NONE;
        let mut left = NONE;
        let mut current = NONE;
        for &(t, k) in &buf {
            let tri = &self.tris[t as usize];
            let (u, w) = (tri.v[(k + 1) % 3], tri.v[(k + 2) % 3]);
            let su = orient2d(pa, self.pts[u as usize], pb);
            let sw = orient2d(pa, self.pts[w as usize], pb);
            if su > 0.0 && sw < 0.0 {
                right = u;
                left = w;
                current = t;
                break;
            }
        }
        self.ring_buf = buf;
        if current == NONE {
            return Err(describe(
                "a boundary edge passes through another boundary node",
            ));
        }
        loop {
            crossing.push_back((right, left));
            let (t, i) = self
                .find_edge(right, left)
                .ok_or_else(|| describe("lost track of a boundary edge"))?;
            let across = self.tris[t as usize].n[i];
            if across == NONE {
                return Err(describe("a boundary edge leaves the triangulation"));
            }
            let j = self.back_index(across, t);
            let apex = self.tris[across as usize].v[j];
            if apex == b {
                break;
            }
            let side = orient2d(pa, pb, self.pts[apex as usize]);
            if side == 0.0 {
                return Err(describe(
                    "a boundary edge passes through another boundary node",
                ));
            }
            if side > 0.0 {
                left = apex;
            } else {
                right = apex;
            }
        }
        let mut budget = 64 * crossing.len() * crossing.len() + 1024;
        while let Some((u, w)) = crossing.pop_front() {
            if budget == 0 {
                return Err(describe("could not recover a boundary edge"));
            }
            budget -= 1;
            let (t, i) = self
                .find_edge(u, w)
                .ok_or_else(|| describe("lost track of a boundary edge"))?;
            if self.tris[t as usize].c[i] {
                return Err(describe("two boundary edges cross"));
            }
            let across = self.tris[t as usize].n[i];
            let j = self.back_index(across, t);
            let p = self.tris[t as usize].v[i];
            let q = self.tris[across as usize].v[j];
            let (pp, pq) = (self.pts[p as usize], self.pts[q as usize]);
            let su = orient2d(pp, pq, self.pts[u as usize]);
            let sw = orient2d(pp, pq, self.pts[w as usize]);
            if su * sw < 0.0 {
                self.flip(t, i);
                if p != a && p != b && q != a && q != b {
                    let sp = orient2d(pa, pb, pp);
                    let sq = orient2d(pa, pb, pq);
                    if sp * sq < 0.0 {
                        crossing.push_back(if sp < 0.0 { (p, q) } else { (q, p) });
                    }
                }
            } else {
                crossing.push_back((u, w));
            }
        }
        if self.find_edge(a, b).is_none() {
            return Err(describe("could not recover a boundary edge"));
        }
        Ok(())
    }

    /// Keep triangles an odd number of boundary crossings from the exterior.
    fn carve(&mut self, helper: u32, crossings: &HashMap<(u32, u32), i32>) -> Result<(), String> {
        let mut depth = vec![-1i32; self.tris.len()];
        let seed = self.vertex_tri[helper as usize];
        depth[seed as usize] = 0;
        let mut queue = VecDeque::from([seed]);
        while let Some(t) = queue.pop_front() {
            let tri = self.tris[t as usize];
            for i in 0..3 {
                let nb = tri.n[i];
                if nb != NONE && depth[nb as usize] < 0 {
                    let (a, b) = (tri.v[(i + 1) % 3], tri.v[(i + 2) % 3]);
                    let step = if tri.c[i] {
                        crossings[&(a.min(b), a.max(b))]
                    } else {
                        0
                    };
                    depth[nb as usize] = depth[t as usize] + step;
                    queue.push_back(nb);
                }
            }
        }
        for (t, d) in depth.iter().enumerate() {
            if self.tris[t].alive && d % 2 == 0 {
                self.kill(t as u32);
            }
        }
        let mut any = false;
        for t in 0..self.tris.len() {
            if !self.tris[t].alive {
                continue;
            }
            any = true;
            let tri = self.tris[t];
            for i in 0..3 {
                if tri.v[i] as usize >= self.boundary {
                    return Err("surface boundary is not closed".to_string());
                }
                let nb = tri.n[i];
                if nb != NONE && !self.tris[nb as usize].alive {
                    if !tri.c[i] {
                        return Err("surface boundary is not closed".to_string());
                    }
                    self.tris[t].n[i] = NONE;
                }
                self.vertex_tri[tri.v[i] as usize] = t as u32;
            }
        }
        if !any {
            return Err("surface has no interior".to_string());
        }
        Ok(())
    }

    /// Compute refinement priority (`> RADIUS_LIMIT` triggers refinement) and circumcenter.
    /// Respects both vertex-interpolated sizes (when `extend_from_boundary` is enabled)
    /// and the exact local background size field at the triangle centroid so coarse
    /// triangles straddling fine corner/bridge patches are always caught.
    #[inline]
    fn candidate_priority(
        &self,
        t: u32,
        sf: &SizeField,
        extend_from_boundary: bool,
    ) -> (f64, P, f64) {
        let tri = &self.tris[t as usize];
        let a = self.pts[tri.v[0] as usize];
        let b = self.pts[tri.v[1] as usize];
        let c = self.pts[tri.v[2] as usize];
        let (center, radius, r2) = circumcircle(a, b, c);
        if !radius.is_finite() {
            return (0.0, center, 0.0);
        }
        let centroid = [(a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0];
        let target = if extend_from_boundary {
            let v_avg = (self.size[tri.v[0] as usize]
                + self.size[tri.v[1] as usize]
                + self.size[tri.v[2] as usize])
                / 3.0;
            if sf.is_empty() {
                sf.clamp(v_avg)
            } else {
                sf.clamp(v_avg.min(sf.background_capped(centroid, v_avg)))
            }
        } else {
            sf.clamp(sf.background(centroid))
        };
        let mut priority = radius / target;
        // Also catch poor-angle triangles whose circumradius is large relative to their shortest edge.
        // When `extend_from_boundary` is false (sharp corner refinement next to a coarse far field),
        // also catch high-aspect transition slivers whose circumradius is smaller than `0.45 * target`.
        if priority <= RADIUS_LIMIT {
            let ab2 = (b[0] - a[0]).powi(2) + (b[1] - a[1]).powi(2);
            let bc2 = (c[0] - b[0]).powi(2) + (c[1] - b[1]).powi(2);
            let ca2 = (a[0] - c[0]).powi(2) + (a[1] - c[1]).powi(2);
            let lmin2 = ab2.min(bc2).min(ca2);
            if lmin2 > 0.0 {
                let trigger = if radius > 0.45 * target {
                    r2 > SHAPE_RATIO_LIMIT_SQ * lmin2
                } else if !extend_from_boundary && radius > 0.12 * target {
                    let lmax2 = ab2.max(bc2).max(ca2);
                    let floor = (3.0 * sf.size_min.max(1.0e-6)).powi(2);
                    lmax2 > floor && r2 > 16.0 * lmin2
                } else {
                    false
                };
                if trigger {
                    let shape_score = 0.48 * (r2 / lmin2).sqrt();
                    if shape_score > priority {
                        priority = shape_score;
                    }
                }
            }
        }
        (priority, center, radius)
    }

    #[inline]
    fn size_at_point(&self, home: u32, p: P, sf: &SizeField, extend_from_boundary: bool) -> f64 {
        if extend_from_boundary {
            let tri = &self.tris[home as usize];
            let a = self.pts[tri.v[0] as usize];
            let b = self.pts[tri.v[1] as usize];
            let c = self.pts[tri.v[2] as usize];
            let area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
            let carried = if area.abs() > 1.0e-18 {
                let inv_a = 1.0 / area;
                let wa = (((b[0] - p[0]) * (c[1] - p[1]) - (b[1] - p[1]) * (c[0] - p[0])) * inv_a)
                    .clamp(0.0, 1.0);
                let wb = (((c[0] - p[0]) * (a[1] - p[1]) - (c[1] - p[1]) * (a[0] - p[0])) * inv_a)
                    .clamp(0.0, 1.0);
                let wc = (1.0 - wa - wb).clamp(0.0, 1.0);
                wa * self.size[tri.v[0] as usize]
                    + wb * self.size[tri.v[1] as usize]
                    + wc * self.size[tri.v[2] as usize]
            } else {
                (self.size[tri.v[0] as usize]
                    + self.size[tri.v[1] as usize]
                    + self.size[tri.v[2] as usize])
                    / 3.0
            };
            sf.clamp(carried.min(sf.background_capped(p, carried)))
        } else {
            sf.clamp(sf.background(p))
        }
    }

    #[inline]
    fn try_insert_interior(
        &mut self,
        p: P,
        home: u32,
        size: f64,
        gap: f64,
    ) -> bool {
        let pi = self.pts.len() as u32;
        self.pts.push(p);
        self.size.push(size);
        self.vertex_tri.push(NONE);
        self.rim_tri.push(NONE);
        self.rim_stamp.push(0);
        if self.insert(pi, home, Some(gap)) {
            true
        } else {
            self.pts.pop();
            self.size.pop();
            self.vertex_tri.pop();
            self.rim_tri.pop();
            self.rim_stamp.pop();
            false
        }
    }

    /// Chew/Ruppert-style Delaunay refinement with centroid fallback for
    /// boundary-blocked oversized/skinny triangles.
    pub fn refine(&mut self, sf: &SizeField, extend_from_boundary: bool, max_points: usize) {
        let mut heap = BinaryHeap::with_capacity(self.tris.len());
        for t in 0..self.tris.len() as u32 {
            if self.tris[t as usize].alive {
                let (ratio, center, radius) = self.candidate_priority(t, sf, extend_from_boundary);
                if ratio > RADIUS_LIMIT {
                    heap.push(Candidate {
                        ratio,
                        tri: t,
                        generation: self.generation[t as usize],
                        center,
                        radius,
                    });
                }
            }
        }

        while let Some(candidate) = heap.pop() {
            let t = candidate.tri;
            if !self.tris[t as usize].alive || self.generation[t as usize] != candidate.generation {
                continue;
            }
            if self.pts.len() >= max_points {
                break;
            }
            let center = candidate.center;
            let mut inserted = false;
            if center[0].is_finite() && center[1].is_finite() {
                if let Some(home) = self.locate(center, t, true) {
                    let size = self.size_at_point(home, center, sf, extend_from_boundary);
                    let gap = (0.5 * size).min(0.85 * candidate.radius);
                    inserted = self.try_insert_interior(center, home, size, gap);
                }
            }
            // Fallback for oversized or skinny triangles whose circumcenter falls
            // outside a curved boundary or too close to a boundary rim vertex.
            if !inserted && candidate.ratio > 1.15 * RADIUS_LIMIT {
                let tri = self.tris[t as usize];
                let a = self.pts[tri.v[0] as usize];
                let b = self.pts[tri.v[1] as usize];
                let c = self.pts[tri.v[2] as usize];
                let mid = [(a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0];
                let size = self.size_at_point(t, mid, sf, extend_from_boundary);
                let gap = (0.38 * size).min(0.45 * candidate.radius);
                inserted = self.try_insert_interior(mid, t, size, gap);
            }
            if !inserted {
                continue;
            }
            for k in 0..self.created.len() {
                let u = self.created[k];
                let (ratio, new_center, new_radius) =
                    self.candidate_priority(u, sf, extend_from_boundary);
                if ratio > RADIUS_LIMIT {
                    heap.push(Candidate {
                        ratio,
                        tri: u,
                        generation: self.generation[u as usize],
                        center: new_center,
                        radius: new_radius,
                    });
                }
            }
        }

        // If a thin strip surface (e.g. a narrow airgap sub-band) received ZERO interior
        // vertices from standard circumradius refinement (`pts.len() == boundary + 3`,
        // where the 3 extra slots are the super-triangle helpers) yet contains
        // boundary-spanning right/obtuse diagonals exceeding the equilateral edge limit
        // (`sqrt(3) * RADIUS_LIMIT * target ≈ 1.225 * target`), split those diagonals once
        // at their circumcenter so the strip gets a clean centered midpoint layer instead
        // of single-layer biased diagonal shear. Surfaces that already received interior
        // vertices are left bit-for-bit untouched.
        if extend_from_boundary && self.pts.len() == self.boundary + 3 && self.pts.len() < max_points
        {
            let mut strip_heap = BinaryHeap::new();
            for t in 0..self.tris.len() as u32 {
                if !self.tris[t as usize].alive {
                    continue;
                }
                let tri = self.tris[t as usize];
                let a = self.pts[tri.v[0] as usize];
                let b = self.pts[tri.v[1] as usize];
                let c = self.pts[tri.v[2] as usize];
                let (center, radius, _) = circumcircle(a, b, c);
                if !radius.is_finite() {
                    continue;
                }
                let centroid = [(a[0] + b[0] + c[0]) / 3.0, (a[1] + b[1] + c[1]) / 3.0];
                let v_avg = (self.size[tri.v[0] as usize]
                    + self.size[tri.v[1] as usize]
                    + self.size[tri.v[2] as usize])
                    / 3.0;
                let target = if sf.is_empty() {
                    sf.clamp(v_avg)
                } else {
                    sf.clamp(v_avg.min(sf.background_capped(centroid, v_avg)))
                };
                let mut free_max2: f64 = 0.0;
                if !tri.c[0] {
                    free_max2 = free_max2.max((c[0] - b[0]).powi(2) + (c[1] - b[1]).powi(2));
                }
                if !tri.c[1] {
                    free_max2 = free_max2.max((a[0] - c[0]).powi(2) + (a[1] - c[1]).powi(2));
                }
                if !tri.c[2] {
                    free_max2 = free_max2.max((b[0] - a[0]).powi(2) + (b[1] - a[1]).powi(2));
                }
                let ratio = free_max2.sqrt() / (1.7320508075688772 * target);
                if ratio > RADIUS_LIMIT {
                    strip_heap.push(Candidate {
                        ratio,
                        tri: t,
                        generation: self.generation[t as usize],
                        center,
                        radius,
                    });
                }
            }
            while let Some(candidate) = strip_heap.pop() {
                let t = candidate.tri;
                if !self.tris[t as usize].alive
                    || self.generation[t as usize] != candidate.generation
                {
                    continue;
                }
                if self.pts.len() >= max_points {
                    break;
                }
                let center = candidate.center;
                if center[0].is_finite() && center[1].is_finite() {
                    if let Some(home) = self.locate(center, t, true) {
                        let size = self.size_at_point(home, center, sf, extend_from_boundary);
                        let gap = (0.5 * size).min(0.85 * candidate.radius);
                        let _ = self.try_insert_interior(center, home, size, gap);
                    }
                }
            }
        }
    }

    /// Flip non-Delaunay interior edges starting from `dirty_stack`.
    fn restore_delaunay_dirty(&mut self, dirty_stack: &mut Vec<u32>) {
        while let Some(t) = dirty_stack.pop() {
            if !self.tris[t as usize].alive {
                continue;
            }
            for i in 0..3 {
                let tri = self.tris[t as usize];
                let nb = tri.n[i];
                if nb == NONE || tri.c[i] {
                    continue;
                }
                let j = self.back_index(nb, t);
                let q = self.pts[self.tris[nb as usize].v[j] as usize];
                let a = self.pts[tri.v[0] as usize];
                let b = self.pts[tri.v[1] as usize];
                let c = self.pts[tri.v[2] as usize];
                if incircle(a, b, c, q) > 0.0 {
                    self.flip(t, i);
                    dirty_stack.push(t);
                    dirty_stack.push(nb);
                    break;
                }
            }
        }
    }

    /// Smart quality-guarded Laplacian smoothing with localized Delaunay edge flipping.
    pub fn smooth(&mut self, passes: u32) {
        if passes == 0 {
            return;
        }
        let first_interior = self.boundary + 3;
        if first_interior >= self.pts.len() {
            return;
        }
        let mut ring = std::mem::take(&mut self.ring_buf);
        let mut dirty_stack: Vec<u32> = Vec::with_capacity(self.tris.len() / 2 + 16);
        for _ in 0..passes {
            dirty_stack.clear();
            self.stamp = self.stamp.wrapping_add(1);
            if self.stamp == 0 {
                self.mark.fill(0);
                self.stamp = 1;
            }
            let stamp = self.stamp;

            for v in first_interior..self.pts.len() {
                if self.vertex_tri[v] == NONE {
                    continue;
                }
                self.fill_ring(v as u32, &mut ring);
                if ring.is_empty() {
                    continue;
                }
                let old = self.pts[v];
                let mut cx = 0.0;
                let mut cy = 0.0;
                let mut worst_before = f64::INFINITY;
                for &(t, k) in &ring {
                    let tri = &self.tris[t as usize];
                    let a = self.pts[tri.v[(k + 1) % 3] as usize];
                    let b = self.pts[tri.v[(k + 2) % 3] as usize];
                    cx += a[0];
                    cy += a[1];
                    worst_before = worst_before.min(quality_metric(old, a, b));
                }
                let inv_deg = 1.0 / ring.len() as f64;
                let centre = [cx * inv_deg, cy * inv_deg];
                let mut worst_after = f64::INFINITY;
                for &(t, k) in &ring {
                    let tri = &self.tris[t as usize];
                    let a = self.pts[tri.v[(k + 1) % 3] as usize];
                    let b = self.pts[tri.v[(k + 2) % 3] as usize];
                    worst_after = worst_after.min(quality_metric(centre, a, b));
                }
                if worst_after > worst_before + 1.0e-12 {
                    self.pts[v] = centre;
                    for &(t, _) in &ring {
                        if self.mark[t as usize] != stamp {
                            self.mark[t as usize] = stamp;
                            dirty_stack.push(t);
                        }
                    }
                }
            }
            if !dirty_stack.is_empty() {
                self.restore_delaunay_dirty(&mut dirty_stack);
            }
        }
        self.ring_buf = ring;
    }

    /// Live triangles as counter-clockwise vertex triples.
    pub fn triangles(&self) -> Vec<[u32; 3]> {
        self.tris.iter().filter(|t| t.alive).map(|t| t.v).collect()
    }
}
