from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers.admin_ingest import router as admin_ingest_router
from app.routers.chat import router as chat_router
from app.routers.drugs import router as drugs_router

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="API Semantik Obat (MediFinder) berbasis FastAPI, SPARQL 1.1, Apache Jena Fuseki, JSON-LD, dan XML/XPath.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(drugs_router)
app.include_router(chat_router)
app.include_router(admin_ingest_router)
