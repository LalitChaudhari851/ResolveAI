# Isolated synthetic demo. Never run against a legacy store.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt constraints.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt -c constraints.txt
COPY src src
COPY migrations migrations
COPY alembic.ini api.py app.py LICENSE ./
EXPOSE 8501
# Only the disposable default database is initialized here. External DBs require explicit setup.
CMD ["sh","-c","set -e; if [ -z \"$RESOLVE_DATABASE_URL\" ]; then python -m alembic upgrade head; python -m src.backend.seed; fi; exec streamlit run app.py --server.port=8501 --server.address=0.0.0.0"]
