"""Point d'entrée FastAPI de DocuMind AI."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .database import init_db
from .routers import documents, misc
from .services.classifier import get_model

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    get_model()  # charge (ou entraîne) le classifieur au démarrage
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


@app.get("/")
def root():
    return {"name": "DocuMind AI", "docs": "/docs"}
