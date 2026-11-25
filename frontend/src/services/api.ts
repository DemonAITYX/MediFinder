import type {
  ChatResponseData,
  DrugDetail,
  DrugSearchItem,
  SchemaOrgDrugJsonLd,
  SparqlAPIResponse,
} from "../types/drug";

const API_BASE = "/api";

async function requestJson<T>(url: string): Promise<T> {
  const response = await fetch(url, {
    headers: { Accept: "application/json" },
  });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const errBody = (await response.json()) as { detail?: string };
      if (errBody.detail) {
        message = errBody.detail;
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
}): Promise<SparqlAPIResponse<DrugSearchItem[]>> {
  const searchParams = new URLSearchParams();
  if (params.q?.trim()) {
    searchParams.set("q", params.q.trim());
  }
  if (params.indication?.trim()) {
    searchParams.set("indication", params.indication.trim());
  }
  if (params.activeIngredient?.trim()) {
    searchParams.set("active_ingredient", params.activeIngredient.trim());
  }
  if (params.category?.trim()) {
    searchParams.set("category", params.category.trim());
  }
  const qs = searchParams.toString();
  const url = `${API_BASE}/drugs/search${qs ? `?${qs}` : ""}`;
  return requestJson<SparqlAPIResponse<DrugSearchItem[]>>(url);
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
  message: string
): Promise<SparqlAPIResponse<ChatResponseData>> {
  const response = await fetch(`${API_BASE}/chat`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ message }),
  });
  if (!response.ok) {
    let errMsg = `HTTP ${response.status}`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) {
        errMsg = body.detail;
      }
    } catch {
      // Abaikan jika bukan JSON
    }
    throw new Error(errMsg);
  }
  return (await response.json()) as SparqlAPIResponse<ChatResponseData>;
}
