from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.services.graphrag_service import graphrag_service

router = APIRouter(prefix="/api", tags=["chat"])


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=12000)

    @field_validator("content", mode="before")
    @classmethod
    def _normalize_content(cls, value: object) -> object:
        if isinstance(value, str):
            trimmed = value.strip()
            if len(trimmed) > 4000:
                return trimmed[:4000]
            return trimmed
        return value


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    history: list[ChatHistoryItem] = Field(default_factory=list)

    @field_validator("message", mode="before")
    @classmethod
    def _strip_message(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("history", mode="before")
    @classmethod
    def _sanitize_history(cls, value: object) -> object:
        if not isinstance(value, list):
            return []
        cleaned: list[dict[str, str]] = []
        for item in value[-10:]:
            if isinstance(item, dict):
                role = item.get("role")
                raw_content = item.get("content")
                if role in ("user", "assistant") and isinstance(raw_content, str):
                    content = raw_content.strip()
                    if content:
                        cleaned.append({"role": role, "content": content[:2000]})
            elif isinstance(item, ChatHistoryItem):
                content = item.content.strip()
                if content:
                    cleaned.append({"role": item.role, "content": content[:2000]})
        return cleaned


class ReferencedDrugSchema(BaseModel):
    id: str
    name: str
    reason: str | None = None
    requires_prescription: bool | None = None
    safety_score: float | None = None


class ChatResponseData(BaseModel):
    answer: str
    intent_detected: str = "drug_info"
    retrieval_mode: str = "hybrid_graphrag"
    guard_status: str = "deterministic_template"
    source_iris: list[str] = Field(default_factory=list)
    referenced_drugs: list[ReferencedDrugSchema] = Field(default_factory=list)
    recommended_drugs: list[ReferencedDrugSchema] = Field(default_factory=list)
    avoided_drugs: list[ReferencedDrugSchema] = Field(default_factory=list)
    model_used: str


class ChatAPIResponse(BaseModel):
    status: str
    data: ChatResponseData
    sparql_query_used: str


@router.post("/chat", response_model=ChatAPIResponse)
async def chat_with_graphrag(payload: ChatRequest) -> ChatAPIResponse:
    """Menjawab pertanyaan & menyarankan obat berbasis GraphRAG v2 (SPARQL Fuseki + Safety Check + Gemini)."""
    try:
        result = await graphrag_service.answer_question(
            payload.message,
            history=[h.model_dump() for h in payload.history],
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    def _to_schema(items: list) -> list[ReferencedDrugSchema]:
        return [
            ReferencedDrugSchema(
                id=d.id,
                name=d.name,
                reason=getattr(d, "reason", None),
                requires_prescription=getattr(d, "requires_prescription", None),
                safety_score=getattr(d, "safety_score", None),
            )
            for d in items
        ]

    return ChatAPIResponse(
        status="success",
        data=ChatResponseData(
            answer=result.answer,
            intent_detected=getattr(result, "intent_detected", "drug_info"),
            retrieval_mode=getattr(result, "retrieval_mode", "hybrid_graphrag"),
            guard_status=getattr(result, "guard_status", "deterministic_template"),
            source_iris=list(getattr(result, "source_iris", []) or []),
            referenced_drugs=_to_schema(result.referenced_drugs),
            recommended_drugs=_to_schema(getattr(result, "recommended_drugs", [])),
            avoided_drugs=_to_schema(getattr(result, "avoided_drugs", [])),
            model_used=result.model_used,
        ),
        sparql_query_used=result.sparql_query_used,
    )
