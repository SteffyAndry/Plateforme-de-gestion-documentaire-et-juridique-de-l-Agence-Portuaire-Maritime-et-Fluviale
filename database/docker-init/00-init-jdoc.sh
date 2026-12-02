#!/usr/bin/env bash
set -Eeuo pipefail

: "${POSTGRES_USER:?POSTGRES_USER is required}"
: "${POSTGRES_DB:?POSTGRES_DB is required}"
: "${DB_OWNER_PASSWORD:?DB_OWNER_PASSWORD is required}"
: "${DB_PASSWORD:?DB_PASSWORD is required}"

echo "[JDOC] Creation des roles PostgreSQL..."

psql \
    --username="${POSTGRES_USER}" \
    --dbname="${POSTGRES_DB}" \
    --set=ON_ERROR_STOP=1 \
    --set="owner_pw=${DB_OWNER_PASSWORD}" \
    --set="app_pw=${DB_PASSWORD}" <<'SQL'

CREATE ROLE jdoc_owner
    LOGIN PASSWORD :'owner_pw'
    NOSUPERUSER CREATEDB NOCREATEROLE;

CREATE ROLE jdoc_app
    LOGIN PASSWORD :'app_pw'
    NOSUPERUSER NOCREATEDB NOCREATEROLE;

SQL

echo "[JDOC] Creation de la base jdoc en UTF8 avec locale francaise..."

createdb \
    --username="${POSTGRES_USER}" \
    --owner=jdoc_owner \
    --encoding=UTF8 \
    --template=template0 \
    --locale=fr_FR.UTF-8 \
    jdoc

echo "[JDOC] Roles et base initialises."