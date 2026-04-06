# =================================================================
#  Dockerfile — Smart Plant Monitor Backend
#
#  Build:  docker build -t plant-monitor-backend .
#  Run:    docker run -p 8000:8000 --env-file .env plant-monitor-backend
# =================================================================

# ── Stage 1: Base image ─────────────────────────────────────────
FROM python:3.12-slim

# ── Metadata ────────────────────────────────────────────────────
LABEL maintainer="Smart Plant Monitor"
LABEL description="Backend relay server for IoT plant monitoring"

# ── Environment variables ───────────────────────────────────────
# Don't write .pyc files
ENV PYTHONDONTWRITEBYTECODE=1
# Don't buffer stdout/stderr (important for Docker logging)
ENV PYTHONUNBUFFERED=1

# ── Working directory ───────────────────────────────────────────
WORKDIR /app

# ── Install dependencies first (cached layer) ──────────────────
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Copy application code ──────────────────────────────────────
COPY . .

# ── Expose port ─────────────────────────────────────────────────
EXPOSE 8000

# ── Health check ────────────────────────────────────────────────
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import httpx; r = httpx.get('http://localhost:8000/health'); assert r.status_code == 200"

# ── Run the server ──────────────────────────────────────────────
# IMPORTANT: --workers 1 because WebSocket state is in-memory.
# Multiple workers = multiple ConnectionManager instances = broken.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]