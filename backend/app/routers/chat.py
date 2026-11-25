from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.graphrag_service import graphrag_service

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)


class ReferencedDrugSchema(BaseModel):
    id: str
    name: str


class ChatResponseData(BaseModel):
    answer: str
    referenced_drugs: list[ReferencedDrugSchema] = Field(default_factory=list)
    model_used: str


class ChatAPIResponse(BaseModel):
    status: str
    data: ChatResponseData
    sparql_query_used: str


@router.post("/chat", response_model=ChatAPIResponse)
async def chat_with_graphrag(payload: ChatRequest) -> ChatAPIResponse:
    """Menjawab pertanyaan obat berbasis GraphRAG (SPARQL Fuseki + Gemini)."""
    try:
        result = await graphrag_service.answer_question(payload.message)
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return ChatAPIResponse(
        status="success",
        data=ChatResponseData(
            answer=result.answer,
            referenced_drugs=[
                ReferencedDrugSchema(id=d.id, name=d.name)
                for d in result.referenced_drugs
            ],
            model_used=result.model_used,
        ),
        sparql_query_used=result.sparql_query_used,
    )
