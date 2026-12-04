FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Confia no endereço do cliente repassado pelo proxy da rede interna (Traefik do EasyPanel).
ENV FORWARDED_ALLOW_IPS="127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fd00::/8"

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY index.html styles.css app.js config.js sw.js manifest.webmanifest ./
COPY icons/ ./icons/
COPY painel/ ./painel/

EXPOSE 80
CMD ["python", "-m", "uvicorn", "painel.app:app", "--host", "0.0.0.0", "--port", "80", "--proxy-headers"]
