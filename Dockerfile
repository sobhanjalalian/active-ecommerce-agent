# Backend + prebuilt UI (frontend/dist). Node is not needed at runtime.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# time zones, so that TZ (docker-compose.yml) sets the clock of the collector's time slots and the day folders
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 active
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api ./api
COPY app ./app
COPY core ./core
COPY migrations ./migrations
COPY alembic.ini ./
COPY frontend/dist ./frontend/dist
COPY data/active_sample.xlsx ./data/active_sample.xlsx
COPY results ./results
RUN mkdir -p data/runtime market_checks backups && chown -R active:active /app
USER active

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health').status==200 else 1)"

# migrations run on first V2 database access; run them explicitly first so failures are visible
CMD ["sh", "-c", "alembic upgrade head && uvicorn api.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
