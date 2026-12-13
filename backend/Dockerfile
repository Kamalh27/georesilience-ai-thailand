# API (FastAPI). Build from the repo root: docker build -f backend/Dockerfile .
FROM python:3.13-slim
# ffmpeg / ffprobe: ground-report videos (metadata stripped, re-encoded if needed)
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/sql ./sql
COPY ml/checkpoints /checkpoints
ENV PRODUCTS_DIR=/data/products CROWD_DIR=/data/crowd CHECKPOINTS_DIR=/checkpoints PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
