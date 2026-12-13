#!/usr/bin/env bash
# Deploy GeoResilience-AI Thailand to a Linux server over SSH (Docker + Compose on the server).
#
#   deploy/deploy.sh <ssh-host>           copy the code, build the images, (re)start the stack
#   deploy/deploy.sh <ssh-host> --data    also replace the server's database, map products and
#                                         context downloads with this machine's (stops api + worker
#                                         while restoring)
#
# The code goes to ~/${REMOTE_DIR} (default apps/georesilience); data to its data/ folder.
# deploy/.env is created on the server on first deploy, with random secrets generated there.
set -euo pipefail

HOST=${1:?usage: deploy/deploy.sh <ssh-host> [--data]}
WITH_DATA=${2:-}
DIR=${REMOTE_DIR:-apps/georesilience}
DB=${FLOODSIGHT_DB:-floodsight}
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"

remote() { ssh -o BatchMode=yes "$HOST" "export DOCKER_HOST=unix:///var/run/docker.sock; cd ~/$DIR && $*"; }
# evaluated on the server: adds the edge overlay when deploy/.env sets EDGE_DYNAMIC_DIR
compose='docker compose -f deploy/compose.yaml $(grep -qE "^EDGE_DYNAMIC_DIR=.+" deploy/.env && echo -f deploy/compose.edge.yaml) --env-file deploy/.env'

echo "==> code -> $HOST:~/$DIR"
ssh -o BatchMode=yes "$HOST" "mkdir -p ~/$DIR/data/products ~/$DIR/data/crowd ~/$DIR/data/raw"
git ls-files -co --exclude-standard | grep -v '^data/' | rsync -az --files-from=- ./ "$HOST:$DIR/"

echo "==> deploy/.env"
remote 'test -f deploy/.env || {
  sed -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" \
      -e "s/^MODERATION_KEY=.*/MODERATION_KEY=$(openssl rand -hex 24)/" \
      -e "s/^APP_UID=.*/APP_UID=$(id -u)/" -e "s/^APP_GID=.*/APP_GID=$(id -g)/" \
      deploy/.env.example > deploy/.env && chmod 600 deploy/.env && echo "created deploy/.env (secrets generated on the server)"; }'

echo "==> build images"
remote "TAG=$(git rev-parse --short HEAD) $compose build"
remote "$compose up -d db"
remote "until $compose exec -T db pg_isready -U postgres -d floodsight -q; do sleep 2; done"

if [[ "$WITH_DATA" == "--data" ]]; then
  dump=$(mktemp -d)/floodsight.dump
  echo "==> dump local database $DB"
  # worldpop: legacy raster table (population now in worldpop_px); unused and unreadable without postgis_raster
  pg_dump -Fc -Z 6 --no-owner --no-acl --exclude-table=public.worldpop -d "$DB" -f "$dump"
  rsync -az --progress "$dump" "$HOST:$DIR/data/floodsight.dump"
  rm -f "$dump"
  echo "==> products, ground-report media, context downloads"
  rsync -az --delete data/products/ "$HOST:$DIR/data/products/"
  rsync -az --delete data/crowd/ "$HOST:$DIR/data/crowd/"
  rsync -az data/raw/ "$HOST:$DIR/data/raw/"
  echo "==> restore database on the server"
  remote "$compose stop api worker 2>/dev/null || true"
  remote "$compose exec -T db dropdb -U postgres --force --if-exists floodsight && \
          $compose exec -T db createdb -U postgres floodsight && \
          $compose exec -T db pg_restore -U postgres -d floodsight --no-owner --exit-on-error < data/floodsight.dump && \
          rm data/floodsight.dump"
else
  echo "==> apply schema (idempotent)"
  for f in backend/sql/00*.sql; do
    remote "$compose exec -T db psql -X -q -v ON_ERROR_STOP=1 -U postgres -d floodsight -c 'SET client_min_messages=warning' -f - < $f"
  done
fi

echo "==> edge route"
remote 'set -a; . deploy/.env; set +a
  if [ -n "${EDGE_DYNAMIC_DIR:-}" ]; then
    : "${PUBLIC_HOST:?set PUBLIC_HOST in deploy/.env}"
    sed -e "s/__HOST__/$PUBLIC_HOST/g" -e "s/__ALIAS__/${EDGE_ALIAS:-georesilience-web}/g" deploy/edge-route.yml \
      > "$EDGE_DYNAMIC_DIR/georesilience.yml.tmp" && mv "$EDGE_DYNAMIC_DIR/georesilience.yml.tmp" "$EDGE_DYNAMIC_DIR/georesilience.yml"
    echo "route $PUBLIC_HOST -> ${EDGE_ALIAS:-georesilience-web}:3000 in $EDGE_DYNAMIC_DIR"
  else echo "no EDGE_DYNAMIC_DIR: web only on ${WEB_BIND:-127.0.0.1}:${WEB_PORT:-3070}"; fi'

echo "==> start"
remote "TAG=$(git rev-parse --short HEAD) $compose up -d"
remote "$compose ps --format 'table {{.Service}}\t{{.Status}}'"
