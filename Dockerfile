# ---- build the web app
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# ---- runtime: API + scraper + built UI
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    EVENTS_DB=/data/events.db REFRESH_HOURS=24 PORT=8000
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY scraper/ scraper/
COPY server/ server/
COPY --from=web /web/dist web/dist
# ship the committed snapshot so the app has events immediately; the refresher replaces it daily
COPY data/events.db /data/events.db
RUN useradd -r -u 10001 app && chown -R app /data
USER app
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import json,urllib.request,sys; j=json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/health')); sys.exit(0 if j.get('ok') and (j.get('fresh') or j.get('refreshing')) else 1)"
CMD ["sh", "-c", "uvicorn server.app:app --host 0.0.0.0 --port ${PORT}"]
