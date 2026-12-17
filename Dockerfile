# All Net AI beta: API + inline worker + the web app (PWA) in one container.
#   docker build -t allnet-api .
#   docker run -p 8000:8000 -v allnet-data:/data -e SECRET_KEY=$(openssl rand -hex 32) allnet-api
# ENV=production: the server refuses to start without a strong SECRET_KEY.
# Multi-arch (amd64 + arm64): docker buildx build --platform linux/amd64,linux/arm64 .

# --- Stage 1: Expo web export (static HTML/JS/CSS, architecture-independent) ---
# Pure JS (npm picks the right optional native helpers per arch from the lockfile).
# For faster cross-builds this stage could use `--platform=$BUILDPLATFORM`.
FROM node:22-bookworm-slim AS web
ENV CI=1 \
    EXPO_NO_TELEMETRY=1 \
    NPM_CONFIG_UPDATE_NOTIFIER=false
WORKDIR /mobile
COPY mobile/package.json mobile/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY mobile/ ./
# same-origin: the bundle calls /api/v1/... on whatever host serves it.
RUN EXPO_OFFLINE=1 EXPO_PUBLIC_API_URL=same-origin npx expo export -p web --output-dir dist \
    && test -f dist/index.html

# --- Stage 2: Python API ---
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MPLBACKEND=Agg \
    PORT=8000 \
    DATABASE_URL=sqlite:////data/allnet.db \
    STORAGE_DIR=/data/storage \
    WORKER_INLINE=true \
    WEB_DIST_DIR=/app/web \
    ENV=production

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
COPY --from=web /mobile/dist ./web

RUN useradd --create-home --uid 10001 app && mkdir -p /data && chown -R app /data /app
USER app
VOLUME ["/data"]
EXPOSE 8000

# One worker process: the inline analysis thread lives in it. Scale by running
# `python -m server.worker` containers with WORKER_INLINE=false on the API.
# Client IPs for rate limiting come from TRUST_PROXY_HEADERS (see server/README.md);
# uvicorn only trusts X-Forwarded-* from FORWARDED_ALLOW_IPS (default: localhost).
CMD ["sh", "-c", "uvicorn server.app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips=\"${FORWARDED_ALLOW_IPS:-127.0.0.1}\" --workers 1 --timeout-keep-alive 15 --limit-concurrency 64"]
