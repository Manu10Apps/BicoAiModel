FROM node:22-bookworm-slim

ENV DEBIAN_FRONTEND=noninteractive \
    NEXT_TELEMETRY_DISABLED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BICOX_INTERNAL_API_URL=http://127.0.0.1:8000

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip python3-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/web
COPY bicox-studio/web/package.json bicox-studio/web/package-lock.json ./
RUN npm ci
COPY bicox-studio/web/ ./
RUN npm run build && npm prune --omit=dev

WORKDIR /app/api
COPY bicox-studio/api/requirements.txt ./
RUN python3 -m venv /opt/bicox-venv \
    && /opt/bicox-venv/bin/pip install --no-cache-dir -r requirements.txt
COPY bicox-studio/api/app/ ./app/

ENV PATH="/opt/bicox-venv/bin:${PATH}" \
    PORT=3000

WORKDIR /app
COPY bicox-studio/deploy/start.sh ./start.sh
EXPOSE 3000
CMD ["/bin/bash", "/app/start.sh"]
