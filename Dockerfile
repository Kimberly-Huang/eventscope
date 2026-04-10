# Root-level Dockerfile used by Railway (build context = repo root).
# Local Docker Compose uses backend/Dockerfile with context: ./backend instead.
FROM python:3.12-slim

WORKDIR /app

# Paths are relative to repo root (Railway's build context)
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
