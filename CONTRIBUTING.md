# Contributing to CivicBridge

Thank you for helping improve CivicBridge, a community assistance and cloud observability pilot.

## Local development

1. Fork the repository and clone your fork.
2. Use Python 3.11 or 3.12, Git and Terraform. Read the [README](README.md) for platform-specific setup.
3. Create a virtual environment, install `backend/requirements.txt` and `pytest==8.4.2`.
4. Run `python -m pytest -q`, create fictional local demo data, and test the application locally.
5. Create a focused feature branch. Avoid changing unrelated files.

## Before opening a pull request

- Run the application tests and relevant browser checks.
- For infrastructure changes, run `terraform fmt -check -recursive`, `terraform init -backend=false`, and `terraform validate` in the Terraform directory. Do not apply infrastructure in an account you do not own or administer.
- For monitoring changes, run the configuration and alert checks described in [OBSERVABILITY.md](docs/OBSERVABILITY.md).
- Document any behavior, cost, migration, security, or operational changes.
- Use only fictional test data; never add access keys, personal access tokens, real passwords, production data, actual tfvars, or state files to Git.

## Review

Open a pull request describing the problem, solution, tests, and risks. Maintainers should review changes before merging; main-branch merges can trigger an AWS application rollout when deployment is configured.

For suspected security vulnerabilities, contact the maintainer privately rather than publishing exploitable details or credentials in an issue. Do not test against the running pilot without permission.

See [OPERATIONS.md](docs/OPERATIONS.md) for security and production limitations. CivicBridge's original project code and documentation are available under the [MIT License](LICENSE). Retain the copyright and license notices on redistribution; third-party components remain subject to their own licenses.
