#!/usr/bin/env bash
# Fetch pinned official Linux x86_64 release assets and check SHA-256 before install.
# Values sourced from the official GitHub release asset digest metadata (2026-12-28).
set -euo pipefail
[[ "$(uname -m)" == x86_64 ]] || { echo "x86_64 required"; exit 1; }
name="${1:?tool name}"
case "$name" in
  prometheus) version=3.17.0; digest=9a73a05033c76ccec9dba2285eabdd897d347186908fa79417356f915fdb9427; binaries="prometheus promtool" ;;
  node_exporter) version=1.13.1; digest=5c00c5234f1ee45900b25539a5a0ab82146a098c15c16a4ec3bc855b597a6477; binaries="node_exporter" ;;
  blackbox_exporter) version=0.30.0; digest=91a606bba48670aa51ec451180758c9ceaf64beacfc4fc7b717b74a25338845c; binaries="blackbox_exporter" ;;
  alertmanager) version=0.35.0; digest=6c7752a903c40c8a749e0b29df9240437e4fbb8228068d0af8807377db32addd; binaries="alertmanager amtool" ;;
  *) echo "Unsupported tool" >&2; exit 1 ;;
esac
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
archive="$name-$version.linux-amd64.tar.gz"
curl --fail --location --retry 5 --connect-timeout 10 --max-time 300 \
  "https://github.com/prometheus/$name/releases/download/v$version/$archive" -o "$tmp/$archive"
(cd "$tmp"; printf '%s  %s\n' "$digest" "$archive" | sha256sum -c; tar -xzf "$archive")
for program in $binaries; do
  install -m 0755 "$tmp/$name-$version.linux-amd64/$program" "/usr/local/bin/$program"
done
