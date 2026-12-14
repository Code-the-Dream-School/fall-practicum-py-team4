# AWS SAM Deployment

The repository-root [template.yaml](../template.yaml) describes the two pipeline
Lambdas, their CloudWatch error alarms, the daily Step Functions workflow, and
its EventBridge schedule. It replaces console-created deployment configuration
with a repeatable CloudFormation stack.

## What the template manages

| Resource | Configuration |
| --- | --- |
| `etl-pipeline` | Container image; `512 MB`, `900 s`, `512 MB` ephemeral storage, one reserved concurrency, `x86_64`; uses the image's default command. |
| `enrichment-pipeline` | Same compute settings and image; overrides the command to `pipeline.orchestration.enrichment_lambda_handler.lambda_handler`. |
| `city-air-tracker-daily-pipeline` | Standard Step Functions workflow: run ETL, then enrichment (`max_batches: 12`, up to 288 records) even if ETL fails; retries transient Lambda service errors. |
| `city-air-tracker-daily-schedule` | EventBridge rule at `cron(0 13 * * ? *)` UTC (13:00 UTC daily) with constant `{}` input, `2` delivery retries (`3600s` max event age), and `city-air-tracker-daily-dlq` attached in `prod`. Disabled for `sam-test` and enabled only when explicitly requested for `prod`. |
| `etl-pipeline-errors`, `enrichment-pipeline-errors` | Alarm on one or more Lambda errors in a 300-second period; production alarms publish to the shared `etl-pipeline-alerts` topic. |

For `sam-test`, resources receive a `-sam-test` suffix, test alarms do not send
SNS notifications, and no SQS dead-letter queue is attached to the test rule.
The test schedule is created disabled. `prod` uses the canonical names used by
the existing deployment and GitHub Actions workflow.

## Shared resources and permissions

The stack references, but does not create or delete, these account resources:

* `EtlLambdaRole`, `StepFunctionsPipelineRole`, and
  `EventBridgeStartStepFunctionsRole`.
* The `fall-practicum-py-team4` ECR repository and the image identified by
  `ImageUri`.
* The root-level SSM SecureString parameters `SUPABASE_URL`, `SUPABASE_KEY`,
  `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, and `OPENROUTER_MODEL`.
* The SNS topic `etl-pipeline-alerts`.
* The SQS dead-letter queue `city-air-tracker-daily-dlq`.
* The Lambda log groups, which remain outside this stack (and are not deleted
  by `sam delete`).

No secret values are placed in the template. The Lambda environment variables
contain only the SSM parameter names; the existing runtime role reads the
values. The dashboard ECS cluster, service, and image repository are also
outside this stack.

The existing IAM policies must trust the relevant AWS services and permit the
workflow to invoke both canonical Lambda functions and the schedule role to
start the workflow. For isolated tests, the test functions use suffixed names;
the existing runtime role's CloudWatch Logs policy may not cover those names.
The test schedule is disabled, so do not start the test state machine unless
the Step Functions role policy has also been extended to allow invoking the
test functions.

## Prerequisites

* AWS CLI and AWS SAM CLI installed.
* AWS credentials for account `<AWS_ACCOUNT_ID>`, region `us-east-2`, with
  CloudFormation deployment permissions and permission to pass the existing
  IAM roles. Use the authorized default profile, not `EtlDeployRole` (which is
  scoped to image publishing and Lambda updates). The deploy identity needs
  permissions to create and execute a change set using the SAM transform, and
  CloudFormation must be permitted to manage the resources in this template
  and pass the existing runtime/orchestration roles.
* A pushed, Lambda-compatible `linux/amd64` image in ECR. Use an immutable tag
  such as the Git commit SHA rather than `latest`.
* **For `prod` (`ScheduleEnabled=true`):** The SQS dead-letter queue
  `city-air-tracker-daily-dlq` (`arn:aws:sqs:us-east-2:<AWS_ACCOUNT_ID>:city-air-tracker-daily-dlq`)
  and its resource policy authorizing `events.amazonaws.com` (`sqs:SendMessage`
  scoped to `arn:aws:events:us-east-2:<AWS_ACCOUNT_ID>:rule/city-air-tracker-daily-schedule`)
  must already exist before deploying `city-air-tracker-prod`. Otherwise,
  CloudFormation target attachment or EventBridge DLQ delivery will fail (see
  [eventbridge_dlq_setup.md](eventbridge_dlq_setup.md)).

Validate locally before deployment:

```bash
sam validate --lint --template-file template.yaml
```

`--lint` also requires `cfn-lint`; if it is not installed, run
`sam validate --template-file template.yaml`.

## Deploy and verify an isolated stack first

Set `IMAGE_TAG` to a pushed commit-SHA tag, then deploy. The test deployment
does not enable its schedule:

```bash
IMAGE_TAG=replace-with-commit-sha

aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name city-air-tracker-sam-test \
  --region us-east-2 \
  --profile default \
  --parameter-overrides \
    Stage=sam-test \
    ImageUri=<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:${IMAGE_TAG} \
    ScheduleEnabled=false \
  --capabilities CAPABILITY_AUTO_EXPAND
```

This submits the SAM-transform template directly to CloudFormation, using the
existing image URI without asking SAM to package or upload an image. With
SAM CLI 1.174.1, `sam deploy` requires an `--image-repository` mapping for
`AWS::Serverless::Function` image resources even when `ImageUri` already
references an existing image; use this CloudFormation command to avoid that
image-upload step.

Wait for both functions to become active, then invoke the freshly deployed
functions directly:

```bash
aws lambda invoke \
  --function-name etl-pipeline-sam-test \
  --region us-east-2 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"mode":"incremental","max_dates_per_city":1}' \
  etl-sam-test-response.json
cat etl-sam-test-response.json

aws lambda invoke \
  --function-name enrichment-pipeline-sam-test \
  --region us-east-2 \
  --cli-read-timeout 900 \
  --cli-binary-format raw-in-base64-out \
  --payload '{"max_batches":1}' \
  enrichment-sam-test-response.json
cat enrichment-sam-test-response.json
```

Do not remove the manually created production resources until both invocations
complete successfully and their expected writes are verified in Supabase
(`gold_air_data` and `pipeline_runs`). Enrichment depends on the external LLM
provider; if it fails, diagnose and repeat the test rather than treating a
successful CloudFormation deployment alone as verification. These test
invocations use the shared SSM parameters and write to the team's Supabase
database, so coordinate the test window and check the resulting data.

## Production cutover

Only after the isolated stack passes the checks above—and after verifying that
`city-air-tracker-daily-dlq` and its `events.amazonaws.com` resource policy are
in place (see [eventbridge_dlq_setup.md](eventbridge_dlq_setup.md))—coordinate
with the account administrator to remove the existing manually managed resources
that would collide with the `prod` names:

* EventBridge rule `city-air-tracker-daily-schedule` (remove its target(s)
  first via `aws events list-targets-by-rule` and `aws events remove-targets`).
* Step Functions state machine `city-air-tracker-daily-pipeline`.
* CloudWatch alarms `etl-pipeline-errors` and
  `enrichment-pipeline-errors`.
* Lambda functions `etl-pipeline` and `enrichment-pipeline`.

Do not delete the shared IAM roles, SNS topic (`etl-pipeline-alerts`), SQS
dead-letter queue (`city-air-tracker-daily-dlq`), ECR repository/images, SSM
parameters, or Lambda log groups. Then deploy the production stack using the
same image tag that passed the test:

```bash
IMAGE_TAG=replace-with-the-same-commit-sha-that-passed-testing

aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name city-air-tracker-prod \
  --region us-east-2 \
  --profile default \
  --parameter-overrides \
    Stage=prod \
    ImageUri=<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:${IMAGE_TAG} \
    ScheduleEnabled=true \
  --capabilities CAPABILITY_AUTO_EXPAND
```

The production functions retain the names used by
`.github/workflows/deploy.yml`. Confirm the stack reaches `CREATE_COMPLETE`,
both functions are active, and the EventBridge rule is enabled before
considering the cutover complete.

> **Production Cutover Completed (2026-12-14 at 14:00 UTC / 9:00 AM EST):** After verifying the isolated `city-air-tracker-sam-test` stack and confirming the legacy morning scheduled run completed cleanly, the legacy manual resources (`etl-pipeline`, `enrichment-pipeline`, `city-air-tracker-daily-pipeline`, `city-air-tracker-daily-schedule`, `etl-pipeline-errors`, and `enrichment-pipeline-errors`) were removed and replaced by the managed `city-air-tracker-prod` CloudFormation/SAM stack (`template.yaml`) in `us-east-2` using image tag `dcb105bd3cf4183de2afd1e6bbe0ebb02a3fe698`.
>
> **Verification Evidence:**
> * **Pre-Cutover Isolation & Scheduled Runs:**
>   * **2026-12-13 (Evening `sam-test` Run):** Isolated SAM test invocation loaded `144` ETL records into `gold_air_data` and enriched `24` records (`max_batches: 1`), verified in CloudWatch Logs and Supabase (`pipeline_runs` and `gold_air_data`).
>   * **2026-12-14 13:00 UTC (8:00 AM EST Scheduled Run):** Legacy automated Step Functions execution ran prior to cutover, adding `0` new ETL records and enriching the remaining `120` backlog records (`144` total records enriched).
> * **Production Stack & Cutover (`2026-12-14 14:00 UTC` / `9:00 AM EST`):** `city-air-tracker-prod` reached `CREATE_COMPLETE` with `etl-pipeline` and `enrichment-pipeline` active, `city-air-tracker-daily-schedule` (`cron(0 13 * * ? *)`, `ENABLED`) targeting `city-air-tracker-daily-pipeline` (`max_batches: 12`), and `city-air-tracker-daily-dlq` attached via `DeadLetterConfig`.
>
> * **Cleanup:** The temporary `city-air-tracker-sam-test` stack was deleted via `sam delete --stack-name city-air-tracker-sam-test --region us-east-2 --profile default`.

## Remove a stack

To remove only the isolated test deployment:

```bash
sam delete --stack-name city-air-tracker-sam-test --region us-east-2 --profile default
```

To remove production, first disable or remove its schedule to prevent new
executions, then run:

```bash
sam delete --stack-name city-air-tracker-prod --region us-east-2 --profile default
```

`sam delete` removes resources owned by that CloudFormation stack, including
its functions, alarms, state machine, and EventBridge rule. Shared IAM roles,
SNS, SQS dead-letter queue, ECR, SSM parameters, and Lambda log groups are not
stack resources and remain in the account.