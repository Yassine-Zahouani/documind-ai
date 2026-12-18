"""Intégration LLM : classification et extraction structurée, via Groq ou Google Gemini.

Fournisseur choisi par LLM_PROVIDER (groq | gemini). Le LLM est optionnel : sans clé API,
l'application fonctionne avec ML + règles. Les sorties sont contraintes par un JSON Schema
(structured output) pour garantir un JSON valide.
Clés gratuites : https://console.groq.com/keys · https://aistudio.google.com/apikey
"""

from __future__ import annotations

import copy
import json
import logging
import re
import threading
import time
from functools import lru_cache

from ..config import settings
from ..monitoring import LLM_CALLS
from .categories import CATEGORIES, DOC_TYPES, fields_for

log = logging.getLogger(__name__)

MAX_CHARS = 30000  # les documents administratifs sont courts ; garde-fou contre les PDF énormes

SYSTEM = (
    "Tu es un assistant d'analyse documentaire. Tu reçois le texte brut d'un document "
    "(souvent issu d'un OCR, donc avec des erreurs possibles). Réponds uniquement à partir "
    "du texte fourni : si une information est absente, renvoie null, n'invente jamais. "
    "Dates au format AAAA-MM-JJ, montants en nombres (point décimal, sans symbole)."
)


# ---------------------------------------------------------------- clients
@lru_cache
def client():
    """Client Google Gemini."""
    from google import genai
    from google.genai import types

    # Délai borné : sans lui, un modèle surchargé (504) bloque l'import plusieurs minutes
    # à cause des tentatives successives. En cas d'échec, le pipeline se replie sur les règles.
    return genai.Client(
        api_key=settings.gemini_api_key,
        http_options=types.HttpOptions(
            timeout=settings.llm_timeout_s * 1000,
            retry_options=types.HttpRetryOptions(attempts=2),
        ),
    )


@lru_cache
def groq_client():
    from groq import Groq

    return Groq(api_key=settings.groq_api_key, timeout=settings.llm_timeout_s, max_retries=1)


# ---------------------------------------------------------------- débit et reprises
_lock = threading.Lock()
_last_call = 0.0
MAX_RETRY_WAIT_S = 65  # au-delà, on abandonne et le pipeline se replie sur les règles


def _throttle() -> None:
    """Espace les appels pour rester sous LLM_RPM requêtes/minute (0 = pas de limite)."""
    global _last_call
    if settings.llm_rpm <= 0:
        return
    with _lock:
        wait = _last_call + 60 / settings.llm_rpm - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call = time.monotonic()


def _retry_delay(exc) -> float | None:
    """Délai d'attente demandé par le fournisseur pour une erreur 429, sinon None (pas de reprise)."""
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status != 429:
        return None
    response = getattr(exc, "response", None)
    header = getattr(response, "headers", {}).get("retry-after") if response is not None else None
    if header:
        try:
            return float(header) + 1
        except ValueError:
            pass
    m = re.search(r"retry in ([\d.]+)s|'retryDelay': '([\d.]+)s'|try again in ([\d.]+)s", str(exc))
    return float(next(g for g in m.groups() if g)) + 1 if m else 30.0


def _call(prompt: str, schema: dict, attempts: int = 3) -> dict:
    for attempt in range(attempts):
        _throttle()
        try:
            out = _generate(prompt, schema)
            LLM_CALLS.labels(settings.llm_provider, "success").inc()
            return out
        except Exception as exc:  # 429 : quota par minute dépassé -> on attend et on réessaie
            delay = _retry_delay(exc)
            LLM_CALLS.labels(settings.llm_provider, "rate_limited" if delay else "error").inc()
            if delay is None or delay > MAX_RETRY_WAIT_S or attempt == attempts - 1:
                raise
            log.info("Quota LLM atteint, nouvel essai dans %.0f s", delay)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def _generate(prompt: str, schema: dict) -> dict:
    return _generate_groq(prompt, schema) if settings.llm_provider == "groq" else _generate_gemini(prompt, schema)


# ---------------------------------------------------------------- Gemini
def _generate_gemini(prompt: str, schema: dict) -> dict:
    from google.genai import types

    resp = client().models.generate_content(
        model=settings.llm_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM,
            temperature=0,  # extraction : on veut des réponses stables
            response_mime_type="application/json",
            response_json_schema=schema,
        ),
    )
    if not resp.text:  # réponse bloquée (filtres de sécurité) ou vide
        reason = resp.candidates[0].finish_reason if resp.candidates else resp.prompt_feedback
        raise RuntimeError(f"Réponse Gemini vide ({reason})")
    return json.loads(resp.text)


# ---------------------------------------------------------------- Groq
_groq_strict_ok = True  # passe à False si le modèle ne gère pas les sorties json_schema


def _generate_groq(prompt: str, schema: dict) -> dict:
    import groq

    global _groq_strict_ok
    strict = copy.deepcopy(schema)
    strict["additionalProperties"] = False  # exigé par le mode strict
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]
    kwargs = dict(model=settings.llm_model, temperature=0)
    if settings.llm_model.startswith("openai/gpt-oss"):
        kwargs["reasoning_effort"] = "low"  # tâche simple : réponse plus rapide
    if _groq_strict_ok:
        try:
            resp = groq_client().chat.completions.create(
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "documind", "schema": strict, "strict": True},
                },
                **kwargs,
            )
        except groq.BadRequestError as exc:
            if "json_schema" not in str(exc) and "response_format" not in str(exc):
                raise
            log.warning("Modèle %s sans sortie json_schema : repli sur le mode JSON", settings.llm_model)
            _groq_strict_ok = False
    if not _groq_strict_ok:  # mode JSON simple : le schéma est donné dans la consigne
        messages[1]["content"] += "\n\nRéponds uniquement par un objet JSON conforme à ce schéma :\n" + json.dumps(
            strict, ensure_ascii=False
        )
        resp = groq_client().chat.completions.create(
            messages=messages, response_format={"type": "json_object"}, **kwargs
        )
    content = resp.choices[0].message.content
    if not content:
        raise RuntimeError(f"Réponse Groq vide ({resp.choices[0].finish_reason})")
    return json.loads(content)


def _truncate(text: str) -> str:
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS] + "\n[...document tronqué...]"


def llm_classify(text: str) -> tuple[str, float]:
    cats = "\n".join(f"- {k} : {v['label']}" for k, v in CATEGORIES.items())
    schema = {
        "type": "object",
        "properties": {
            "doc_type": {"type": "string", "enum": DOC_TYPES},
            "confidence": {"type": "number"},
        },
        "required": ["doc_type", "confidence"],
    }
    out = _call(
        f"Catégories possibles :\n{cats}\n\nIdentifie la catégorie du document ci-dessous et donne "
        f"une confiance entre 0 et 1.\n\n<document>\n{_truncate(text)}\n</document>",
        schema,
    )
    doc_type = out["doc_type"] if out.get("doc_type") in DOC_TYPES else "autre"
    return doc_type, max(0.0, min(1.0, float(out.get("confidence", 0))))


NUMERIC_HINT = ("montant", "nombre")


def _field_schema(desc: str) -> dict:
    if any(h in desc.lower() for h in NUMERIC_HINT) and "trouvés" not in desc:
        return {"type": ["number", "null"], "description": desc}
    if "trouvé" in desc.lower() or desc.lower().startswith("adresses e-mail"):
        return {"type": "array", "items": {"type": "string"}, "description": desc}
    return {"type": ["string", "null"], "description": desc}


def llm_extract(text: str, doc_type: str) -> dict:
    fields = fields_for(doc_type)
    schema = {
        "type": "object",
        "properties": {k: _field_schema(d) for k, d in fields.items()},
        "required": list(fields),
    }
    listing = "\n".join(f"- {k} : {d}" for k, d in fields.items())
    return _call(
        f"Type de document : {CATEGORIES.get(doc_type, CATEGORIES['autre'])['label']}.\n"
        f"Extrais les champs suivants :\n{listing}\n\n<document>\n{_truncate(text)}\n</document>",
        schema,
    )
