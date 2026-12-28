#!/usr/bin/env bash
# Run after installing pinned binaries (see deployment helper).
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 monitoring/render_config.py --region us-east-1 --project civicbridge-dev --vpc vpc-abc123 --asg civicbridge-dev-asg --website https://example.test --topic arn:aws:sns:us-east-1:123456789012:civicbridge-alerts --output "$work"
"${PROMTOOL:-promtool}" check config "$work/prometheus.yml"
"${AMTOOL:-amtool}" check-config "$work/alertmanager.yml"
"${BLACKBOX:-blackbox_exporter}" --config.file="$work/blackbox.yml" --config.check
"${PROMTOOL:-promtool}" test rules monitoring/rules.test.yml
python3 - <<'PY'
import json
from pathlib import Path
d=json.loads(Path("monitoring/grafana/dashboard.json").read_text())
assert d["uid"]=="civicbridge-overview"
assert len(d["panels"])==12
assert len({p["id"] for p in d["panels"]})==12
for p in d["panels"]: assert p["datasource"]["uid"]=="civicbridge-prometheus" and p["targets"][0]["expr"]
print("Dashboard JSON structurally verified: 12 panels")
PY
