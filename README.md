# Serverless Integration Pipeline

A vendor data integration on AWS serverless, with the release pipeline around it: tag-based promotion through four environments, an approval gate before production, and alerts the moment a partner API starts failing.

**Stack:** AWS Lambda · Amazon EventBridge Scheduler · AWS SAM · S3 · Secrets Manager · SQS · CloudWatch · X-Ray · Terraform · GitHub Actions (OIDC) · Python 3.12

## Architecture

```
EventBridge schedule ──► dealer-sync Lambda ──► vendor REST API
                              │   ▲                  │
                 S3 export ───┘   └── Secrets Manager │ 4xx / 5xx
                                                      ▼
                      retries ──► SQS dead-letter   webhook alert (Slack / Teams)
                                       │
                                CloudWatch alarms
```

1. EventBridge Scheduler runs the sync Lambda on a schedule (enabled in prod only).
2. The Lambda reads the latest export from S3, which stands in for a Snowflake unload.
3. Records go to the vendor API in batches, using a URL and key held in Secrets Manager.
4. A 4xx or 5xx response posts a webhook alert right away (warning for 4xx, critical for 5xx). The invocation then fails, so EventBridge retries it, then moves it to the dead-letter queue, and CloudWatch alarms fire.

## Release flow

```
git tag v1.2.0 ──► build + test ──► dev ──► int ──► test ──► [approval] ──► prod
                    (one artifact)    auto    auto    auto     change gate
```

- **CI** (`ci.yml`) runs on every push and PR: ruff, pytest, cfn-lint, `terraform fmt` and `validate`, and `sam build`.
- **Release** (`release.yml`) runs on a version tag. It builds once and promotes the same artifact through every stage, with a smoke test after each deploy.
- **Prod approval:** the `prod` GitHub environment has required reviewers, so a production release waits for an approved change.
- **No stored AWS keys:** each deploy job assumes an IAM role through GitHub OIDC. Only this repo's environments can assume it.

## Repository layout

| Path | Purpose |
|---|---|
| `src/sync_handler.py` | Scheduled sync: load from S3, batch to the vendor API, alert on errors |
| `src/alerts.py` | Webhook alerts for 4xx/5xx responses; never breaks the sync |
| `src/health_handler.py` | `/health` endpoint used by post-deploy smoke tests |
| `template.yaml` | SAM: functions, schedule, DLQ, encrypted bucket, secret, alarms |
| `terraform/` | GitHub OIDC provider and a least-scope deploy role, with S3 remote state |
| `tests/` | Unit tests with fake S3, Secrets Manager and HTTP clients; no AWS needed |
| `.github/workflows/` | CI, tag-based release, and a reusable per-stage deploy |

## Run the tests locally

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
cfn-lint template.yaml
```

## Set up deployment

1. **Bootstrap the deploy role** (once):
   ```bash
   cd terraform
   terraform init -backend-config="bucket=<your-state-bucket>"
   terraform apply
   ```
2. Add the `deploy_role_arn` output as the repository secret `AWS_ROLE_ARN`. Optionally add `ALERT_WEBHOOK_URL`.
3. Create the GitHub environments `dev`, `int`, `test` and `prod`, and add required reviewers to `prod`.
4. Release:
   ```bash
   git tag v1.0.0 && git push origin v1.0.0
   ```
5. After the first deploy, put the real vendor URL and API key in the `integration/<stage>/vendor` secret.

## Observability

- Structured JSON logs for each sync: integration, total, sent and failed counts
- X-Ray tracing on every function
- CloudWatch alarms on Lambda errors and on dead-letter queue depth
- Instant webhook alerts on vendor API errors, with severity
