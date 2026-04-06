# =================================================================
#  Dockerfile — Smart Plant Monitor Backend (Render)
#
#  Render-specific notes:
#    - Render injects a PORT env var at runtime (e.g., 10000)
#    - The app MUST listen on 0.0.0.0:$PORT
#    - Render provides HTTPS termination automatically
#    - Do NOT hardcode the port
# =================================================================

# ── Base Image ──────────────────────────────────────────────────
FROM python:3.12-slim

# ── Metadata ────────────────────────────────────────────────────
LABEL maintainer="Smart Plant Monitor"
LABEL description="Backend relay server for IoT plant monitoring (Render)"

# ── Environment variables ───────────────────────────────────────
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# ── Default PORT (Render overrides this at runtime) ─────────────
ENV PORT=8000

# ── Working directory ───────────────────────────────────────────
WORKDIR /app

# ── Install dependencies first (cached layer) ──────────────────
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# ── Copy application code ──────────────────────────────────────
COPY . .

# ── Expose (informational — Render uses PORT env var) ──────────
EXPOSE ${PORT}

# ── Run the server ──────────────────────────────────────────────
#
#  CRITICAL RENDER NOTES:
#    1. MUST use shell form (not JSON array) so $PORT is expanded
#       JSON form: ["uvicorn", ...] does NOT expand $PORT
#       Shell form: uvicorn ... $PORT   DOES expand $PORT
#
#    2. --workers 1 because WebSocket state is in-memory
#
#    3. Render's health check hits the root URL by default
#       Our / and /health endpoints handle this
#
CMD uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1