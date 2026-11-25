from typing import Any, Literal

from pydantic import BaseModel, Field


class SparqlAPIResponse(BaseModel):
    """Format response JSON standar untuk seluruh endpoint API MediFinder."""

    status: Literal["success", "error"]
    data: Any
    sparql_query_used: str


class HealthData(BaseModel):
    fastapi: str
    fuseki: Literal["connected", "disconnected"]
    fuseki_detail: str
    fuseki_endpoint: str


class DrugSearchItem(BaseModel):
    id: str
    uri: str
    name: str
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
    publisher: str | None = None
    source: str | None = None
    date: str | None = None
    language: str | None = None
    description: str | None = None


class RelatedDrugItem(BaseModel):
    id: str
    uri: str
    name: str


class RelatedDrugs(BaseModel):
    same_active_ingredient: list[RelatedDrugItem] = Field(default_factory=list)
    same_therapeutic_class: list[RelatedDrugItem] = Field(default_factory=list)
    potential_interactions: list[RelatedDrugItem] = Field(default_factory=list)


class DrugDetail(BaseModel):
    id: str
    uri: str
    name: str
    brand_names: list[str] = Field(default_factory=list)
    description: str | None = None
    active_ingredients: list[str] = Field(default_factory=list)
    therapeutic_class: str | None = None
    dosage: DosageInfo = Field(default_factory=DosageInfo)
    indications: list[str] = Field(default_factory=list)
    side_effects: list[str] = Field(default_factory=list)
    secondary_side_effects: list[str] = Field(default_factory=list)
    dublin_core: DublinCoreMetadata = Field(default_factory=DublinCoreMetadata)
    farmaplus_profile: FarmaplusProfile = Field(default_factory=FarmaplusProfile)
    external_links: ExternalLinkedData = Field(default_factory=ExternalLinkedData)
    related_drugs: RelatedDrugs = Field(default_factory=RelatedDrugs)
