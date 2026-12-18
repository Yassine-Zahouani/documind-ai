"""Configuration des tests : base SQLite temporaire, LLM et n8n désactivés.

Les variables d'environnement doivent être posées AVANT l'import de l'application,
car la configuration (pydantic-settings) est lue à l'import.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

_tmp = Path(tempfile.mkdtemp(prefix="documind_tests_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(_tmp / "uploads")
os.environ["LLM_ENABLED"] = "false"
os.environ["LLM_PROVIDER"] = "gemini"  # les tests simulent les clients, indépendamment du .env
os.environ["LLM_MODEL"] = ""
os.environ["N8N_WEBHOOK_URL"] = ""
# modèle propre aux tests : même comportement en local et en CI, quel que soit le modèle entraîné sur le poste
os.environ["CLASSIFIER_PATH"] = str(_tmp / "classifier.joblib")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"  # petits documents d'exemple versionnés avec les tests


@pytest.fixture(scope="session")
def client():
    from backend.app.main import app

    with TestClient(app) as c:  # déclenche le lifespan (création des tables, chargement du modèle)
        yield c
