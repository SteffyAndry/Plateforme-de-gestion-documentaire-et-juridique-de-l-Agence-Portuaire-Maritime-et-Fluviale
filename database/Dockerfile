FROM postgres:17-bookworm

# Locale française et extensions PostgreSQL nécessaires à JDoc.
RUN apt-get update \
    && apt-get install -y --no-install-recommends locales postgresql-contrib-17 \
    && sed -i '/^# fr_FR.UTF-8 UTF-8/s/^# //' /etc/locale.gen \
    && locale-gen fr_FR.UTF-8 \
    && rm -rf /var/lib/apt/lists/*

ENV LANG=fr_FR.UTF-8
ENV LC_ALL=fr_FR.UTF-8

COPY docker-post-restore.sql /opt/jdoc-db/post-restore.sql
COPY docker-init/00-init-jdoc.sh /docker-entrypoint-initdb.d/00-init-jdoc.sh

RUN chmod 0555 /docker-entrypoint-initdb.d/00-init-jdoc.sh