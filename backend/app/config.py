"""Configuration centralisée (variables d'environnement / fichier .env)."""

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent

DEFAULT_MODELS = {
    "gemini": "gemini-3.5-flash-lite",
    "groq": "openai/gpt-oss-20b",  # sorties JSON Schema strictes ; modèle rapide de l'offre gratuite
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # aucun identifiant dans le code : PostgreSQL est configuré par DATABASE_URL (.env, Docker, Azure)
    database_url: str = "sqlite:///./documind.db"
    upload_dir: str = "./storage/uploads"

    ocr_lang: str = "fra+eng"
    tesseract_cmd: str | None = None

    # Fournisseur LLM : "groq" (gratuit, rapide) ou "gemini" (Google AI Studio)
    llm_provider: Literal["gemini", "groq"] = "gemini"
    # Clé Google AI Studio (GEMINI_API_KEY ; GOOGLE_API_KEY accepté aussi)
    gemini_api_key: str | None = Field(None, validation_alias=AliasChoices("gemini_api_key", "google_api_key"))
    groq_api_key: str | None = None
    llm_model: str | None = None  # vide = modèle par défaut du fournisseur (DEFAULT_MODELS)
    llm_enabled: bool = True
    llm_timeout_s: int = 45
    llm_rpm: int = 0  # limite de requêtes/minute (0 = aucune ; 15 pour l'offre gratuite Gemini)

    classifier_path: str = str(BASE_DIR / "ml" / "classifier.joblib")

    n8n_webhook_url: str | None = None
    low_confidence_threshold: float = 0.6

    @model_validator(mode="after")
    def _default_model(self):
        if not self.llm_model:
            self.llm_model = DEFAULT_MODELS[self.llm_provider]
        return self

    @property
    def llm_api_key(self) -> str | None:
        return self.groq_api_key if self.llm_provider == "groq" else self.gemini_api_key

    @property
    def llm_available(self) -> bool:
        return bool(self.llm_enabled and self.llm_api_key)


settings = Settings()
