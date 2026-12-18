"""Notification n8n : envoie un événement au webhook configuré (non bloquant)."""

from __future__ import annotations

import logging

import httpx

from ..config import settings

log = logging.getLogger(__name__)


def notify(event: str, payload: dict) -> None:
    if not settings.n8n_webhook_url:
        return
    try:
        httpx.post(settings.n8n_webhook_url, json={"event": event, **payload}, timeout=5)
    except Exception as exc:  # n8n indisponible : ne doit jamais bloquer le traitement
        log.warning("Webhook n8n injoignable : %s", exc)
