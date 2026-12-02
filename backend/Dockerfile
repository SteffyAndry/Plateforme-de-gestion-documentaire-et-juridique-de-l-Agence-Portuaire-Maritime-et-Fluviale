FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app/backend

# Installation de Tesseract OCR et des langues nécessaires.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        tesseract-ocr \
        tesseract-ocr-fra \
        tesseract-ocr-eng \
        tesseract-ocr-osd \
    && rm -rf /var/lib/apt/lists/*

# Installation des dépendances verrouillées du projet.
COPY requirements.lock.txt ./requirements.lock.txt

RUN python -m pip install --no-cache-dir -r requirements.lock.txt \
    && python -m pip install --no-cache-dir gunicorn==27.0.1

# Copie du code backend.
COPY . .

# Création des dossiers de stockage et de journalisation.
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin jdoc \
    && mkdir -p /app/stockage /app/logs \
    && chown jdoc:jdoc /app/stockage /app/logs

# Exécution avec un utilisateur non privilégié.
USER jdoc

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "2", \
     "--timeout", "300", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]