# Hosted API, built from the repo root (same as backend/Dockerfile, for hosts that build at the root).
# No browser here: the Playwright bot runs as an agent on the user's PC, see agent/.
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
ENV STORAGE_BACKEND=db STORAGE_DIR=/tmp/storage
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
