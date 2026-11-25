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
  drug_category: string | null;
  dosage_form: string | null;
  packaging: string | null;
  het_price_idr: number | null;
  requires_prescription: boolean | null;
  atc_code: string | null;
  drugbank_id: string | null;
}

export interface FarmaplusProfile {
  drug_category: string | null;
  dosage_form: string | null;
  packaging: string | null;
  het_price_idr: number | null;
  requires_prescription: boolean | null;
}

export interface ExternalLinkedData {
  dbpedia_uri: string | null;
  drugbank_id: string | null;
  drugbank_url: string | null;
  atc_code: string | null;
  cas_number: string | null;
  bioavailability: string | null;
  elimination_half_life: string | null;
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
  farmaplus_profile: FarmaplusProfile;
  external_links: ExternalLinkedData;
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
