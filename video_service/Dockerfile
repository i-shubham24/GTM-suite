FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    chromium \
    ffmpeg \
    fonts-liberation \
    libasound2 \
    libatk-bridge2.0-0 \
    libatk1.0-0 \
    libcairo2 \
    libcups2 \
    libdbus-1-3 \
    libdrm2 \
    libgbm1 \
    libgtk-3-0 \
    libnspr4 \
    libnss3 \
    libpango-1.0-0 \
    libx11-6 \
    libx11-xcb1 \
    libxcb1 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libxshmfence1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/video_service

COPY package.json package-lock.json ./
RUN npm ci

COPY tsconfig.json remotion.config.ts ./
COPY src ./src
COPY public ./public
COPY samples ./samples

RUN npm run typecheck

ENV VIDEO_SERVICE_HOST=0.0.0.0 \
    VIDEO_SERVICE_PORT=3123 \
    MEDIA_ROOT=/data/media \
    RENDER_OUT_DIR=/data/renders/video \
    REMOTION_BROWSER_EXECUTABLE=/usr/bin/chromium

EXPOSE 3123

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:' + (process.env.VIDEO_SERVICE_PORT || 3123) + '/health').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"

CMD ["npm", "run", "server"]
