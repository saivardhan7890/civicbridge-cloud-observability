# CIVICBRIDGE 2.0 | Operations, troubleshooting & production readiness

## Architecture and network boundaries

| Tier | AZ first | AZ second | What runs here |
|---|---|---|---|
| Public | 10.42.0.0/24 | 10.42.1.0/24 | Internet-facing ALB, NAT + EIP in first public subnet |
| Private app | 10.42.10.0/24 | 10.42.11.0/24 | EC2 ASG (1 initially, up to 3 by default), dedicated monitoring EC2 in AZ first; no public IP |
| Isolated DB | 10.42.20.0/24 | 10.42.21.0/24 | RDS subnet group; one primary RDS instance in single-AZ lab |

VPC 10.42.0.0/16. Public routes: 0.0.0.0/0 → IGW. App routes: 0.0.0.0/0 → single NAT, S3 prefix list → gateway endpoint. Database route table: local route only. AWS chooses DB AZ unless specified. ASG can launch in either app subnet. Application EC2 instances are identical: Nginx :80 proxies to Gunicorn :8000 (loopback). Browser TLS terminates at ALB. ALB-to-target is HTTP within the private VPC; postgres uses verified TLS. SG rules: client CIDRs → ALB 443/80; ALB SG → app SG 80; app SG → DB SG 5432. No inbound port 22. The app's HTTPS outbound supports package downloads, SSM, Secrets Manager and CloudWatch. Native VPC DNS is available. The dedicated monitor has no inbound rules, HTTPS egress and SG-to-SG scrape access to 9100 (Node Exporter) and 9101 (Flask metrics). Its Blackbox HTTPS probe reaches the website via NAT; ALB allows that NAT EIP only. Grafana, Prometheus, Alertmanager and Blackbox bind loopback. See OBSERVABILITY.md.

## Workflow & data model

![CI/CD workflow](workflow.png)

| Table | Purpose |
|---|---|
| users | Unique email, display name, scrypt password hash, member/admin role |
| sessions | SHA-256 token hash, user ID, expiration; secure HttpOnly cookie on AWS |
| requests | Category, general area, title, details, timing, owner, assigned volunteer, state and timestamps |
| messages | Private conversation between owner and current volunteer |
| audit | Request transition timeline with actor, action and time |
| rate_limits | Database-backed login/registration/submission/message throttles |

State machine: PENDING → OPEN or REJECTED (moderator); OPEN → CLAIMED (different member); CLAIMED → OPEN (release, clears previous messages); CLAIMED → COMPLETED (request owner); PENDING/OPEN/CLAIMED → CANCELLED (owner); OPEN/CLAIMED → CANCELLED (moderator removes). Conditional SQL updates guarantee that only one volunteer can win concurrent claims. Completed messages remain readable by the participants; cancelled requests' messages are inaccessible in the UI/API. Database retention/deletion policy still needs to be defined for real users.

## API reference

All URLs are relative to /api. Mutations require a same-origin custom header `X-Civic-Request: 1` and JSON where applicable. Cookies are same-site, HttpOnly and secure in AWS. No permissive CORS.

| Method | Route | Auth | Result |
|---|---|---|---|
| GET | /health | No | 200 if app schema accessible, 503 if DB unavailable |
| GET | /stats | No | Open, in-progress and completed counts |
| POST | /register | No | Create member; email ownership not verified |
| POST | /login | No | Login sets opaque session cookie |
| GET | /me | Member | Current profile |
| POST | /logout | Cookie optional | Revoke session, clear cookie |
| GET | /requests?view=board | Member | Approved open requests (latest 100) |
| GET | /requests?view=mine | Member | Own or assigned (latest 100) |
| GET | /requests?view=admin | Admin | Pending first, then other requests (max 100) |
| POST | /requests | Member | Create PENDING request |
| POST | /requests/{id}/action | Member/admin | Role/state-dependent transition |
| GET | /requests/{id}/timeline | Owner/assigned/admin | Audit actions and timestamps |
| GET | /requests/{id}/messages | Owner/assigned | Conversation (latest 100) |
| POST | /requests/{id}/messages | Owner/assigned and CLAIMED | Send private message |

Errors: 400 validation, 401 missing/expired session, 403 unauthorized/origin, 409 state conflict/duplicate registration, 413 payload too large, 429 throttled, 500 generic application failure, 503 health unavailable. Parameterized SQL and client text rendering avoid SQL injection and DOM HTML injection in the supplied paths.

## Monitoring and diagnostics

Primary monitoring: [Prometheus, Grafana, Node Exporter, Blackbox Exporter, Alertmanager](OBSERVABILITY.md). Supplementary CloudWatch → Dashboards → Terraform output dashboard_name, view healthy hosts, target errors, app CPU and DB CPU. CloudWatch alarms: zero healthy hosts, repeated 5xx, DB free space below 5 GiB and monitoring EC2 status failure; optional SNS email confirmation. View application log group output log_group; streams are separated by instance ID and access/error/bootstrap/nginx-error. RDS postgres/upgrade logs retain 14 days. Metrics are not a substitute for synthetic end-to-end monitoring.

SSM session commands:

```bash
sudo systemctl status civicbridge nginx node-exporter amazon-ssm-agent
sudo journalctl -u civicbridge -n 100 --no-pager
sudo tail -n 100 /var/log/civicbridge-bootstrap.log
sudo nginx -t
curl -fsS http://127.0.0.1/api/health
curl -fsS http://127.0.0.1:9101/metrics
curl -fsS http://127.0.0.1:9100/metrics
curl -fsS http://127.0.0.1:8000/api/health
sudo /opt/aws/amazon-cloudwatch-agent/bin/amazon-cloudwatch-agent-ctl -a status
```

Do not print `/etc/civicbridge.env` or Secrets Manager values into tickets, terminal captures, GitHub logs or manager demonstrations. The service account has no login shell, systemd filesystem restrictions and an IMDS access deny rule. Only authorized operators may enter SSM.

| Symptom | Check / resolution |
|---|---|
| terraform init provider error | Check network to Terraform registry/HashiCorp, CLI version. Retain .terraform.lock.hcl. |
| terraform validate provider handshake | Run on a normal workstation or GitHub runner; execution sandbox may block Unix sockets. Do not apply until validate succeeds. |
| AccessDenied or ServiceQuotaExceeded | Identify service in first error; ask account administrator for approved permissions/quotas. |
| ACM pending validation | Verify Route 53 zone is public and delegated by registrar; correct zone ID/domain. Do not overwrite other projects. |
| 503 before first release | Expected: ASG capacity zero. Populate app secret and run initial deployment. |
| 503 after deployment | Inspect ASG scaling activities, launch failure, target health and bootstrap log. Check app secret exists, NAT and SG rules, HTTPS outbound and DB. |
| Instance fails SSM | Check EC2 profile and SSM agent, NAT route, outbound HTTPS and account permissions. EC2 serial/console output may help. |
| Target health 404 | Target path must be /api/health. Check Nginx/Gunicorn config and service PID. |
| Target health 503 | App database connection or schema unavailable. Check RDS status, app→DB SG rule, role setup and TLS CA. |
| DNS/TLS error | Inspect ACM issued state, DNS alias, hosted-zone delegation and correct subdomain. |
| Website times out externally | Confirm client public IPv4 is in allowed_cidrs; update and apply if IP changed. Do not open all IPs to debug. |
| GitHub role assumption failed | Run OIDC diagnostic on main; check exact subject, issuer, audience, branch and role ARN. |
| Deployment timed out | Read ASG instance refresh status and activity, target health, and logs. Do not blindly launch more instances. |
| Error 429 | Respect rate limits; retry later. For pilot use separate trusted tester IPs where necessary. |

## Rollback

Artifacts are stored by full Git SHA in `releases/<sha>.tar.gz` and checksum companion. S3 versioning retains pointer history but current release objects are not automatically expired. Before deploying, record the known good SHA:

```bash
BUCKET=$(terraform -chdir=terraform output -raw release_bucket)
aws s3 cp "s3://$BUCKET/current.txt" -
aws autoscaling describe-instance-refreshes --auto-scaling-group-name "$(terraform -chdir=terraform output -raw asg_name)"
```

If refresh is still active, cancel with console or `aws autoscaling cancel-instance-refresh --auto-scaling-group-name NAME`, wait for it to finish cancelling, and inspect fleet health. Cancellation is **not** rollback. After resolving root cause, run GitHub workflow manually with **rollback_sha = known good 40-character SHA**, or authorized terminal:

```bash
bash scripts/local-deploy.sh KNOWN_GOOD_40_CHAR_SHA --existing
```

The script switches pointer and requests a new instance refresh. Wait for healthy targets, then verify application functionality manually. Rollback cannot reverse incompatible DB schema/data changes. Add versioned database migrations and tested backward compatibility before changing schema in a real production environment.

For failed first deployment, correct the cause, cancel any active refresh, then redeploy HEAD or the previous artifact. Ensure the ASG desired capacity is at least one. If an ASG keeps replacing unhealthy instances, pause capacity only when authorized and aware of downtime: set min & desired to 0 in the ASG console, then redeploy.

## Release and database secret management

RDS creates/manages the master password. EC2 bootstrap retrieves the scoped master and app secrets, creates or updates a separate login role (not superuser/CREATEDB/CREATEROLE), grants DB connect and public schema usage/create, and constructs a root-only /etc/civicbridge.env. Gunicorn operates as the lesser role. App schema DDL runs at startup under an advisory lock; no destructive migrations are included. Secrets are not in user data, Git, artifacts, or Terraform password resources. EC2 IAM still has master-secret read for self-bootstrap; production should separate provisioning/migration privilege from runtime instance role and adopt a rotation process with overlap. Do not edit the secret while old instances run; rotating without orchestrating both roles and fleet may break connections. Use an approved maintenance operation.

## Operational costs and availability

Default: one t3.small app instance, one t3.medium monitoring instance with 25 GiB encrypted EBS, one db.t4g.micro managed database, one NAT gateway, one ALB, two AZ subnet placements, max three app instances. During healthy refresh, temporary additional instances can run; ASG capacity may temporarily exceed desired capacity. RDS single-AZ, single NAT, standalone monitoring EC2 and local Prometheus/Grafana data are deliberate lab cost tradeoffs and are not multi-AZ high availability. Monitor replacement deletes monitoring history and custom Grafana changes; export/snapshot first if needed. The dashboard is re-provisioned from Git. For a resilient environment, use min/desired two, per-AZ NAT or approved VPC endpoints strategy, RDS Multi-AZ, disaster-recovery backups and alerting. Add cost monitoring and budget threshold before apply. RDS, NAT, ALB/IPv4, Route 53, Secrets Manager, CloudWatch, S3, EBS, snapshots and traffic can bill. The account may have credits but do not assume free tier. AWS Pricing Calculator: https://calculator.aws/.

## Production-readiness gates (required before public usage)

This code is a functional pilot, not certified or penetration-tested production software. It has no email/MFA verification, password reset, account suspension, automatic abuse-content filtering, dedicated incident-response capability or legal/privacy workflows. Use verified identity (e.g. approved OIDC/Cognito email verification, subject to account access), controlled registration, account recovery, anti-abuse review, operational support and data-retention/deletion after review. Add AWS WAF or approved edge controls and distributed rate-limit strategy if exposing the board publicly; test against volume/DoS. Establish consent and avoid collecting medical/financial/emergency/precise address information. Add durable DB migrations, database monitoring, backups/restore exercise, automated dependency scanning, threat model and penetration test. Review roles, separate master/migration access, use encrypted remote state and deployment approvals, restrict ALB CIDRs until reviewed. The system uses TLS client→ALB and verified DB TLS; ALB→EC2 HTTP is inside private VPC and requires review if end-to-end TLS is mandated. The browser board refreshes every 30 seconds, not streaming real-time WebSockets. No SMS, CloudFront, paid payments or external maps are required.

## Safe cleanup (disposable lab only)

1. Verify this is the correct AWS account, region and Terraform state. Disable GitHub deploy by deleting the repository variable AWS_ROLE_ARN **before** destroying.
2. Decide whether to preserve data (including monitoring EBS history and Grafana customizations). The default lab has `protect_database=false`, so Terraform destroy deletes DB without final snapshot. Do not proceed if valuable data exists. If necessary, create and verify a snapshot/export first. Snapshots keep incurring storage charges. If protection=true, plan/apply a deliberate change to disable deletion protection only after backup approval.
3. Empty **only** the generated release bucket (all object versions and delete markers), after recording or exporting required artifacts. AWS Console S3 → bucket from exact `release_bucket` output → Empty; carefully confirm bucket name. Never empty a shared bucket.
4. Review destroy plan from project root:

```bash
terraform -chdir=terraform plan -destroy -out=destroy.tfplan
terraform -chdir=terraform show destroy.tfplan
terraform -chdir=terraform apply destroy.tfplan
```

5. Check VPC/NAT/EIP/ALB/EC2/RDS/Secrets/S3/CloudWatch and billing dashboards. Secrets configured with 7-day recovery may be pending deletion; existing names may prevent immediate recreation. Existing parent hosted zone is not managed by this stack. If this stack created the GitHub OIDC provider, verify no other roles now rely on it before destroy; maintain or import it into shared infrastructure if reused. Do not delete unrelated resources.
6. Keep private state/records until cleanup confirmed. Do not commit them. AWS may still charge for retained snapshots/logs/other resources or usage already accrued.

## Technical references

- AWS EC2 Auto Scaling instance refresh: https://docs.aws.amazon.com/autoscaling/ec2/userguide/instance-refresh-overview.html
- GitHub OIDC for AWS: https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws
- AWS RDS connection TLS: https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/UsingWithRDS.SSL.html
- Terraform AWS provider: https://registry.terraform.io/providers/hashicorp/aws/latest/docs
- AWS Systems Manager Session Manager: https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager.html
