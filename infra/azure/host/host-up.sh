#!/usr/bin/env bash
# Runs on the review machine, as root, from its app folder; deploy.sh copies it there and calls it. Builds
# the shop at REF, starts it, and loads the data when deploy.sh sent some (seed/shop.dump).
# Running it again updates the code and keeps the data, the secrets and the passwords.
#
#   REPO=https://github.com/... REF=<commit> SITE_HOST=<name> OWNER_EMAIL=<address> ./host-up.sh
set -euo pipefail
cd "$(dirname "$0")"
: "${REPO:?}" "${REF:?}" "${SITE_HOST:?}" "${OWNER_EMAIL:?}"

echo "== the code at $REF"
[[ -d src/.git ]] || git clone --quiet --no-checkout "$REPO" src
git -C src fetch --quiet origin "$REF"
git -C src checkout --quiet --force --detach FETCH_HEAD
sha="$(git -C src rev-parse HEAD)"
cp src/compose.prod.yml .
install -m 755 src/tools/ops/backup.sh src/tools/ops/restore-drill.sh .

echo "== building the image"
image="1984-bookstore:$sha"
docker build --quiet --build-arg GIT_SHA="$sha" --build-arg BUILT_AT="$(date -u +%FT%TZ)" -t "$image" src

umask 077   # from here on: secrets. Not before: the image keeps the modes of the files it copies
if [[ ! -s .env ]]; then
  echo "== first run: making the secrets"
  cat > .env <<ENV
APP_ENV=production
SITE_HOST=$SITE_HOST
BOOKSTORE_SECRET_KEY=$(openssl rand -hex 40)
BOOKSTORE_ALLOWED_HOSTS=$SITE_HOST,127.0.0.1,localhost
BOOKSTORE_SITE_URL=https://$SITE_HOST
POSTGRES_PASSWORD=$(openssl rand -hex 24)
BOOKSTORE_PROVIDERS=openlibrary
ENV
fi
if [[ ! -s gate/users ]]; then
  openssl rand -hex 10 > gate-password
  mkdir -p gate
  hash="$(docker run --rm caddy:2-alpine caddy hash-password --plaintext "$(cat gate-password)")"
  echo "review $hash" > gate/users
fi
mkdir -p cards seed
chmod -R a+rX cards seed gate Caddyfile

sed -i '/^BOOKSTORE_IMAGE=/d' .env
echo "BOOKSTORE_IMAGE=$image" >> .env
compose=(docker compose -f compose.prod.yml -f compose.review.yml --env-file .env)

shop() { "${compose[@]}" exec -T app python -m bookstore "$@" </dev/null; }
sql() { "${compose[@]}" exec -T db psql -U bookstore -d "${1:-bookstore}" -At -v ON_ERROR_STOP=1; }

if [[ -s seed/shop.dump ]]; then
  echo "== loading the data"
  "${compose[@]}" up -d db
  # Over TCP: the server that sets up a new database answers on the socket only, then stops.
  for _ in $(seq 1 60); do "${compose[@]}" exec -T db pg_isready -q -h 127.0.0.1 -U bookstore -d bookstore </dev/null && break; sleep 1; done
  # Into a database beside the live one, so a dump that does not restore changes nothing.
  printf '%s\n' 'drop database if exists incoming;' 'create database incoming;' | sql postgres >/dev/null
  "${compose[@]}" exec -T db pg_restore -U bookstore -d incoming --no-owner --exit-on-error < seed/shop.dump
  diff seed/expected <(sql incoming < counts.sql) || { echo "host-up: the restored counts differ from the local shop's" >&2; exit 1; }
  if [[ "$(echo "select to_regclass('books') is not null" | sql)" == t ]]; then
    ./backup.sh before-data
    "${compose[@]}" stop app worker beat
  fi
  printf '%s\n' 'drop database bookstore with (force);' 'alter database incoming rename to bookstore;' | sql postgres >/dev/null
  if [[ -s seed/media.tar ]]; then
    "${compose[@]}" run --rm -T --no-deps app tar -C /data -xf - < seed/media.tar
  fi
  rm -f seed/shop.dump seed/media.tar
fi

echo "== starting"
"${compose[@]}" up -d --remove-orphans
"${compose[@]}" restart caddy >/dev/null 2>&1   # it reads a changed Caddyfile only when it starts
ready=
for _ in $(seq 1 90); do
  if curl -fsS -m 5 http://127.0.0.1:8040/readyz >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [[ -z "$ready" ]]; then
  "${compose[@]}" logs --tail 60 migrate app >&2
  echo "host-up: the app did not become ready" >&2
  exit 1
fi

owner=
if [[ "$(echo 'select count(*) from users' | sql)" == 0 ]]; then
  echo "== making the owner's account"
  owner="$(shop staff add "$OWNER_EMAIL" --role Owner)"
fi

docker image prune -f >/dev/null
echo
echo "data: $(sql < counts.sql | tr '\n' ' ')"
echo "version: $(curl -fsS http://127.0.0.1:8040/version)"
echo "review password (user: review): $(cat gate-password)"
if [[ -n "$owner" ]]; then echo "$owner"; fi
