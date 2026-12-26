#!/usr/bin/env bash
# Checks a running, password-protected stack from outside: nothing is reachable without
# signing in, everything works after. Used by CI and after a staging deployment.
#
#   ./deploy/smoke-test.sh https://203-0-113-7.sslip.io USER PASSWORD
#   CURL_OPTS=-k ./deploy/smoke-test.sh https://localhost:8443 USER PASSWORD
set -euo pipefail
base=$1 user=$2 pass=$3
jar=$(mktemp); trap 'rm -f "$jar"' EXIT
key=$(openssl rand -hex 32)
c() { curl -sS --max-time 20 ${CURL_OPTS:-} "$@"; }
code() { c -o /dev/null -w '%{http_code}' "$@"; }
failed=0
expect() { # WHAT WANTED GOT
  if [ "$2" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1: wanted $2, got $3"; failed=1; fi
}

expect "health is open" 200 "$(code "$base/api/health")"
for path in / /index.html /assets/x.js /docs /openapi.json /api/lab/strategies /api/health/x /api/profile; do
  expect "signed out: $path" 401 "$(code --path-as-is "$base$path")"
done
expect "signed out: path tricks" 401 "$(code --path-as-is "$base/api/health/../lab/strategies")"
expect "signed out: POST" 401 "$(code -X POST -H "X-PokerLab-Client: $key" "$base/api/sessions" --json '{}')"
expect "signed out: POST to health" 401 "$(code -X POST "$base/api/health")"
expect "wrong password" 401 "$(code -u "$user:wrong" "$base/")"
expect "empty cookie" 401 "$(code -H 'Cookie: pokerlab_staging=' "$base/")"
expect "made-up cookie" 401 "$(code -H 'Cookie: pokerlab_staging=0123abcd' "$base/")"
expect "no cookie is handed out when refused" 0 "$(c -D - -o /dev/null -u "$user:wrong" "$base/" | grep -ci '^set-cookie' || true)"

expect "sign in" 200 "$(code -c "$jar" -u "$user:$pass" "$base/")"
expect "cookie flags" 1 "$(c -D - -o /dev/null -u "$user:$pass" "$base/" | grep -i '^set-cookie' | grep -i secure | grep -i httponly | grep -ci samesite)"
expect "the app, by cookie" 1 "$(c -b "$jar" "$base/" | grep -c '<div id="root">')"
expect "security headers" 2 "$(c -b "$jar" -D - -o /dev/null "$base/" | grep -ciE '^(strict-transport-security|content-security-policy):')"
# The app's own Authorization header must survive the staging sign-in.
profile=$(c -b "$jar" -X POST "$base/api/profiles" --json '{"name":"smoke"}' | sed 's/.*"key":"\([^"]*\)".*/\1/')
expect "profile key works beside the staging sign-in" 200 "$(code -b "$jar" -H "Authorization: Bearer $profile" "$base/api/profile")"
expect "delete the test profile" 204 "$(code -b "$jar" -X DELETE -H "Authorization: Bearer $profile" "$base/api/profile")"
game=$(c -b "$jar" -H "X-PokerLab-Client: $key" "$base/api/sessions" --json '{}' | sed 's/.*"session_id":"\([^"]*\)".*/\1/')
expect "deal a hand" 200 "$(code -b "$jar" -X POST -H "X-PokerLab-Client: $key" "$base/api/sessions/$game/hands")"
expect "end the game" 204 "$(code -b "$jar" -X DELETE -H "X-PokerLab-Client: $key" "$base/api/sessions/$game")"
exit "$failed"
