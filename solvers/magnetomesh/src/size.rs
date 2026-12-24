//! High-speed background mesh size field: minimum of distance-threshold fields
//! indexed by a flat CSR uniform grid with squared-distance pruning and early-out.

use crate::curve::{dist_sq, CurveGeom};
use crate::model::Options;
use crate::predicates::P;

#[inline(always)]
fn point_to_aabb_dist_sq(p: P, b: [f64; 4]) -> f64 {
    let dx = if p[0] < b[0] {
        b[0] - p[0]
    } else if p[0] > b[2] {
        p[0] - b[2]
    } else {
        0.0
    };
    let dy = if p[1] < b[1] {
        b[1] - p[1]
    } else if p[1] > b[3] {
        p[1] - b[3]
    } else {
        0.0
    };
    dx * dx + dy * dy
}

/// Exact lower bound on squared distance from a curve to an AABB `[x0, y0, x1, y1]`.
fn curve_to_aabb_dist_sq_lower_bound(c: &CurveGeom, cell: [f64; 4]) -> f64 {
    // Quick check: if curve bbox overlaps cell, lower bound is 0.
    let cb = c.bbox();
    let dx = if cb[2] < cell[0] {
        cell[0] - cb[2]
    } else if cb[0] > cell[2] {
        cb[0] - cell[2]
    } else {
        0.0
    };
    let dy = if cb[3] < cell[1] {
        cell[1] - cb[3]
    } else if cb[1] > cell[3] {
        cb[1] - cell[3]
    } else {
        0.0
    };
    let box_d2 = dx * dx + dy * dy;
    if box_d2 == 0.0 {
        // Refine for arcs: check cell corners/center distance to arc radius band.
        if let CurveGeom::Arc {
            c: center, r0, r1, ..
        } = *c
        {
            let r_min = r0.min(r1);
            let r_max = r0.max(r1);
            // Furthest point in cell from center:
            let fx = (cell[0] - center[0]).abs().max((cell[2] - center[0]).abs());
            let fy = (cell[1] - center[1]).abs().max((cell[3] - center[1]).abs());
            let max_r = fx.hypot(fy);
            if max_r < r_min {
                let d = r_min - max_r;
                return d * d;
            }
            // Closest point in cell to center:
            let min_r = point_to_aabb_dist_sq(center, cell).sqrt();
            if min_r > r_max {
                let d = min_r - r_max;
                return d * d;
            }
        }
    }
    box_d2
}

pub struct Threshold {
    pub size_min: f64,
    size_max: f64,
    dist_min: f64,
    dist_min_sq: f64,
    dist_max: f64,
    inv_dist_span: f64,
    size_span: f64,
    points: Vec<P>,
    curves: Vec<CurveGeom>,
    origin: [f64; 2],
    inv_cell: f64,
    nx: usize,
    ny: usize,
    // Flat CSR arrays for zero pointer-chasing in the inner query loop.
    pt_offsets: Vec<u32>,
    pt_indices: Vec<u32>,
    cv_offsets: Vec<u32>,
    cv_indices: Vec<u32>,
}

impl Threshold {
    pub fn new(
        points: Vec<P>,
        curves: Vec<CurveGeom>,
        size_min: f64,
        size_max: f64,
        dist_min: f64,
        dist_max: f64,
    ) -> Threshold {
        let reach = dist_max.max(dist_min).max(0.0);
        let reach_sq = reach * reach;
        let dist_span = (dist_max - dist_min).max(0.0);
        let inv_dist_span = if dist_span > 0.0 {
            1.0 / dist_span
        } else {
            0.0
        };
        let mut field = Threshold {
            size_min,
            size_max,
            dist_min,
            dist_min_sq: dist_min.max(0.0) * dist_min.max(0.0),
            dist_max,
            inv_dist_span,
            size_span: size_max - size_min,
            points,
            curves,
            origin: [0.0, 0.0],
            inv_cell: 0.0,
            nx: 0,
            ny: 0,
            pt_offsets: Vec::new(),
            pt_indices: Vec::new(),
            cv_offsets: Vec::new(),
            cv_indices: Vec::new(),
        };
        if field.points.is_empty() && field.curves.is_empty() {
            return field;
        }

        let mut bb = [
            f64::INFINITY,
            f64::INFINITY,
            f64::NEG_INFINITY,
            f64::NEG_INFINITY,
        ];
        for p in &field.points {
            bb[0] = bb[0].min(p[0] - reach);
            bb[1] = bb[1].min(p[1] - reach);
            bb[2] = bb[2].max(p[0] + reach);
            bb[3] = bb[3].max(p[1] + reach);
        }
        let curve_boxes: Vec<[f64; 4]> = field
            .curves
            .iter()
            .map(|c| {
                let b = c.bbox();
                let exp = [b[0] - reach, b[1] - reach, b[2] + reach, b[3] + reach];
                bb[0] = bb[0].min(exp[0]);
                bb[1] = bb[1].min(exp[1]);
                bb[2] = bb[2].max(exp[2]);
                bb[3] = bb[3].max(exp[3]);
                exp
            })
            .collect();

        let dx_tot = (bb[2] - bb[0]).max(1.0e-12);
        let dy_tot = (bb[3] - bb[1]).max(1.0e-12);
        let extent = dx_tot.max(dy_tot);
        // Fine enough to isolate features tightly while keeping grid memory compact (< 256x256).
        let cell = (reach * 0.5).max(extent / 160.0).max(1.0e-9);
        let nx = ((dx_tot / cell).floor() as usize + 1).clamp(1, 256);
        let ny = ((dy_tot / cell).floor() as usize + 1).clamp(1, 256);
        let cell = (dx_tot / nx as f64).max(dy_tot / ny as f64).max(cell);
        let nx = ((dx_tot / cell).floor() as usize + 1).max(1);
        let ny = ((dy_tot / cell).floor() as usize + 1).max(1);
        let n_cells = nx * ny;
        field.origin = [bb[0], bb[1]];
        field.inv_cell = 1.0 / cell;
        field.nx = nx;
        field.ny = ny;

        // Build per-cell point lists with exact point-to-cell-AABB pruning.
        let mut pt_lists: Vec<Vec<u32>> = vec![Vec::new(); n_cells];
        for (idx, &p) in field.points.iter().enumerate() {
            let i0 = (((p[0] - reach - bb[0]) * field.inv_cell).floor().max(0.0) as usize)
                .min(nx - 1);
            let i1 = (((p[0] + reach - bb[0]) * field.inv_cell).floor().max(0.0) as usize)
                .min(nx - 1);
            let j0 = (((p[1] - reach - bb[1]) * field.inv_cell).floor().max(0.0) as usize)
                .min(ny - 1);
            let j1 = (((p[1] + reach - bb[1]) * field.inv_cell).floor().max(0.0) as usize)
                .min(ny - 1);
            for j in j0..=j1 {
                let y0 = bb[1] + j as f64 * cell;
                let y1 = y0 + cell;
                let row = j * nx;
                for i in i0..=i1 {
                    let x0 = bb[0] + i as f64 * cell;
                    if point_to_aabb_dist_sq(p, [x0, y0, x0 + cell, y1]) <= reach_sq + 1.0e-12 {
                        pt_lists[row + i].push(idx as u32);
                    }
                }
            }
        }
        // Build per-cell curve lists with arc radial-band & bbox pruning.
        let mut cv_lists: Vec<Vec<u32>> = vec![Vec::new(); n_cells];
        for (idx, b) in curve_boxes.iter().enumerate() {
            let c = &field.curves[idx];
            let i0 = (((b[0] - bb[0]) * field.inv_cell).floor().max(0.0) as usize).min(nx - 1);
            let i1 = (((b[2] - bb[0]) * field.inv_cell).floor().max(0.0) as usize).min(nx - 1);
            let j0 = (((b[1] - bb[1]) * field.inv_cell).floor().max(0.0) as usize).min(ny - 1);
            let j1 = (((b[3] - bb[1]) * field.inv_cell).floor().max(0.0) as usize).min(ny - 1);
            for j in j0..=j1 {
                let y0 = bb[1] + j as f64 * cell;
                let y1 = y0 + cell;
                let row = j * nx;
                for i in i0..=i1 {
                    let x0 = bb[0] + i as f64 * cell;
                    if curve_to_aabb_dist_sq_lower_bound(c, [x0, y0, x0 + cell, y1])
                        <= reach_sq + 1.0e-12
                    {
                        cv_lists[row + i].push(idx as u32);
                    }
                }
            }
        }

        // Flatten into CSR arrays.
        field.pt_offsets = Vec::with_capacity(n_cells + 1);
        let pt_total: usize = pt_lists.iter().map(Vec::len).sum();
        field.pt_indices = Vec::with_capacity(pt_total);
        field.pt_offsets.push(0);
        for list in pt_lists {
            field.pt_indices.extend_from_slice(&list);
            field.pt_offsets.push(field.pt_indices.len() as u32);
        }

        field.cv_offsets = Vec::with_capacity(n_cells + 1);
        let cv_total: usize = cv_lists.iter().map(Vec::len).sum();
        field.cv_indices = Vec::with_capacity(cv_total);
        field.cv_offsets.push(0);
        for list in cv_lists {
            field.cv_indices.extend_from_slice(&list);
            field.cv_offsets.push(field.cv_indices.len() as u32);
        }

        field
    }

    #[inline]
    pub fn value(&self, p: P) -> f64 {
        self.value_capped(p, self.size_max)
    }

    /// Evaluate field at `p`, returning `min(field(p), current_best)` with early-out.
    #[inline]
    pub fn value_capped(&self, p: P, current_best: f64) -> f64 {
        if self.size_min >= current_best {
            return current_best;
        }
        if self.nx == 0 {
            return self.size_max.min(current_best);
        }
        let fx = (p[0] - self.origin[0]) * self.inv_cell;
        let fy = (p[1] - self.origin[1]) * self.inv_cell;
        if fx < 0.0 || fy < 0.0 || fx >= self.nx as f64 || fy >= self.ny as f64 {
            return self.size_max.min(current_best);
        }
        let cell_idx = (fy as usize) * self.nx + (fx as usize);

        // Compute the distance cutoff beyond which this field cannot beat `current_best`.
        let cutoff_d = if current_best >= self.size_max || self.size_span <= 0.0 {
            self.dist_max
        } else {
            self.dist_min
                + (self.dist_max - self.dist_min) * (current_best - self.size_min) / self.size_span
        };
        let cutoff_d2 = cutoff_d * cutoff_d;
        let mut best_d2 = cutoff_d2;

        let p_start = self.pt_offsets[cell_idx] as usize;
        let p_end = self.pt_offsets[cell_idx + 1] as usize;
        for &idx in &self.pt_indices[p_start..p_end] {
            let d2 = dist_sq(p, self.points[idx as usize]);
            if d2 < best_d2 {
                if d2 <= self.dist_min_sq {
                    return self.size_min;
                }
                best_d2 = d2;
            }
        }

        let c_start = self.cv_offsets[cell_idx] as usize;
        let c_end = self.cv_offsets[cell_idx + 1] as usize;
        for &idx in &self.cv_indices[c_start..c_end] {
            let d2 = self.curves[idx as usize].distance_sq_bounded(p, best_d2);
            if d2 < best_d2 {
                if d2 <= self.dist_min_sq {
                    return self.size_min;
                }
                best_d2 = d2;
            }
        }

        if best_d2 >= cutoff_d2 {
            return self.size_max.min(current_best);
        }
        let d = best_d2.sqrt();
        if d <= self.dist_min {
            self.size_min
        } else if d >= self.dist_max || self.inv_dist_span == 0.0 {
            self.size_max.min(current_best)
        } else {
            self.size_min + self.size_span * (d - self.dist_min) * self.inv_dist_span
        }
    }
}

pub struct SizeField {
    thresholds: Vec<Threshold>,
    pub size_min: f64,
    pub size_max: f64,
}

impl SizeField {
    pub fn new(mut thresholds: Vec<Threshold>, opts: &Options) -> SizeField {
        // Sort by smallest `size_min` first so queries tighten `current_best` immediately.
        thresholds.sort_by(|a, b| a.size_min.total_cmp(&b.size_min));
        SizeField {
            thresholds,
            size_min: opts.size_min,
            size_max: opts.size_max,
        }
    }

    pub fn empty(opts: &Options) -> SizeField {
        SizeField::new(Vec::new(), opts)
    }

    #[inline(always)]
    pub fn is_empty(&self) -> bool {
        self.thresholds.is_empty()
    }

    /// Smallest field value at `p`; `f64::INFINITY` when there are no fields.
    #[inline]
    pub fn background(&self, p: P) -> f64 {
        self.background_capped(p, f64::INFINITY)
    }

    /// Evaluate `min(cap, background(p))` with early-out across sorted fields.
    #[inline]
    pub fn background_capped(&self, p: P, cap: f64) -> f64 {
        let mut best = cap;
        for field in &self.thresholds {
            if field.size_min >= best {
                break;
            }
            best = field.value_capped(p, best);
        }
        best
    }

    #[inline(always)]
    pub fn clamp(&self, size: f64) -> f64 {
        size.max(self.size_min).min(self.size_max)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn threshold_ramps_and_early_outs_match_exact() {
        let field = Threshold::new(vec![[0.0, 0.0]], vec![], 0.1, 1.0, 1.0, 3.0);
        assert_eq!(field.value([0.5, 0.0]), 0.1);
        assert!((field.value([2.0, 0.0]) - 0.55).abs() < 1e-12);
        assert_eq!(field.value([0.0, 5.0]), 1.0);
        assert_eq!(field.value([100.0, 100.0]), 1.0);
        assert!((field.value_capped([2.0, 0.0], 0.4) - 0.4).abs() < 1e-12);
        assert!((field.value_capped([2.0, 0.0], 0.8) - 0.55).abs() < 1e-12);
    }

    #[test]
    fn grid_lookup_matches_brute_force() {
        let pts: Vec<P> = (0..40)
            .map(|k| [(k as f64 * 0.7).cos() * 10.0, (k as f64 * 1.3).sin() * 10.0])
            .collect();
        let arc = CurveGeom::arc([5.0, 0.0], [0.0, 0.0], [0.0, 5.0]);
        let line = CurveGeom::line([-4.0, -4.0], [4.0, -2.0]);
        let field = Threshold::new(pts.clone(), vec![arc, line], 0.1, 1.0, 0.2, 1.5);
        for k in 0..3000 {
            let p = [
                (k as f64 * 0.37).sin() * 13.0,
                (k as f64 * 0.91).cos() * 13.0,
            ];
            let mut d = arc.distance(p).min(line.distance(p));
            for q in &pts {
                d = d.min((p[0] - q[0]).hypot(p[1] - q[1]));
            }
            let expect = if d <= 0.2 {
                0.1
            } else if d >= 1.5 {
                1.0
            } else {
                0.1 + 0.9 * (d - 0.2) / 1.3
            };
            assert!(
                (field.value(p) - expect).abs() < 1e-11,
                "p={p:?} got={} expect={expect}",
                field.value(p)
            );
        }
    }
}
