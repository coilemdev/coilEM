//! Fast 1D curve geometry, exact trig-free distance queries, and adaptive curve meshing.

use crate::model::Options;
use crate::predicates::P;
use crate::size::SizeField;
use std::f64::consts::PI;

#[derive(Clone, Copy, Debug)]
pub enum CurveGeom {
    Line {
        a: P,
        b: P,
        dx: f64,
        dy: f64,
        inv_len2: f64,
        len: f64,
    },
    /// Circular arc taking the short way round (`|sweep| <= PI`).
    /// Radius interpolates linearly from `r0` to `r1` so endpoints are exact.
    /// Precomputes `mid_dir` and `cos_half_sweep` so angular sector tests use
    /// a single dot product — zero `atan2` calls in distance queries.
    Arc {
        c: P,
        r0: f64,
        r1: f64,
        a0: f64,
        sweep: f64,
        p0: P,
        p1: P,
        mid_dir: P,
        cos_half_sweep: f64,
        len: f64,
    },
}

#[inline(always)]
pub fn dist_sq(p: P, q: P) -> f64 {
    let dx = p[0] - q[0];
    let dy = p[1] - q[1];
    dx * dx + dy * dy
}

#[inline(always)]
fn dist(p: P, q: P) -> f64 {
    dist_sq(p, q).sqrt()
}

impl CurveGeom {
    pub fn line(a: P, b: P) -> CurveGeom {
        let dx = b[0] - a[0];
        let dy = b[1] - a[1];
        let len2 = dx * dx + dy * dy;
        let inv_len2 = if len2 > 0.0 { 1.0 / len2 } else { 0.0 };
        CurveGeom::Line {
            a,
            b,
            dx,
            dy,
            inv_len2,
            len: len2.sqrt(),
        }
    }

    pub fn arc(start: P, center: P, end: P) -> CurveGeom {
        let a0 = (start[1] - center[1]).atan2(start[0] - center[0]);
        let a1 = (end[1] - center[1]).atan2(end[0] - center[0]);
        let mut sweep = a1 - a0;
        while sweep > PI {
            sweep -= 2.0 * PI;
        }
        while sweep <= -PI {
            sweep += 2.0 * PI;
        }
        let r0 = dist(start, center);
        let r1 = dist(end, center);
        let mid_ang = a0 + 0.5 * sweep;
        let mid_dir = [mid_ang.cos(), mid_ang.sin()];
        let cos_half_sweep = (0.5 * sweep.abs()).cos();
        let len = 0.5 * (r0 + r1) * sweep.abs();
        CurveGeom::Arc {
            c: center,
            r0,
            r1,
            a0,
            sweep,
            p0: start,
            p1: end,
            mid_dir,
            cos_half_sweep,
            len,
        }
    }

    #[inline]
    pub fn eval(&self, t: f64) -> P {
        match *self {
            CurveGeom::Line { a, dx, dy, .. } => [a[0] + dx * t, a[1] + dy * t],
            CurveGeom::Arc {
                c,
                r0,
                r1,
                a0,
                sweep,
                ..
            } => {
                let r = r0 + (r1 - r0) * t;
                let ang = a0 + sweep * t;
                let (s, cs) = ang.sin_cos();
                [c[0] + r * cs, c[1] + r * s]
            }
        }
    }

    #[inline(always)]
    pub fn length(&self) -> f64 {
        match *self {
            CurveGeom::Line { len, .. } | CurveGeom::Arc { len, .. } => len,
        }
    }

    /// Fraction of a full circle this curve covers; zero for a line.
    #[inline(always)]
    pub fn turn_fraction(&self) -> f64 {
        match *self {
            CurveGeom::Line { .. } => 0.0,
            CurveGeom::Arc { sweep, .. } => sweep.abs() / (2.0 * PI),
        }
    }

    /// Squared Euclidean distance from `p` to this curve, with early-out upper bound `best_d2`.
    #[inline]
    pub fn distance_sq_bounded(&self, p: P, best_d2: f64) -> f64 {
        match *self {
            CurveGeom::Line {
                a,
                dx,
                dy,
                inv_len2,
                ..
            } => {
                if inv_len2 == 0.0 {
                    return dist_sq(p, a);
                }
                let t = (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) * inv_len2).clamp(0.0, 1.0);
                let px = a[0] + t * dx - p[0];
                let py = a[1] + t * dy - p[1];
                px * px + py * py
            }
            CurveGeom::Arc {
                c,
                r0,
                r1,
                p0,
                p1,
                mid_dir,
                cos_half_sweep,
                ..
            } => {
                let vx = p[0] - c[0];
                let vy = p[1] - c[1];
                let r2 = vx * vx + vy * vy;
                let r_avg = 0.5 * (r0 + r1);
                // Fast radial rejection before computing dot product:
                let r = r2.sqrt();
                let dr = (r - r_avg).abs();
                if dr * dr >= best_d2 && (r0 - r1).abs() <= 1.0e-6 {
                    return dr * dr;
                }
                if r > 1.0e-15 {
                    let dot = (vx * mid_dir[0] + vy * mid_dir[1]) / r;
                    if dot >= cos_half_sweep - 1.0e-15 {
                        return dr * dr;
                    }
                }
                dist_sq(p, p0).min(dist_sq(p, p1))
            }
        }
    }

    #[inline]
    pub fn distance(&self, p: P) -> f64 {
        self.distance_sq_bounded(p, f64::INFINITY).sqrt()
    }

    /// Tight axis-aligned bounding box: `[xmin, ymin, xmax, ymax]`.
    pub fn bbox(&self) -> [f64; 4] {
        match *self {
            CurveGeom::Line { a, b, .. } => [
                a[0].min(b[0]),
                a[1].min(b[1]),
                a[0].max(b[0]),
                a[1].max(b[1]),
            ],
            CurveGeom::Arc {
                c,
                r0,
                r1,
                p0,
                p1,
                mid_dir,
                cos_half_sweep,
                ..
            } => {
                let r = r0.max(r1);
                let mut xmin = p0[0].min(p1[0]);
                let mut ymin = p0[1].min(p1[1]);
                let mut xmax = p0[0].max(p1[0]);
                let mut ymax = p0[1].max(p1[1]);
                // Check the four cardinal directions; if inside the arc sector, extend bbox.
                if mid_dir[0] >= cos_half_sweep - 1.0e-15 {
                    xmax = xmax.max(c[0] + r);
                }
                if -mid_dir[0] >= cos_half_sweep - 1.0e-15 {
                    xmin = xmin.min(c[0] - r);
                }
                if mid_dir[1] >= cos_half_sweep - 1.0e-15 {
                    ymax = ymax.max(c[1] + r);
                }
                if -mid_dir[1] >= cos_half_sweep - 1.0e-15 {
                    ymin = ymin.min(c[1] - r);
                }
                [xmin, ymin, xmax, ymax]
            }
        }
    }
}

/// Nodes placed along one curve.
pub struct CurveMesh {
    /// Interior nodes, start to end. Endpoints are geometry points.
    pub interior: Vec<P>,
    /// Target size at every node including both ends.
    pub sizes: Vec<f64>,
}

fn integrate<F: Fn(f64) -> f64>(
    f: &F,
    t0: f64,
    f0: f64,
    t1: f64,
    f1: f64,
    depth: u32,
    out: &mut Vec<(f64, f64)>,
) {
    let tm = 0.5 * (t0 + t1);
    let fm = f(tm);
    let trap = 0.5 * (f0 + f1) * (t1 - t0);
    let simpson = (f0 + 4.0 * fm + f1) / 6.0 * (t1 - t0);
    if depth < 12 && (simpson - trap).abs() > 1.0e-3 {
        integrate(f, t0, f0, tm, fm, depth + 1, out);
        integrate(f, tm, fm, t1, f1, depth + 1, out);
    } else {
        out.push((tm, fm));
        out.push((t1, f1));
    }
}

/// How densely one curve wants to be meshed: `1 / size(t)`, integrated.
pub struct CurveDensity {
    /// `(t, length / size)` along the curve.
    samples: Vec<(f64, f64)>,
    /// Integral of the density up to each sample.
    cumulative: Vec<f64>,
    /// Segments the curve gets when it is meshed on its own.
    pub segments: usize,
}

/// Integrate `1 / size(t)` along the curve, so that equal steps of the
/// integral are one local target size long.
pub fn curve_density(
    geom: &CurveGeom,
    lc0: f64,
    lc1: f64,
    sf: &SizeField,
    opts: &Options,
) -> Result<CurveDensity, String> {
    let length = geom.length();
    if !length.is_finite() || length <= 0.0 {
        return Err("curve has zero length".to_string());
    }
    let size_at = |t: f64| -> f64 {
        let from_points = if opts.size_from_points {
            lc0 + (lc1 - lc0) * t
        } else {
            f64::INFINITY
        };
        let p = geom.eval(t);
        let bg = sf.background_capped(p, from_points);
        sf.clamp(from_points.min(bg))
    };
    let density = |t: f64| length / size_at(t);

    // Choose initial piece count proportional to expected segment count so short
    // curves don't waste dozens of background field queries.
    let s0 = size_at(0.0);
    let s1 = size_at(1.0);
    let est_segs = length / s0.min(s1).max(1.0e-9);
    let pieces = (est_segs.ceil() as usize).clamp(4, 32);

    let mut samples: Vec<(f64, f64)> = Vec::with_capacity(4 * pieces);
    samples.push((0.0, length / s0));
    let inv_pieces = 1.0 / pieces as f64;
    for k in 0..pieces {
        let t0 = k as f64 * inv_pieces;
        let t1 = if k + 1 == pieces {
            1.0
        } else {
            (k + 1) as f64 * inv_pieces
        };
        let f0 = samples.last().unwrap().1;
        let f1 = if k + 1 == pieces {
            length / s1
        } else {
            density(t1)
        };
        integrate(&density, t0, f0, t1, f1, 0, &mut samples);
    }

    // Enforce max size growth rate along the curve (matching smooth 1D gradation).
    let max_growth = opts.max_growth.max(0.0);
    for i in 1..samples.len() {
        let reach =
            length / samples[i - 1].1 + max_growth * (samples[i].0 - samples[i - 1].0) * length;
        samples[i].1 = samples[i].1.max(length / reach);
    }
    for i in (0..samples.len() - 1).rev() {
        let reach =
            length / samples[i + 1].1 + max_growth * (samples[i + 1].0 - samples[i].0) * length;
        samples[i].1 = samples[i].1.max(length / reach);
    }

    let mut cumulative = Vec::with_capacity(samples.len());
    cumulative.push(0.0);
    for w in samples.windows(2) {
        let last = *cumulative.last().unwrap();
        cumulative.push(last + 0.5 * (w[0].1 + w[1].1) * (w[1].0 - w[0].0));
    }
    let total = *cumulative.last().unwrap();

    let mut segments = (total + 0.99).floor().max(1.0) as usize;
    let frac = geom.turn_fraction();
    if frac > 0.0 {
        let circle_min = (opts.min_circle_nodes as f64 * frac - 1.0e-9)
            .ceil()
            .max(0.0) as usize;
        segments = segments.max(2).max(circle_min);
    }

    Ok(CurveDensity {
        samples,
        cumulative,
        segments,
    })
}

impl CurveDensity {
    /// The whole integral: the curve's length in target sizes.
    pub fn total(&self) -> f64 {
        *self.cumulative.last().unwrap()
    }

    /// Point and target size where the integral reaches `target`. `seg` is the
    /// sample to search from; pass it back in for the next, larger target.
    fn at(&self, geom: &CurveGeom, target: f64, seg: &mut usize) -> (P, f64) {
        while *seg + 2 < self.cumulative.len() && self.cumulative[*seg + 1] < target {
            *seg += 1;
        }
        let (ta, fa) = self.samples[*seg];
        let (tb, fb) = self.samples[*seg + 1];
        let dt = tb - ta;
        let need = (target - self.cumulative[*seg]) / dt;
        let s = if (fb - fa).abs() <= 1.0e-12 * fa.abs().max(fb.abs()) {
            need / fa
        } else {
            (-fa + (fa * fa + 2.0 * (fb - fa) * need).max(0.0).sqrt()) / (fb - fa)
        };
        let s = s.clamp(0.0, 1.0);
        (geom.eval(ta + dt * s), geom.length() / (fa + (fb - fa) * s))
    }

    /// Nodes of the curve meshed on its own, in equal-density segments.
    pub fn place(&self, geom: &CurveGeom) -> CurveMesh {
        let length = geom.length();
        let total = self.total();
        let segments = self.segments;
        let mut interior = Vec::with_capacity(segments.saturating_sub(1));
        let mut sizes = Vec::with_capacity(segments + 1);
        sizes.push(length / self.samples[0].1);
        let mut seg = 0usize;
        let inv_segments = 1.0 / segments as f64;
        for k in 1..segments {
            let (point, size) = self.at(geom, total * (k as f64 * inv_segments), &mut seg);
            interior.push(point);
            sizes.push(size);
        }
        sizes.push(length / self.samples.last().unwrap().1);
        CurveMesh { interior, sizes }
    }
}

/// Smallest count from `least` up that shares no factor with any of `repeats`.
fn coprime_count(least: usize, repeats: &[u32]) -> usize {
    fn gcd(a: usize, b: usize) -> usize {
        if b == 0 {
            a
        } else {
            gcd(b, a % b)
        }
    }
    let mut count = least;
    while repeats.iter().any(|&r| r > 1 && gcd(count, r as usize) > 1) {
        count += 1;
    }
    count
}

/// One arc of a full circle, in the order the circle is walked.
pub struct RingArc<'a> {
    pub geom: &'a CurveGeom,
    pub density: &'a CurveDensity,
    /// The walk runs from the arc's end to its start.
    pub backwards: bool,
}

/// Mesh a full circle as one ring instead of arc by arc.
///
/// A circle drawn as four arcs always gets a multiple of four nodes, and often
/// a count every pole or slot divides. Each pole then meets the ring at the same
/// offset and makes the same discretization error, and the errors add up in the
/// cogging torque instead of cancelling. A count that shares no factor with
/// `repeats` (the pole and slot counts) gives every pole and slot its own offset.
///
/// Returns, for each arc, its nodes and target sizes from its own start to its
/// own end, both ends included. The ends move along the circle to the ring's
/// nearest nodes, except where the walk begins. An arc whose ends move to the
/// same node comes back with that one node and no segment.
pub fn mesh_ring(arcs: &[RingArc], repeats: &[u32]) -> Vec<Vec<(P, f64)>> {
    let count = coprime_count(arcs.iter().map(|a| a.density.segments).sum(), repeats);
    let mut offsets = vec![0.0];
    for a in arcs {
        offsets.push(offsets.last().unwrap() + a.density.total());
    }
    let total = *offsets.last().unwrap();

    let mut ring = Vec::with_capacity(count + 1);
    let mut arc = 0usize;
    for k in 0..count {
        let target = total * (k as f64 / count as f64);
        while arc + 1 < arcs.len() && offsets[arc + 1] <= target {
            arc += 1;
        }
        let a = &arcs[arc];
        let along = target - offsets[arc];
        let own = if a.backwards {
            a.density.total() - along
        } else {
            along
        };
        ring.push(a.density.at(a.geom, own, &mut 0));
    }
    ring.push(ring[0]);

    let cut = |i: usize| (count as f64 * offsets[i] / total).round() as usize;
    arcs.iter()
        .enumerate()
        .map(|(i, a)| {
            let mut nodes = ring[cut(i)..=cut(i + 1)].to_vec();
            if a.backwards {
                nodes.reverse();
            }
            nodes
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn arc_distance_trig_free_matches_exact() {
        let arc = CurveGeom::arc([1.0, 0.0], [0.0, 0.0], [0.0, 1.0]);
        assert!((arc.length() - PI / 2.0).abs() < 1e-12);
        let mid = arc.eval(0.5);
        assert!((mid[0] - mid[1]).abs() < 1e-12 && mid[0] > 0.7);
        assert!((arc.distance([2.0, 2.0]) - (8.0f64.sqrt() - 1.0)).abs() < 1e-12);
        assert!((arc.distance([0.0, -1.0]) - 2.0f64.sqrt()).abs() < 1e-12);
        assert!((arc.distance([0.0, 0.0]) - 1.0).abs() < 1e-12);

        let back = CurveGeom::arc([0.0, 1.0], [0.0, 0.0], [1.0, 0.0]);
        assert!((back.eval(0.25)[1] - (3.0 * PI / 8.0).sin()).abs() < 1e-12);
        assert!(back.distance([0.5, 0.5]) < 0.3);

        // Semicircle (nearly PI sweep)
        let semi = CurveGeom::arc([10.0, 0.0], [0.0, 0.0], [-10.0, 0.001]);
        assert!((semi.distance([0.0, 12.0]) - 2.0).abs() < 1e-3);
        assert!((semi.distance([0.0, -5.0]) - (10.0f64.hypot(5.0))).abs() < 1e-2);
    }

    #[test]
    fn uniform_and_graded_line_meshing() {
        let line = CurveGeom::line([0.0, 0.0], [10.0, 0.0]);
        let sf = SizeField::empty(&Options::default());
        let mesh = curve_density(&line, 1.0, 1.0, &sf, &Options::default()).unwrap().place(&line);
        assert_eq!(mesh.interior.len(), 9);
        for (k, p) in mesh.interior.iter().enumerate() {
            assert!((p[0] - (k + 1) as f64).abs() < 1e-9);
        }

        let graded = curve_density(&line, 0.1, 1.0, &sf, &Options::default()).unwrap().place(&line);
        let first = graded.interior[0][0];
        let last = 10.0 - graded.interior.last().unwrap()[0];
        assert!(first < 0.2 && last > 0.7, "{first} {last}");
    }

    #[test]
    fn ring_count_shares_no_factor_with_the_repeats() {
        assert_eq!(coprime_count(532, &[14, 12]), 533);
        assert_eq!(coprime_count(504, &[16, 24]), 505);
        assert_eq!(coprime_count(45, &[2, 3, 5]), 47);
        assert_eq!(coprime_count(12, &[1, 0]), 12);
        assert_eq!(coprime_count(12, &[]), 12);
    }

    #[test]
    fn ring_is_evenly_spaced_across_its_arcs_whichever_way_they_run() {
        let at = |deg: f64| [10.0 * deg.to_radians().cos(), 10.0 * deg.to_radians().sin()];
        let sf = SizeField::empty(&Options::default());
        // The third arc is drawn against the walk.
        let ends = [(0.0, 90.0), (90.0, 180.0), (270.0, 180.0), (270.0, 360.0)];
        let geoms: Vec<CurveGeom> =
            ends.iter().map(|&(a, b)| CurveGeom::arc(at(a), [0.0, 0.0], at(b))).collect();
        let densities: Vec<CurveDensity> = geoms
            .iter()
            .map(|g| curve_density(g, 1.0, 1.0, &sf, &Options::default()).unwrap())
            .collect();
        let arcs: Vec<RingArc> = (0..4)
            .map(|i| RingArc { geom: &geoms[i], density: &densities[i], backwards: i == 2 })
            .collect();
        let mut nodes = mesh_ring(&arcs, &[8, 12]);
        nodes[2].reverse();

        let count: usize = nodes.iter().map(|n| n.len() - 1).sum();
        assert_eq!(count, 65, "four arcs of 16 segments, then up to a count coprime with 8 and 12");
        let step = 2.0 * PI / count as f64;
        let mut k = 0;
        for (i, arc) in nodes.iter().enumerate() {
            assert_eq!(arc[0].0, nodes[(i + 3) % 4].last().unwrap().0, "arcs share their end nodes");
            for (p, size) in &arc[..arc.len() - 1] {
                let want = [10.0 * (step * k as f64).cos(), 10.0 * (step * k as f64).sin()];
                assert!(dist(*p, want) < 1.0e-9, "node {k}: {p:?} {want:?}");
                assert!((size - 1.0).abs() < 1.0e-9);
                k += 1;
            }
        }
    }

    #[test]
    fn ring_keeps_its_fine_spacing_where_the_size_is_small() {
        let at = |deg: f64| [10.0 * deg.to_radians().cos(), 10.0 * deg.to_radians().sin()];
        let sf = SizeField::empty(&Options::default());
        let geoms: Vec<CurveGeom> = (0..4)
            .map(|i| CurveGeom::arc(at(90.0 * i as f64), [0.0, 0.0], at(90.0 * (i + 1) as f64)))
            .collect();
        // Fine at 0 degrees, coarse at 180.
        let lc = [0.1, 0.55, 1.0, 0.55, 0.1];
        let densities: Vec<CurveDensity> = geoms
            .iter()
            .enumerate()
            .map(|(i, g)| curve_density(g, lc[i], lc[i + 1], &sf, &Options::default()).unwrap())
            .collect();
        let arcs: Vec<RingArc> = geoms
            .iter()
            .zip(&densities)
            .map(|(geom, density)| RingArc { geom, density, backwards: false })
            .collect();
        let nodes = mesh_ring(&arcs, &[14, 12]);
        for arc in &nodes {
            for w in arc.windows(2) {
                let (step, size) = (dist(w[0].0, w[1].0), 0.5 * (w[0].1 + w[1].1));
                assert!(step < 1.15 * size && step > 0.7 * size, "step {step} at size {size}");
            }
        }
        assert!(dist(nodes[0][0].0, nodes[0][1].0) < 0.13);
        assert!(dist(nodes[2][0].0, nodes[2][1].0) > 0.8);
    }
}
