# All Net AI beta API + inline worker in one container.
#   docker build -t allnet-api .
#   docker run -p 8000:8000 -v allnet-data:/data -e SECRET_KEY=change-me allnet-api
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg \
    PORT=8000 \
    DATABASE_URL=sqlite:////data/allnet.db \
    STORAGE_DIR=/data/storage \
    WORKER_INLINE=true

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./requirements.txt
COPY server/requirements.txt ./server/requirements.txt
RUN pip install -r server/requirements.txt

COPY src ./src
COPY server ./server
COPY assets/demo_annotated_clip.mp4 ./assets/demo_annotated_clip.mp4

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown -R app /data /app
USER app
VOLUME ["/data"]
EXPOSE 8000

# One worker process: the inline analysis thread lives in it. Scale by running
# `python -m server.worker` containers with WORKER_INLINE=false on the API.
CMD ["sh", "-c", "uvicorn server.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*' --workers 1"]
