import { offerCrashReport } from './crashReport';
import { validationErrorMessage } from './apiErrors';
import { readCompactFieldFrame } from './compactFieldFrame';
import type { RunSetupProvenance, SolveProfileDocument } from './solveProfiles';
import type { PublicFieldLinePlot, SolveResult } from './model';
import type { PublicSolvedPosition } from './solveProgress';
import { normalizeComparisonResult, type ComparisonFields, type ComparisonResult } from './runComparison';
import type { ComparisonInputs } from './runInputChanges';
import type { CustomSteel } from './customSteel';
import type { DrivePerformance, FluxLinkageMapPayload, MapSettings, PerformanceMapProgress, PerformanceMapStatus, PerformanceReportKind } from './performance';

export function importPublicSteel(body: {
  name: string; source: string; csv_text: string; lamination_thickness_mm: number | null;
  loss_csv_text?: string; density_kg_m3?: number; resistivity_ohm_m?: number;
}): Promise<{ material: CustomSteel; warnings: string[] }> {
  return requestJson('/materials/import', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) as Promise<{ material: CustomSteel; warnings: string[] }>;
}

export type PublicMotorConfig = Record<string, unknown>;
export type PublicJson = Record<string, unknown>;
export type PublicSolverId = 'magneto2d' | 'elmer';
export type PublicSolveRequest = PublicMotorConfig | {
  config: PublicMotorConfig;
  project_name?: string;
  run_setup?: RunSetupProvenance | null;
  run_setups?: SolveProfileDocument;
  solve_mesh_key?: string;
  solver?: PublicSolverId;
};

export interface PublicApiError {
  error_code: string;
  message: string;
  /** The rejected fields, when the API refused the request's shape or values. */
  validation?: unknown;
  field?: string | null;
  suggestion?: string | null;
}

export interface PublicSolveProgress {
  position: number;
  total: number;
  elapsed_s: number;
  stage: string;
  torque_Nm?: number;
  angle_deg?: number;
  phase_a_V?: number;
  phase_b_V?: number;
  phase_c_V?: number;
  field_frame?: PublicJson;
  field_line_frame?: PublicJson;
  solver_detail?: PublicJson;
  /** Kept by the page from earlier events of the same solve (withCarriedPublicSolveState), not sent by the server. */
  solved_position?: PublicSolvedPosition;
  mesh_fraction?: number;
}

export interface PublicSolveStreamHandlers {
  onProgress: (progress: PublicSolveProgress) => void;
  onComplete: (result: PublicJson) => void;
  onError: (error: PublicApiError) => void;
}

export type PublicRunExportKind = 'pdf' | 'csv' | 'package';

export interface PublicRunListRecord {
  project_slug: string;
  run_id: string;
  path: string;
  size_bytes?: number | null;
  status: string;
  project_name?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  solver_name?: string | null;
  run_setup?: RunSetupProvenance | null;
  /** The design's saved-setup scope, which survives edits; unnamed designs can share a slug. */
  design_scope?: string | null;
  field_playback_removed_at?: string | null;
  /** Current, speed and drive as the run's request entered them. Completed runs only. */
  operating_point?: {
    current_A?: number; current_convention?: string; speed_rpm?: number; current_angle_deg?: number; excitation_mode?: string;
  } | null;
  /** The few results that tell one run from another, from the run's report summary. Completed runs only. */
  headline?: {
    mean_torque_Nm?: number; back_emf_fundamental_V?: number; cogging_peak_to_peak_Nm?: number; efficiency_pct?: number;
    solve_time_s?: number;
  } | null;
}

export interface PublicRunStoragePolicy {
  max_bytes: number;
  used_bytes: number;
  available_bytes: number;
  accepting_new_runs: boolean;
  automatic_durable_run_deletion: boolean;
  recommended_keep_latest_per_project: number;
  automatic_field_playback_removal?: boolean;
  field_playback_keep_latest_per_project?: number;
}

export interface PublicRunListPayload extends PublicJson {
  storage: PublicRunStoragePolicy;
  runs: PublicRunListRecord[];
}

export interface PublicRunDeletionPayload extends PublicJson {
  status: 'deleted';
  run_id: string;
  storage: PublicRunStoragePolicy;
}

export interface PublicRunComparisonPayload extends PublicJson {
  result: ComparisonResult;
  inputs?: ComparisonInputs | null;
  fields?: ComparisonFields | null;
}

const LOCAL_API_HOSTS = new Set(['127.0.0.1', 'localhost', '::1']);

export function resolvePublicApiBase(configured?: string): string {
  const candidate = (configured || 'http://127.0.0.1:8000').replace(/\/$/, '');
  const parsed = new URL(candidate);
  if (!LOCAL_API_HOSTS.has(parsed.hostname)) {
    throw new Error('The public coilEM client accepts only a loopback API endpoint.');
  }
  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error('The public coilEM client requires an HTTP loopback API endpoint.');
  }
  return parsed.toString().replace(/\/$/, '');
}

// The Vite dev server runs apart from the API (`npm run dev` next to uvicorn on
// 8000). A production bundle is served by the `coilem` launcher's API process,
// so it calls its own origin, whatever port the launcher bound.
export const PUBLIC_API_BASE = resolvePublicApiBase(
  import.meta.env.DEV ? import.meta.env.VITE_COILEM_LOCAL_API_BASE : globalThis.location.origin,
);

async function parseApiError(response: Response): Promise<PublicApiError> {
  const fallback: PublicApiError = {
    error_code: 'REQUEST_FAILED',
    message: `Local API request failed with HTTP ${response.status}.`,
  };
  try {
    const payload = await response.json() as PublicJson;
    const detail = payload.detail;
    if (typeof detail === 'string' && detail) return { ...fallback, message: detail };
    const rejected = validationErrorMessage(detail);
    if (rejected) return { ...fallback, message: rejected, validation: detail };
    if (detail && typeof detail === 'object') {
      offerCrashReport(detail);
      return { ...fallback, ...(detail as PublicApiError) };
    }
    return { ...fallback, ...(payload as unknown as PublicApiError) };
  } catch {
    return fallback;
  }
}

async function requestJson(
  path: string,
  init?: RequestInit,
): Promise<PublicJson> {
  const response = await fetch(`${PUBLIC_API_BASE}${path}`, init);
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return response.json() as Promise<PublicJson>;
}

function postConfig(path: string, config: PublicMotorConfig): Promise<PublicJson> {
  return requestJson(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  });
}

export function getPublicHealth(): Promise<PublicJson> {
  return requestJson('/health');
}

/** The local backend's daily update check, as `GET /updates` reports it. */
export interface UpdateStatus {
  current: string;
  enabled: boolean;
  disabled_by: 'environment' | null;
  switch: string;
  checked_at: string | null;
  up_to_date: boolean;
  latest: string | null;
  release_url: string | null;
  upgrade_command: string | null;
  /** Whether the app can upgrade and restart itself; otherwise it shows the command. */
  self_upgrade: boolean;
  /** What the last upgrade from the app did, for an hour after the restart. */
  last_upgrade: { ok: boolean; from: string; to: string | null; message: string | null; manual: string | null } | null;
}

export function getUpdateStatus(): Promise<UpdateStatus> {
  return requestJson('/updates') as unknown as Promise<UpdateStatus>;
}

/** Ask the launcher to stop, upgrade coilEM and start it again on the same port. */
export function startUpgradeAndRestart(): Promise<PublicJson> {
  return requestJson('/updates/upgrade', { method: 'POST' });
}

export function getPublicMaterials(): Promise<PublicJson> {
  return requestJson('/materials');
}

export function generatePublicPreview(config: PublicMotorConfig, options?: { construction?: boolean; statorOnly?: boolean; diagnostic?: boolean }): Promise<PublicJson> {
  const path = options?.construction
    ? `/preview?construction=true${options.statorOnly ? '&stator_only=true' : ''}${options.diagnostic ? '&diagnostic=true' : ''}`
    : '/preview';
  return postConfig(path, config);
}

export function generatePublicMesh(config: PublicMotorConfig): Promise<PublicJson> {
  return postConfig('/solver/mesh-preview', config);
}

export function validatePublicSolve(request: PublicSolveRequest): Promise<PublicJson> {
  return postConfig('/solve/validate', request as PublicMotorConfig);
}

export function runPublicSolve(request: PublicSolveRequest): Promise<PublicJson> {
  return postConfig('/solve', request as PublicMotorConfig);
}

export function loadPublicRun(projectSlug: string, runId: string): Promise<PublicJson> {
  return requestJson(
    `/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}`,
  );
}

export async function loadPublicRunComparison(projectSlug: string, runId: string): Promise<PublicRunComparisonPayload> {
  const payload = await requestJson(
    `/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}/comparison`,
  ) as PublicRunComparisonPayload;
  return { ...payload, result: normalizeComparisonResult(payload.result, payload.inputs) };
}

export function loadPublicRunComparisonField(projectSlug: string, runId: string, signal?: AbortSignal): Promise<PublicJson> {
  return requestJson(`/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}/comparison/field`, { signal });
}

export function listPublicRuns(): Promise<PublicRunListPayload> {
  return requestJson('/runs') as Promise<PublicRunListPayload>;
}

export function deletePublicRun(projectSlug: string, runId: string): Promise<PublicRunDeletionPayload> {
  return requestJson(
    `/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}`,
    {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirm_run_id: runId }),
    },
  ) as Promise<PublicRunDeletionPayload>;
}

export function openPublicRunFolder(projectSlug: string, runId: string): Promise<PublicJson> {
  return requestJson(
    `/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}/open-folder`,
    { method: 'POST' },
  );
}

/** The saved thermal results of a run, by record id: they go into its PDF and CSV report. */
export interface RunThermalRecords { estimate?: string | null; curve?: string | null; running?: string | null }

export async function downloadPublicRunExport(
  projectSlug: string,
  runId: string,
  exportKind: PublicRunExportKind,
  thermal: RunThermalRecords = {},
): Promise<void> {
  const suffix = exportKind === 'package' ? 'package.zip' : `report.${exportKind}`;
  // The stored report is written when the run completes; one with the run's thermal results is built on request.
  const query = new URLSearchParams();
  if (exportKind !== 'package') {
    if (thermal.estimate) query.set('thermal', thermal.estimate);
    if (thermal.curve) query.set('thermal_curve', thermal.curve);
    if (thermal.running) query.set('thermal_running', thermal.running);
  }
  const response = await fetch(
    `${PUBLIC_API_BASE}/runs/${encodeURIComponent(projectSlug)}/${encodeURIComponent(runId)}/${suffix}${query.size ? `?${query}` : ''}`,
  );
  if (!response.ok) {
    throw await parseApiError(response);
  }
  const extension = exportKind === 'package' ? 'zip' : exportKind;
  await saveDownload(response, `coilem-${projectSlug}-${runId}.${extension}`);
}

/** Save a download response under the server's file name, else the default. */
async function saveDownload(response: Response, defaultName: string): Promise<void> {
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  const plainName = disposition.match(/filename="?([^";]+)"?/i)?.[1];
  const filename = encodedName
    ? decodeURIComponent(encodedName)
    : plainName || defaultName;
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function getPublicFieldFrame(artifactId: string, signal?: AbortSignal): Promise<PublicJson> {
  return requestJson(`/solve/field-frame/${encodeURIComponent(artifactId)}`, { signal });
}

/** One solved position of a running solve, without its PM-only field. */
export async function getPublicLoadedField(artifactId: string, signal?: AbortSignal): Promise<PublicFieldLinePlot> {
  const response = await fetch(`${PUBLIC_API_BASE}/solve/field-frame/${encodeURIComponent(artifactId)}/loaded`, { signal });
  if (!response.ok) throw await parseApiError(response);
  return readCompactFieldFrame(await response.arrayBuffer()) as unknown as PublicFieldLinePlot;
}

/** One solved position, or its PM-only field, as the compact arrays playback draws (fieldDrawing.ts). */
export function fieldDrawingUrl(artifactId: string, composition: 'frame' | 'pm'): string {
  return new URL(
    `${PUBLIC_API_BASE}/solve/field-frame/${encodeURIComponent(artifactId)}/drawing?composition=${composition}`,
    window.location.href,
  ).href;
}

/** How far a saved run's playback images are drawn; totals are null for images drawn with their result. */
export interface PublicPlaybackStatus {
  frames_total: number | null;
  frames_drawn: number | null;
  drawing: boolean;
  ready: boolean;
}

export async function getPublicPlaybackStatus(artifactId: string, composition: string): Promise<PublicPlaybackStatus> {
  const query = new URLSearchParams({ composition });
  return await requestJson(`/solve/playback-status/${encodeURIComponent(artifactId)}?${query}`) as unknown as PublicPlaybackStatus;
}

export function runPublicArmatureField(request: PublicSolveRequest): Promise<PublicJson> {
  return postConfig('/solve/field-composition/armature', request as PublicMotorConfig);
}

export function streamPublicArmatureField(
  request: PublicSolveRequest,
  handlers: PublicSolveStreamHandlers,
): AbortController {
  return streamPublicRequest(
    '/solve/field-composition/armature/stream',
    'The local API returned no stator-field stream.',
    request,
    handlers,
  );
}

export async function cancelPublicSolve(): Promise<PublicJson> {
  return requestJson('/solve/cancel', { method: 'POST' });
}

export function streamPublicSolve(
  request: PublicSolveRequest,
  handlers: PublicSolveStreamHandlers,
): AbortController {
  return streamPublicRequest(
    '/solve/stream',
    'The local API returned no solve stream.',
    request,
    handlers,
  );
}

/** The design's stored flux-linkage map, if any, and the solves a new one needs (#139). */
export function getPerformanceMapStatus(request: PublicSolveRequest, map: MapSettings): Promise<PerformanceMapStatus> {
  return postConfig('/performance/map/status', { request, map } as PublicMotorConfig) as unknown as Promise<PerformanceMapStatus>;
}

/** Solve the map on the local solve lane; /solve/cancel stops it and finished points are kept. */
export function streamPerformanceMap(
  request: PublicSolveRequest,
  map: MapSettings,
  handlers: {
    onProgress: (progress: PerformanceMapProgress) => void;
    onComplete: (payload: FluxLinkageMapPayload) => void;
    onError: (error: PublicApiError) => void;
  },
): AbortController {
  return streamPublicRequest('/performance/map/stream', 'The local API returned no map stream.', { request, map } as PublicMotorConfig, {
    onProgress: (progress) => handlers.onProgress(progress as unknown as PerformanceMapProgress),
    onComplete: (payload) => handlers.onComplete(payload as unknown as FluxLinkageMapPayload),
    onError: handlers.onError,
  });
}

/** Torque–speed envelope and efficiency map from a finished map under the drive limits (#140, #141). */
export function computeDrivePerformance(body: Record<string, unknown>): Promise<DrivePerformance> {
  return postConfig('/performance/drive', body as PublicMotorConfig) as unknown as Promise<DrivePerformance>;
}

/** The Torque–speed tab's results as a PDF, the performance CSV or the id/iq table (#142), built from the drive request. */
export async function downloadPerformanceReport(kind: PerformanceReportKind, body: Record<string, unknown>): Promise<void> {
  const response = await fetch(`${PUBLIC_API_BASE}/performance/report/${kind}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw await parseApiError(response);
  }
  await saveDownload(response, kind === 'pdf' ? 'coilem-performance.pdf' : `coilem-${kind === 'idiq' ? 'idiq-table' : 'performance'}.csv`);
}

function streamPublicRequest(
  path: string,
  unavailableMessage: string,
  request: PublicSolveRequest,
  handlers: PublicSolveStreamHandlers,
): AbortController {
  const controller = new AbortController();

  void fetch(`${PUBLIC_API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
    signal: controller.signal,
  }).then(async (response) => {
    if (!response.ok) {
      handlers.onError(await parseApiError(response));
      return;
    }

    const reader = response.body?.getReader();
    if (!reader) {
      handlers.onError({
        error_code: 'STREAM_UNAVAILABLE',
        message: unavailableMessage,
      });
      return;
    }

    const decoder = new TextDecoder();
    let buffer = '';
    let eventType = '';
    let terminalEvent = false;
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        if (!terminalEvent) handlers.onError({
          error_code: 'STREAM_INTERRUPTED',
          message: 'The local solve stream ended before completion. Finished map points are kept; retry to resume.',
        });
        break;
      }

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        if (line.startsWith('event: ')) {
          eventType = line.slice(7).trim();
          continue;
        }
        if (!line.startsWith('data: ') || !eventType) continue;

        try {
          const payload = JSON.parse(line.slice(6)) as PublicJson;
          if (eventType === 'progress') {
            handlers.onProgress(payload as unknown as PublicSolveProgress);
          } else if (eventType === 'complete') {
            terminalEvent = true;
            handlers.onComplete(payload);
          } else if (eventType === 'error') {
            terminalEvent = true;
            offerCrashReport(payload);
            handlers.onError(payload as unknown as PublicApiError);
          }
        } catch {
          terminalEvent = true;
          handlers.onError({
            error_code: 'STREAM_PARSE_FAILED',
            message: 'The local solve stream returned invalid JSON.',
          });
        }
        eventType = '';
      }
    }
  }).catch((error: unknown) => {
    if (error instanceof DOMException && error.name === 'AbortError') return;
    handlers.onError({
      error_code: 'LOCAL_API_UNREACHABLE',
      message: 'The local coilEM API is unreachable.',
    });
  });

  return controller;
}

export function computeThermalPoint(body: Record<string, unknown>): Promise<import('./thermal').ThermalAnalysis> {
  return requestJson('/performance/thermal/point', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) as unknown as Promise<import('./thermal').ThermalAnalysis>;
}
export function getLatestThermalAnalysis(project: string, run: string, kind: 'point' | 'rating' | 'running') {
  return requestJson(`/performance/thermal/latest/${encodeURIComponent(project)}/${encodeURIComponent(run)}/${kind}`) as unknown as Promise<import('./thermal').ThermalAnalysis | null>;
}
export function getThermalAnalysis(id: string): Promise<import('./thermal').ThermalAnalysis> {
  return requestJson(`/performance/thermal/record/${encodeURIComponent(id)}`) as unknown as Promise<import('./thermal').ThermalAnalysis>;
}
export function streamThermalRating(body: Record<string, unknown>, handlers: PublicSolveStreamHandlers): AbortController {
  return streamPublicRequest('/performance/thermal/stream', 'The thermal stream is unavailable.', body, handlers);
}
export function streamRunningPoint(body: Record<string, unknown>, handlers: PublicSolveStreamHandlers): AbortController {
  return streamPublicRequest('/performance/thermal/running/stream', 'The calculation at running temperature is unavailable.', body, handlers);
}
export async function downloadThermalAnalysis(id: string, kind: 'pdf' | 'csv', origin?: {project_slug: string; run_id: string} | null): Promise<void> {
  const query = origin ? '?' + new URLSearchParams({project_slug: origin.project_slug, run_id: origin.run_id}) : '';
  const response = await fetch(`${PUBLIC_API_BASE}/performance/thermal/report/${encodeURIComponent(id)}/${kind}${query}`);
  if (!response.ok) throw await parseApiError(response);
  await saveDownload(response, `coilem-thermal.${kind}`);
}
