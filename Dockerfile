# Image unique pour l'API, le serveur MCP, l'interface, MLflow et l'ingestion (CPU).
FROM python:3.13-slim

# Bibliotheques systeme demandees par OpenCV (OCR docTR)
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
# Sans les outils de benchmark, de test et de rendu ; torch sans CUDA.
RUN grep -vE "^(easyocr|playwright|markdown|pytest)" requirements.txt > /tmp/requirements.txt \
 && pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r /tmp/requirements.txt

COPY config/ config/
COPY prompts/ prompts/
COPY corpus/ corpus/
COPY eval/photos/ eval/photos/
COPY scripts/ scripts/
COPY src/ src/

RUN useradd --create-home maintidoc && mkdir -p data /mlflow /home/maintidoc/.cache \
 && chown -R maintidoc data /mlflow /home/maintidoc/.cache
USER maintidoc
ENV PYTHONUNBUFFERED=1 PYTHONPATH=/app
