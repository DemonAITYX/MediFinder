import type {
  ChatResponseData,
  DrugDetail,
  DrugReasoningSummary,
  DrugSearchItem,
  InteractionAskData,
  InteractionCheckResponseData,
  ReactionDrugHit,
  SchemaOrgDrugJsonLd,
  SparqlAPIResponse,
  TherapeuticGroupItem,
} from "../types/drug";

const API_BASE = "/api";

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    headers: {
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
    ...init,
  });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as {
        detail?: string | Array<{ msg?: string; loc?: unknown[] }>;
      };
      if (typeof errBody.detail === "string" && errBody.detail.trim()) {
        message = errBody.detail.trim();
      } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
        const parts = errBody.detail
          .map((item) => (typeof item?.msg === "string" ? item.msg.trim() : ""))
          .filter(Boolean);
        if (parts.length > 0) {
          message = parts.join("; ");
        }
      }
    } catch {
      // Gunakan pesan status default jika body bukan JSON
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export async function searchDrugs(params: {
  q?: string;
  indication?: string;
  activeIngredient?: string;
  category?: string;
  source?: string;
  atcPrefix?: string;
  pharmClass?: string;
  therapeuticGroup?: string;
  sortBy?: string;
  limit?: number;
  offset?: number;
}): Promise<SparqlAPIResponse<DrugSearchItem[]>> {
  const searchParams = new URLSearchParams();
  if (params.q?.trim()) searchParams.set("q", params.q.trim());
  if (params.indication?.trim()) searchParams.set("indication", params.indication.trim());
  if (params.activeIngredient?.trim()) searchParams.set("active_ingredient", params.activeIngredient.trim());
  if (params.category?.trim()) searchParams.set("category", params.category.trim());
  if (params.source?.trim()) searchParams.set("source", params.source.trim());
  if (params.atcPrefix?.trim()) searchParams.set("atc_prefix", params.atcPrefix.trim());
  if (params.pharmClass?.trim()) searchParams.set("pharm_class", params.pharmClass.trim());
  if (params.therapeuticGroup?.trim()) searchParams.set("therapeutic_group", params.therapeuticGroup.trim());
  if (params.sortBy?.trim()) searchParams.set("sort_by", params.sortBy.trim());
  if (params.limit) searchParams.set("limit", String(params.limit));
  if (params.offset) searchParams.set("offset", String(params.offset));
  const qs = searchParams.toString();
  const url = `${API_BASE}/drugs/search${qs ? `?${qs}` : ""}`;
  return requestJson<SparqlAPIResponse<DrugSearchItem[]>>(url);
}

export async function getTaxonomyGroups(
  source?: string
): Promise<SparqlAPIResponse<TherapeuticGroupItem[]>> {
  const qs = source ? `?source=${encodeURIComponent(source)}` : "";
  return requestJson<SparqlAPIResponse<TherapeuticGroupItem[]>>(
    `${API_BASE}/taxonomy/groups${qs}`
  );
}

export async function askDrugInteraction(
  drugA: string,
  drugB: string
): Promise<SparqlAPIResponse<InteractionAskData>> {
  const sp = new URLSearchParams({ drug_a: drugA, drug_b: drugB });
  return requestJson<SparqlAPIResponse<InteractionAskData>>(
    `${API_BASE}/interactions/ask?${sp.toString()}`
  );
}

export async function getDrugReasoning(
  drugId: string
): Promise<SparqlAPIResponse<DrugReasoningSummary>> {
  return requestJson<SparqlAPIResponse<DrugReasoningSummary>>(
    `${API_BASE}/drugs/${encodeURIComponent(drugId)}/reasoning`
  );
}

export function getDrugRdfUrl(
  drugId: string,
  format: "turtle" | "jsonld" | "xml" | "nt"
): string {
  return `${API_BASE}/drugs/${encodeURIComponent(drugId)}/rdf?format=${format}`;
}

export function getDrugXmlUrl(drugId: string): string {
  return `${API_BASE}/drugs/${encodeURIComponent(drugId)}/xml`;
}

export async function searchByReaction(params: {
  q: string;
  ageGroup?: string;
  sex?: string;
  limit?: number;
}): Promise<SparqlAPIResponse<ReactionDrugHit[]>> {
  const searchParams = new URLSearchParams();
  searchParams.set("q", params.q.trim());
  if (params.ageGroup?.trim()) searchParams.set("age_group", params.ageGroup.trim());
  if (params.sex?.trim()) searchParams.set("sex", params.sex.trim());
  if (params.limit) searchParams.set("limit", String(params.limit));
  return requestJson<SparqlAPIResponse<ReactionDrugHit[]>>(
    `${API_BASE}/reactions/search?${searchParams.toString()}`
  );
}

export async function checkMultiDrugInteractions(
  drugIds: string[]
): Promise<SparqlAPIResponse<InteractionCheckResponseData>> {
  return requestJson<SparqlAPIResponse<InteractionCheckResponseData>>(
    `${API_BASE}/interactions/check`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ drug_ids: drugIds }),
    }
  );
}

export async function getDrugDetail(
  drugId: string
): Promise<SparqlAPIResponse<DrugDetail>> {
  return requestJson<SparqlAPIResponse<DrugDetail>>(
    `${API_BASE}/drugs/${encodeURIComponent(drugId)}`
  );
}

export async function getDrugJsonLd(
  drugId: string
): Promise<SchemaOrgDrugJsonLd> {
  const response = await fetch(
    `${API_BASE}/drugs/${encodeURIComponent(drugId)}/jsonld`,
    {
      headers: { Accept: "application/ld+json, application/json" },
    }
  );
  if (!response.ok) {
    throw new Error(`Gagal memuat JSON-LD (HTTP ${response.status})`);
  }
  return (await response.json()) as SchemaOrgDrugJsonLd;
}

export function getXmlExportUrl(xpath?: string): string {
  const base = `${API_BASE}/drugs/export/xml`;
  if (xpath?.trim()) {
    return `${base}?xpath=${encodeURIComponent(xpath.trim())}`;
  }
  return base;
}

export async function sendChatMessage(
  message: string,
  history?: Array<{ role: "user" | "assistant"; content: string }>
): Promise<SparqlAPIResponse<ChatResponseData>> {
  return requestJson<SparqlAPIResponse<ChatResponseData>>(`${API_BASE}/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, history: history ?? [] }),
  });
}

// === Admin 24/7 Ingestor & Reports API ===

export interface AdminCatalogStats {
  total_drugs: number;
  ioni_count: number;
  fda_count: number;
  other_count: number;
  total_interactions: number;
  drugs_with_interactions: number;
  total_side_effects: number;
  drugs_with_side_effects: number;
  total_ingredients: number;
  with_atc_count: number;
  with_drugbank_count: number;
  with_faers_count: number;
  pct_atc: number;
  pct_drugbank: number;
  pct_faers: number;
}

export interface AdminOverviewData {
  catalog: AdminCatalogStats;
  summary_24h: {
    added_24h: number;
    enriched_24h: number;
    errors_24h: number;
    interactions_24h: number;
    side_effects_24h: number;
    ingredients_24h: number;
  };
  worker: Record<string, string>;
  queue_counts: Record<string, number>;
  fuseki: { connected: boolean; detail: string };
  llm: { model: string; base_url: string };
  system: {
    disk_total_gb: number;
    disk_used_gb: number;
    disk_free_gb: number;
    mem_total_mb: number;
    mem_used_mb: number;
    mem_available_mb: number;
  };
}

export interface AdminJob {
  id: number;
  source_type: string;
  source_ref: string;
  mode: string;
  status: string;
  priority: number;
  params: Record<string, unknown>;
  total_candidates: number;
  processed_count: number;
  added_count: number;
  enriched_count: number;
  skipped_dup_count: number;
  failed_batches: number;
  output_file: string;
  log_file: string;
  last_error: string;
  created_at: string;
  started_at: string;
  finished_at: string;
  updated_at: string;
}

export interface AdminReportsData {
  hourly: Array<{
    hour: string;
    hour_iso: string;
    added: number;
    enriched: number;
    errors: number;
  }>;
  by_source: Array<{
    source_type: string;
    added: number;
    enriched: number;
    errors: number;
    new_interactions: number;
    new_side_effects: number;
    new_ingredients: number;
    last_event_at: string;
  }>;
  recent_events: Array<{
    id: number;
    job_id: number;
    drug_id: string;
    generic_name: string;
    source_type: string;
    action: string;
    new_interactions: number;
    new_side_effects: number;
    new_ingredients: number;
    model_used: string;
    latency_ms: number;
    detail: string;
    created_at: string;
  }>;
  publish_runs: Array<{
    id: number;
    triggered_by: string;
    drugs_before: number;
    drugs_after: number;
    interactions_after: number;
    side_effects_after: number;
    duration_sec: number;
    status: string;
    error: string;
    created_at: string;
  }>;
}

export interface AdminSourceItem {
  id: string;
  name: string;
  category: string;
  adapter_type: string;
  mode: "new_drugs" | "enrich";
  endpoint: string;
  format: string;
  license: string;
  description_id: string;
  fields_enriched: string[];
  default_params: Record<string, unknown>;
  one_click_supported: boolean;
  stats: {
    added: number;
    enriched: number;
    errors: number;
    last_event_at: string;
  };
}

export interface UploadPreviewResult {
  detected_format: string;
  recommended_mode: "new_drugs" | "enrich";
  estimated_count: number;
  sample_records: Array<Record<string, unknown>>;
  requires_llm: boolean;
  notes: string;
}

function adminHeaders(token: string, extra?: Record<string, string>): Record<string, string> {
  return {
    "X-Admin-Token": token,
    ...(extra ?? {}),
  };
}

export async function verifyAdminToken(token: string): Promise<{ authenticated: boolean }> {
  return requestJson<{ authenticated: boolean }>(`${API_BASE}/admin/ingest/auth/verify`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function getAdminOverview(token: string): Promise<{ data: AdminOverviewData }> {
  return requestJson<{ data: AdminOverviewData }>(`${API_BASE}/admin/ingest/overview`, {
    headers: adminHeaders(token),
  });
}

export async function getAdminReports(
  token: string,
  hours = 24
): Promise<{ data: AdminReportsData }> {
  return requestJson<{ data: AdminReportsData }>(
    `${API_BASE}/admin/ingest/reports?hours=${hours}`,
    { headers: adminHeaders(token) }
  );
}

export async function getAdminSources(token: string): Promise<{ data: AdminSourceItem[] }> {
  return requestJson<{ data: AdminSourceItem[] }>(`${API_BASE}/admin/ingest/sources`, {
    headers: adminHeaders(token),
  });
}

export async function getAdminJobs(token: string): Promise<{ data: AdminJob[] }> {
  return requestJson<{ data: AdminJob[] }>(`${API_BASE}/admin/ingest/jobs?limit=60`, {
    headers: adminHeaders(token),
  });
}

export async function getAdminJobLogs(
  token: string,
  jobId: number
): Promise<{ data: { job_id: number; lines: string[] } }> {
  return requestJson<{ data: { job_id: number; lines: string[] } }>(
    `${API_BASE}/admin/ingest/jobs/${jobId}/logs?tail=150`,
    { headers: adminHeaders(token) }
  );
}

export async function createAdminSourceJob(
  token: string,
  payload: {
    source_type: string;
    source_ref?: string;
    mode: "new_drugs" | "enrich";
    priority?: number;
    params?: Record<string, unknown>;
  }
): Promise<{ data: AdminJob }> {
  return requestJson<{ data: AdminJob }>(`${API_BASE}/admin/ingest/jobs/source`, {
    method: "POST",
    headers: adminHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
  });
}

export async function uploadAdminPayload(
  token: string,
  formData: FormData
): Promise<{ preview: UploadPreviewResult; data?: AdminJob }> {
  return requestJson<{ preview: UploadPreviewResult; data?: AdminJob }>(
    `${API_BASE}/admin/ingest/jobs/upload`,
    {
      method: "POST",
      headers: adminHeaders(token),
      body: formData,
    }
  );
}

export async function cancelAdminJob(token: string, jobId: number): Promise<{ data: AdminJob }> {
  return requestJson<{ data: AdminJob }>(`${API_BASE}/admin/ingest/jobs/${jobId}/cancel`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function retryAdminJob(token: string, jobId: number): Promise<{ data: AdminJob }> {
  return requestJson<{ data: AdminJob }>(`${API_BASE}/admin/ingest/jobs/${jobId}/retry`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function pauseAdminWorker(token: string): Promise<{ data: Record<string, string> }> {
  return requestJson<{ data: Record<string, string> }>(`${API_BASE}/admin/ingest/worker/pause`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function resumeAdminWorker(token: string): Promise<{ data: Record<string, string> }> {
  return requestJson<{ data: Record<string, string> }>(`${API_BASE}/admin/ingest/worker/resume`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function publishAdminNow(token: string): Promise<{ message: string }> {
  return requestJson<{ message: string }>(`${API_BASE}/admin/ingest/worker/publish-now`, {
    method: "POST",
    headers: adminHeaders(token),
  });
}

export async function patchAdminWorkerConfig(
  token: string,
  patch: Record<string, unknown>
): Promise<{ data: Record<string, string> }> {
  return requestJson<{ data: Record<string, string> }>(`${API_BASE}/admin/ingest/worker/config`, {
    method: "PATCH",
    headers: adminHeaders(token, { "Content-Type": "application/json" }),
    body: JSON.stringify(patch),
  });
}

export async function downloadAdminReport(
  token: string,
  format: "csv" | "json"
): Promise<void> {
  const resp = await fetch(`${API_BASE}/admin/ingest/reports/export?format=${format}`, {
    headers: adminHeaders(token),
  });
  if (!resp.ok) {
    throw new Error(`Gagal mengunduh laporan (HTTP ${resp.status})`);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `medifinder_ingest_report.${format}`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
