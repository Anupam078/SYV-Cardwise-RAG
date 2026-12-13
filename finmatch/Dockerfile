# FinMatch - single container: API + web UI. Small image, non-root, listens on $PORT (Render sets it).
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY app ./app
COPY data ./data
COPY scripts ./scripts
# Regenerate synthetic data at build time (deterministic seed => identical files) and fail the
# build early if anything is broken.
RUN python scripts/generate_synthetic_data.py > /dev/null \
 && useradd -m appuser && mkdir -p runtime && chown -R appuser /app
USER appuser
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
