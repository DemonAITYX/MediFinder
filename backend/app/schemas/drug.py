from typing import Any, Literal

from pydantic import BaseModel, Field


class PaginationMeta(BaseModel):
    total: int
    limit: int
    offset: int
    page: int
    total_pages: int
    has_next: bool
    has_prev: bool


class SparqlAPIResponse(BaseModel):
    """Format response JSON standar untuk seluruh endpoint API MediFinder."""

    status: Literal["success", "error"]
    data: Any
    pagination: PaginationMeta | None = None
    fuzzy_matched: bool = False
    corrected_terms: list[str] = Field(default_factory=list)
    sparql_query_used: str


class DrugSuggestItem(BaseModel):
    id: str
    uri: str
    name: str
    catalog_source: str | None = None
    drug_category: str | None = None
    het_price_idr: int | None = None
    atc_code: str | None = None
    matched_text: str | None = None
    match_type: Literal["exact", "prefix", "contains", "token", "fuzzy"] = "contains"
    score: float = 1.0


class HealthData(BaseModel):
    fastapi: str
    fuseki: Literal["connected", "disconnected"]
    fuseki_detail: str
    fuseki_endpoint: str


class DrugSearchItem(BaseModel):
    id: str
    uri: str
    name: str
    catalog_source: str | None = None
    brand_names: list[str] = Field(default_factory=list)
    active_ingredients: list[str] = Field(default_factory=list)
    indications: list[str] = Field(default_factory=list)
    therapeutic_class: str | None = None
    drug_category: str | None = None
    dosage_form: str | None = None
    packaging: str | None = None
    het_price_idr: int | None = None
    requires_prescription: bool | None = None
    atc_code: str | None = None
    drugbank_id: str | None = None
    unii: str | None = None
    rxcui: str | None = None
    empirical_safety_score: float | None = None
    faers_report_count: int | None = None
    faers_fatal_count: int | None = None
    pharmacologic_epc: list[str] = Field(default_factory=list)
    pharmacologic_moa: list[str] = Field(default_factory=list)


class FarmaplusProfile(BaseModel):
    drug_category: str | None = None
    dosage_form: str | None = None
    packaging: str | None = None
    het_price_idr: int | None = None
    requires_prescription: bool | None = None


class ExternalLinkedData(BaseModel):
    dbpedia_uri: str | None = None
    drugbank_id: str | None = None
    drugbank_url: str | None = None
    atc_code: str | None = None
    cas_number: str | None = None
    unii: str | None = None
    rxcui: str | None = None
    spl_set_id: str | None = None
    fda_label_url: str | None = None
    bioavailability: str | None = None
    elimination_half_life: str | None = None


class DosageInfo(BaseModel):
    adult: str | None = None
    child: str | None = None
    max_daily: str | None = None
    route: str | None = None


class DublinCoreMetadata(BaseModel):
    title: str | None = None
    creator: str | None = None
    subject: str | None = None
    publisher: str | None = None
    source: str | None = None
    date: str | None = None
    language: str | None = None
    description: str | None = None
    type: str | None = None
    format: str | None = None
    identifier: str | None = None
    rights: str | None = None


class AtcLevelItem(BaseModel):
    level: int
    code: str
    label: str


class PharmacologicClasses(BaseModel):
    epc: list[str] = Field(default_factory=list)
    moa: list[str] = Field(default_factory=list)
    pe: list[str] = Field(default_factory=list)
    cs: list[str] = Field(default_factory=list)


class FdaLabelMonograph(BaseModel):
    spl_set_id: str | None = None
    fda_label_url: str | None = None
    mechanism_of_action: str | None = None
    clinical_pharmacology: str | None = None
    contraindications: str | None = None
    warnings: str | None = None
    drug_interactions_summary: str | None = None


class RelatedDrugItem(BaseModel):
    id: str
    uri: str
    name: str


class DetailedInteractionItem(BaseModel):
    target_id: str
    target_uri: str
    target_name: str
    target_drug_id: str | None = None
    severity: str
    description: str
    source: str


class PolypharmacyRiskItem(BaseModel):
    partner_name: str
    partner_uri: str
    partner_drug_id: str | None = None
    role_pattern: str
    co_report_count: int = 0
    serious_count: int = 0
    death_count: int = 0
    hospitalization_count: int = 0
    top_reactions: list[str] = Field(default_factory=list)


class FaersReactionItem(BaseModel):
    effect: str
    id_label: str | None = None
    meddra_code: str | None = None
    meddra_uri: str | None = None
    wikidata_uri: str | None = None
    report_count: int = 0
    serious_count: int = 0
    death_count: int = 0
    hospitalization_count: int = 0


class DemographicReactionItem(BaseModel):
    stratum_type: Literal["age_group", "sex"]
    stratum_value: str
    strata_total_reports: int = 0
    effect: str
    id_label: str | None = None
    report_count: int = 0
    serious_count: int = 0


class FaersSafetySummary(BaseModel):
    empirical_safety_score: float | None = None
    primary_suspect_reports: int = 0
    serious_reports: int = 0
    death_reports: int = 0
    hospitalization_reports: int = 0
    life_threatening_reports: int = 0
    top_reactions: list[FaersReactionItem] = Field(default_factory=list)
    demographics: list[DemographicReactionItem] = Field(default_factory=list)
    polypharmacy_risks: list[PolypharmacyRiskItem] = Field(default_factory=list)


class RelatedDrugs(BaseModel):
    same_active_ingredient: list[RelatedDrugItem] = Field(default_factory=list)
    same_therapeutic_class: list[RelatedDrugItem] = Field(default_factory=list)
    same_atc_class: list[RelatedDrugItem] = Field(default_factory=list)
    same_pharmacologic_class: list[RelatedDrugItem] = Field(default_factory=list)
    potential_interactions: list[RelatedDrugItem] = Field(default_factory=list)
    detailed_interactions: list[DetailedInteractionItem] = Field(default_factory=list)


class DrugDetail(BaseModel):
    id: str
    uri: str
    name: str
    catalog_source: str | None = None
    brand_names: list[str] = Field(default_factory=list)
    description: str | None = None
    mechanism_of_action_id: str | None = None
    active_ingredients: list[str] = Field(default_factory=list)
    therapeutic_class: str | None = None
    dosage: DosageInfo = Field(default_factory=DosageInfo)
    indications: list[str] = Field(default_factory=list)
    side_effects: list[str] = Field(default_factory=list)
    secondary_side_effects: list[str] = Field(default_factory=list)
    food_interactions: list[str] = Field(default_factory=list)
    atc_hierarchy: list[AtcLevelItem] = Field(default_factory=list)
    pharmacologic_classes: PharmacologicClasses = Field(default_factory=PharmacologicClasses)
    fda_label: FdaLabelMonograph = Field(default_factory=FdaLabelMonograph)
    faers_safety: FaersSafetySummary = Field(default_factory=FaersSafetySummary)
    dublin_core: DublinCoreMetadata = Field(default_factory=DublinCoreMetadata)
    farmaplus_profile: FarmaplusProfile = Field(default_factory=FarmaplusProfile)
    external_links: ExternalLinkedData = Field(default_factory=ExternalLinkedData)
    related_drugs: RelatedDrugs = Field(default_factory=RelatedDrugs)


class ReactionDrugHit(BaseModel):
    drug_id: str
    drug_uri: str
    drug_name: str
    catalog_source: str | None = None
    effect: str
    id_label: str | None = None
    meddra_code: str | None = None
    meddra_uri: str | None = None
    wikidata_uri: str | None = None
    report_count: int = 0
    serious_count: int = 0
    death_count: int = 0
    hospitalization_count: int = 0
    empirical_safety_score: float | None = None
    stratum_info: str | None = None


class InteractionCheckRequest(BaseModel):
    drug_ids: list[str] = Field(..., min_length=2, max_length=10)


class InteractionCheckFinding(BaseModel):
    drug_a_id: str
    drug_a_name: str
    drug_b_id: str
    drug_b_name: str
    kind: Literal["clinical_interaction", "faers_polypharmacy"]
    severity: str
    role_pattern: str | None = None
    description: str
    source: str
    co_report_count: int | None = None
    death_count: int | None = None
    hospitalization_count: int | None = None
    top_reactions: list[str] = Field(default_factory=list)


class TherapeuticGroupItem(BaseModel):
    id: str
    uri: str
    label: str
    drug_count: int = 0


class InteractionAskData(BaseModel):
    drug_a: str
    drug_b: str
    has_recorded_interaction: bool
    open_world_note: str


class DrugReasoningSummary(BaseModel):
    drug_id: str
    drug_uri: str
    drug_name: str
    asserted_facts: dict[str, Any] = Field(default_factory=dict)
    inferred_relations: dict[str, Any] = Field(default_factory=dict)
    axioms_applied: list[str] = Field(default_factory=list)


class QualityAnalyticsData(BaseModel):
    total_drugs: int = 0
    ioni_curated_count: int = 0
    fda_spl_localized_count: int = 0
    openfda_count: int = 0
    missing_atc_count: int = 0
    missing_dosage_count: int = 0
    missing_moa_id_ioni_count: int = 0
    missing_interactions_count: int = 0
    by_therapeutic_group: list[TherapeuticGroupItem] = Field(default_factory=list)
