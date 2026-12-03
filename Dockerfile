# 1) Yönetim portalı (React + Vite, Akbank CodeWiki tasarım sistemi)
FROM node:20-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY ui/ ./
RUN npm run build

# 2) Python servisleri
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 PYTHONPATH=/app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mcpgw ./mcpgw
COPY mocks ./mocks
COPY scripts ./scripts
COPY idl ./idl
COPY policies ./policies
COPY --from=ui /ui/dist ./ui/dist
