import type {
  ChatResponseData,
  DrugDetail,
  DrugReasoningSummary,
  DrugSearchItem,
  DrugSuggestItem,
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
    ...init,
    headers: {
      Accept: "application/json",
      ...(init?.headers ?? {}),
    },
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
  signal?: AbortSignal;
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
  return requestJson<SparqlAPIResponse<DrugSearchItem[]>>(url, {
    signal: params.signal,
  });
}

export async function suggestDrugs(params: {
  q: string;
  source?: string;
  limit?: number;
  signal?: AbortSignal;
}): Promise<SparqlAPIResponse<DrugSuggestItem[]>> {
  const searchParams = new URLSearchParams();
  searchParams.set("q", params.q.trim());
  if (params.source?.trim()) searchParams.set("source", params.source.trim());
  if (params.limit) searchParams.set("limit", String(params.limit));
  return requestJson<SparqlAPIResponse<DrugSuggestItem[]>>(
    `${API_BASE}/drugs/suggest?${searchParams.toString()}`,
    { signal: params.signal }
  );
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
