# CIVICBRIDGE 2.0
## Cloud-Native Community Assistance and Observability Platform
**Flagship cloud engineering portfolio project | AWS + Terraform + GitHub Actions + Prometheus + Grafana**

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

CivicBridge is a practical, non-emergency community help exchange. A requester submits a need; an administrator reviews it; a volunteer claims an approved request; the two coordinate privately; the requester confirms completion. The system stores an audit timeline and provides aggregate impact metrics. All example users and records are fictional.

![AWS architecture](docs/architecture.png)

**Deployment record:** The 29 December 2026 AWS pilot delivered successfully through [GitHub Actions](https://github.com/saivardhan7890/civicbridge-cloud-observability/actions/runs/52483981220). See [verified milestones and remaining hardening items](docs/DEPLOYMENT-VERIFICATION.md) and [contribution guidelines](CONTRIBUTING.md).

## 1. What you will receive

- Responsive HTML, CSS, and JavaScript frontend (no Node build step).
- Python 3.11 / Flask API, Gunicorn, Nginx, SQLite locally and PostgreSQL on AWS.
- Registration and session-based login, moderator approval/rejection/removal, searchable board, volunteer claim/release, owner confirmation, private participant messages, request timeline, 30-second dashboard refresh.
- Terraform for two Availability Zones, six subnets, ALB, private EC2 Auto Scaling, isolated RDS, Route 53/ACM, S3, IAM, Secrets Manager, SSM, CloudWatch alarms/dashboard and optional SNS emails.
- GitHub Actions CI/CD with OIDC, automated checks, commit-addressed artifacts, checksum verification, health-aware EC2 rollout, documented rollback.
- Dedicated private EC2 observability server with Prometheus, Grafana, Node Exporter, Blackbox Exporter and Alertmanager; private application metrics and automatic EC2 discovery.
- Provisioned 12-panel Grafana dashboard, nine alert rules, SNS routing and CloudWatch fallbacks.
- Local test suite, deployment/operations runbook, architecture and workflow diagrams, manager-ready PDF. Read [OBSERVABILITY.md](docs/OBSERVABILITY.md) for exact monitoring setup.

**Do not treat this as an audited public service.** It is a portfolio-ready pilot with real backend persistence and role checks. Start with trusted tester IP addresses. Read [production readiness and operations](docs/OPERATIONS.md) before expanding access.

## 2. Folder structure

```
CIVICBRIDGE/
  frontend/                 HTML / CSS / JS
  backend/                  Flask routes, DB adapter, operator CLI, dependencies
  terraform/                Infrastructure (.tf files separated by AWS component)
    terraform.tfvars.example
    user-data.sh.tftpl
    .terraform.lock.hcl
  deploy/                   EC2 bootstrap, DB role setup, systemd, Nginx, exporter
  monitoring/               Prometheus/Grafana/Blackbox/Alertmanager configuration
  scripts/                  Secret initialization, packaging and deployment
  tests/                    API integration tests and browser smoke
  .github/workflows/         OIDC subject discovery and CI/CD
  docs/                     Architecture, workflow, runbook, manager report
  README.md
```

## 3. Before creating any AWS resources

Install **Git**, **Python 3.11+**, **Terraform 1.11.4** (or compatible version 1.6+), **AWS CLI v2**, **AWS Session Manager plugin**, and **VS Code**. Use Bash (Linux/macOS, or WSL Ubuntu/Git Bash on Windows). Terraform and AWS CLI must be visible to that same terminal. Python commands below use `python3`; use `python` on Windows if appropriate.

Check:

```bash
git --version
python3 --version
terraform version
aws --version
session-manager-plugin
aws sts get-caller-identity
```

Authenticate with your authorized AWS CLI profile / IAM Identity Center. Do not share keys, credentials, AWS account details or state files. Your operator must be allowed to provision networking, EC2/ASG, ALB, RDS, Route 53/ACM, IAM, S3, SSM, Secrets Manager, CloudWatch and SNS. Some organizations restrict IAM creation; get manager approval. Verify service quotas, two usable AZs, and your domain's delegated public hosted zone. This project uses **us-east-1** by default; CloudFront and SMS are not required.

**Costs begin during terraform apply**, not when the website first receives traffic. NAT gateway, ALB, RDS, EC2, public IPv4, hosted zone, secrets, storage, logs and data transfer can charge even with low traffic. Use a budget alert, review the AWS Pricing Calculator (https://calculator.aws/), and follow cleanup steps after testing. Default lab RDS is single-AZ; one NAT gateway and the monitoring EC2 are not fully resilient. The new monitoring server uses t3.medium and encrypted 25 GiB gp3; include it in the cost review. The supplied OSS monitoring tools do not require a paid software license.

## 4. Test the application locally first (no AWS charges)

In VS Code open the **CIVICBRIDGE** directory, not its parent.

```bash
python3 -m venv .venv
source .venv/bin/activate            # WSL/Linux/macOS
# Git Bash on Windows: source .venv/Scripts/activate
python -m pip install -r backend/requirements.txt pytest==8.4.2
python -m pytest -q
python -m backend.manage seed
python -m backend.app
```

Open **http://127.0.0.1:5000**. Open http://127.0.0.1:5000/metrics to see local Prometheus metrics after visiting the page. In AWS, the website blocks /metrics; only the separate monitoring SG can scrape port 9101. The local server is not a production server. Demo seed works only with SQLite and is never invoked by EC2.

| Local fictional account | Email | Password |
|---|---|---|
| Requester | member@example.test | LocalDemoOnly!123 |
| Volunteer | helper@example.test | LocalDemoOnly!123 |
| Moderator | admin@example.test | LocalDemoOnly!123 |

Try signing in as the helper; claim a sample request; go to My activity; send a message. Sign in as the member and complete the request. Register a new account, submit a request, sign in as admin and approve it. Demo records are local and never migrate to AWS.

For a clean local database, stop the server and remove **local-data/** only after confirming you do not need its local records. To create a clean local DB without demo accounts, use `python -m backend.manage init` instead of seed, register your own account, then use `python -m backend.manage promote YOUR_EMAIL`.

## 5. Create and push your own private GitHub repository

Create a new **private, empty** repository named `civicbridge` (no README initialization), and copy its HTTPS or SSH URL. Do not upload credentials or actual `terraform.tfvars`. The hidden `.github/` directory must be included; use Git rather than manually uploading files in the browser.

```bash
git init
git checkout -b main
git add .
git status
git commit -m "Initial CivicBridge AWS portfolio project"
git remote add origin https://github.com/YOUR_USERNAME/civicbridge.git
git push -u origin main
```

If you already initialized the repository, use `git branch -M main` and inspect `git remote -v` before adding or modifying the remote. Enable GitHub Actions if the repository settings require it. The initial push runs CI; deployment is skipped until AWS variables are configured.

### Discover the exact GitHub OIDC subject

GitHub → **Actions** → **Discover GitHub OIDC subject** → **Run workflow** on branch **main** → open job logs. Copy exactly the printed `github_oidc_subject = "..."` value. Do not copy a token. The subject may contain immutable owner/repository IDs for newer repositories; the discovery workflow avoids guessing its format.

In AWS Console → IAM → Identity providers, check whether **token.actions.githubusercontent.com** already exists. If yes, verify audience `sts.amazonaws.com` and set `create_github_oidc_provider = false` in the next step. If not, leave true. Do not delete another team's provider. If AWS disallows managing OIDC, use the authorized local deployment alternative in step 9.

## 6. Prepare DNS and Terraform input

Use a new subdomain rather than replacing an existing project. If your domain is `saivardhan.online`, you could choose `civicbridge.saivardhan.online`. Confirm registrar nameservers already delegate the parent domain to your existing public Route 53 hosted zone. Copy its zone ID from **Route 53 → Hosted zones**. Do not create a second hosted zone with the same parent name or overwrite records for another project.

Find your own public IPv4 address using a trusted network/IP checker and use `/32` for initial testing. If your ISP changes your IP, update the CIDR and apply Terraform again. Never enter a private 192.168/10.x address as the ALB public client CIDR.

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars
```

Open `terraform.tfvars` and replace:

| Field | Your value |
|---|---|
| project_name | civicbridge (or unique lowercase name) |
| environment | dev |
| aws_region | us-east-1 |
| domain_name | your dedicated subdomain |
| hosted_zone_id | existing public hosted-zone ID |
| allowed_cidrs | your trusted public IPv4 /32, optionally manager's public /32 |
| github_oidc_subject | exact discovered GitHub OIDC subject |
| create_github_oidc_provider | true only if not already present |
| alert_email | optional email for CloudWatch AND Alertmanager; confirm SNS |
| instance_type | t3.small |
| db_instance_class | db.t4g.micro |
| db_multi_az | false in the lab |
| protect_database | false in disposable lab; true for durable data |
| max_app_instances | 3 |
| monitoring_instance_type | t3.medium (private observability server) |

Do not manually add the NAT EIP to allowed_cidrs; Terraform creates its own separate HTTPS SG rule for the Blackbox probe. No AWS password or API secret belongs in tfvars. The operator script creates an application DB secret after infrastructure is provisioned. RDS manages its master password in Secrets Manager. Protect Terraform state even though app passwords are not written into it; it contains infrastructure metadata. For team environments, use an approved encrypted remote state backend with locking instead of the local state default. Keep state outside Git.

## 7. Provision AWS infrastructure (Terraform)

From inside `terraform/`:

```bash
terraform init
terraform fmt -check -recursive
terraform validate
terraform plan -out=civicbridge.tfplan
terraform show civicbridge.tfplan
# Review costs, resources and DNS changes. Apply only after approval.
terraform apply civicbridge.tfplan
terraform output
```

ACM DNS certificate validation and RDS creation may take many minutes. Do not press Ctrl+C unless you understand Terraform partial deployment/state. If an apply fails, read the first error, correct the issue, then run plan and apply again. Never blindly create duplicate resources.

At this point the ASG deliberately has **min=0, desired=0**, and the ALB may return 503. This is normal before your first deployment. RDS, ALB, NAT and the private observability server already exist and may be billing. Confirm SNS subscription if requested. Website and missing-app monitoring alerts may fire before the first release; this is expected. The monitoring server bootstraps asynchronously after apply, so wait for cloud-init and check services using SSM.

### Validate the generated infrastructure in console

VPC → six subnets; public route to internet gateway; app route to NAT; DB routes local only.  
EC2 → ALB, listener 443 + 80 redirect, target group `/api/health`, ASG present but no instances yet.  
RDS → private network, PostgreSQL, encryption, status Available.  
Secrets Manager → managed RDS master secret and empty app secret container.  
S3 → private release bucket, versioning, encryption.  
ACM → Issued; Route 53 → new subdomain Alias A pointing to ALB.  
IAM → EC2 app role, separate monitoring role with EC2 discovery/SNS publishing privileges, exact-repo GitHub OIDC role.
EC2 → dedicated private observability instance, no inbound rules or public IP; monitoring SG scrapes app SG ports 9100/9101 only.
S3 → revision-addressed monitoring assets uploaded by Terraform alongside app releases.

## 8. Initialize the app credential (one time)

From project root:

```bash
cd ..
bash scripts/init-app-secret.sh
```

This generates a random 64-character hex password, writes it to the app secret, and prints no password. If it detects an existing current secret, it does not overwrite it. The EC2 bootstrap uses the RDS-managed master credential only during role creation/setup and the application connects with the separate `civicapp` DB role. Do not manually rotate the application secret during a rollout; see operations runbook.

## 9. Configure GitHub CD and deploy

From the project root, retrieve output values:

```bash
terraform -chdir=terraform output -raw aws_region
terraform -chdir=terraform output -raw release_bucket
terraform -chdir=terraform output -raw asg_name
terraform -chdir=terraform output -raw target_group_arn
terraform -chdir=terraform output -raw github_deploy_role_arn
```

GitHub repository → **Settings → Secrets and variables → Actions → Variables → New repository variable**. Enter the following, using the matching Terraform output. Set **AWS_ROLE_ARN last**.

| Repository variable | Terraform output |
|---|---|
| AWS_REGION | aws_region |
| RELEASE_BUCKET | release_bucket |
| ASG_NAME | asg_name |
| TARGET_GROUP_ARN | target_group_arn |
| AWS_ROLE_ARN | github_deploy_role_arn |

These are identifiers, not long-lived access keys. No AWS access-key secret is needed for OIDC.

Go to **Actions → CIVICBRIDGE CI/CD → Run workflow**, branch **main**, rollback_sha blank. CI must pass before deployment. GitHub uploads a versioned, SHA-256-verified source archive to S3, sets the release pointer, then activates one private EC2 instance. It waits for healthy targets. On later main pushes it deploys a new release via an ASG instance refresh. Expect bootstrap time; the workflow waits up to 30 minutes. Do not start two deployments from a local shell and GitHub simultaneously.

### Optional local deploy

If CI passes but your authorized AWS account cannot use GitHub Actions OIDC, an approved operator with AWS CLI access can run:

```bash
git status
bash scripts/local-deploy.sh
```

Run this only after local tests and Terraform validation pass. It uses your terminal's existing AWS credentials and outputs, packages committed HEAD, and runs the same deployment script. If GitHub OIDC is disallowed entirely, Terraform role creation requires the trusted issuer; ask your AWS administrator to authorize/create it before applying the supplied full stack, or remove the GitHub-specific resources only with an approved infrastructure design change. The local mode does not bypass IAM restrictions.

## 10. Verify first deployment and promote your admin

```bash
terraform -chdir=terraform output -raw website_url
```

Open the URL from your allowed network. Check that HTTPS is valid. In EC2 → Target Groups the instance should be Healthy. Browse `https://YOUR_SUBDOMAIN/api/health` and expect:

```json
{"status":"ok"}
```

Register your intended admin email in the website using a strong unique password. Registration does **not** verify email ownership in this pilot; only promote an account you personally registered and authenticated. In AWS Console: EC2 → Instances → select the private application instance → **Connect → Session Manager → Connect**. You must have permission to open SSM sessions. No bastion/public IP/SSH key is required.

Run the following **inside SSM**, replacing the email:

```bash
sudo systemd-run --wait --pipe --collect \
  --property=User=civicbridge \
  --property=Group=civicbridge \
  --property=WorkingDirectory=/opt/civicbridge \
  --property=EnvironmentFile=/etc/civicbridge.env \
  /opt/civicbridge/.venv/bin/python -m backend.manage promote your-email@example.com
```

Sign out/in or reload. Moderation appears. Register two separate real tester accounts (never use local demo password), create a request and perform the workflow in the acceptance checklist.

## 10A. Access Grafana and verify monitoring

Complete [Observability setup and verification](docs/OBSERVABILITY.md). Grafana, Prometheus, Blackbox and Alertmanager are installed by monitoring EC2 user data. No public 3000/9090/9093/9115 ports are required. First verify monitoring bootstrap via SSM; then open the local Grafana tunnel and check the provisioned dashboard, Prometheus targets, website probe, and SNS subscription.

## 11. Subsequent updates

Edit code on a feature branch, run tests, commit, push, open a pull request, require CI, then merge to main. GitHub deploys only after CI passes and repository variables are set.

```bash
git checkout -b feature/improve-board
# edit source
python -m pytest -q
git add frontend backend tests
git commit -m "Improve community board"
git push -u origin feature/improve-board
```

For infrastructure changes: review changes separately, run `terraform plan`, and apply from an authorized operator terminal. GitHub workflow **does not apply infrastructure**, minimizing CI permissions. The launch template update alone does not replace existing instances; trigger a release refresh after infrastructure changes affecting instances. Monitoring config changes are Terraform-managed S3 objects; the revision changes monitoring user data and replaces the standalone instance. Its local history is disposable. Review replacement in the plan and preserve any required history before applying. Application CI/CD does not automatically deploy monitoring configuration.

## 12. Acceptance checklist

- [ ] HTTPS URL resolves from approved client network. HTTP redirects to HTTPS.
- [ ] User registration/login, session cookie, sign-out work.
- [ ] Member-created request is pending and invisible to other users until approved.
- [ ] Admin can approve, reject or remove appropriate requests.
- [ ] Another user claims a request; no self-claim or double claim.
- [ ] Only the requester and assigned volunteer can access private messages.
- [ ] Requester completes assistance, timeline records actions, completed metric increments.
- [ ] Unauthenticated users receive only aggregate stats, no request data.
- [ ] No public EC2 IP, no inbound SSH, DB not public.
- [ ] ALB target healthy; view EC2 access/error logs in CloudWatch.
- [ ] Monitoring EC2 online in SSM, private; Grafana provisioned dashboard opens via tunnel.
- [ ] Prometheus civicbridge-app and civicbridge-node targets UP for every active instance; monitoring-node UP.
- [ ] Probe success=1; public /metrics responds 404; traffic appears in Grafana after several scrapes.
- [ ] Nine alert rules loaded; confirm SNS and perform controlled alert test or synthetic rule test.
- [ ] Verify monitor EC2 CloudWatch status-check alarm.
- [ ] Test subsequent source update and a rollback to a previous commit.
- [ ] Demonstrate SSM and review AWS costs with manager.
- [ ] Complete security/identity, privacy, and resilience review before public access.

## 13. Stop charges safely

See [Operations runbook](docs/OPERATIONS.md) for rollback, troubleshooting and cleanup. Do not delete unrelated Route 53 zones, shared IAM providers or existing infrastructure.

## 14. Verification status

See [TEST-REPORT.md](docs/TEST-REPORT.md). Thirteen SQLite/multiprocess tests, monitoring configuration and synthetic alert tests passed locally. The Terraform provider handshake failed in the execution workspace; complete Terraform validate on your local machine or GitHub CI before applying. CI runs PostgreSQL 16 and Chromium smoke tests; live EC2/Grafana bootstrap and AWS deployment are not verified. No AWS infrastructure was provisioned or GitHub repo created. No claim of zero deployment errors is made.

## 15. License

CivicBridge's original project code and documentation are licensed under the [MIT License](LICENSE), copyright 2026 Sai Vardhan. Third-party software and dependencies remain subject to their respective licenses. The license does not grant permission to access or test the deployed AWS pilot or its data.
