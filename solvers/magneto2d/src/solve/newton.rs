//! Motor policy for the shared, topology-independent field Newton solver.
//! The adapter owns excitation continuation, convergence reporting and the
//! mapping from a critical element back to a motor region.
use super::nonlinear::{
    nonlinear_iteration_diagnostic, NonlinearIterationDiagnostic, NonlinearLoopOutput,
    NonlinearSolveConfig, NonlinearUpdate, NonlinearWorstUpdate,
};
use super::types::{NonlinearConvergence, SolveProfile};
use super::{
    emit_angle_iteration_progress, emit_angle_solve_context, AngleProgressContext,
    SolveMatrixPattern,
};
use crate::field::{
    self, FieldSolveProfile, MagnetostaticProblem, NewtonMonitor, NewtonStep, SolveTimings,
};
use crate::materials::{MaterialProps, MU_0};
use crate::mesh::TriMesh;

/// The correction solve cannot justify demanding unlimited relative reduction
/// from an initial defect already at the tight linear solver's accuracy.
pub(super) const NEWTON_RHS_RESIDUAL_FLOOR: f64 = super::LINEAR_SOLVE_TIGHT_TOL;

/// The RHS normalization cancels in this ratio because sources and constraints
/// are fixed within a continuation stage. PM/Dirichlet magnitude therefore
/// cannot make a large fraction of the initial nonlinear defect look small.
pub(super) fn initial_scaled_residual(residual: f64, initial: f64) -> f64 {
    residual / initial.max(1.0e-30)
}

pub(super) fn newton_has_converged(residual: f64, initial: f64, tolerance: f64) -> bool {
    residual.is_finite()
        && (initial_scaled_residual(residual, initial) <= tolerance
            || residual <= NEWTON_RHS_RESIDUAL_FLOOR)
}

fn convergence_record(
    history: &[f64],
    rhs_residual: f64,
    initial: f64,
    reference: f64,
    reference_cap: Option<f64>,
    config: NonlinearSolveConfig,
) -> NonlinearConvergence {
    let residual_definition = match reference_cap {
        Some(cap) => format!(
            "scaled_residual = L2(f - K(A) A) / min(L2(f - K(A0) A0), {cap} L2(f)); rhs_scaled_residual = L2(f - K(A) A) / L2(f); after model constraints, at full current"
        ),
        None => "scaled_residual = L2(f - K(A) A) / L2(f - K(A0) A0); rhs_scaled_residual = L2(f - K(A) A) / L2(f); after model constraints, each continuation stage".to_string(),
    };
    NonlinearConvergence {
        method: "newton".into(),
        iterations: history.len(),
        max_iterations: config.max_iterations,
        stage_iterations: vec![history.len()],
        stage_iteration_cap: config.max_iterations,
        raw_max_residual: None,
        scaled_residual: history.last().copied(),
        rhs_scaled_residual: Some(rhs_residual),
        initial_rhs_scaled_residual: Some(initial),
        // Present only when a cap is in force; without one the reference is the
        // starting mismatch above.
        reference_rhs_scaled_residual: reference_cap.map(|_| reference),
        absolute_residual_floor: Some(NEWTON_RHS_RESIDUAL_FLOOR),
        residual_definition,
        tolerance: config.newton_convergence_threshold,
        stopping_test: "scaled_residual <= tolerance OR rhs_scaled_residual <= absolute_residual_floor at every continuation stage".into(),
        solution_reused: false,
        fallback_from: None,
    }
}

struct StageMonitor<'a, 'p> {
    mesh: &'a TriMesh,
    labels: &'a [String],
    currents: &'a [f64],
    problem: &'a MagnetostaticProblem,
    progress: Option<&'a AngleProgressContext<'p>>,
    rotor_angle_rad: f64,
    offset: usize,
    stage: usize,
    stages: usize,
    reference_cap: Option<f64>,
    first: Option<f64>,
    /// The residual last tested for convergence: before a line search, the
    /// residual its step starts from.
    checked: f64,
    diagnostics: &'a mut Vec<NonlinearIterationDiagnostic>,
    profile: Option<&'a mut SolveProfile>,
    previous: SolveTimings,
}

impl StageMonitor<'_, '_> {
    fn reference(&self) -> f64 {
        let first = self.first.expect("first residual precedes line search");
        self.reference_cap.map_or(first, |cap| first.min(cap))
    }
}

impl NewtonMonitor for StageMonitor<'_, '_> {
    fn begin(&mut self, iteration: usize) {
        if let Some(p) = self.profile.as_deref_mut() {
            p.newton_correction_calls += 1;
        }
        emit_angle_solve_context(
            self.progress,
            iteration,
            self.problem.options.nonlinear.max_iterations,
        );
    }

    fn residual_floor(&self) -> f64 {
        NEWTON_RHS_RESIDUAL_FLOOR
    }

    fn converged(&mut self, residual: f64, tolerance: f64) -> bool {
        self.first.get_or_insert(residual);
        self.checked = residual;
        newton_has_converged(residual, self.reference(), tolerance)
    }

    fn correction_options(&self, mut linear: field::LinearSolveOptions) -> field::LinearSolveOptions {
        // v0.5.11 allows 5,000 correction iterations even for one pole pitch.
        linear.max_iterations = 5_000;
        linear
    }

    fn accept_unconverged_correction(&self) -> bool {
        // As in v0.5.11: the line search judges the step, and a rejected one
        // sends the solve to the current ramp or the Picard fallback.
        true
    }

    fn linear_work(&mut self, assembly_ms: u64, direct_ms: u64) {
        if let Some(p) = self.profile.as_deref_mut() {
            // The generic kernel assembles source and stiffness in one pass.
            p.linear_stiffness_assembly_ms += assembly_ms;
            p.direct_csr_refill_ms += assembly_ms;
            p.direct_cholesky_solve_ms += direct_ms;
        }
    }

    fn correction_work(&mut self, residual_ms: u64, tangent_ms: u64) {
        if let Some(p) = self.profile.as_deref_mut() {
            p.residual_eval_ms += residual_ms;
            p.tangent_assembly_ms += tangent_ms;
            p.direct_csr_refill_ms += tangent_ms;
        }
    }

    fn search_work(&mut self, candidates: usize, total_ms: u64, before: SolveTimings, after: SolveTimings) {
        if let Some(p) = self.profile.as_deref_mut() {
            p.line_search_candidate_count += candidates as u64;
            p.line_search_attempt_count += candidates.saturating_sub(1) as u64;
            p.line_search_total_ms += total_ms;
            p.line_search_field_compute_ms += after.field_recovery_ms - before.field_recovery_ms;
            p.line_search_material_update_ms += after.material_update_ms - before.material_update_ms;
            p.line_search_residual_eval_ms += after.assembly_ms - before.assembly_ms;
        }
    }

    fn accepted(&mut self, step: NewtonStep<'_>) {
        let opts = &self.problem.options.nonlinear;
        let scaled = initial_scaled_residual(step.residual, self.reference());
        emit_angle_iteration_progress(
            self.progress,
            step.iteration,
            opts.max_iterations,
            step.timings.assembly_ms - self.previous.assembly_ms,
            step.timings.linear_solve_ms - self.previous.linear_solve_ms,
            scaled,
            opts.tolerance,
            step.worst.map(|u| u.element_id),
        );
        self.previous = step.timings;
        eprintln!(
            "  newton: stage={}/{} iter={} residual={:.6} accepted_residual={:.6} damping={:.6} line_search_attempts={}",
            self.stage, self.stages, step.iteration, self.checked, step.residual, step.damping, step.backtracks,
        );
        let Some(worst) = step.worst else { return };
        let i = worst.element_id;
        let field = &step.fields[i];
        let grade = &self.labels[self.problem.elements[i].material_id];
        let change = NonlinearUpdate {
            raw_max_residual: worst.raw_residual,
            applied_max_residual: worst.residual,
            worst_element: Some(i),
            worst_update: Some(NonlinearWorstUpdate {
                element_index: i,
                region: self.mesh.regions[i],
                steel_grade: grade.clone(),
                b_x_t: field.bx,
                b_y_t: field.by,
                b_mag_t: field.b_mag,
                previous_mu_rel: worst.previous_mu_r,
                target_mu_rel: worst.target_mu_r,
                relaxed_mu_rel: worst.relaxed_mu_r,
                previous_nu: 1.0 / (MU_0 * worst.previous_mu_r),
                target_nu: 1.0 / (MU_0 * worst.target_mu_r.max(1.0)),
                relaxed_nu: 1.0 / (MU_0 * worst.relaxed_mu_r),
                raw_residual: worst.raw_residual,
                relaxation: 1.0,
                mu_rel_step_cap: f64::MAX,
                capped: false,
            }),
        };
        // The diagnostic records only the critical element's current.
        if let Some(row) = nonlinear_iteration_diagnostic(
            self.mesh,
            self.currents,
            &change,
            self.offset + step.iteration,
            self.rotor_angle_rad.to_degrees(),
            scaled,
            opts.tolerance,
            step.damping,
            step.backtracks,
        ) {
            self.diagnostics.push(row);
        }
    }
}

pub(super) fn run_newton_nonlinear_loop(
    problem: &mut MagnetostaticProblem,
    mesh: &TriMesh,
    labels: &[String],
    j_z: &[f64],
    current_scales: &[f64],
    reference_cap: Option<f64>,
    mut materials: Vec<MaterialProps>,
    az_warm_start: Option<&[f64]>,
    progress: Option<&AngleProgressContext<'_>>,
    rotor_angle_rad: f64,
    config: NonlinearSolveConfig,
    matrix_pattern: Option<&SolveMatrixPattern>,
    mut profile: Option<&mut SolveProfile>,
) -> Result<NonlinearLoopOutput, String> {
    let local;
    let prepared = if let Some(shared) = matrix_pattern {
        &shared.prepared
    } else {
        local = SolveMatrixPattern::new(problem)?;
        &local.prepared
    };
    let mut az = az_warm_start.map(<[f64]>::to_vec);
    let mut fields = None;
    let mut diagnostics = Vec::new();
    let mut residual_history = Vec::new();
    let mut stage_iterations = Vec::new();
    let mut convergence = None;
    let mut assembly_time_ms = 0;
    let mut solve_time_ms = 0;
    // Set each stage from the original sources. A failed full-current
    // attempt must never compound the scaling on the retry ramp.
    for (index, &scale) in current_scales.iter().enumerate() {
        let scaled;
        let currents = if scale == 1.0 {
            j_z
        } else {
            scaled = j_z.iter().map(|j| j * scale).collect::<Vec<_>>();
            &scaled
        };
        for (element, &current) in problem.elements.iter_mut().zip(currents) {
            element.current_density_z_a_per_m2 = current;
        }
        eprintln!(
            "  newton_continuation: stage={}/{} current_scale={scale:.3}",
            index + 1,
            current_scales.len(),
        );
        let mut monitor = StageMonitor {
            mesh,
            labels,
            problem,
            currents,
            progress,
            rotor_angle_rad,
            offset: residual_history.len(),
            stage: index + 1,
            stages: current_scales.len(),
            reference_cap,
            first: None,
            checked: f64::NAN,
            diagnostics: &mut diagnostics,
            profile: profile.as_deref_mut(),
            previous: SolveTimings::default(),
        };
        let mut timing = SolveTimings::default();
        let mut stats = FieldSolveProfile::default();
        let result = field::solve_newton_stage(
            problem,
            prepared,
            materials.iter().map(|m| m.mu_rel),
            az.take(),
            &mut timing,
            &mut stats,
            &mut monitor,
        );
        if let Some(p) = monitor.profile.as_deref_mut() {
            p.linear_solve_calls += 1;
            p.field_compute_ms += timing.field_recovery_ms;
            p.material_update_ms += timing.material_update_ms;
            p.direct_cholesky_solves += stats.direct_successful_solves;
            p.pcg.add_assign(&stats.pcg);
        }
        let stage = result.map_err(|e| {
            format!(
                "{e}; stage={}/{} current_scale={scale}",
                index + 1,
                current_scales.len()
            )
        })?;
        let reference = monitor.reference();
        let first = monitor.first.unwrap();
        let raw = *stage
            .residuals
            .last()
            .ok_or("Newton stage has no residual")?;
        let scaled: Vec<_> = stage
            .residuals
            .iter()
            .map(|&v| initial_scaled_residual(v, reference))
            .collect();
        convergence = Some(convergence_record(
            &scaled,
            raw,
            first,
            reference,
            reference_cap,
            config,
        ));
        stage_iterations.push(scaled.len());
        residual_history.extend(scaled);
        assembly_time_ms += timing.assembly_ms;
        solve_time_ms += timing.linear_solve_ms;
        for (m, mu) in materials.iter_mut().zip(stage.mu_r) {
            m.with_mu_rel(mu);
        }
        az = Some(stage.az);
        fields = Some(stage.fields);
    }
    let mut convergence = convergence.ok_or("Newton continuation has no stages")?;
    convergence.iterations = residual_history.len();
    convergence.max_iterations = config.max_iterations * current_scales.len();
    convergence.stage_iterations = stage_iterations;
    Ok(NonlinearLoopOutput {
        convergence,
        materials,
        az: az.unwrap(),
        fields: fields.unwrap(),
        residual_history,
        diagnostics,
        assembly_time_ms,
        solve_time_ms,
    })
}
