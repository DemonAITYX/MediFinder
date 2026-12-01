export interface PaginationMeta {
  total: number;
  limit: number;
  offset: number;
  page: number;
  total_pages: number;
  has_next: boolean;
  has_prev: boolean;
}

export interface SparqlAPIResponse<T> {
  status: "success" | "error";
  data: T;
  pagination?: PaginationMeta | null;
  sparql_query_used: string;
  fuzzy_matched?: boolean;
  corrected_terms?: string[];
}

export interface DrugSuggestItem {
  id: string;
  uri: string;
  name: string;
  catalog_source: string | null;
  drug_category: string | null;
  het_price_idr: number | null;
  atc_code: string | null;
  matched_text: string | null;
  match_type: string;
  score: number;
}

export interface DrugSearchItem {
  id: string;
  uri: string;
  name: string;
  catalog_source: string | null;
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
  unii: string | null;
  rxcui: string | null;
  empirical_safety_score: number | null;
  faers_report_count: number | null;
  faers_fatal_count: number | null;
  pharmacologic_epc: string[];
  pharmacologic_moa: string[];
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
  unii: string | null;
  rxcui: string | null;
  spl_set_id: string | null;
  fda_label_url: string | null;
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
  subject?: string | null;
  publisher: string | null;
  source: string | null;
  date: string | null;
  language: string | null;
  description: string | null;
  type?: string | null;
  format?: string | null;
  identifier?: string | null;
  rights?: string | null;
}

export interface AtcLevelItem {
  level: number;
  code: string;
  label: string;
}

export interface PharmacologicClasses {
  epc: string[];
  moa: string[];
  pe: string[];
  cs: string[];
}

export interface FdaLabelMonograph {
  spl_set_id: string | null;
  fda_label_url: string | null;
  mechanism_of_action: string | null;
  clinical_pharmacology: string | null;
  contraindications: string | null;
  warnings: string | null;
  drug_interactions_summary: string | null;
}

export interface RelatedDrugItem {
  id: string;
  uri: string;
  name: string;
}

export interface DetailedInteractionItem {
  target_id: string;
  target_uri: string;
  target_name: string;
  target_drug_id: string | null;
  severity: string;
  description: string;
  source: string;
}

export interface PolypharmacyRiskItem {
  partner_name: string;
  partner_uri: string;
  partner_drug_id: string | null;
  role_pattern: string;
  co_report_count: number;
  serious_count: number;
  death_count: number;
  hospitalization_count: number;
  top_reactions: string[];
}

export interface FaersReactionItem {
  effect: string;
  id_label: string | null;
  meddra_code: string | null;
  meddra_uri: string | null;
  wikidata_uri: string | null;
  report_count: number;
  serious_count: number;
  death_count: number;
  hospitalization_count: number;
}

export interface DemographicReactionItem {
  stratum_type: "age_group" | "sex";
  stratum_value: string;
  strata_total_reports: number;
  effect: string;
  id_label: string | null;
  report_count: number;
  serious_count: number;
}

export interface FaersSafetySummary {
  empirical_safety_score: number | null;
  primary_suspect_reports: number;
  serious_reports: number;
  death_reports: number;
  hospitalization_reports: number;
  life_threatening_reports: number;
  top_reactions: FaersReactionItem[];
  demographics: DemographicReactionItem[];
  polypharmacy_risks: PolypharmacyRiskItem[];
}

export interface RelatedDrugs {
  same_active_ingredient: RelatedDrugItem[];
  same_therapeutic_class: RelatedDrugItem[];
  same_atc_class: RelatedDrugItem[];
  same_pharmacologic_class: RelatedDrugItem[];
  potential_interactions: RelatedDrugItem[];
  detailed_interactions: DetailedInteractionItem[];
}

export interface DrugDetail {
  id: string;
  uri: string;
  name: string;
  catalog_source: string | null;
  brand_names: string[];
  description: string | null;
  mechanism_of_action_id?: string | null;
  active_ingredients: string[];
  therapeutic_class: string | null;
  dosage: DosageInfo;
  indications: string[];
  side_effects: string[];
  secondary_side_effects: string[];
  food_interactions: string[];
  atc_hierarchy: AtcLevelItem[];
  pharmacologic_classes: PharmacologicClasses;
  fda_label: FdaLabelMonograph;
  faers_safety: FaersSafetySummary;
  dublin_core: DublinCoreMetadata;
  farmaplus_profile: FarmaplusProfile;
  external_links: ExternalLinkedData;
  related_drugs: RelatedDrugs;
}

export interface ReactionDrugHit {
  drug_id: string;
  drug_uri: string;
  drug_name: string;
  catalog_source: string | null;
  effect: string;
  id_label: string | null;
  meddra_code: string | null;
  meddra_uri: string | null;
  wikidata_uri: string | null;
  report_count: number;
  serious_count: number;
  death_count: number;
  hospitalization_count: number;
  empirical_safety_score: number | null;
  stratum_info: string | null;
}

export interface InteractionCheckFinding {
  drug_a_id: string;
  drug_a_name: string;
  drug_b_id: string;
  drug_b_name: string;
  kind: "clinical_interaction" | "faers_polypharmacy";
  severity: string;
  role_pattern: string | null;
  description: string;
  source: string;
  co_report_count: number | null;
  death_count: number | null;
  hospitalization_count: number | null;
  top_reactions: string[];
}

export interface InteractionCheckResponseData {
  checked_inputs: string[];
  total_findings: number;
  findings: InteractionCheckFinding[];
}

export interface SchemaOrgDrugJsonLd {
  "@context": string | unknown[] | Record<string, unknown>;
  "@type": string | string[];
  "@id": string;
  name: string;
  alternateName?: string[];
  description?: string;
  activeIngredient?: string;
  administrationRoute?: string;
  indication?: Array<{ "@type": string; "@id"?: string; name: string }>;
  warning?: string;
  interactingDrug?: Array<{ "@type": string; "@id"?: string; name: string }>;
}

export interface ReferencedDrug {
  id: string;
  name: string;
  reason?: string | null;
  requires_prescription?: boolean | null;
  safety_score?: number | null;
}

export interface ChatResponseData {
  answer: string;
  intent_detected?: string;
  retrieval_mode?: string;
  guard_status?: string;
  source_iris?: string[];
  referenced_drugs: ReferencedDrug[];
  recommended_drugs?: ReferencedDrug[];
  avoided_drugs?: ReferencedDrug[];
  model_used: string;
}

export interface TherapeuticGroupItem {
  id: string;
  uri: string;
  label: string;
  drug_count: number;
}

export interface InteractionAskData {
  drug_a: string;
  drug_b: string;
  has_recorded_interaction: boolean;
  open_world_note: string;
}

export interface DrugReasoningSummary {
  drug_id: string;
  drug_uri: string;
  drug_name: string;
  asserted_facts: Record<string, unknown>;
  inferred_relations: {
    superclass_entailment?: string[];
    skos_top_groups_property_path?: string[];
    inverse_diobatiOleh_indications?: string[];
    symmetric_berinteraksiDengan_targets?: string[];
    transitive_memilikiEfekSamaDengan?: string[];
    atc_skos_broader_ancestors?: string[];
  };
  axioms_applied: string[];
}
