# Monitoring worker (Sentinel-1 search, OlmoEarth on CPU, PostGIS impact). Build from the repo root:
#   docker build -f ml/Dockerfile .
FROM python:3.13-slim
# libexpat: needed by the GDAL bundled in the rasterio / pyogrio wheels (not in the slim image)
RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY ml/requirements.txt .
# CPU-only PyTorch first, so the requirements below do not pull the CUDA build
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.9.1 \
 && pip install --no-cache-dir -r requirements.txt
COPY ml/floodml ./floodml
COPY ml/scripts ./scripts
COPY ml/checkpoints ./checkpoints
# scenes cache, context downloads, products and the OlmoEarth weights all live on the /data volume
ENV DATA_DIR=/data PRODUCTS_DIR=/data/products HEAD_CHECKPOINT=/app/checkpoints/embunet_s1.pt \
    HF_HOME=/data/hf HOME=/data/home PYTHONUNBUFFERED=1
CMD ["python", "-u", "-m", "floodml.worker", "forever"]
