# Cloud Deployment Summary & Runbook

**Last Updated:** 2026-12-14  
**Environment:** `prod`  
**AWS Region:** `us-east-2`  
**AWS Account ID:** `<AWS_ACCOUNT_ID>`

---

## 1. Deployed Resources

| Resource Type | Name / Identifier | ARN / URI / Details | Purpose |
| :--- | :--- | :--- | :--- |
| **Lambda Function** | `etl-pipeline` | `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline` | Extracts, transforms, and loads raw data into the database. |
| **Lambda Function** | `enrichment-pipeline` | `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:enrichment-pipeline` | Enriches landed records with external/derived data. |
| **ECS Fargate Service** | `py4-dashboard-cluster` / `py4-dashboard-task-service-k8ei2rie` | `0.5 vCPU`, `1 GB` RAM, port `8501` (scaled to `0` between demos) | Hosts the containerized Streamlit dashboard. |
| **ECR Repository** | `fall-practicum-py-team4` | `<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4` (Lifecycle: keep last 3 images) | Stores container images for `etl-pipeline` and `enrichment-pipeline`. |
| **ECR Repository** | `fall-practicum-py-team4-dashboard` | `<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard` (Lifecycle: keep last 3 images) | Stores container images for `py4-dashboard-cluster`. |
| **CloudFormation / SAM Stack** | `city-air-tracker-prod` | Defined in [`template.yaml`](../template.yaml) (see [`sam_info.md`](./sam_info.md)) | Manages the production Lambdas, Step Functions state machine, EventBridge schedule, and CloudWatch alarms. |
| **Step Functions** | `city-air-tracker-daily-pipeline` | Standard workflow (`etl-pipeline` → `enrichment-pipeline` with `max_batches: 12`, including after ETL failure) | Orchestrates daily sequential execution via SAM stack `city-air-tracker-prod`. |
| **EventBridge Rule** | `city-air-tracker-daily-schedule` | `cron(0 13 * * ? *)` (13:00 UTC daily), `ENABLED`, target input `{}`, DLQ `city-air-tracker-daily-dlq` | Triggers `city-air-tracker-daily-pipeline` daily with 2 retries (3600s max age) and SQS DLQ fallback. |
| **SNS Topic** | `etl-pipeline-alerts` | `arn:aws:sns:us-east-2:<AWS_ACCOUNT_ID>:etl-pipeline-alerts` | Receives alarm notifications and forwards to subscribers (email). |
| **CloudWatch Alarm** | `etl-pipeline-errors` | Metric: `Errors` (> 0) | Alerts via SNS when `etl-pipeline` fails. |
| **CloudWatch Alarm** | `enrichment-pipeline-errors` | Metric: `Errors` (> 0) | Alerts via SNS when `enrichment-pipeline` fails. |
| **SSM Parameters** | 5 parameters (see Section 3) | Flat names | Stores runtime secrets and configuration values. |
---

> *See `aws_iam_policies_team_setup.md` for IAM roles (`EtlDeployRole`, `EtlLambdaRole`, `StepFunctionsPipelineRole`, `EventBridgeStartStepFunctionsRole`, `EcsDashboardExecutionRole`), OIDC trust policies, and CLI/Docker deployment steps.*


## 2. Monitoring & Alarms (CloudWatch + SNS)

| Alarm Name | Target Resource | Metric | Threshold / Condition | Evaluation Period | Action (SNS Topic) |
|---|---|---|---|---|---|
| `etl-pipeline-errors` | `etl-pipeline` | `Errors` | `>= 1` | 1 period of 5 min | `etl-pipeline-alerts` |
| `enrichment-pipeline-errors` | `enrichment-pipeline` | `Errors` | `>= 1` | 1 period of 5 min | `etl-pipeline-alerts` |

* **SNS Topic:** `etl-pipeline-alerts` (`arn:aws:sns:us-east-2:<AWS_ACCOUNT_ID>:etl-pipeline-alerts`)
* **Subscribers:** Team email
* **Log Groups:**
  * `/aws/lambda/etl-pipeline`
  * `/aws/lambda/enrichment-pipeline`
  * `/ecs/py4-dashboard-task`
* **Cost Monitoring (AWS Budgets):** Configured with a `$10.00` monthly cost threshold alarm to alert the team early against unexpected spend.

### EventBridge Dead-Letter Queue (`city-air-tracker-daily-dlq`)

* **What Is Captured:** Raw EventBridge scheduled event JSON payloads that failed to invoke the Step Functions target (for example, due to throttling, target misconfiguration, or IAM permission errors), along with SQS message attributes (`ERROR_CODE`, `ERROR_MESSAGE`, `RULE_ARN`, `TARGET_ARN`). *(Runtime exceptions inside `etl-pipeline` or `enrichment-pipeline` after Step Functions starts are handled by Step Functions `Catch: States.ALL`, CloudWatch Alarms, and `pipeline_runs` rather than this queue.)*

* **Inspecting Failed Events:** Open **Amazon SQS (`us-east-2`) → `city-air-tracker-daily-dlq` → Send and receive messages → Poll for messages**, or run:
  ```bash
  aws sqs receive-message \
    --queue-url https://sqs.us-east-2.amazonaws.com/<AWS_ACCOUNT_ID>/city-air-tracker-daily-dlq \
    --attribute-names All \
    --message-attribute-names All \
    --max-number-of-messages 5 \
    --visibility-timeout 30 \
    --region us-east-2
  ```

* **Retrying or Discarding:** After resolving the underlying trigger issue, replay the missed run by starting the `city-air-tracker-*` Step Functions state machine (or invoking `etl-pipeline` manually), then delete the processed message from the queue via the console or `aws sqs delete-message --receipt-handle "<RECEIPT_HANDLE>"` (or discard it directly if a newer daily run has already caught up).

---

## 3. Runtime Configuration

### Lambda Compute Settings

| Function | Memory (MB) | Timeout (Seconds) | Ephemeral Storage (MB) | Reserved Concurrency | Architecture |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `etl-pipeline` | `512` | `900` | `512` | `1` | `x86_64` |
| `enrichment-pipeline` | `512` | `900` | `512` | `1` | `x86_64` |

### SSM Parameter Store Mapping

| # | SSM Parameter Name | Type | Mapped Environment Variable | Used By |
| :--- | :--- | :--- | :--- | :--- |
| 1 | `SUPABASE_KEY` | `SecureString` | `SUPABASE_KEY_SSM_PARAMETER` | `etl-pipeline`, `enrichment-pipeline`, `py4-dashboard-task` |
| 2 | `SUPABASE_URL` | `SecureString` | `SUPABASE_URL_SSM_PARAMETER` | `etl-pipeline`, `enrichment-pipeline`, `py4-dashboard-task` |
| 3 | `OPENWEATHER_API_KEY` | `SecureString` | `OPENWEATHER_API_KEY_SSM_PARAMETER` | `etl-pipeline` |
| 4 | `OPENROUTER_API_KEY` | `SecureString` | `OPENROUTER_API_KEY_SSM_PARAMETER` | `enrichment-pipeline` |
| 5 | `OPENROUTER_MODEL` | `SecureString` | `OPENROUTER_MODEL_SSM_PARAMETER` | `enrichment-pipeline` |

---

## 4. Local vs. Cloud Differences

| Dimension | Local Development | AWS Cloud Deployment | Notes / Trade-offs |
| :--- | :--- | :--- | :--- |
| **Orchestration** | **Prefect** (local flows, tasks, retries, UI) | **AWS Step Functions + EventBridge + Lambda (deployed via AWS SAM)** (serverless event-driven execution) | Lambda removes the need to host a Prefect server/worker, though complex DAG retries and observability shift to CloudWatch/EventBridge. |
| **Configuration & Secrets** | **`.env` file** (loaded via `python-dotenv` or shell) | **AWS SSM Parameter Store** (fetched at runtime or injected via deploy script/IaC) | SSM provides centralized secret rotation, KMS encryption, and IAM-scoped access without committing secrets to disk. |
| **Packaging** | **ZIP / Local Python virtualenv** | **Container Image (ECR)** | Container images bypass Lambda's 250 MB unzipped size limit, allowing heavier data dependencies (e.g., `pandas`, `numpy`) and consistent OS-level libraries. |

---

## 5. Verification Evidence

### Production SAM Cutover & Automated Pipeline Verification (`2026-12-13` – `2026-12-14`)

* **2026-12-13 13:00 UTC (Daily Scheduled Run):** Loaded `288` ETL records into `gold_air_data` (`pipeline_runs` ID `a60760ad-bb56-4ee7-a9f6-d4d89206206f`), followed by `264` records enriched (`55f5ea46-c407-40fb-8257-3fb44e951a27`) plus `24` enriched during the `13:00 UTC` run.
* **2026-12-14 03:12 UTC / 2026-12-13 10:12 PM EST (`sam-test` Isolated Run):** Isolated SAM test invocation loaded `144` ETL records into `gold_air_data` (`d0f50558-78e9-496e-aea5-d5e4c3d40d0e`) and enriched `24` records (`max_batches: 1`, `e64c7d9f-ee09-4e54-8276-cb4a292e14f8`), verified in CloudWatch Logs and Supabase (`pipeline_runs` and `gold_air_data`).
* **2026-12-14 13:00 UTC (8:00 AM EST Scheduled Run):** Legacy automated Step Functions execution ran prior to cutover, adding `0` new ETL records (`e56f8051-f8e2-424c-a449-1f059c51ee71`) and enriching the remaining `120` backlog records (`9b21ecf1-2d3e-4c51-877b-57c9f5fdadb7`).
* **2026-12-14 14:00 UTC (9:00 AM EST Production Cutover):** Legacy manual resources were removed and `city-air-tracker-prod` reached `CREATE_COMPLETE` in `us-east-2` (image tag `dcb105bd3cf4183de2afd1e6bbe0ebb02a3fe698`) with `etl-pipeline` and `enrichment-pipeline` active, `city-air-tracker-daily-schedule` (`cron(0 13 * * ? *)`, `ENABLED`) targeting `city-air-tracker-daily-pipeline` (`max_batches: 12`), and `city-air-tracker-daily-dlq` attached via `DeadLetterConfig`. The temporary `city-air-tracker-sam-test` stack was deleted via `sam delete`.
* **Dashboard Verification (`py4-dashboard-cluster`):** Kept scaled to `0` between demos; live verification of newly landed and enriched `gold_air_data` records in the Streamlit UI (`port 8501`), verification screenshot in Jira.

### Idempotency Check (Second Run Creates No Duplicates)

* **Back-to-Back Execution Proof (`2026-12-13` → `2026-12-14`):** After the `2026-12-13 13:00 UTC` run (`288` ETL records) and the `2026-12-14 03:12 UTC` `sam-test` run (`144` ETL records, `24` enriched), the subsequent scheduled run at `2026-12-14 13:00 UTC` re-executed the full pipeline without duplicating data:
  * **ETL Step (`etl-pipeline`):** Incremental date planning detected all `432` records (`288 + 144`) were already present, resulting in `0` duplicate rows inserted (`records_added = 0`, run `e56f8051-f8e2-424c-a449-1f059c51ee71`).
  * **Enrichment Step (`enrichment-pipeline`):** Selected only rows where `llm_response IS NULL`, skipping all already-enriched rows and processing solely the remaining `120` unenriched rows from the `sam-test` batch, run `9b21ecf1-2d3e-4c51-877b-57c9f5fdadb7`).
* **Dimension Idempotency (`2026-12-09` Baseline):** Re-running `etl-pipeline` for `New York` also confirmed city geocoding deduplication (`extract_geocoding: 0`, `load_raw_cities: 0`, `load_gold_cities: 0`).
* **Database Uniqueness Verification Query (`retrieve_date >= '2026-12-13'`):**
  ```sql
  SELECT
    COUNT(*) AS total_rows,
    COUNT(DISTINCT (city_id, date_time)) AS unique_city_timestamps,
    COUNT(llm_response) AS enriched_rows
  FROM gold_air_data
  WHERE retrieve_date >= '2026-12-13';
  ```
  **Query Result:**
  ```json
  [
    {
      "total_rows": 432,
      "unique_city_timestamps": 432,
      "enriched_rows": 432
    }
  ]
  ```
  *(Reconciles exact row counts across `pipeline_runs`: `288` ETL rows from `2026-12-13 13:00 UTC` + `144` ETL rows from `2026-12-14 03:12 UTC` + `0` rows from `2026-12-14 13:00 UTC` = `432` total rows, with `432` unique `(city_id, date_time)` records and all `432` rows enriched.)*

### Non-Happy-Path Verification (Partial Batch Failure & Automated Recovery)

* **Scenario Tested (`2026-12-09` Enrichment Batch Validation Failure):** During a 3-batch enrichment run (`max_batches: 3`, 72 target rows), Batch 1 (`24` rows) succeeded and persisted to `gold_air_data`, while Batch 2 failed upstream LLM JSON schema validation (`EnrichmentBatchError: LLM batch validation failed: Expected JSON object`).
* **Observed Failure Handling & Recovery:**
  1. **Graceful Partial Persistence & Audit Logging:** Batch 1's `24` enriched rows were committed prior to the Batch 2 exception, and `pipeline_runs` recorded a `FAILED` audit row (`id: 93a84b79-d474-480b-93ab-52a42ee32ba8`) capturing the exact exception message and partial `records_added: 24`.
  2. **Alarming:** The Lambda error metric incremented (`Errors >= 1`), triggering the `enrichment-pipeline-errors` CloudWatch alarm → `etl-pipeline-alerts` SNS notification, verification screenshot in Jira.
  3. **Idempotent Retry Recovery:** Re-invoking `enrichment-pipeline` (`RequestId: 3a3103b0-d57b-4f90-b06c-fcc8a33f1968`) automatically skipped the `24` persisted rows from Run 1 and enriched the remaining `48` rows (`status: SUCCESS`), completing all `72` records without duplication.
* **Orchestration-Level Fault Tolerance (`city-air-tracker-daily-pipeline`):** In Step Functions, the `Run ETL` state defines `Catch: States.ALL` routed to `Run Enrichment`, ensuring a transient OpenWeather/ETL error does not block `enrichment-pipeline` from clearing unenriched backlog records.

### Pre-Cutover Manual Lambda Invocation Baseline (`2026-12-09`)

#### ETL Lambda

```bash
aws lambda invoke \
  --function-name etl-pipeline \
  --region us-east-2 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"mode": "incremental", "max_dates_per_city": 3}' \
  response.json && cat response.json
```

**Response Output:**
```json
{"status": "SUCCESS", "mode": "incremental", "max_dates_per_city": 3, "cities": ["New York"], "counts": {"planning_cities": 1, "planning_dates": 3, "extract_geocoding": 0, "load_raw_cities": 0, "transform_cities": 0, "load_gold_cities": 0, "extract_air_pollution": 3, "load_raw_air_pollution": 3, "transform_air_records": 72, "transform_rolling_records": 72, "load_gold_air_records": 72}, "succeeded_cities": ["new york"], "failed_cities": []}
```

#### Enrichment Lambda

```bash
aws lambda invoke \
  --function-name enrichment-pipeline \
  --region us-east-2 \
  --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"max_batches": 3}' \
  response.json && cat response.json
```

**Response Output (Run 1 — `RequestId: 93a84b79-d474-480b-93ab-52a42ee32ba8`, 24 rows saved before Batch 2 failed):**
```json
{
  "errorMessage": "LLM batch validation failed: Expected JSON object",
  "errorType": "EnrichmentBatchError",
  "requestId": "93a84b79-d474-480b-93ab-52a42ee32ba8",
  "stackTrace": [
    "  File \"/var/task/services/pipeline/src/pipeline/orchestration/enrichment_lambda_handler.py\", line 41, in lambda_handler\n    result = run_enrichment(\n",
    "  File \"/var/task/services/pipeline/src/pipeline/llm_enrich/enrich.py\", line 293, in run_enrichment\n    responses, llm_model = enrich_batch(batch)\n",
    "  File \"/var/task/services/pipeline/src/pipeline/llm_enrich/enrich.py\", line 157, in enrich_batch\n    raise EnrichmentBatchError(\n"
  ]
}
```

**Response Output (Run 2 — `RequestId: 3a3103b0-d57b-4f90-b06c-fcc8a33f1968`, remaining 48 rows saved):**
```json
{
  "success": 48,
  "llm_model": "meta/muse-ember-1.1:free, nvidia/nemotron-3.5-super-vl:free",
  "prompt_version": "v2"
}
```

### Database Verification: Rows Landed

```sql
SELECT
  retrieve_date,
  COUNT(llm_response) AS rows_loaded
FROM gold_air_data
WHERE retrieve_date = '2026-12-09'
GROUP BY retrieve_date;
```

**Query Result:**
```text
retrieve_date | rows_loaded
--------------+------------
2026-12-09    |     72
```

### Database Verification: `pipeline_runs` Audit Row

```sql
SELECT
  id,
  process,
  run_type,
  status,
  message,
  records_added,
  runs_time,
  created_at,
  llm_model,
  prompt_version
FROM pipeline_runs
ORDER BY created_at DESC
LIMIT 3;
```

**Query Result:**
```text
  -[ RECORD 1 ]------------------------------------------------------------------------------------
  id             | 3a3103b0-d57b-4f90-b06c-fcc8a33f1968
  process        | City Air Tracker LLM Enrichment
  run_type       | PIPELINE
  status         | SUCCESS
  message        |
  records_added  | 48
  runs_time      | 55.7
  created_at     | 2026-12-09 13:59:19.497286+00
  llm_model      | meta/muse-ember-1.1:free, nvidia/nemotron-3.5-super-vl:free
  prompt_version | v2
  -[ RECORD 2 ]------------------------------------------------------------------------------------
  id             | 93a84b79-d474-480b-93ab-52a42ee32ba8
  process        | City Air Tracker LLM Enrichment
  run_type       | PIPELINE
  status         | FAILED
  message        | EnrichmentBatchError: LLM batch validation failed: Expected JSON object
  records_added  | 24
  runs_time      | 121.57
  created_at     | 2026-12-09 13:57:14.263334+00
  llm_model      | nvidia/nemotron-3-ultra-550b-a55b:free
  prompt_version | v2
  -[ RECORD 3 ]------------------------------------------------------------------------------------
  id             | b5ca782b-b27d-435b-a773-5142e97eeff2
  process        | City Air Tracker ETL
  run_type       | PIPELINE
  status         | SUCCESS
  message        |
  records_added  | 72
  runs_time      | 2.66
  created_at     | 2026-12-09 13:54:12.477132+00
  llm_model      | NULL
  prompt_version | NULL

```

---

## 6. Known Issues & Open Questions

### Known Issues & Operational Notes

* **Shared ECR Image Requirement:** Both `etl-pipeline` and `enrichment-pipeline` share `fall-practicum-py-team4`. Because AWS Lambda pins `@sha256:` digests and ECR retains only the last 3 images, every ETL image push must update both Lambda functions to prevent `StateReasonCode: ImageDeleted` errors.

* **CloudFormation `ImageUri` Drift vs. CI/CD Updates:** GitHub Actions (`.github/workflows/deploy.yml`) updates `etl-pipeline` and `enrichment-pipeline` directly via `aws lambda update-function-code` on merges to `main`, rather than re-running `aws cloudformation deploy`. Because `fall-practicum-py-team4` retains only the 3 most recent images in ECR, the original `ImageUri` parameter stored in the `city-air-tracker-prod` stack metadata will eventually expire after 3+ newer pushes. This causes no runtime outage (live Lambdas point to the newest digest), but if re-running `aws cloudformation deploy` or recreating the stack later, pass the latest commit-SHA tag currently in ECR rather than the initial deployment tag.

* **CI/CD Deployment and Scope:** Automated GitHub Actions CI/CD deployment (`.github/workflows/deploy.yml`) is active for pushes/merges to `main`. Each run assumes `EtlDeployRole` via OIDC (`repo:Code-the-Dream-School@65357669/fall-practicum-py-team4@1396633356:ref:refs/heads/main`), builds the `linux/amd64` container image without provenance/SBOM attestations, pushes it to `fall-practicum-py-team4` tagged with `${{ github.sha }}`, and updates `etl-pipeline` and then `enrichment-pipeline` sequentially (`aws lambda wait function-updated-v2`). Because `etl-pipeline` updates and waits first, a build, push, or `etl-pipeline` update failure halts the workflow before `enrichment-pipeline` is modified. Workflow failures appear in the GitHub Actions **Deploy Lambda Function** run log, and deployed digests/states can be verified via `aws lambda get-function` (see `lambda_deployment.md`). The Streamlit dashboard (`py4-dashboard-cluster`) intentionally remains on a manual ECR `:latest` push workflow (see `dashboard_deployment.md`) since it stays scaled to `0` between demos.

* **Reserved Concurrency (`1`):** Both `etl-pipeline` and `enrichment-pipeline` are capped at `1` concurrent execution to prevent overlapping runs (e.g., manual tests colliding with scheduled Step Functions executions), avoid duplicate batch processing, and cap worst-case concurrency spend.

* **Automated Scheduling & CloudWatch Log Retention:** Automated daily scheduling (`city-air-tracker-daily-schedule` at `13:00 UTC` → `city-air-tracker-daily-pipeline`) is live and managed via the `city-air-tracker-prod` SAM/CloudFormation stack (`template.yaml`). CloudWatch log groups (`/aws/lambda/...` and `/ecs/py4-dashboard-task`) remain external to the SAM stack; a log retention policy (e.g., 14 or 30 days) still needs to be applied.

### Open Questions

* **CloudWatch Log Retention:** What retention window (e.g., 14 or 30 days) should be set for the Lambda and ECS CloudWatch log groups?