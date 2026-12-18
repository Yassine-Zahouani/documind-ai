"""Point d'entrée FastAPI de DocuMind AI."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator

from .config import settings
from .database import init_db
from .monitoring import publish_model_info
from .routers import documents, misc
from .services.classifier import get_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    get_model()  # charge (ou entraîne) le classifieur au démarrage
    publish_model_info(settings.classifier_path)
    yield


app = FastAPI(
    title="DocuMind AI",
    description="Numérisation et analyse intelligente de documents : OCR, classification, extraction.",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.include_router(documents.router)
app.include_router(misc.router)

# Métriques HTTP (requêtes, statuts, latences par route) + métriques métier, exposées sur /metrics
Instrumentator(excluded_handlers=["/metrics"]).instrument(
    app, latency_lowr_buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30)
).expose(app, include_in_schema=False)


@app.get("/")
def root():
    return {"name": "DocuMind AI", "docs": "/docs"}
