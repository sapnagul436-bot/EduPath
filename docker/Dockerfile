# EduPath web + API (Flask served by Gunicorn). Build from the repository root:  docker build -f docker/Dockerfile -t edupath .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install -r /app/backend/requirements.txt

COPY ai_engine /app/ai_engine
COPY backend /app/backend
COPY docker/entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh && useradd --system --no-create-home edupath && chown -R edupath /app
USER edupath

ENV FLASK_ENV=production PORT=8000 WEB_CONCURRENCY=3
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/api/v1/health')" || exit 1
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["web"]
