# HKFUBASE Three-Market Quant Watchboard (LuCI Light)
# Pure Python 3.12 standard library runtime — ZERO pip dependencies.
FROM python:3.12-slim

ENV PYTHONUTF8=1 \
    PYTHONIOENCODING=utf-8 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    WB_ACCESS_PASSWORD="" \
    SEC_USER_AGENT="HKFuBaseWatchboard/2.1 (admin@hkfubase.com)"

WORKDIR /app

# Create runtime directories for mounted config/cache/state/output
RUN mkdir -p /app/config /app/cache /app/state /app/output /app/site

# Copy core Python modules, UI assets, example configs & helper scripts
COPY watchboard.py data_layer.py analytics.py ./
COPY ui/ ./ui/
COPY config/watchlist.example.json config/alerts.example.json config/settings.example.json config/portfolio.example.json ./config/
COPY scripts/refresh.sh ./scripts/refresh.sh
RUN chmod +x /app/scripts/refresh.sh

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=45s --retries=3 \
  CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=4); assert r.status == 200"

CMD ["python", "watchboard.py", "--serve", "--host", "0.0.0.0", "--port", "8765", "--no-browser"]
