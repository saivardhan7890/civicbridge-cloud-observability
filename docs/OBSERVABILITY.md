# CIVICBRIDGE 2.0 | Third-party observability installation & operations

## 1. Monitoring architecture
![Observability data flow](monitoring_architecture.png)

The existing application architecture remains: one public ALB, 2 AZs / 6 subnets, private EC2 Auto Scaling and isolated RDS. The second initial EC2 is a **private t3.medium monitoring server**, in the first private app subnet with encrypted 25 GiB gp3 EBS. Grafana and Prometheus interfaces are not public. All monitoring infrastructure is in terraform/observability.tf; it is created during Terraform apply, independent of the application ASG's initial zero capacity.

| Component | Location | Port | What it does |
|---|---|---|---|
| Nginx application | Each app EC2 | 80 (ALB SG only) | Reverse proxy to Gunicorn loopback 8000 |
| Prometheus Python client | Gunicorn app workers | /metrics via Nginx **9101** (monitor SG only) | HTTP counter and duration histogram, multiprocess aggregation |
| Node Exporter | Every app EC2 | 9100 (monitor SG only) | Host CPU, memory, filesystem and network metrics |
| Node Exporter | Monitor EC2 | 127.0.0.1:9100 | Monitor host's own metrics |
| Prometheus | Monitor EC2 | 127.0.0.1:9090 | 15-second scrape/evaluation, 7-day and 5 GB retention caps |
| Grafana OSS | Monitor EC2 | 127.0.0.1:3000 | 12-panel provisioned dashboard, 30-second refresh |
| Blackbox Exporter | Monitor EC2 | 127.0.0.1:9115 | HTTPS /api/health through public DNS, NAT and ALB |
| Alertmanager | Monitor EC2 | 127.0.0.1:9093 | Route alerts to SNS using instance role / SigV4 |
| CloudWatch / SNS | Managed AWS | AWS API via HTTPS | ALB/RDS metrics, logs, independent monitor EC2 status and optional email |

Prometheus EC2 discovery filters the exact VPC, running state and ASG tag, refreshes every 30s, and uses private IP addresses. When the Auto Scaling fleet changes, discovered targets follow without editing IPs. The instance role permits EC2 Describe calls in the region, scoped S3 read, scoped SNS Publish and SSM. App and monitoring roles are separate. The monitor cannot connect to the RDS security group or read DB secrets.

Website probe: Blackbox → HTTPS via NAT EIP → Route 53/ACM ALB hostname → Nginx → Flask /api/health → DB query. HTTP 200 and verified TLS are required. Failure could come from DNS, NAT, certificate, routing or the app/DB. The probe uses no customer credentials. Before initial release a 503 and missing app targets are expected.

Metrics use bounded HTTP method/status and route **template**, not raw URL, user email, IDs, cookies or messages. Public Nginx port 80 blocks /metrics and deletes the internal marker; monitor-only port 9101 allows exact /metrics and rewrites the trusted marker/loopback address. Gunicorn's workers share a runtime multiprocess directory, cleared at service start; worker exit is handled. The monitor does not scrape app business data.

## 2. Preflight

1. Finish local tests in README.
2. Set monitoring_instance_type = "t3.medium" in terraform.tfvars (AL2023 x86_64; t3.small is lower cost but has less RAM headroom).
3. Set alert_email to your preferred operational address if desired. Confirm SNS email after apply. Blank means alerts still exist, but no email without a confirmed subscriber.
4. Install the AWS CLI v2 and [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html) in the same terminal/OS.
5. Verify operator IAM permits SSM StartSession including the AWS-StartPortForwardingSession document and intended private instance. Do not open 22/3000/9090.
6. Review cost: one additional t3.medium, EBS, NAT data for downloads and other AWS services bill even while idle. The five OSS tools need no paid license in this setup. No managed Grafana workspace is created.

## 3. Provision and check bootstrap

Use the main README steps for GitHub, DNS, Terraform plan/apply, secret initialization and release deployment. Terraform uploads monitoring config and bootstrap to a revision-addressed private S3 prefix; monitor EC2 user data downloads it and installs packages. Official Linux amd64 release assets for four Prometheus-family tools are version-pinned with verified SHA-256 digest metadata. Grafana OSS uses the official signed stable RPM repository (version can vary). Monitoring infrastructure/config changes are applied by Terraform, not the app CI/CD.

After terraform apply, from project root in Bash:

    export AWS_REGION=$(terraform -chdir=terraform output -raw aws_region)
    export MONITOR_ID=$(terraform -chdir=terraform output -raw monitoring_instance_id)
    aws ssm describe-instance-information --filters "Key=InstanceIds,Values=$MONITOR_ID" --region "$AWS_REGION"
    aws ssm start-session --target "$MONITOR_ID" --region "$AWS_REGION"

If no SSM record, wait several minutes and check instance state, IAM profile, NAT route, SSM agent and egress 443. Or EC2 Console → monitor → Connect → Session Manager.

Inside **monitor SSM**:

    sudo cloud-init status --wait
    sudo tail -n 80 /var/log/civicbridge-monitoring-bootstrap.log
    sudo systemctl status prometheus grafana-server alertmanager blackbox-exporter node-exporter --no-pager
    sudo ss -lntp | grep -E '3000|9090|9093|9100|9115'
    curl -fsS http://127.0.0.1:9090/-/ready
    curl -fsS http://127.0.0.1:3000/api/health
    curl -fsS http://127.0.0.1:9093/-/ready

All five services should be active. Monitoring node listeners should be loopback. Terraform apply completion is **not** proof that cloud-init completed.

## 4. Grafana login via secure port forwarding

Inside **monitor SSM** only, retrieve unique initial Grafana password:

    sudo cat /etc/civicbridge-grafana/initial-password

Do not paste it into chat, screenshots, or GitHub. Initial username is admin. Change password after first login. The file contains the initial password, not an updated password after changing in Grafana. Use approved identity and account recovery for production.

Open a **second local terminal** (not SSM shell) from project directory; keep it running:

    export AWS_REGION=$(terraform -chdir=terraform output -raw aws_region)
    export MONITOR_ID=$(terraform -chdir=terraform output -raw monitoring_instance_id)
    aws ssm start-session --target "$MONITOR_ID" --region "$AWS_REGION" \
      --document-name AWS-StartPortForwardingSession \
      --parameters '{"portNumber":["3000"],"localPortNumber":["3000"]}'

Open **http://localhost:3000** in your browser. Login → **Dashboards → CivicBridge → CivicBridge | Production Observability**. Prometheus datasource and dashboard are provisioned automatically. No external dashboard ID required. If local 3000 occupied, use localPortNumber 13000 and browse localhost:13000. Keep the tunnel terminal open. Do not casually delete Grafana's SQLite DB or password environment file.

## 5. Prometheus targets and Alertmanager

Open another local terminal using the same exports:

    aws ssm start-session --target "$MONITOR_ID" --region "$AWS_REGION" \
      --document-name AWS-StartPortForwardingSession \
      --parameters '{"portNumber":["9090"],"localPortNumber":["9090"]}'

Open http://localhost:9090/targets. Expected:
- prometheus, alertmanager, monitoring-node: UP.
- civicbridge-app and civicbridge-node: one UP per active healthy app EC2 (empty *before release*).
- civicbridge-https: UP means exporter scraped successfully; **probe_success = 1** means website healthy.

For Alertmanager use the command with both ports 9093, then http://localhost:9093. On Prometheus Alerts view check nine rules. Prometheus and Alertmanager use the private SSM authorization boundary; do not expose their unauthenticated UIs.

## 6. Generate safe real traffic

After deployment / HTTPS success, from approved client Bash:

    URL=$(terraform -chdir=terraform output -raw website_url)
    curl -fsS "$URL/api/health"
    curl -s -o /dev/null -w '%{http_code}\n' "$URL/metrics"  # expect 404
    for i in $(seq 1 25); do curl -fsS "$URL/api/stats" >/dev/null; sleep 1; done

Register two tester accounts and one admin, then exercise request/approval/claim/message/completion. Grafana updates after at least two 15s scrapes, typically within one or two 30s dashboard refreshes. A five-minute rate window smooths activity; short low-traffic runs may show fractional requests/sec. /api/health is excluded from user traffic/latency panels. Flask response timer excludes ALB/TLS/network; Blackbox probe duration measures end-to-end health route time. Near-real-time polling is not a guaranteed 15s alert delivery or WebSocket stream.

PromQL examples:

    up{job="civicbridge-app"}
    up{job="civicbridge-node"}
    probe_success{job="civicbridge-https"}
    sum by (status) (rate(civicbridge_http_requests_total{route!="/api/health"}[5m]))
    histogram_quantile(0.95,sum by (le)(rate(civicbridge_http_request_duration_seconds_bucket{route!="/api/health"}[5m])))
    100 * (1 - avg by(instance)(rate(node_cpu_seconds_total{mode="idle"}[5m])))

## 7. Alerts and notification flow

Prometheus evaluates every 15s. Alertmanager groups the alert, waits 30s and publishes to configured SNS with instance role (no AWS keys); SNS sends email only to confirmed subscribers. CloudWatch also routes ALB/RDS/monitor-host alarms to the topic, so related incidents may create two alerts. Initial ASG zero can cause expected alerts.

| Alert | Threshold / pending time |
|---|---|
| WebsiteUnreachable | Probe fails or disappears for 5 minutes |
| NoApplicationMetrics | No healthy app metric targets for 10 minutes |
| NodeExporterDown | Discovered node-exporter scrape fails for 3 minutes |
| HighNodeCPU | >85% for 5 minutes |
| LowNodeMemory | >90% for 5 minutes |
| LowRootDisk | <15% free for 5 minutes |
| ElevatedHTTP5xx | >5% errors with >0.2 req/sec for 5 minutes |
| HighApplicationLatency | p95 >1 sec with >0.2 req/sec for 5 minutes |
| TLSCertificateExpiring | <14 days for 10 minutes |

Safe test: synthetic CI rule tests cover WebsiteUnreachable and NodeExporterDown before/after thresholds. To test SNS delivery on a **disposable lab only**, with no other users and manager approval, stop Node Exporter (not the app) on one app EC2 through SSM. Wait 3 min plus scrape/group/send time, inspect firing alert/mail, then immediately restart. Never test by stopping RDS or live production services.

    # Only in approved disposable lab, on an APP EC2 SSM shell:
    sudo systemctl stop node-exporter
    # Monitor Prometheus Alerts; once observed or after 5 min, restore:
    sudo systemctl start node-exporter
    sudo systemctl is-active node-exporter

If no email, confirm subscription, Alertmanager SNS role and service logs. Notification delivery is not verified until tested on AWS.

## 8. Common issues

| Symptom | Action |
|---|---|
| Monitor not reachable via SSM | Check IAM profile, NAT route, egress 443, SSM permissions/plugin and state. |
| Grafana unavailable/login failed | Check cloud-init, grafana-server status, journal, tunnel; initial password only before changing. |
| Zero app targets | Expected before deployment; otherwise check tag aws:autoscaling:groupName, exact VPC/region and ec2:DescribeInstances permission. Allow 30s discovery. |
| Node target down | App SSM: systemctl status node-exporter; curl 127.0.0.1:9100/metrics; check SG 9100 from monitor SG only. |
| App metrics down | App SSM: curl 127.0.0.1:9101/metrics; check Nginx, Gunicorn, metrics runtime directory, SG 9101. |
| Probe success 0 | Check ALB targets, TLS/DNS, NAT EIP ingress; open /api/health from allowed tester. |
| No user traffic | Wait two scrapes and dashboard refresh; send valid traffic. Health-only traffic excluded. |
| Alert delivery fails | Check SNS confirmed subscription, topic/region, IAM SNS Publish and Alertmanager logs. |
| Bootstrap download fails | Check /var/log/civicbridge-monitoring-bootstrap.log, NAT HTTPS and S3 access; never turn off verification. |
| Monitoring disk full | Inspect df -h, retention caps and logs; resize after review or export history before replacement. |

Diagnostics on monitor SSM:

    sudo journalctl -u prometheus -u alertmanager -u blackbox-exporter -u grafana-server -n 100 --no-pager
    sudo /usr/local/bin/promtool check config /etc/civicbridge-monitoring/prometheus.yml
    sudo /usr/local/bin/amtool check-config /etc/civicbridge-monitoring/alertmanager.yml
    sudo /usr/local/bin/blackbox_exporter --config.file=/etc/civicbridge-monitoring/blackbox.yml --config.check

## 9. Production evolution and cost

- Single monitor EC2 is intentional for a lab. Local Prometheus history, Alertmanager silences and Grafana DB/customizations do not survive replacement by default. Config changes via Terraform replace the monitoring host. Export/snapshot needed data first; production needs durable storage, HA/remote write and redundant alerts.
- Retention time or size cap, whichever first, applies. Metrics/Grafana access is private, not an SLA.
- RDS and ALB metrics/logs remain in CloudWatch; no separate PostgreSQL exporter or CloudWatch datasource added. CloudWatch EC2 status alarm detects certain host failures but not every monitoring service failure. Production needs independent synthetic checks.
- Grafana uses local admin login, SSM and signed RPM; add approved identity, role controls, version policy and backups in shared production.
- Loki/Alloy and OpenTelemetry traces are later extensions, not installed. CloudWatch logs are retained.
- Use AWS budgets and follow full Terraform cleanup. Never destroy valuable database or monitoring history without backup.

## Official references
- Prometheus EC2 discovery: https://prometheus.io/docs/prometheus/latest/configuration/configuration/#ec2_sd_config
- Prometheus multiprocessing: https://prometheus.github.io/client_python/multiprocess/
- Grafana provisioning: https://grafana.com/docs/grafana/latest/administration/provisioning/
- Grafana signed RPM: https://grafana.com/docs/grafana/latest/setup-grafana/installation/redhat-rhel-fedora/
- Alertmanager SNS: https://prometheus.io/docs/alerting/latest/configuration/#sns_config
- SSM forwarding: https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-sessions-start.html
