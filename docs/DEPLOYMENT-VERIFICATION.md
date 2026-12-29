# CIVICBRIDGE 2.0 — deployment and verification record

**Deployment:** 29 December 2026 · AWS us-east-1 · controlled pilot
**Production application release:** [212115d](https://github.com/saivardhan7890/civicbridge-cloud-observability/commit/212115d215255075491ce4d6fc9ae7f8bc292410)
**Successful delivery evidence:** [GitHub Actions run 52483981220](https://github.com/saivardhan7890/civicbridge-cloud-observability/actions/runs/52483981220)

## Verified milestones

| Check | Result / evidence |
|---|---|
| Source repository | Public, default branch main; [MIT license](../LICENSE) |
| Automated application tests | 13 SQLite and 13 PostgreSQL 16 tests passed |
| Chromium smoke test, JavaScript, Bash, Terraform validation | CI passed |
| Prometheus rules, Alertmanager and Blackbox configuration | CI passed |
| Terraform infrastructure | Apply completed; operator retrieved Terraform outputs |
| GitHub → AWS authentication | OIDC role assumption succeeded, no permanent AWS keys required by CI |
| Application delivery | S3 release uploaded; CI reported release deployed and 1/1 healthy ALB targets |
| Private monitoring access | AWS Systems Manager session and Grafana port forwarding established |
| Prometheus readiness | Ready response observed |
| Grafana health | Database health OK; provisioned CivicBridge dashboard visible |
| Scrape targets | Operator reported all Prometheus targets UP |
| Alertmanager | Synthetic CivicBridgeNotificationTest was visible and routed to aws-sns |
| Production administrator | Operator confirmed successful account promotion on application EC2 |
| Live application acceptance | Operator confirmed requester, administrator and volunteer workflow successful on AWS |
| SNS email delivery | Operator confirmed receipt of the synthetic Alertmanager notification |

## Acceptance outcome

**Controlled pilot functional acceptance: passed on 29 December 2026**, including operator-confirmed live application workflow and SNS notification delivery. These operator confirmations supplement the CI logs and health evidence; they are not independent external production audits.

## Handover and hardening items

- Capture sanitized screenshots of the Grafana panels, Prometheus targets, and successful deployment for the portfolio. Never publish credentials, tokens, private user data, or Terraform state.
- Verify that any exposed AWS access keys have been revoked; use an authorized non-root identity and temporary credentials for ongoing operation.
- The maintainer approved the MIT license for the original project code and documentation on 29 December 2026; see [LICENSE](../LICENSE). Third-party components retain their own license terms.

## Architectural boundary

The application and monitoring EC2 instances are private; the ALB serves HTTPS to trusted tester CIDRs, RDS remains isolated, and administrative monitoring consoles are accessible through SSM tunnels. The initial deployment is a controlled, billable pilot, not an audited or highly available public service. Before wider access, implement the production readiness measures described in [OPERATIONS.md](OPERATIONS.md) and review costs and data governance.

## Reproduction and operations

- [Project README](../README.md)
- [Infrastructure architecture](architecture.png)
- [Observability architecture](monitoring_architecture.png)
- [Observability instructions](OBSERVABILITY.md)
- [Operational runbook](OPERATIONS.md)
- [Preparation test report](TEST-REPORT.md)

The documentation commit is separate from the last deployed application release; it does not change running infrastructure.
