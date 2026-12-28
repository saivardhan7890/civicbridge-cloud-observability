#!/usr/bin/env bash
# Invoked by EC2 user data after release verification. Requires root.
set -Eeuo pipefail
umask 077
cd /opt/civicbridge
: "${DB_HOST:?}" "${DB_NAME:?}" "${DB_USER:?}" "${AWS_DEFAULT_REGION:?}" "${MASTER_SECRET:?}" "${APP_SECRET:?}" "${APP_ORIGIN:?}" "${LOG_GROUP:?}"
getent passwd civicbridge >/dev/null || useradd --system --home-dir /opt/civicbridge --shell /sbin/nologin civicbridge
install -d -m 0755 /etc/pki/rds
curl -fSL --retry 5 https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem -o /etc/pki/rds/global-bundle.pem
chmod 0644 /etc/pki/rds/global-bundle.pem
python3.11 -m venv /opt/civicbridge/.venv
/opt/civicbridge/.venv/bin/pip install --disable-pip-version-check --no-input -r backend/requirements.txt
install -d -m 0700 /run/civicbridge-secrets
trap 'rm -rf /run/civicbridge-secrets' EXIT
aws secretsmanager get-secret-value --secret-id "$MASTER_SECRET" --query SecretString --output text > /run/civicbridge-secrets/master.json
aws secretsmanager get-secret-value --secret-id "$APP_SECRET" --query SecretString --output text > /run/civicbridge-secrets/app.json
/opt/civicbridge/.venv/bin/python deploy/prepare_database.py
rm -rf /run/civicbridge-secrets
# Root-owned config and app files; service identity can only read runtime files.
chmod -R a+rX /opt/civicbridge/backend /opt/civicbridge/frontend /opt/civicbridge/.venv
chmod 0755 /opt/civicbridge/deploy
chmod 0644 /opt/civicbridge/deploy/gunicorn.conf.py
install -d -m 0750 -o civicbridge -g civicbridge /var/log/civicbridge
touch /var/log/civicbridge/access.log /var/log/civicbridge/error.log
chown civicbridge:civicbridge /var/log/civicbridge/*.log
chmod 0640 /var/log/civicbridge/*.log
install -m 0644 deploy/civicbridge.service /etc/systemd/system/civicbridge.service
install -m 0644 deploy/nginx.conf /etc/nginx/nginx.conf
getent passwd node-exporter >/dev/null || useradd --system --shell /sbin/nologin node-exporter
bash deploy/install-prometheus-tool.sh node_exporter
install -m 0644 deploy/node-exporter.service /etc/systemd/system/node-exporter.service
install -m 0644 deploy/logrotate.conf /etc/logrotate.d/civicbridge
systemctl daemon-reload
nginx -t
systemctl enable --now civicbridge
systemctl enable --now nginx
systemctl enable --now node-exporter
for attempt in $(seq 1 30); do
  if curl -fsS --max-time 5 http://127.0.0.1/api/health >/dev/null; then break; fi
  sleep 5
done
curl -fsS --max-time 10 http://127.0.0.1/api/health
curl -fsS --max-time 10 http://127.0.0.1:9100/metrics >/dev/null
curl -fsS --max-time 10 http://127.0.0.1:9101/metrics >/dev/null
python3.11 - <<'PY'
import json, os
log_group=os.environ["LOG_GROUP"]
files=[("access","/var/log/civicbridge/access.log"),("error","/var/log/civicbridge/error.log"),("nginx-error","/var/log/nginx/error.log"),("bootstrap","/var/log/civicbridge-bootstrap.log")]
conf={"agent":{"run_as_user":"root"},"logs":{"logs_collected":{"files":{"collect_list":[{"file_path":path,"log_group_name":log_group,"log_stream_name":label+"/{instance_id}"} for label,path in files]}}}}
with open("/opt/aws/amazon-cloudwatch-agent/etc/civicbridge.json","w") as f: json.dump(conf,f)
PY
/opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a fetch-config -m ec2 -c file:/opt/aws/amazon-cloudwatch-agent/etc/civicbridge.json -s
echo "CivicBridge bootstrap completed."
