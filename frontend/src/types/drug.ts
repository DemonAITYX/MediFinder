export interface SparqlAPIResponse<T> {
  status: "success" | "error";
  data: T;
  sparql_query_used: string;
}

export interface DrugSearchItem {
  id: string;
  uri: string;
  name: string;
  brand_names: string[];
  active_ingredients: string[];
  indications: string[];
  therapeutic_class: string | null;
}

export interface DosageInfo {
  adult: string | null;
  child: string | null;
  max_daily: string | null;
  route: string | null;
}

export interface DublinCoreMetadata {
  title: string | null;
  creator: string | null;
  publisher: string | null;
  source: string | null;
  date: string | null;
  language: string | null;
  description: string | null;
}

export interface RelatedDrugItem {
  id: string;
  uri: string;
  name: string;
}

export interface RelatedDrugs {
  same_active_ingredient: RelatedDrugItem[];
  same_therapeutic_class: RelatedDrugItem[];
  potential_interactions: RelatedDrugItem[];
}

export interface DrugDetail {
  id: string;
  uri: string;
  name: string;
  brand_names: string[];
  description: string | null;
  active_ingredients: string[];
  therapeutic_class: string | null;
  dosage: DosageInfo;
  indications: string[];
  side_effects: string[];
  secondary_side_effects: string[];
  dublin_core: DublinCoreMetadata;
  related_drugs: RelatedDrugs;
}

export interface SchemaOrgDrugJsonLd {
  "@context": string;
  "@type": string;
  "@id": string;
  name: string;
  alternateName?: string[];
  description?: string;
  activeIngredient?: string;
  administrationRoute?: string;
  indication?: Array<{ "@type": string; name: string }>;
  warning?: string;
  interactingDrug?: Array<{ "@type": string; name: string }>;
}

export interface ReferencedDrug {
  id: string;
  name: string;
}

export interface ChatResponseData {
  answer: string;
  referenced_drugs: ReferencedDrug[];
  model_used: string;
}
