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
| `city-air-tracker-daily-pipeline` | Standard Step Functions workflow: run ETL, then enrichment (up to one batch) even if ETL fails; retries transient Lambda service errors. |
| `city-air-tracker-daily-schedule` | EventBridge rule at `cron(0 13 * * ? *)` UTC (13:00 UTC daily). The rule is disabled for `sam-test` and enabled only when explicitly requested for `prod`. |
| `etl-pipeline-errors`, `enrichment-pipeline-errors` | Alarm on one or more Lambda errors in a 300-second period; production alarms publish to the shared `etl-pipeline-alerts` topic. |

For `sam-test`, resources receive a `-sam-test` suffix and test alarms do not
send SNS notifications. The test schedule is created disabled.
`prod` uses the canonical names used by the existing deployment and GitHub
Actions workflow.

## Shared resources and permissions

The stack references, but does not create or delete, these account resources:

* `EtlLambdaRole`, `StepFunctionsPipelineRole`, and
  `EventBridgeStartStepFunctionsRole`.
* The `fall-practicum-py-team4` ECR repository and the image identified by
  `ImageUri`.
* The root-level SSM SecureString parameters `SUPABASE_URL`, `SUPABASE_KEY`,
  `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, and `OPENROUTER_MODEL`.
* The SNS topic `etl-pipeline-alerts`.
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
* AWS credentials for account `037590970192`, region `us-east-2`, with
  CloudFormation deployment permissions and permission to pass the existing
  IAM roles. Use the authorized default profile, not `EtlDeployRole` (which is
  scoped to image publishing and Lambda updates). The deploy identity needs
  permissions to create and execute a change set using the SAM transform, and
  CloudFormation must be permitted to manage the resources in this template
  and pass the existing runtime/orchestration roles.
* A pushed, Lambda-compatible `linux/amd64` image in ECR. Use an immutable tag
  such as the Git commit SHA rather than `latest`.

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
    ImageUri=037590970192.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:${IMAGE_TAG} \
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

Only after the isolated stack passes the checks above, coordinate with the
account administrator to remove the existing manually managed resources that
would collide with the `prod` names:

* Lambda functions `etl-pipeline` and `enrichment-pipeline`.
* CloudWatch alarms `etl-pipeline-errors` and
  `enrichment-pipeline-errors`.
* The existing Step Functions state machine
  `city-air-tracker-daily-pipeline`.
* Any existing EventBridge rule targeting that state machine, after verifying
  its name and targets. There was no EventBridge rule in the account when this
  template was prepared.

Do not delete the shared IAM roles, SNS topic, ECR repository/images, SSM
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
    ImageUri=037590970192.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:${IMAGE_TAG} \
    ScheduleEnabled=true \
  --capabilities CAPABILITY_AUTO_EXPAND
```

The production functions retain the names used by
`.github/workflows/deploy.yml`. Confirm the stack reaches `CREATE_COMPLETE`,
both functions are active, and the EventBridge rule is enabled before
considering the cutover complete.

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
SNS, ECR, SSM parameters, and Lambda log groups are not stack resources and
remain in the account.
