# The HTTP API (api.py) with Chromium for the PDF step. The web UI in web/ is hosted separately.
FROM python:3.12-slim

# fonts-liberation: metric-compatible with Arial, which the resume stylesheet asks for
RUN apt-get update \
    && apt-get install -y --no-install-recommends chromium fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    CHROME_PATH=/usr/bin/chromium \
    CHROME_FLAGS="--no-sandbox --disable-dev-shm-usage" \
    APPLY_LLM=litellm \
    OUTREACHR_OUT=/data/out \
    DATABASE_URL=sqlite:////data/outreachr.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data/out

EXPOSE 8000
# Set at run time: OUTREACHR_API_TOKEN, OUTREACHR_ALLOWED_ORIGINS, an LLM key and a model id (see README).
CMD ["sh", "-c", "uvicorn api:app --host 0.0.0.0 --port ${PORT:-8000}"]
