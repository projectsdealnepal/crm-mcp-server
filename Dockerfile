FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CRM_HOST=0.0.0.0 CRM_PORT=8000 CRM_DB_PATH=/data/crm.db CRM_AUDIT_LOG=/data/audit.jsonl
COPY pyproject.toml README.md ./
COPY crm_mcp ./crm_mcp
RUN pip install --no-cache-dir . && useradd --create-home app && mkdir /data && chown app /data
USER app
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["crm-mcp", "--http"]
