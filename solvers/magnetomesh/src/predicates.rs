//! Exact adaptive-precision 2D geometric predicates (orientation and in-circle).
//!
//! Each predicate first evaluates the determinant in IEEE-754 double precision
//! and returns immediately when its magnitude exceeds Shewchuk's proven rounding
//! bound ("A" error bounds). When points are nearly collinear or cocircular
//! (which happens constantly on motor airgap and bore circles), it falls back
//! to exact Shewchuk floating-point expansion arithmetic stored entirely on
//! the stack — zero heap allocations.

pub type P = [f64; 2];

#[inline(always)]
fn two_sum(a: f64, b: f64) -> (f64, f64) {
    let x = a + b;
    let bv = x - a;
    let av = x - bv;
    (x, (a - av) + (b - bv))
}

#[inline(always)]
fn fast_two_sum(a: f64, b: f64) -> (f64, f64) {
    let x = a + b;
    (x, b - (x - a))
}

#[inline(always)]
fn two_prod(a: f64, b: f64) -> (f64, f64) {
    let x = a * b;
    (x, a.mul_add(b, -x))
}

#[inline(always)]
fn two_diff(a: f64, b: f64) -> (f64, f64) {
    let x = a - b;
    let bv = a - x;
    let av = x + bv;
    (x, (a - av) + (bv - b))
}

/// Fixed-capacity non-overlapping floating-point expansion on the stack.
/// Components are stored from smallest magnitude to largest magnitude.
struct StackExp<const N: usize> {
    data: [f64; N],
    len: usize,
}

impl<const N: usize> StackExp<N> {
    #[inline(always)]
    fn new() -> Self {
        Self {
            data: [0.0; N],
            len: 0,
        }
    }

    #[inline(always)]
    fn as_slice(&self) -> &[f64] {
        &self.data[..self.len]
    }

    #[inline(always)]
    fn sign(&self) -> f64 {
        for &part in self.as_slice().iter().rev() {
            if part != 0.0 {
                return part.signum();
            }
        }
        0.0
    }
}

/// Compute `a * b - c * d` as an exact expansion of up to 4 components.
#[inline]
fn two_two_diff(a1: f64, a0: f64, b1: f64, b0: f64) -> ([f64; 4], usize) {
    let (s1, s0) = two_diff(a0, b0);
    let (t1, t0) = two_sum(a1, s1);
    let (u1, u0) = two_diff(t1, b1);
    let (v1, v0) = two_sum(t0, u0);
    let (w1, w0) = two_sum(u1, v1);
    // Compress zero terms while keeping increasing magnitude order.
    let mut out = [0.0; 4];
    let mut len = 0;
    for x in [s0, v0, w0, w1] {
        if x != 0.0 {
            out[len] = x;
            len += 1;
        }
    }
    (out, len)
}

/// Exact expansion sum of `e` and `f`, eliminating zero components.
/// Shewchuk's `fast_expansion_sum_zeroelim`.
#[inline]
fn expansion_sum_zeroelim<const N: usize>(e: &[f64], f: &[f64]) -> StackExp<N> {
    let mut h = StackExp::<N>::new();
    if e.is_empty() {
        for &x in f {
            if x != 0.0 {
                h.data[h.len] = x;
                h.len += 1;
            }
        }
        return h;
    }
    if f.is_empty() {
        for &x in e {
            if x != 0.0 {
                h.data[h.len] = x;
                h.len += 1;
            }
        }
        return h;
    }

    let mut ei = 0usize;
    let mut fi = 0usize;
    let mut enow = e[0];
    let mut fnow = f[0];
    let mut q: f64;
    if (fnow > enow) == (fnow > -enow) {
        q = enow;
        ei += 1;
    } else {
        q = fnow;
        fi += 1;
    }

    if ei < e.len() && fi < f.len() {
        enow = e[ei];
        fnow = f[fi];
        let (qnew, hh) = if (fnow > enow) == (fnow > -enow) {
            ei += 1;
            fast_two_sum(enow, q)
        } else {
            fi += 1;
            fast_two_sum(fnow, q)
        };
        q = qnew;
        if hh != 0.0 {
            h.data[h.len] = hh;
            h.len += 1;
        }
        while ei < e.len() && fi < f.len() {
            enow = e[ei];
            fnow = f[fi];
            let (qnew, hh) = if (fnow > enow) == (fnow > -enow) {
                ei += 1;
                two_sum(q, enow)
            } else {
                fi += 1;
                two_sum(q, fnow)
            };
            q = qnew;
            if hh != 0.0 {
                h.data[h.len] = hh;
                h.len += 1;
            }
        }
    }
    while ei < e.len() {
        let (qnew, hh) = two_sum(q, e[ei]);
        ei += 1;
        q = qnew;
        if hh != 0.0 {
            h.data[h.len] = hh;
            h.len += 1;
        }
    }
    while fi < f.len() {
        let (qnew, hh) = two_sum(q, f[fi]);
        fi += 1;
        q = qnew;
        if hh != 0.0 {
            h.data[h.len] = hh;
            h.len += 1;
        }
    }
    if q != 0.0 || h.len == 0 {
        h.data[h.len] = q;
        h.len += 1;
    }
    h
}

/// Exact expansion sum of `e` and `-f`, eliminating zero components.
#[inline]
fn expansion_diff_zeroelim<const N: usize>(e: &[f64], f: &[f64]) -> StackExp<N> {
    let mut neg = [0.0; N];
    let flen = f.len();
    for i in 0..flen {
        neg[i] = -f[i];
    }
    expansion_sum_zeroelim(e, &neg[..flen])
}

/// Scale an expansion `e` by scalar `b`, eliminating zero components.
/// Shewchuk's `scale_expansion_zeroelim`.
#[inline]
fn scale_expansion_zeroelim<const N: usize>(e: &[f64], b: f64) -> StackExp<N> {
    let mut h = StackExp::<N>::new();
    if e.is_empty() || b == 0.0 {
        return h;
    }
    let (mut q, hh) = two_prod(e[0], b);
    if hh != 0.0 {
        h.data[h.len] = hh;
        h.len += 1;
    }
    for &enow in &e[1..] {
        let (prod1, prod0) = two_prod(enow, b);
        let (sum, hh1) = two_sum(q, prod0);
        if hh1 != 0.0 {
            h.data[h.len] = hh1;
            h.len += 1;
        }
        let (qnew, hh2) = fast_two_sum(prod1, sum);
        if hh2 != 0.0 {
            h.data[h.len] = hh2;
            h.len += 1;
        }
        q = qnew;
    }
    if q != 0.0 || h.len == 0 {
        h.data[h.len] = q;
        h.len += 1;
    }
    h
}

/// Exact determinant of 2x2 matrix `[a - c; b - c]` as an expansion.
#[inline]
fn orient2d_exact_exp(a: P, b: P, c: P) -> StackExp<16> {
    let (axby1, axby0) = two_prod(a[0], b[1]);
    let (axcy1, axcy0) = two_prod(a[0], c[1]);
    let (a_terms, alen) = two_two_diff(axby1, axby0, axcy1, axcy0);

    let (bxcy1, bxcy0) = two_prod(b[0], c[1]);
    let (bxay1, bxay0) = two_prod(b[0], a[1]);
    let (b_terms, blen) = two_two_diff(bxcy1, bxcy0, bxay1, bxay0);

    let (cxay1, cxay0) = two_prod(c[0], a[1]);
    let (cxby1, cxby0) = two_prod(c[0], b[1]);
    let (c_terms, clen) = two_two_diff(cxay1, cxay0, cxby1, cxby0);

    let ab = expansion_sum_zeroelim::<12>(&a_terms[..alen], &b_terms[..blen]);
    expansion_sum_zeroelim::<16>(ab.as_slice(), &c_terms[..clen])
}

/// Exact 2x2 cross product `p[0]*q[1] - p[1]*q[0]` as an expansion.
#[inline]
fn cross_exp(p: P, q: P) -> ([f64; 4], usize) {
    let (a1, a0) = two_prod(p[0], q[1]);
    let (b1, b0) = two_prod(p[1], q[0]);
    two_two_diff(a1, a0, b1, b0)
}

/// Positive when a, b, c turn counter-clockwise, negative when clockwise,
/// zero when collinear. Only the sign is exact.
#[inline]
pub fn orient2d(a: P, b: P, c: P) -> f64 {
    let l = (a[0] - c[0]) * (b[1] - c[1]);
    let r = (a[1] - c[1]) * (b[0] - c[0]);
    let det = l - r;
    if det.abs() > 3.330_669_073_875_471_6e-16 * (l.abs() + r.abs()) {
        return det;
    }
    orient2d_exact(a, b, c)
}

#[cold]
fn orient2d_exact(a: P, b: P, c: P) -> f64 {
    orient2d_exact_exp(a, b, c).sign()
}

/// Positive when d is strictly inside the circle through counter-clockwise
/// a, b, c; negative outside; zero on the circle. Only the sign is exact.
#[inline]
pub fn incircle(a: P, b: P, c: P, d: P) -> f64 {
    let adx = a[0] - d[0];
    let ady = a[1] - d[1];
    let bdx = b[0] - d[0];
    let bdy = b[1] - d[1];
    let cdx = c[0] - d[0];
    let cdy = c[1] - d[1];

    let bdxcdy = bdx * cdy;
    let cdxbdy = cdx * bdy;
    let cdxady = cdx * ady;
    let adxcdy = adx * cdy;
    let adxbdy = adx * bdy;
    let bdxady = bdx * ady;

    let alift = adx * adx + ady * ady;
    let blift = bdx * bdx + bdy * bdy;
    let clift = cdx * cdx + cdy * cdy;

    let det = alift * (bdxcdy - cdxbdy) + blift * (cdxady - adxcdy) + clift * (adxbdy - bdxady);
    let permanent = (bdxcdy.abs() + cdxbdy.abs()) * alift
        + (cdxady.abs() + adxcdy.abs()) * blift
        + (adxbdy.abs() + bdxady.abs()) * clift;
    if det.abs() > 1.110_223_024_625_157_7e-15 * permanent {
        return det;
    }
    incircle_exact(a, b, c, d)
}

/// Multiply expansion `e` by `x * x + y * y` using exact stack expansions.
#[inline]
fn mul_by_norm_sq<const N: usize>(e: &[f64], p: P) -> StackExp<N> {
    let ex = scale_expansion_zeroelim::<N>(e, p[0]);
    let exx = scale_expansion_zeroelim::<N>(ex.as_slice(), p[0]);
    let ey = scale_expansion_zeroelim::<N>(e, p[1]);
    let eyy = scale_expansion_zeroelim::<N>(ey.as_slice(), p[1]);
    expansion_sum_zeroelim::<N>(exx.as_slice(), eyy.as_slice())
}

#[cold]
pub fn incircle_exact(a: P, b: P, c: P, d: P) -> f64 {
    // Exact 4x4 determinant det([a, |a|^2, 1; b, |b|^2, 1; c, |c|^2, 1; d, |d|^2, 1])
    // using Shewchuk's exact cofactor expansion (zero heap allocations).
    let (ab, ablen) = cross_exp(a, b);
    let (bc, bclen) = cross_exp(b, c);
    let (cd, cdlen) = cross_exp(c, d);
    let (da, dalen) = cross_exp(d, a);
    let (ac, aclen) = cross_exp(a, c);
    let (bd, bdlen) = cross_exp(b, d);

    let temp = expansion_sum_zeroelim::<8>(&cd[..cdlen], &da[..dalen]);
    let cda = expansion_sum_zeroelim::<12>(temp.as_slice(), &ac[..aclen]);

    let temp = expansion_sum_zeroelim::<8>(&da[..dalen], &ab[..ablen]);
    let dab = expansion_sum_zeroelim::<12>(temp.as_slice(), &bd[..bdlen]);

    let temp = expansion_sum_zeroelim::<8>(&ab[..ablen], &bc[..bclen]);
    let abc = expansion_diff_zeroelim::<12>(temp.as_slice(), &ac[..aclen]);

    let temp = expansion_sum_zeroelim::<8>(&bc[..bclen], &cd[..cdlen]);
    let bcd = expansion_diff_zeroelim::<12>(temp.as_slice(), &bd[..bdlen]);

    let adet = mul_by_norm_sq::<96>(bcd.as_slice(), a);
    let bdet = mul_by_norm_sq::<96>(cda.as_slice(), b);
    let cdet = mul_by_norm_sq::<96>(dab.as_slice(), c);
    let ddet = mul_by_norm_sq::<96>(abc.as_slice(), d);

    let ab_sum = expansion_diff_zeroelim::<192>(adet.as_slice(), bdet.as_slice());
    let cd_sum = expansion_diff_zeroelim::<192>(cdet.as_slice(), ddet.as_slice());
    let total = expansion_sum_zeroelim::<384>(ab_sum.as_slice(), cd_sum.as_slice());
    total.sign()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn orientation_signs_and_collinear_exactness() {
        assert!(orient2d([0.0, 0.0], [1.0, 0.0], [0.0, 1.0]) > 0.0);
        assert!(orient2d([0.0, 0.0], [0.0, 1.0], [1.0, 0.0]) < 0.0);
        assert_eq!(orient2d([0.0, 0.0], [1.0, 1.0], [2.0, 2.0]), 0.0);
        let a = [0.1, 0.1];
        let b = [0.3, 0.3];
        let c = [0.7, 0.7];
        assert_eq!(orient2d(a, b, c), 0.0);
        let nudged = [0.7, 0.7 + 1.0e-16];
        assert_eq!(orient2d(a, b, nudged), orient2d(a, b, [0.7, 0.8]).signum());
    }

    #[test]
    fn incircle_signs_match_fast_and_exact() {
        let (a, b, c) = ([0.0, 0.0], [1.0, 0.0], [0.0, 1.0]);
        assert!(incircle(a, b, c, [0.25, 0.25]) > 0.0);
        assert!(incircle(a, b, c, [2.0, 2.0]) < 0.0);
        assert_eq!(incircle(a, b, c, [1.0, 1.0]), 0.0);
        assert!(incircle_exact(a, b, c, [0.25, 0.25]) > 0.0);
        assert!(incircle_exact(a, b, c, [2.0, 2.0]) < 0.0);
        assert_eq!(incircle_exact(a, b, c, [1.0, 1.0]), 0.0);

        let inside = [1.0 - f64::EPSILON, 1.0 - f64::EPSILON];
        let outside = [1.0 + f64::EPSILON, 1.0 + f64::EPSILON];
        assert!(incircle(a, b, c, inside) > 0.0);
        assert!(incircle(a, b, c, outside) < 0.0);

        // Cocircular points on a realistic motor airgap radius (R = 50.0 mm).
        let r = 50.0f64;
        let pts = [
            [r, 0.0],
            [0.0, r],
            [-r, 0.0],
            [0.0, -r],
        ];
        assert_eq!(incircle(pts[0], pts[1], pts[2], pts[3]), 0.0);
        assert!(incircle(pts[0], pts[1], pts[2], [0.0, -r + 1e-13]) > 0.0);
        assert!(incircle(pts[0], pts[1], pts[2], [0.0, -r - 1e-13]) < 0.0);
    }
}
