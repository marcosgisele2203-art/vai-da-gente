FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY index.html styles.css app.js config.js sw.js manifest.webmanifest ./
COPY icons/ ./icons/
COPY painel/ ./painel/

EXPOSE 80
CMD ["python", "-m", "uvicorn", "painel.app:app", "--host", "0.0.0.0", "--port", "80"]
