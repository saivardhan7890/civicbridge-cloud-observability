#!/usr/bin/env bash
set -Eeuo pipefail
umask 027
cd /opt/civicbridge-monitoring
: "${AWS_DEFAULT_REGION:?}" "${PROJECT_ID:?}" "${VPC_ID:?}" "${ASG_NAME:?}" "${WEBSITE_URL:?}" "${SNS_TOPIC:?}"
systemctl enable --now amazon-ssm-agent || true
dnf install -y python3.11 tar gzip openssl
# Pin release assets and verify their SHA-256. The RPM repository verifies Grafana signatures.
for tool in prometheus node_exporter blackbox_exporter alertmanager; do
  bash install-prometheus-tool.sh "$tool"
done
for user in prometheus node-exporter blackbox-exporter alertmanager; do
  getent passwd "$user" >/dev/null || useradd --system --shell /sbin/nologin "$user"
done
install -d -m 0755 /etc/civicbridge-monitoring
python3.11 render_config.py --region "$AWS_DEFAULT_REGION" --project "$PROJECT_ID" --vpc "$VPC_ID" --asg "$ASG_NAME" --website "$WEBSITE_URL" --topic "$SNS_TOPIC" --output /etc/civicbridge-monitoring
chmod 0644 /etc/civicbridge-monitoring/*.yml
/usr/local/bin/promtool check config /etc/civicbridge-monitoring/prometheus.yml
/usr/local/bin/amtool check-config /etc/civicbridge-monitoring/alertmanager.yml
/usr/local/bin/blackbox_exporter --config.file=/etc/civicbridge-monitoring/blackbox.yml --config.check
install -d -m 0750 -o prometheus -g prometheus /var/lib/civicbridge-prometheus
install -d -m 0750 -o alertmanager -g alertmanager /var/lib/civicbridge-alertmanager
for service in prometheus alertmanager blackbox-exporter node-exporter; do
  install -m 0644 "$service.service" "/etc/systemd/system/$service.service"
done
# Monitoring-node exporter never needs an inbound listener.
sed -i 's/0.0.0.0:9100/127.0.0.1:9100/' /etc/systemd/system/node-exporter.service
systemctl daemon-reload
for service in node-exporter alertmanager blackbox-exporter prometheus; do systemctl enable --now "$service"; done
cat > /etc/yum.repos.d/grafana.repo <<'REPO'
[grafana]
name=grafana
baseurl=https://rpm.grafana.com
repo_gpgcheck=1
enabled=1
gpgcheck=1
gpgkey=https://rpm.grafana.com/gpg.key
sslverify=1
REPO
dnf install -y grafana
install -d -m 0755 /etc/grafana/provisioning/datasources /etc/grafana/provisioning/dashboards
install -d -m 0755 /var/lib/grafana/dashboards
install -m 0644 grafana/datasource.yml /etc/grafana/provisioning/datasources/civicbridge.yml
install -m 0644 grafana/provider.yml /etc/grafana/provisioning/dashboards/civicbridge.yml
install -m 0644 grafana/dashboard.json /var/lib/grafana/dashboards/civicbridge.json
# The credential is generated only on that server, not in Terraform or Git.
install -d -m 0700 /etc/civicbridge-grafana
if [[ ! -f /etc/civicbridge-grafana/initial-password ]]; then
    (umask 077; openssl rand -hex 24 > /etc/civicbridge-grafana/initial-password)
fi
PASSWORD=$(cat /etc/civicbridge-grafana/initial-password)
(umask 077; printf '%s\n' 'GF_SERVER_HTTP_ADDR=127.0.0.1' 'GF_SERVER_HTTP_PORT=3000' 'GF_USERS_ALLOW_SIGN_UP=false' 'GF_AUTH_ANONYMOUS_ENABLED=false' 'GF_SECURITY_ADMIN_USER=admin' "GF_SECURITY_ADMIN_PASSWORD=$PASSWORD" > /etc/civicbridge-grafana/runtime.env)
unset PASSWORD
install -d -m 0755 /etc/systemd/system/grafana-server.service.d
cat > /etc/systemd/system/grafana-server.service.d/civicbridge.conf <<'CONF'
[Service]
EnvironmentFile=/etc/civicbridge-grafana/runtime.env
IPAddressDeny=169.254.169.254
IPAddressDeny=fd00:ec2::254
CONF
systemctl daemon-reload
systemctl enable --now grafana-server
for attempt in $(seq 1 30); do
  if curl -fsS http://127.0.0.1:3000/api/health >/dev/null && curl -fsS http://127.0.0.1:9090/-/ready >/dev/null; then break; fi
  sleep 5
done
curl -fsS http://127.0.0.1:3000/api/health
curl -fsS http://127.0.0.1:9090/-/ready
curl -fsS http://127.0.0.1:9093/-/ready
curl -fsS http://127.0.0.1:9100/metrics >/dev/null
curl -fsS http://127.0.0.1:9115/metrics >/dev/null
echo "CivicBridge monitoring bootstrap complete. Access UIs with SSM port forwarding."
