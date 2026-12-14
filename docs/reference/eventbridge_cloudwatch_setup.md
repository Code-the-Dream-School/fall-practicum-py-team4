# EventBridge Scheduling & CloudWatch Monitoring

City Air Tracker | AWS Region: `us-east-2` (Ohio) | Updated: December 12, 2026

## 1. Overview & Architecture

The daily workflow uses an Amazon EventBridge **scheduled rule (legacy)** on the default event bus to start an AWS Step Functions Standard state machine. Step Functions invokes the existing ETL Lambda first, waits for its outcome, and then invokes the enrichment Lambda. Each function writes its own logs to CloudWatch and records pipeline-level execution information in Supabase.

```mermaid
flowchart TD
    A[EventBridge daily rule] --> B[Step Functions Standard workflow]
    B --> C[etl-pipeline]
    C -->|Success| D[enrichment-pipeline]
    C -->|Caught failure| D
    D --> E[Final workflow status]
    C -.-> F[CloudWatch Logs and Supabase]
    D -.-> F
    A -.->|Undelivered event| G[SQS dead-letter queue]
```

The ETL catch handler routes ordinary catchable task failures to enrichment, allowing it to process previously saved records even if ingestion fails. An enrichment failure does not rerun ETL or roll back its committed database changes. The overall workflow reports failure when either pipeline fails. This does not imply that the other Lambda failed. Certain terminal Step Functions errors cannot be caught by `States.ALL`.

## 2. Schedule & Configuration

| Setting | Configured value |
| :--- | :--- |
| Rule name | `city-air-tracker-daily-schedule` |
| Rule type / event bus | Scheduled rule (legacy) / `default` |
| Schedule expression | `cron(0 13 * * ? *)` |
| Frequency | Once daily, including weekends |
| Execution time | 13:00 UTC (8:00 AM EST; 9:00 AM EDT) |
| Target | `city-air-tracker-daily-pipeline` |
| Workflow type | Standard |
| EventBridge execution role | `EventBridgeStartStepFunctionsRole` |
| Step Functions execution role | `StepFunctionsPipelineRole` |
| Target input | Constant JSON; intended value `{}` (confirm saved input) |
| Enrichment payload | `{"max_batches": 12}` (reported updated) |
| Delivery retries | 2, for retryable target delivery failures |
| Maximum event age | 1 hour |
| Dead-letter queue | `city-air-tracker-daily-dlq` |
| Rule status | Enabled (managed by CloudFormation/SAM stack `city-air-tracker-prod`) |

The rule uses a fixed UTC time; it does not adjust for daylight saving time. The first expected trigger after creation on December 12, 2026 is December 13, 2026 at 13:00 UTC (8 AM EST), assuming the rule is enabled.

### Frequency & cost rationale

A single morning run provides a daily refresh while limiting calls to OpenWeather, OpenRouter and Supabase. Sequential execution allows enrichment to process records already saved by ETL without relying on a fixed delay between two separate schedules. This frequency is consistent with the team's documented daily schedule and cost-control approach.

Enrichment is capped at 12 batches of up to 24 records, or 288 records per invocation (configured in `template.yaml`). It may process fewer when the backlog is smaller. Retries and manual reruns can increase requests. Check whether daily incoming records exceed enrichment throughput and monitor OpenRouter quotas and the Lambda timeout of 900 seconds.

For a 31-day month, the baseline is 31 workflow executions, 62 Lambda invocations, approximately 124 Standard state transitions (four states per successful execution), and up to 372 initial enrichment API requests, excluding retries and manual tests. At the documented 512 MB memory and 900-second timeout for each function, even if both ran to the full timeout each day, baseline Lambda compute would be approximately 27,900 GB-seconds per month. AWS lists monthly free allowances of 4,000 Standard state transitions, 1 million Lambda requests and 400,000 GB-seconds of Lambda compute. These estimates are modest relative to those allowances, but shared account usage, eligibility, retries, logs, external API limits and other services must be considered. The team's IAM documentation also describes a $10 monthly AWS budget alert; it is not a hard spending cap.

## 3. Manual vs. Scheduled Execution

| Manual | Scheduled |
| :--- | :--- |
| Operator selects **Start execution** in Step Functions | EventBridge calls `StartExecution` at the configured time |
| Operator supplies the workflow input | EventBridge supplies the rule's saved constant JSON |
| Runs immediately | Runs automatically once daily |
| Uses the same state machine, Lambda functions and database | Uses the same state machine, Lambda functions and database |

With identical inputs and workflow definitions, the pipeline logic is the same. The initial manual test used an enrichment limit of one batch; the SAM-deployed daily configuration uses 12. To reproduce a scheduled run manually, use the same current definition and target input. A manual invocation of just one Lambda is different: it bypasses Step Functions ordering and failure handling.

## 4. Where to Find Logs & Execution History

Use the team's regular IAM credentials in Ohio; do not assume `EtlDeployRole` for ordinary scheduling or monitoring.

1. **EventBridge → Rules** (default event bus): open `city-air-tracker-daily-schedule` and review its target and monitoring. On the EventBridge dashboard, choose **Classic & Default bus**, not **Scheduler**. The Scheduler tab uses different IAM permissions and metrics; an access-denied message there does not indicate that this rule failed to create.
2. **Step Functions → State machines → `city-air-tracker-daily-pipeline` → Executions**: select an execution to view its graph, inputs, outputs, retries and errors. Standard execution history is available even with additional Step Functions CloudWatch logging disabled.
3. **CloudWatch → Logs → Log Management**: open the appropriate log group and select the recent log stream matching the execution time. The Step Functions execution event table also links to Lambda log groups.

| Function | Log group |
| :--- | :--- |
| ETL | `/aws/lambda/etl-pipeline` |
| Enrichment | `/aws/lambda/enrichment-pipeline` |

The request ID in `START` and `REPORT` can be matched to `pipeline_runs.id` in Supabase when the handler uses the Lambda request ID for tracking. Multiple invocations may appear in the same stream. Use the invocation timestamp and request ID rather than the stream name alone.

CLI alternatives (Git Bash):

```bash
aws events describe-rule --name city-air-tracker-daily-schedule --region us-east-2
aws events list-targets-by-rule --rule city-air-tracker-daily-schedule --region us-east-2
aws logs tail /aws/lambda/etl-pipeline --since 24h --region us-east-2
aws logs tail /aws/lambda/enrichment-pipeline --since 24h --region us-east-2
```

Confirm the saved rule is `ENABLED` and the target output contains the correct state machine, role, `Input`, `RetryPolicy` and `DeadLetterConfig`.

## 5. Healthy & Failed Runs

### Healthy run — observed manual test

On December 9, 2026 at approximately 7:37:51 PM EST (December 10 at 00:37:51 UTC), Step Functions successfully ran ETL and then enrichment. The overall workflow completed in about 14.83 seconds with no task retries. The enrichment CloudWatch log showed the following application messages (observed values):

```text
Batch 1/1: calling OpenRouter (24 rows)...
Batch 1/1: OpenRouter responded in 11.1s. Saving to Supabase...
Batch 1/1: saved in 0.1s (total saved: 24).
```

The invocation included `START`, `END` and `REPORT` entries; the reported Lambda duration was approximately 12.61 seconds. Its Supabase pipeline run matched the CloudWatch request ID:

| Field | Observed value |
| :--- | :--- |
| `id` | `30b01dd3-593e-4601-910c-b543e0362bef` |
| `status` | `SUCCESS` |
| `records_added` | 24 |
| `runs_time` | 11.9 |
| `created_at` (UTC) | `2026-12-10 00:37:54.370379+00` |
| `process` | City Air Tracker LLM Enrichment |
| `prompt_version` | `v2` |
| `run_type` | `PIPELINE` |

An ETL run from the earlier manual workflow was also verified in Supabase: ID `45a9719c-bbca-48d6-8b5f-d9e1aa84e95c`, `SUCCESS`, 24 records added, `runs_time` 2.28, created at `2026-12-10 00:34:58.802471+00`. This is from a different execution than the enrichment example above. A healthy run can legitimately process zero records when no new or pending data exists.

### Failed run — observed invocation error

In an earlier manual workflow test, ETL succeeded but Step Functions could not invoke `enrichment-pipeline:$LATEST` due to an IAM permission mismatch. Execution history recorded `Lambda.AWSLambdaException` / `AccessDeniedException` (HTTP 403). Enrichment was attempted four times (initial attempt plus three task retries), then the workflow failed. ETL was not restarted. Removing the qualified `:$LATEST` reference and using `enrichment-pipeline` allowed the subsequent manual execution to succeed.

This was an invocation failure, so enrichment Python logs or database run records should not be expected for those rejected attempts. A failure after the Python handler starts would instead typically show an exception and traceback in the function log group. For example (illustrative, not an observed run):

```text
ERROR: LLM batch validation failed
ERROR: Enrichment failed after 0 successfully saved records
ERROR: Enrichment Lambda failed
```

Look for the actual error, failed task status and any partial database results. `END` and `REPORT` entries alone do not establish success. A configuration or initialization failure may prevent pipeline tracking from being written.

### Existing CloudWatch alarms

| Alarm | Metric / threshold |
| :--- | :--- |
| `etl-pipeline-errors` | `AWS/Lambda` Errors, Sum >= 1 in 5 minutes |
| `enrichment-pipeline-errors` | `AWS/Lambda` Errors, Sum >= 1 in 5 minutes |

The team's documented alarm settings use 1 of 1 breaching datapoints, missing data treated as non-breaching, and SNS topic `etl-pipeline-alerts`. An OK alarm alone is not evidence of an invocation. Earlier console screenshots showed action warnings; notification delivery has not been independently verified here. EventBridge delivery failures and Step Functions invocation authorization failures may occur before Lambda runs and may not increment Lambda's Errors metric.

## 6. Verify the First Automatic Run

**Status as of December 12, 2026: pending.** Manual execution and database tracking were verified, and the rule was reported created. The first scheduled execution has not yet been observed. Complete the following checks after the scheduled time without manually starting another execution during the verification window.

- [ ] Confirm the rule is enabled and target settings are saved.
- [ ] In CloudWatch Metrics, inspect `AWS/Events` metrics filtered by `RuleName = city-air-tracker-daily-schedule` around 13:00 UTC, including `TriggeredRules`, `InvocationAttempts` or `Invocations`, and `FailedInvocations` where available. Metrics can be delayed or absent; corroborate with execution history.
- [ ] Locate the new Step Functions execution and verify the start time, execution ARN, ETL outcome, enrichment outcome and final status. Confirm EventBridge triggered it, using the rule metrics and absence of a manual invocation (or CloudTrail `StartExecution` caller evidence if available).
- [ ] Open both CloudWatch log groups and record the matching Lambda request IDs and results. Inspect `AWS/Lambda` Invocations, Errors and Duration for each function as supporting evidence.
- [ ] Match both request IDs to `pipeline_runs.id` and verify `status`, `records_added`, `runs_time` and `created_at`.
- [ ] Where records were expected, inspect the relevant `gold_air_data` rows or compare before/after counts and confirm saved measurements and summaries. Account for new ETL records when interpreting the backlog.
- [ ] Capture screenshots or record the identifiers below. If the rule cannot deliver to Step Functions, consult [the DLQ runbook](eventbridge_dlq_setup.md).

Example SQL for the first expected daily run (UTC window; adjust for delayed delivery and runtime):

```sql
SELECT id, process, status, records_added, runs_time, created_at,
       llm_model, prompt_version, run_type, message
FROM pipeline_runs
WHERE created_at >= '2026-12-13 13:00:00+00'
  AND created_at <  '2026-12-13 14:40:00+00'
  AND run_type = 'PIPELINE'
ORDER BY created_at;
```

Match the exact request IDs rather than assuming every row in the time window belongs to this run. To monitor the enrichment backlog, using the `llm_response` field referenced by the supplied enrichment code:

```sql
SELECT COUNT(*) AS total_records,
       COUNT(NULLIF(llm_response, '')) AS enriched_records,
       COUNT(*) FILTER (WHERE llm_response IS NULL OR llm_response = '') AS pending_records
FROM gold_air_data;
```

Confirm the deployed column name if the schema has changed. A backlog count is supplementary evidence, not proof of which rows were modified by one invocation.

### Scheduled execution evidence (to complete)

| Evidence | Result |
| :--- | :--- |
| Scheduled date/time (UTC) | Pending |
| EventBridge rule delivery / metric | Pending |
| Step Functions execution ARN and status | Pending |
| ETL request ID / status / records | Pending |
| Enrichment request ID / status / records | Pending |
| Database row verification | Pending |

The ETL-failure-to-enrichment path is configured but has not been demonstrated by the supplied manual tests. Validate it in an approved controlled test rather than breaking production intentionally.

## 7. Pause, Resume or Remove the Schedule

In EventBridge, open **Rules** or **Scheduled rule (legacy)**, select the rule on the default event bus, and use **Disable**, **Enable** or **Delete** as appropriate. Disabling prevents future scheduled triggers; it does not cancel workflow executions that already started, and in-flight deliveries may still occur. Manual Step Functions executions remain possible.

CLI pause and resume:

```bash
aws events disable-rule --name city-air-tracker-daily-schedule --region us-east-2
aws events enable-rule --name city-air-tracker-daily-schedule --region us-east-2
```

To permanently remove the schedule with team approval, disable it, list its target IDs, remove all targets, then delete the rule. Substitute the actual target ID(s) returned by the list command and verify removal succeeds before deleting.

```bash
aws events list-targets-by-rule --rule city-air-tracker-daily-schedule --region us-east-2
aws events remove-targets --rule city-air-tracker-daily-schedule --ids "TARGET_ID" --region us-east-2
aws events delete-rule --name city-air-tracker-daily-schedule --region us-east-2
```

Deleting the rule does not delete the state machine, Lambda functions, existing logs, database records or SQS queue. Retain the queue until outstanding messages have been reviewed.

## References

- [AWS: Creating a scheduled rule (legacy)](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-create-rule-schedule.html)
- [AWS: Schedule patterns](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-scheduled-rule-pattern.html)
- [AWS: EventBridge monitoring metrics](https://docs.aws.amazon.com/eventbridge/latest/userguide/eb-monitoring.html)
- [AWS: EventBridge CLI examples](https://docs.aws.amazon.com/cli/latest/userguide/cli_eventbridge_code_examples.html)
- [AWS: Step Functions pricing](https://aws.amazon.com/step-functions/pricing/)
- [AWS: Serverless free allowances](https://aws.amazon.com/free/serverless/)
- Project evidence: team IAM/deployment documentation; supplied Step Functions, CloudWatch, Supabase and EventBridge review screenshots; operator updates through December 12, 2026.
