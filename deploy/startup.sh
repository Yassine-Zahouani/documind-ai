#!/bin/bash
# Commande de démarrage Azure App Service (Linux, Python).
# L'image Python d'App Service ne contient pas Tesseract : il est installé au démarrage du conteneur
# (une seule fois par conteneur ; les PDF avec couche texte fonctionnent même sans lui).
set -e

if ! command -v tesseract >/dev/null 2>&1; then
  echo "Installation de Tesseract OCR..."
  (apt-get update -qq && apt-get install -y -qq --no-install-recommends tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng >/dev/null) \
    || echo "Tesseract indisponible : l'OCR des images sera désactivé"
fi

mkdir -p /home/data/uploads
exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
