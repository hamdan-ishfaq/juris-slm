#!/bin/sh
set -eu

UPLOADS_DIR="/app/src/data/uploads"
BRANDING_DIR="/app/src/data/branding"
CORPUS_DIR="/app/src/data/corpus_uploads"
CACHE_DIR="/home/juris/.cache/huggingface"

mkdir -p "$UPLOADS_DIR" "$BRANDING_DIR" "$CORPUS_DIR" "$CACHE_DIR"

# Migrations don't run here: the app's database role can't change the schema. See the "migrate" compose service.

# Named volumes may be root-owned from prior root containers — fix once at start.
if [ "$(id -u)" = "0" ]; then
  python -c "import slowapi" 2>/dev/null || pip install --no-cache-dir 'slowapi>=0.1.9,<0.2.0'
  chown -R juris:juris "$UPLOADS_DIR" "$BRANDING_DIR" "$CORPUS_DIR" "$CACHE_DIR" 2>/dev/null || true
  exec gosu juris "$@"
fi

exec "$@"
