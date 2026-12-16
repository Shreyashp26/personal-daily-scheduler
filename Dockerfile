FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SERVE_FRONTEND=1 \
    FRONTEND_DIR=/app/frontend \
    SCHEDULER_DB=/data/scheduler.db

WORKDIR /app

# Install first so this layer is cached until the dependencies change.
COPY pyproject.toml README.md ./
COPY backend ./backend
RUN pip install --no-cache-dir ".[api]"

COPY frontend ./frontend

# Run as a normal user; the database lives in a volume.
RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser
VOLUME /data

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/tasks/stats')"

# Web app + API on :8000. For the MCP server use the same image:
#   docker run -i --rm -v daylight-data:/data IMAGE daylight-mcp
CMD ["uvicorn", "daylight.main:app", "--host", "0.0.0.0", "--port", "8000"]
