#!/usr/bin/env bash
# Day-to-day operation of a PokerLab server (docs/operations.md). Run it on the server:
#
#   ./deploy/pokerlab.sh init DOMAIN     write deploy/pokerlab.env, password-protected
#   ./deploy/pokerlab.sh password        new staging password (signs everyone out)
#   ./deploy/pokerlab.sh deploy          back up, build this commit, start it, wait until healthy
#   ./deploy/pokerlab.sh rollback [TAG]  start the previous release (or TAG) again
#   ./deploy/pokerlab.sh status          releases, containers, disk
#   ./deploy/pokerlab.sh check           health check; reports to POKERLAB_PING_URL if set
#   ./deploy/pokerlab.sh offsite         copy backups to POKERLAB_OFFSITE with rclone
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
ENV_FILE=deploy/pokerlab.env
STATE=deploy/.state
RCLONE=rclone/rclone:1
CADDY=caddy:2.11-alpine
DISK_LIMIT=${POKERLAB_DISK_LIMIT:-85}   # percent used that counts as a problem
OFFSITE_MAX_AGE=50  # hours

die() { echo "error: $*" >&2; exit 1; }
need_env() { [ -f "$ENV_FILE" ] || die "$ENV_FILE is missing; run: $0 init DOMAIN"; }
dc() { docker compose --env-file "$ENV_FILE" "$@"; }

get() { # the last value of a setting, without quotes
  { grep -E "^$1=" "$ENV_FILE" || true; } | tail -1 | cut -d= -f2- | sed "s/^'\(.*\)'\$/\1/"
}
put() { # replace a setting (single quotes: Compose must not expand "$" in it)
  local tmp; tmp=$(mktemp "$ENV_FILE.XXXXXX")
  grep -vE "^$1=" "$ENV_FILE" >"$tmp" || true
  printf "%s='%s'\n" "$1" "$2" >>"$tmp"
  mv "$tmp" "$ENV_FILE"
}

new_password() {
  local pw hash
  docker image inspect "$CADDY" >/dev/null 2>&1 || ./deploy/pull.sh "$CADDY" >&2
  pw=$(openssl rand -hex 12)   # 96 random bits: no guessing, so a cheap hash is enough
  hash=$(printf '%s\n' "$pw" | docker run --rm -i "$CADDY" caddy hash-password --algorithm bcrypt --bcrypt-cost 10)
  case "$hash" in '$2'*) ;; *) die "could not hash the password" ;; esac
  put POKERLAB_STAGING_USER "${1:-tester}"
  put POKERLAB_STAGING_HASH "$hash"
  put POKERLAB_STAGING_COOKIE "$(openssl rand -hex 32)"
  echo "Staging sign-in (shown once; only its hash is stored):"
  echo "  user:     ${1:-tester}"
  echo "  password: $pw"
}

cmd_init() {
  [ $# -eq 1 ] || die "usage: $0 init DOMAIN"
  [ ! -e "$ENV_FILE" ] || die "$ENV_FILE exists already; edit it, or use: $0 password"
  cp deploy/public.env.example "$ENV_FILE"
  put POKERLAB_DOMAIN "$1"
  put POKERLAB_ACCESS staging
  new_password
}

cmd_password() {
  need_env
  new_password "$(get POKERLAB_STAGING_USER)"
  if [ -n "$(dc ps -q caddy)" ]; then dc up -d --no-build --no-deps caddy; fi
}

start() { # start release $1 and wait until it is healthy
  put POKERLAB_IMAGE_TAG "$1"
  dc up -d --no-build --remove-orphans --wait --wait-timeout 240 || return 1
  # A changed Caddyfile is not noticed by Compose.
  dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1 || return 1
  # Only releases that became healthy are ever offered for a rollback.
  mkdir -p "$STATE"
  echo "$1" >"$STATE/healthy"
}

cmd_deploy() {
  need_env
  local tag old
  [ -z "$(git status --porcelain)" ] || die "uncommitted changes here; a release must be a commit"
  tag=$(git rev-parse --short=12 HEAD)
  old=$(cat "$STATE/healthy" 2>/dev/null || true)
  if [ -n "$(dc ps -q --status running backup)" ]; then
    echo "Backing up first ..."
    dc exec -T backup python -m pokerlab.backup create
  fi
  echo "Building $tag ..."
  # Newest base images first, so that the build itself needs nothing from the registry.
  ./deploy/pull.sh --base || die "the base images could not be downloaded; nothing was changed"
  docker build -t "pokerlab:$tag" .
  ./deploy/pull.sh "$CADDY" || echo "could not check for a newer Caddy; keeping the present one"
  mkdir -p "$STATE"
  if [ -n "$old" ] && [ "$old" != "$tag" ]; then echo "$old" >"$STATE/previous"; fi
  if ! start "$tag"; then
    dc logs --tail 40 app caddy || true
    die "$tag did not become healthy.${old:+ Go back with: $0 rollback}"
  fi
  # Keep this release and the previous one; drop older images and old build layers.
  docker image ls pokerlab --format '{{.Tag}}' | while read -r t; do
    case "$t" in "$tag" | "$(cat "$STATE/previous" 2>/dev/null)" | "<none>") ;;
      *) docker image rm "pokerlab:$t" >/dev/null 2>&1 || true ;;
    esac
  done
  docker image prune -f >/dev/null
  docker builder prune -f --filter until=168h >/dev/null 2>&1 || true
  echo "Running $tag.${old:+ Previous release: $(cat "$STATE/previous" 2>/dev/null || echo none).}"
}

cmd_rollback() {
  need_env
  local tag now
  tag=${1:-$(cat "$STATE/previous" 2>/dev/null || true)}
  [ -n "$tag" ] || die "no previous release is recorded"
  docker image inspect "pokerlab:$tag" >/dev/null 2>&1 || die "no image pokerlab:$tag on this server"
  now=$(cat "$STATE/healthy" 2>/dev/null || true)
  start "$tag" || die "$tag did not become healthy; see: docker compose logs app"
  if [ -n "$now" ] && [ "$now" != "$tag" ]; then echo "$now" >"$STATE/previous"; fi
  echo "Running $tag. Saved progress is untouched."
}

cmd_status() {
  need_env
  echo "release:  $(get POKERLAB_IMAGE_TAG)   previous: $(cat "$STATE/previous" 2>/dev/null || echo none)"
  echo "access:   $(get POKERLAB_ACCESS)   https://$(get POKERLAB_DOMAIN)"
  dc ps
  df -h . | tail -1
  docker system df
}

problems() { # prints one line per problem
  local s id state domain port url body used stamp hours
  for s in app caddy backup; do
    id=$(dc ps -aq "$s" 2>/dev/null || true)
    if [ -z "$id" ]; then echo "$s: no container"; continue; fi
    state=$(docker inspect -f '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' "$id")
    case "$state" in running | "running healthy" | "running starting") ;; *) echo "$s: $state" ;; esac
  done
  domain=$(get POKERLAB_DOMAIN); port=$(get POKERLAB_HTTPS_PORT)
  url="https://$domain${port:+:$port}/api/health"
  # Through the public address, so DNS, the certificate and Caddy are covered as well.
  if ! body=$(curl -fsS --max-time 20 $([ "$domain" = localhost ] && echo -k) "$url" 2>&1); then
    echo "$url: $body"
  elif ! grep -q '"storage":"ok"' <<<"$body"; then
    echo "progress storage is unavailable"
  fi
  used=$(df -P . | awk 'NR==2 {sub("%","",$5); print $5}')
  if [ "$used" -ge "$DISK_LIMIT" ]; then echo "disk is ${used}% full"; fi
  if [ -n "$(get POKERLAB_OFFSITE)" ]; then
    stamp=$(cat "$STATE/offsite" 2>/dev/null || echo 0)
    hours=$((($(date +%s) - stamp) / 3600))
    if [ "$hours" -ge "$OFFSITE_MAX_AGE" ]; then echo "no off-site backup in the last $OFFSITE_MAX_AGE h"; fi
  fi
}

cmd_check() {
  need_env
  local found ping
  found=$(problems)
  ping=$(get POKERLAB_PING_URL)
  if [ -n "$found" ]; then echo "$found"; else echo "ok"; fi
  if [ -n "$ping" ]; then
    curl -fsS --max-time 20 --retry 3 -o /dev/null --data-raw "${found:-ok}" "$ping${found:+/fail}" ||
      echo "could not reach the monitoring service"
  fi
  [ -z "$found" ]
}

cmd_offsite() {
  need_env
  local dest; dest=$(get POKERLAB_OFFSITE)
  [ -n "$dest" ] || die "POKERLAB_OFFSITE is not set in $ENV_FILE"
  [ -f deploy/rclone.conf ] || die "deploy/rclone.conf is missing (docs/operations.md)"
  # copy, never sync: a backup deleted or lost here stays there.
  docker run --rm --log-driver none -v pokerlab_backups:/backups:ro \
    -v "$PWD/deploy/rclone.conf:/config/rclone/rclone.conf:ro" \
    ${POKERLAB_RCLONE_ARGS:-} "$RCLONE" copy /backups "$dest" \
    --include 'pokerlab-*.sqlite3.gz' --immutable --stats-one-line -v
  mkdir -p "$STATE"
  date +%s >"$STATE/offsite"
}

cmd=${1:-}; shift || true
case "$cmd" in
  init | password | deploy | rollback | status | check | offsite) "cmd_$cmd" "$@" ;;
  *) sed -n '2,11p' "$0" | cut -c3-; exit 2 ;;
esac
