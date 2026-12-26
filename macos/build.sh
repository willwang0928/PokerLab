#!/usr/bin/env bash
# Build PokerLab.app from this checkout and install (or update) it: "make app".
# See docs/mac-app.md. Everything is prepared and tested in a temporary folder first; the
# installed app is replaced only at the end, after a backup of the saved progress.
#
# Overrides, for tests: APP_NAME, APP_ID, APP_PORT, APP_DEST, APP_PYTHON, TEST_HOOK=1.
set -euo pipefail
cd "$(dirname "$0")/.."
NAME=${APP_NAME:-PokerLab}
ID=${APP_ID:-io.github.willwang0928.pokerlab}
PORT=${APP_PORT:-8917}
DEST=${APP_DEST:-/Applications}
APP="$DEST/$NAME.app"
DATA="$HOME/Library/Application Support/$NAME"

die() { echo "error: $*" >&2; exit 1; }
[ "$(uname)" = Darwin ] || die "this builds a Mac app; it needs macOS"
command -v swiftc >/dev/null || die "Apple's command line tools are missing: xcode-select --install"
command -v npm >/dev/null || die "Node.js is missing (needed to build, not to play)"

# The real interpreter, not a virtual environment that may be deleted later.
PY=${APP_PYTHON:-}
if [ -z "$PY" ]; then
  if [ -x backend/.venv/bin/python ]; then PY=backend/.venv/bin/python; else PY=$(command -v python3); fi
fi
PY=$("$PY" -c 'import os, sys; print(os.path.realpath(getattr(sys, "_base_executable", None) or sys.executable))')
"$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Python 3.11 or newer is needed ($PY is older)"

work=$(mktemp -d)
pid=
trap '[ -z "$pid" ] || kill "$pid" 2>/dev/null || true; rm -rf "$work"' EXIT
new="$work/$NAME.app"
res="$new/Contents/Resources"
mkdir -p "$new/Contents/MacOS" "$res/python"

echo "Building the frontend ..."
if [ ! -d frontend/node_modules ]; then npm --prefix frontend ci --no-audit --no-fund; fi
npm --prefix frontend run build -- --outDir "$res/frontend" --emptyOutDir --logLevel warn >"$work/npm.log" 2>&1 ||
  { cat "$work/npm.log"; exit 1; }

echo "Adding the backend ..."
"$PY" -m pip install -q --disable-pip-version-check --no-deps --only-binary :all: --no-compile \
  --target "$res/python" -r backend/requirements.lock
rm -rf "$res/python/bin"
cp -R backend/pokerlab "$res/python/pokerlab"
find "$res/python" -name __pycache__ -type d -prune -exec rm -rf {} +
"$PY" -m compileall -q --invalidation-mode unchecked-hash "$res/python"

echo "Compiling the launcher ..."
swiftc -O ${TEST_HOOK:+-D TEST_HOOK} -target "$(uname -m)-apple-macosx13.0" -o "$new/Contents/MacOS/$NAME" macos/main.swift macos/Splash.swift
strip -x "$new/Contents/MacOS/$NAME"
cp macos/AppIcon.icns "$res/"
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' backend/pokerlab/__init__.py)
build=$(git rev-parse --short HEAD 2>/dev/null || echo unknown)
[ -z "$(git status --porcelain 2>/dev/null)" ] || build="$build+changes"
cat >"$new/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>$NAME</string>
  <key>CFBundleExecutable</key><string>$NAME</string>
  <key>CFBundleIdentifier</key><string>$ID</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>CFBundleShortVersionString</key><string>$version</string>
  <key>CFBundleVersion</key><string>$build</string>
  <key>LSMinimumSystemVersion</key><string>13.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.card-games</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSAppTransportSecurity</key><dict><key>NSAllowsLocalNetworking</key><true/></dict>
  <key>PokerLabPort</key><integer>$PORT</integer>
  <key>PokerLabPython</key><string>$PY</string>
</dict></plist>
PLIST
plutil -lint -s "$new/Contents/Info.plist"
codesign --force --sign - "$new" 2>/dev/null

echo "Testing the new version ..."
clean=(env -i HOME="$HOME" PATH=/usr/bin:/bin PYTHONPATH="$res/python" PYTHONDONTWRITEBYTECODE=1)
free=$("$PY" -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
# Not through a function: "$!" must be the server itself, or stopping it would miss.
"${clean[@]}" POKERLAB_PORT="$free" POKERLAB_DATA_DIR="$work/data" POKERLAB_STATIC_DIR="$res/frontend" \
  "$PY" -s -P -m pokerlab >"$work/server.log" 2>&1 &
pid=$!
ok=
for _ in $(seq 1 120); do
  if curl -fs "http://127.0.0.1:$free/api/health" 2>/dev/null | grep -q '"storage":"ok"'; then ok=1; break; fi
  kill -0 "$pid" 2>/dev/null || break
  sleep 0.25
done
[ -z "$ok" ] || curl -fs "http://127.0.0.1:$free/" | grep -q '<div id="root">' || ok=
kill "$pid" 2>/dev/null || true
wait "$pid" 2>/dev/null || true
pid=
[ -n "$ok" ] || { cat "$work/server.log"; die "the new version does not start; the installed app was not changed"; }
codesign --verify --strict "$new" || die "the bundle changed while running"

# The installed app, if open, quits normally (hands in play end; progress is saved).
running() { pgrep -f "^$APP/Contents/MacOS/" || true; }
was=$(running)
if [ -n "$was" ]; then
  echo "Closing $NAME ..."
  kill $was
  for _ in $(seq 1 80); do [ -n "$(running)" ] || break; sleep 0.25; done
  [ -z "$(running)" ] || die "$NAME did not close; quit it and run this again"
fi
if [ -f "$DATA/pokerlab.sqlite3" ]; then
  echo "Backing up saved progress ..."
  "${clean[@]}" "$PY" -s -P -m pokerlab.backup create --db "$DATA/pokerlab.sqlite3" --dir "$DATA/backups" --keep 14
fi
mkdir -p "$DEST"
if [ -e "$APP" ]; then mv "$APP" "$work/old.app"; fi
if ! mv "$new" "$APP"; then
  rm -rf "$APP"
  if [ -e "$work/old.app" ]; then mv "$work/old.app" "$APP"; fi
  die "could not install to $DEST; the previous version was put back"
fi
# Tell macOS at once, so Spotlight, Launchpad and the Dock know the app and its icon.
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" || true
echo "Installed $APP ($version, $build, $(du -sh "$APP" | cut -f1 | tr -d ' '))."
if [ -n "$was" ]; then open "$APP"; fi
