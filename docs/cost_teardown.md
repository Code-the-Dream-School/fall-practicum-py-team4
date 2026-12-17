# Cost Review & Teardown Checklist

**Status:** Completed
**Last Updated:** 2026-12-16

> **Teardown only after the demo has been recorded or presented.** Deleting
> resources is permanent. Confirm before removing anything you may 
> still need. To simply stop spending without deleting anything,
> use the **Pause** steps in Section 3.

---

## 1. Cost Model (what we are billed for)

The pipeline is designed to stay inside AWS Free Tier allowances. The table below
lists the services that can generate charges and the team's control for each.

| Service | What generates cost | Team control | Free Tier / allowance |
| --- | --- | --- | --- |
| AWS Lambda (`etl-pipeline`, `enrichment-pipeline`) | Requests + GB-seconds, only while a run executes | 512 MB memory, 900 s timeout, reserved concurrency `1`, one run/day | 1M requests + 400,000 GB-s / month |
| AWS Step Functions | Standard state transitions | 4 transitions per successful daily run | 4,000 state transitions / month |
| Amazon EventBridge | Rule evaluations | One daily rule | Free |
| Amazon ECR (2 repos) | Image storage | 3-image lifecycle retention on each repo | 500 MB-month private (12 months) |
| Amazon ECS Fargate (`py4-dashboard`) | vCPU-hours, GB-hours, public IPv4 **only while `desired-count = 1`** | Scaled to `0` between demos | None — but `0` tasks = `$0.00` |
| Amazon CloudWatch | Log ingestion + storage; alarms | 2 alarms; Container Insights disabled; **log retention still not applied** | 5 GB logs ingest, 10 alarms (free) |
| Amazon SNS (`etl-pipeline-alerts`) | Email notifications on alarm | Only fires on failure | 1,000 email deliveries / month |
| Amazon SQS (`city-air-tracker-daily-dlq`) | Requests while messages exist | Empty unless EventBridge delivery fails | 1M requests / month |
| AWS SSM Parameter Store | 5 `SecureString` parameters | Standard parameters | Free (standard tier) |
| AWS Budgets | The budget itself | One budget | First 2 budgets free |

**Baseline monthly estimate** (documented in [`reference/eventbridge_cloudwatch_setup.md`](./reference/eventbridge_cloudwatch_setup.md)):

- 31 workflow executions → 62 Lambda invocations → ~124 Standard state transitions.
- Worst case (both Lambdas running the full 900 s every day): ~27,900 GB-seconds/month.
- Enrichment capped at 12 batches × 24 records = up to 288 records/day.
- Dashboard Fargate: **$0.00** while scaled to `0`.

All of the above is far below the free allowances. The **$10.00/month AWS Budgets
alarm is a notification, not a hard cap**, it warns the team early but does not stop spending.

---

## 2. Resource Inventory

Every resource the team created, where it is managed, and the teardown decision.
Fill in the **Final decision** column when the teardown is executed.

### Managed by the `city-air-tracker-prod` SAM/CloudFormation stack

| Resource | Type | Cost driver | Needed after demo? | Final decision |
| --- | --- | --- | --- | --- |
| `etl-pipeline` | Lambda (container) | Invocations / GB-s | No | Remove with stack |
| `enrichment-pipeline` | Lambda (container) | Invocations / GB-s | No | Remove with stack |
| `city-air-tracker-daily-pipeline` | Step Functions Standard | State transitions | No | Remove with stack |
| `city-air-tracker-daily-schedule` | EventBridge rule | Free | No (disable first) | Remove with stack |
| `etl-pipeline-errors` | CloudWatch alarm → SNS | Free (≤10 alarms) | No | Remove with stack |
| `enrichment-pipeline-errors` | CloudWatch alarm → SNS | Free (≤10 alarms) | No | Remove with stack |
| `city-air-tracker-prod` | CloudFormation stack | Metadata only | No | Delete stack last |

### Shared account resources (created outside the stack)

| Resource | Type | Cost driver | Needed after demo? | Final decision |
| --- | --- | --- | --- | --- |
| `fall-practicum-py-team4` | ECR repo (ETL/enrichment image) | Storage (3-image retention) | No | Delete |
| `fall-practicum-py-team4-dashboard` | ECR repo (dashboard image) | Storage (3-image retention) | No | Delete |
| `py4-dashboard-cluster` | ECS cluster | Free while no tasks run | No | Delete |
| `py4-dashboard-task-service-k8ei2rie` | ECS service | Fargate + public IPv4 while `1` task | No | Scale 0, then delete |
| `py4-dashboard-task` | ECS task definition | None (definitions are free) | No | Deregister |
| `py4-dashboard-sg` | EC2 security group | Free | No | Delete |
| `etl-pipeline-alerts` | SNS topic (email) | Notifications | No | Delete |
| `city-air-tracker-daily-dlq` | SQS queue | Requests / storage (14-day retention) | No | Delete |
| `SUPABASE_URL`, `SUPABASE_KEY`, `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | SSM `SecureString` ×5 | Free | No | Delete |
| `/aws/lambda/etl-pipeline` | CloudWatch log group | Log storage (retention unset) | No | Delete |
| `/aws/lambda/enrichment-pipeline` | CloudWatch log group | Log storage (retention unset) | No | Delete |
| `/ecs/py4-dashboard-task` | CloudWatch log group | Log storage | No | Delete |
| `EtlLambdaRole`, `StepFunctionsPipelineRole`, `EventBridgeStartStepFunctionsRole` | IAM roles | Free | No | Delete |
| `EtlDeployRole` + GitHub OIDC provider | IAM role / identity provider | Free | No | Delete |
| `EcsDashboardExecutionRole` | IAM role | Free | No | Delete |
| `POWERUSER` group + inline/customer-managed policies | IAM group/policies | Free | Yes (account access) | Remove users |
| AWS Budgets alarm (`$10.00/mo`) | Budget | First 2 free | Yes (keep for safety) | Keep |
| Supabase project + tables | External Postgres | Supabase plan (not AWS) | Team decision | Delete |

> **Note:** The Supabase database is **outside AWS** and is not removed by any
> command here. Data survives the teardown; only the compute/trigger layer is
> removed.

---

## 3. Pause Project (stop spending)

Use these to stop the pipeline temporarily.

```bash
# 1. Pause the daily schedule (managed by the stack).
#    The clean, drift-free way is a stack update with the schedule disabled:
aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name city-air-tracker-prod \
  --region us-east-2 \
  --profile default \
  --parameter-overrides \
    Stage=prod \
    ImageUri=<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:<IMAGE_TAG> \
    ScheduleEnabled=false \
  --capabilities CAPABILITY_AUTO_EXPAND

# 2. Scale the dashboard to zero (Fargate + public IPv4 billing stops).
aws ecs update-service \
  --cluster py4-dashboard-cluster \
  --service py4-dashboard-task-service-k8ei2rie \
  --desired-count 0 \
  --region us-east-2
```

To resume, re-deploy with `ScheduleEnabled=true` and scale the dashboard to `1`
(see [`dashboard_deployment.md`](./dashboard_deployment.md) for the public-IP lookup).

> `aws events disable-rule` also works in the console, but because the rule is
> stack-managed, a later stack update can overwrite that manual change.

---

## 4. Teardown Sequence (permanent removal)

Run these **in order** to permanently remove the project.

### Step 0 — Record the starting point

Capture the current spend and state **before** deleting anything, so the final
report has real numbers.

```bash
# AWS Budgets is a global service; query it in us-east-1.
aws budgets describe-budgets \
  --account-id <AWS_ACCOUNT_ID> \
  --region us-east-1

# Actual spend by service for the project window (Cost Explorer must be enabled).
aws ce get-cost-and-usage \
  --time-period Start=2026-11-01,End=2026-12-15 \
  --granularity MONTHLY \
  --metrics UnblendedCost \
  --group-by Type=DIMENSION,Key=SERVICE \
  --region us-east-1

# Anything still running?
aws lambda list-functions --region us-east-2 \
  --query "Functions[?starts_with(FunctionName,'etl')||starts_with(FunctionName,'enrichment')].FunctionName"
aws ecs describe-services --cluster py4-dashboard-cluster \
  --services py4-dashboard-task-service-k8ei2rie --region us-east-2 \
  --query "services[0].{desired:desiredCount,running:runningCount}"
```

Record the results in the **Spend evidence** section (Section 7).

### Step 1 — Stop the daily trigger

Disable or remove the schedule before deleting compute so no run fires mid-teardown.
Deleting the stack in Step 2 removes the rule, so simply proceed if the stack is
next.

### Step 2 — Delete the application stack

*a. Delete the stack*

```bash
aws cloudformation delete-stack \
  --stack-name city-air-tracker-prod \
  --region us-east-2 \
  --profile default
```
*b. Wait for and verify deletion*: The terminal will pause until the two Lambdas, alarms, Step Functions state machine, and EventBridge rule are completely removed, then return to your prompt with no output

```bash
aws cloudformation wait stack-delete-complete \
  --stack-name city-air-tracker-prod \
  --region us-east-2 \
  --profile default
```

*b. Confirm the stack is gone:* The command returns an error stating Stack with id *city-air-tracker-prod* does not exist.

```bash
aws cloudformation describe-stacks \
  --stack-name city-air-tracker-prod \
  --region us-east-2 \
  --profile default
```

This removes the two Lambdas, both alarms, the state machine, and the EventBridge rule. **Shared resources are not touched** (see Section 5).

### Step 3 — Stop and remove the dashboard

```bash
aws ecs update-service --cluster py4-dashboard-cluster \
  --service py4-dashboard-task-service-k8ei2rie --desired-count 0 --region us-east-2
aws ecs delete-service --cluster py4-dashboard-cluster \
  --service py4-dashboard-task-service-k8ei2rie --force --region us-east-2
aws ecs delete-cluster --cluster py4-dashboard-cluster --region us-east-2

# List active task revisions
aws ecs list-task-definitions \
  --family-prefix py4-dashboard-task \
  --status ACTIVE \
  --region us-east-2

# Deregister the task definition (repeat per active revision).
aws ecs deregister-task-definition \
  --task-definition py4-dashboard-task:<REVISION> --region us-east-2
```

If the service refuses to delete because a task is still running, wait for the
`0`-task transition or stop it with `aws ecs stop-task`.

### Step 4 — Remove shared AWS resources

> Delete ECR **after** the stack, otherwise the Lambdas briefly point at a deleted
> image. Delete IAM roles **after** the stack releases them.

```bash
# SQS dead-letter queue
aws sqs delete-queue \
  --queue-url https://sqs.us-east-2.amazonaws.com/<AWS_ACCOUNT_ID>/city-air-tracker-daily-dlq \
  --region us-east-2

# SNS topic
aws sns delete-topic \
  --topic-arn arn:aws:sns:us-east-2:<AWS_ACCOUNT_ID>:etl-pipeline-alerts \
  --region us-east-2

# ECR repositories (--force deletes images too)
aws ecr delete-repository --repository-name fall-practicum-py-team4 \
  --force --region us-east-2
aws ecr delete-repository --repository-name fall-practicum-py-team4-dashboard \
  --force --region us-east-2

# CloudWatch log groups (optional — keep if you want the run history for the writeup)
aws logs delete-log-group --log-group-name /aws/lambda/etl-pipeline --region us-east-2
aws logs delete-log-group --log-group-name /aws/lambda/enrichment-pipeline --region us-east-2
aws logs delete-log-group --log-group-name /ecs/py4-dashboard-task --region us-east-2

# SSM secrets (only after the values are no longer needed / rotated)
for p in SUPABASE_URL SUPABASE_KEY OPENWEATHER_API_KEY OPENROUTER_API_KEY OPENROUTER_MODEL; do
  aws ssm delete-parameter --name "$p" --region us-east-2
done
```

**IAM cleanup:**

1. Detach inline/customer-managed policies from the team roles and group, then remove `EtlLambdaRole`, `StepFunctionsPipelineRole`, `EventBridgeStartStepFunctionsRole`, `EtlDeployRole`, and `EcsDashboardExecutionRole`.
2. Delete the GitHub OIDC provider `token.actions.githubusercontent.com`.
3. Delete the `DashboardTeamAccess`, `EtlScheduleAndObservabilityAccess`, and `StepFunctionsTeamAccess` policies **only after** confirming no other team needs account access.
4. Keep the `POWERUSER` group and the AWS Budgets alarm unless the account is being closed.

> Keep the **AWS Budgets** alarm. It is the last line of defence if anything is
> recreated later.

### Step 5 — Verify the account is clean

```bash
aws cloudformation list-stacks --region us-east-2 \
  --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE \
  --query "StackSummaries[?contains(StackName,'city-air-tracker')].StackName"

aws ecs list-clusters --region us-east-2 \
  --query "clusterArns[?contains(@,'py4-dashboard')]"

aws sqs list-queues --region us-east-2 \
  --query "QueueUrls[?contains(@,'city-air-tracker')]"

aws sns list-topics --region us-east-2 \
  --query "Topics[?contains(@,'etl-pipeline')]"

aws ecr describe-repositories --region us-east-2 \
  --query "repositories[?contains(repositoryName,'fall-practicum')].repositoryName"
```

All of these should return empty. Then re-check Cost Explorer after 24 hours to
confirm spend has flattened.

---

## 5. What Removes What (quick reference)

| Action | Removes | Leaves behind |
| --- | --- | --- |
| `sam delete --stack-name city-air-tracker-prod` | 2 Lambdas, 2 alarms, state machine, EventBridge rule | IAM roles, SNS, SQS, ECR, SSM, log groups, dashboard, database |
| `aws ecs delete-service` + `delete-cluster` | Dashboard task/service/cluster | Task definition (deregister separately), security group, ECR repo, log group |
| `aws ecr delete-repository --force` | Images + repo | — (CI/CD will fail on next push) |
| `aws ssm delete-parameter` | One secret | — (Lambdas must be gone first) |
| `aws logs delete-log-group` | Log history | — |

> Deleting the ECR repositories also disables the GitHub Actions `deploy.yml`
> workflow until the repo is recreated. If the team may demo again, **keep the
> repositories** and only delete the compute.

---

## 6. Recreate the Deployment

If the team wants to run the project again, follow the existing runbooks in this
order. The full commands live in the linked documents; this is the sequence.

1. **Account safety rails** — confirm the AWS Budgets alarm and `POWERUSER` group
   exist: [`aws_iam_policies_team_setup.md`](./aws_iam_policies_team_setup.md).
2. **Secrets** — create the 5 SSM `SecureString` parameters (`SUPABASE_URL`,
   `SUPABASE_KEY`, `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`).
3. **Shared resources** — create the SNS topic `etl-pipeline-alerts`, the SQS
   queue `city-air-tracker-daily-dlq` and its `events.amazonaws.com` resource
   policy: [`reference/eventbridge_dlq_setup.md`](./reference/eventbridge_dlq_setup.md).
4. **IAM roles** — recreate `EtlLambdaRole`, `StepFunctionsPipelineRole`,
   `EventBridgeStartStepFunctionsRole`, `EtlDeployRole` (+ OIDC provider), and
   `EcsDashboardExecutionRole`: [`aws_iam_policies_team_setup.md`](./aws_iam_policies_team_setup.md).
5. **Container images** — build and push the `linux/amd64` ETL/enrichment image to
   `fall-practicum-py-team4`, and the dashboard image to
   `fall-practicum-py-team4-dashboard`:
   [`lambda_deployment.md`](./lambda_deployment.md) and
   [`dashboard_deployment.md`](./dashboard_deployment.md).
6. **Application stack** — deploy the SAM stack with the pushed commit-SHA image
   tag: [`sam_info.md`](./sam_info.md). Use `ScheduleEnabled=false` for a test
   stack, `true` for production.
7. **Dashboard** — recreate the ECS cluster/service/task definition/security group
   and scale to `1` for the demo:
   [`dashboard_deployment.md`](./dashboard_deployment.md).
8. **Verify** — manually invoke `etl-pipeline` and `enrichment-pipeline`, confirm
   rows in `gold_air_data` and `pipeline_runs`, then allow one scheduled run and
   check CloudWatch: [`deployment_notes.md`](./deployment_notes.md).

---

## 7. Spend Evidence (to be completed during teardown)

**Budgets alarm**

- Budget name: _<name>_
- Limit: `$10.00` / month
- Current spend at review: `$0.06` (`$0.059` actual unblended)
- Forecast: `$0.06` (not yet populated by AWS Budgets; status `HEALTHY`)
- Status: OK

**Resource counts before deletion**

| Check | Result |
| --- | --- |
| Lambda functions (`etl-pipeline`, `enrichment-pipeline`) | `2` (`enrichment-pipeline`, `etl-pipeline`) |
| Step Functions state machine | ☑ present ☐ absent *(removed with stack)* |
| EventBridge rule state | ☐ ENABLED ☑ DISABLED ☐ absent *(disabled via `ScheduleEnabled=false`)* |
| ECS desired / running tasks | `0` / `0` |
| SQS messages in DLQ | `0` *(not queried; $0.00 SQS usage)* |
| ECR images retained | `≤ 3 per repo` *(not queried; 3-image lifecycle policy active)* |

**Post-teardown confirmation**

- All `city-air-tracker-*` / `py4-dashboard-*` resources gone (Section 4.5): ☑
- Budgets alarm left in place: ☑ (`My Monthly Cost Budget` kept)

---

## 8. Sign-off

| Item | Name | Date |
| --- | --- | --- |
| Teardown executed by | Camilo | 12/16/25 |
| Teardown approved by team | Dominic/William | 12/16/25 |
| Teardown approved by mentor | Payal | 12/16/25 |

