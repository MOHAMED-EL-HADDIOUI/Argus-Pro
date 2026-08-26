# Pinned minor version of the slim base; bump deliberately so image rebuilds
# never silently change the Python runtime underneath a passing build.
FROM python:3.12-slim-bookworm

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Deps first so source edits don't invalidate the wheel layer. constraints.txt
# pins transitive versions to the exact set the suite was validated against.
COPY pyproject.toml README.md constraints.txt ./
COPY src ./src
RUN pip install --no-cache-dir -c constraints.txt .

COPY eval ./eval

# Run as an unprivileged user (no shell needed; read-only app dir).
RUN useradd --system --uid 10001 --no-create-home argus \
    && chown -R argus:argus /app
USER argus

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

CMD ["uvicorn", "--factory", "argus.api.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
