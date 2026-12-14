# AWS Lambda Deployment (`etl-pipeline` & `enrichment-pipeline`)

Both `etl-pipeline` and `enrichment-pipeline` are deployed as container-image AWS Lambda functions in `us-east-2` from a shared ECR image (`fall-practicum-py-team4`).

* **`etl-pipeline`** (`pipeline.orchestration.lambda_handler.lambda_handler`): Reads city names from `config/cities.txt`, uses `AirPollutionPlanner` to select missing dates, geocodes new cities into `gold_cities`, pulls OpenWeather historical air pollution data, computes 7-day rolling averages, and upserts raw and gold tables in Supabase.

* **`enrichment-pipeline`** (overrides the container `CMD` to `pipeline.orchestration.enrichment_lambda_handler.lambda_handler`): Reads unenriched gold air quality records from Supabase, generates natural-language air quality summaries via OpenRouter (configured via the OPENROUTER_MODEL SSM parameter), and writes the enriched insights back to Supabase.

On failure, both handlers log the failed stage and partial counts and re-raise so AWS Lambda, Step Functions, and CloudWatch Alarms report a failed invocation.

> *See [aws_iam_policies_team_setup](./aws_iam_policies_team_setup.md) for IAM role policies (`EtlDeployRole`, `EtlLambdaRole`), OIDC CI/CD setup, and one-time `~/.aws/config` / `ecr-login` configuration. See [deployment_notes](./deployment_notes.md) for the full deployed resource inventory and verification logs.*

## Event Shapes

### `etl-pipeline`

The city list is packaged into the container image from `services/pipeline/config/cities.txt` (one city per line; blank lines and `#` comments are ignored). Rebuild, push, and redeploy whenever the city list changes.

Invocations (manual, EventBridge, or Step Functions) accept an empty JSON object `{}` for incremental planning, or optional planner settings (also supported under an EventBridge event's `detail` property):

```json
{
  "mode": "incremental",
  "max_dates_per_city": 3
}
```

* `mode`: Defaults to `incremental`; can be set to `backfill` (67-day default window).
* `max_dates_per_city`: Optional positive integer to cap dates per city and stay within the `900s` Lambda timeout.

### `enrichment-pipeline`

Invocations accept `{}` to process all pending batches (1 batch == 24 records as a single call to the LLM), or an optional batch cap:

```json
{
  "max_batches": 1
}
```

* `max_batches`: Optional positive integer limiting the number of LLM enrichment batches processed in a single invocation.

## AWS Configuration (`us-east-2`)

### 1. Runtime & Compute

* **Functions:** `etl-pipeline` and `enrichment-pipeline`
* **Packaging:** Shared container image from ECR repository `fall-practicum-py-team4` (`enrichment-pipeline` overrides the container `CMD` to invoke the enrichment handler)
* **Compute Settings:** `512 MB` memory, `900s` timeout, `512 MB` ephemeral storage, 1 reserved concurrency (prevents overlapping runs and race conditions), `x86_64` architecture.
* **Execution Role:** `EtlLambdaRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlLambdaRole`) — scoped to read-only SSM access for the 5 pipeline parameters and write-only CloudWatch Logs access to `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline`.
* **Network:** Runs outside a private VPC with direct outbound HTTPS access to Open-Meteo, OpenWeather, OpenRouter, and Supabase PostgreSQL.

### 2. SSM Parameter Store & Environment Variables

Secrets are stored in AWS Systems Manager Parameter Store as flat, root-level `SecureString` parameters (no path prefix) and mapped via pointer environment variables:

| SSM Parameter Name | Lambda Environment Variable | Used By |
| :--- | :--- | :--- |
| `OPENWEATHER_API_KEY` | `OPENWEATHER_API_KEY_SSM_PARAMETER` | `etl-pipeline` |
| `SUPABASE_URL` | `SUPABASE_URL_SSM_PARAMETER` | `etl-pipeline`, `enrichment-pipeline` |
| `SUPABASE_KEY` | `SUPABASE_KEY_SSM_PARAMETER` | `etl-pipeline`, `enrichment-pipeline` |
| `OPENROUTER_API_KEY` | `OPENROUTER_API_KEY_SSM_PARAMETER` | `enrichment-pipeline` |
| `OPENROUTER_MODEL` | `OPENROUTER_MODEL_SSM_PARAMETER` | `enrichment-pipeline` |

Secrets are fetched at invocation time from SSM and are never logged or baked into the Docker image.

### 3. Orchestration & Monitoring

- **Scheduling & Chaining:** The daily schedule (`city-air-tracker-daily-schedule` at `cron(0 13 * * ? *)` UTC, `ENABLED`) triggers the Standard Step Functions workflow (`city-air-tracker-daily-pipeline`), which runs `etl-pipeline` followed by `enrichment-pipeline` (`max_batches: 12`), including after ETL failure. Both functions, the workflow, the schedule (with `city-air-tracker-daily-dlq` attached), and the CloudWatch alarms are managed by the `city-air-tracker-prod` SAM/CloudFormation stack (`template.yaml`; see the [SAM deployment runbook](./sam_info.md)).
- **Alarms & Logs:** CloudWatch Alarms (`etl-pipeline-errors` and `enrichment-pipeline-errors`, `Errors >= 1` over 5 minutes) publish failure notifications to the `etl-pipeline-alerts` SNS topic. Execution logs stream to `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline`. See [CloudWatch alarm documentation](./cloudwatch_alarm_documentation.md) for threshold rules and alert testing.

## Build, Push & Deploy Container Image

*(All CLI commands below use standard **Bash** syntax, compatible with macOS, Linux, WSL, and Windows Git Bash.)*

### Automated GitHub Actions CI/CD (`main`)

Pushes and merged pull requests to `main` automatically trigger `.github/workflows/deploy.yml`:
1. **Authenticate via OIDC:** Assumes `arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlDeployRole` (`id-token: write`) without stored AWS secrets.
2. **Build & Push Image:** Builds the `linux/amd64` image (`--provenance=false --sbom=false`), tags it with `${{ github.sha }}`, and pushes it to `fall-practicum-py-team4`.
3. **Sequential Rollout & Failure Handling:** Updates `etl-pipeline` first and waits (`aws lambda wait function-updated-v2`) before updating `enrichment-pipeline`. If authentication, image build/push, or the `etl-pipeline` update fails, the workflow stops immediately before touching `enrichment-pipeline`.
4. **How to Check for Failures:** Check the **Actions → Deploy Lambda Function** workflow log in GitHub for step errors, inspect `Code.ResolvedImageUri` and `Configuration.LastUpdateStatus` via `aws lambda get-function`, or query `AssumeRoleWithWebIdentity` events in AWS CloudTrail (`us-east-2`) if OIDC authentication is rejected.

### Manual Local Deployment (`--profile etl-deploy`)

For local testing or manual deploys outside `main`, assume `EtlDeployRole` via `--profile etl-deploy` with `amazon-ecr-credential-helper` (`ecr-login`):


1. **Build a Lambda-compatible `linux/amd64` image locally** (disabling OCI provenance/SBOM attestations, which Lambda rejects):

   ```bash
   docker buildx build \
     --platform linux/amd64 \
     --provenance=false \
     --sbom=false \
     -t <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --load .
   ```

2. **Sanity-check the handler imports inside the container:**

   ```bash
   docker run --rm --entrypoint python \
     <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     -c "from pipeline.orchestration.lambda_handler import lambda_handler; from pipeline.orchestration.enrichment_lambda_handler import lambda_handler as enrich_handler; print(lambda_handler, enrich_handler)"
   ```

3. **Push the image to ECR** (prefix `AWS_PROFILE=etl-deploy` inline so `ecr-login` assumes `EtlDeployRole` for this command only without leaving `AWS_PROFILE` set in your shell):

   ```bash
   AWS_PROFILE=etl-deploy docker push <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest
   ```

4. **Update both Lambda functions to the new image digest:**
   Because AWS Lambda pins each function to a specific `@sha256:` digest and the ECR lifecycle policy retains only the **3 most recent images**, always update **both** `etl-pipeline` and `enrichment-pipeline` after pushing `:latest` to prevent `StateReasonCode: ImageDeleted` errors:

   ```bash
   aws lambda update-function-code \
     --function-name etl-pipeline \
     --image-uri <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --profile etl-deploy \
     --region us-east-2

   aws lambda update-function-code \
     --function-name enrichment-pipeline \
     --image-uri <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --profile etl-deploy \
     --region us-east-2
   ```

5. **Verify both deployments completed** (`State: "Active"`, `LastUpdateStatus: "Successful"`):

   ```bash
   aws lambda get-function \
     --function-name etl-pipeline \
     --query "Configuration.{State:State,LastUpdateStatus:LastUpdateStatus,Timeout:Timeout,MemorySize:MemorySize}" \
     --profile etl-deploy \
     --region us-east-2

   aws lambda get-function \
     --function-name enrichment-pipeline \
     --query "Configuration.{State:State,LastUpdateStatus:LastUpdateStatus,Timeout:Timeout,MemorySize:MemorySize}" \
     --profile etl-deploy \
     --region us-east-2
   ```

## Manual Verification & Local Checks

### Manual AWS Invocations

Invoke both functions directly (using your default `POWERUSER` profile) to verify live runs:

```bash
# 1. Invoke etl-pipeline
aws lambda invoke \
  --function-name etl-pipeline \
  --region us-east-2 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"mode": "incremental", "max_dates_per_city": 3}' \
  etl_response.json && cat etl_response.json

# 2. Invoke enrichment-pipeline
aws lambda invoke \
  --function-name enrichment-pipeline \
  --region us-east-2 \
  --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"max_batches": 1}' \
  enrichment_response.json && cat enrichment_response.json
```

> **Database Verification:** After confirming successful invocations (`"statusCode": 200`), run the Supabase SQL verification queries in **Section 5 (Verification Evidence)** of [deployment_notes.md](./deployment_notes.md) to confirm rows landed, LLM-enriched insights were written, and `pipeline_runs` audit entries were recorded.

### Local Unit Tests

Install the project's dependencies and run both Lambda handler test suites (`test_lambda_handler.py` and `test_enrichment_lambda_handler.py`) from the repository root:

```bash
python -m pip install -r requirements.txt -r requirements-lambda.txt
python -m pytest services/pipeline/tests/handler/ -q
```

These tests mock SSM, Supabase, and external APIs so they do not require AWS credentials or modify a database.