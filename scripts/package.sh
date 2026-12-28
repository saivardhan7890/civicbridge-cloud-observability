#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="$PWD/dist"
mkdir -p "$OUT"
# Archive only deployed source/config; source tree never contains secrets.
tar --sort=name --mtime='UTC 2020-01-01' --owner=0 --group=0 --numeric-owner \
  --exclude='__pycache__' --exclude='*.pyc' -czf "$OUT/civicbridge-release.tar.gz" backend frontend deploy
(cd "$OUT" && sha256sum civicbridge-release.tar.gz > civicbridge-release.sha256)
echo "Release packaged in dist/."
