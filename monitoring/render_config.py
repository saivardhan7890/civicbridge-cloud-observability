"""Render configured, validated Prometheus and Alertmanager files from templates."""
import argparse
import re
from pathlib import Path
from shutil import copyfile

parser = argparse.ArgumentParser()
for key in ("region", "project", "vpc", "asg", "website", "topic"):
    parser.add_argument("--" + key, required=True)
parser.add_argument("--output", required=True)
args = parser.parse_args()
patterns = {
    "region": r"[a-z0-9-]+",
    "project": r"[a-z0-9-]+",
    "vpc": r"vpc-[a-f0-9]+",
    "asg": r"[a-z0-9-]+",
    "website": r"https://[a-z0-9.-]+",
    "topic": r"arn:aws:sns:[a-z0-9-]+:[0-9]{12}:[a-zA-Z0-9_-]+",
}
for key, regex in patterns.items():
    if not re.fullmatch(regex, getattr(args, key)):
        raise SystemExit(f"Invalid value: {key}")
src = Path(__file__).resolve().parent
dst = Path(args.output)
dst.mkdir(parents=True, exist_ok=True)
for name in ("prometheus.yml", "alertmanager.yml"):
    config = (src / (name + ".tmpl")).read_text()
    for key in patterns:
        config = config.replace(f"__{key.upper()}__", getattr(args, key))
    if re.search(r"__[A-Z]+__", config):
        raise RuntimeError("Unrendered placeholder found")
    (dst / name).write_text(config)
for name in ("alerts.yml", "blackbox.yml"):
    copyfile(src / name, dst / name)
