# AWS IAM Policies & Team Auth Setup (`City Air Tracker`)

> *This document covers IAM guardrails, least-privilege roles, GitHub Actions OIDC trust policies, and one-time local CLI/Docker authentication setup. For the deployed resource inventory and verification logs, see [`deployment_notes.md`](./deployment_notes.md). For Lambda Docker build, ECR push, and deployment commands, see [`lambda_deployment.md`](./lambda_deployment.md).*

## Architecture Guardrails: What Protects What & Who Can Access What

To enforce least-privilege access across the batch ETL pipeline, LLM enrichment pipeline, and Streamlit dashboard, permissions and safeguards are separated across human operators, scoped deployment roles (for both local CLI and GitHub Actions CI/CD), runtime compute (AWS Lambda, AWS Step Functions, and AWS ECS Fargate), container registries, and billing controls (AWS Account `<AWS_ACCOUNT_ID>`, Region `us-east-2`):

### 1. Developers, GitHub Actions CI/CD & `EtlDeployRole`

* **Who:** Team IAM users in the `POWERUSER` user group using their standard AWS credentials for console access, dashboard operations, Step Functions orchestration, and ETL scheduling/observability, and assuming `EtlDeployRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlDeployRole`) via short-lived STS credentials for batch ETL image pushes and function deployments—either locally via `--profile etl-deploy` (`sts:AssumeRole`) or automatically from GitHub Actions via OpenID Connect (`sts:AssumeRoleWithWebIdentity`).

* **Can Access:**

  * **Baseline Human & Console Access (`POWERUSER` + `LambdaReadOnlyConsoleAccess`):** AWS Console login via the account IAM sign-in URL, self-service password management, CloudTrail event lookup, and read-only Lambda console visibility (`lambda:ListFunctions`, `lambda:GetFunction`, `lambda:GetFunctionConfiguration`, `lambda:ListTags`) for monitoring without code/configuration write privileges.

  * **Direct Dashboard Operations & Observability (`DashboardTeamAccess` inline policy on `POWERUSER`):** Grants teammates direct permissions using their default AWS credentials (no `sts:AssumeRole` required) to:

    * **Inspect Logs & Troubleshoot Issues:** View CloudWatch log groups and read/filter log streams in `arn:aws:logs:us-east-2:<AWS_ACCOUNT_ID>:log-group:/ecs/py4-dashboard-task:*` (`logs:DescribeLogGroups`, `logs:DescribeLogStreams`, `logs:GetLogEvents`, `logs:FilterLogEvents`), inspect ECS service events and stopped-task exit reasons (`ecs:DescribeServices`, `ecs:DescribeTasks`), and look up task ENI public IP addresses (`ec2:DescribeNetworkInterfaces`).

    * **Start, Stop & Deploy Dashboard Updates:** Scale `py4-dashboard-task-service-k8ei2rie` between `0` and `1` tasks (`ecs:UpdateService`, `ecs:StopTask`), register new revisions of `py4-dashboard-task` (`ecs:RegisterTaskDefinition`), and pass `EcsDashboardExecutionRole` (`iam:PassRole` conditioned on `ecs-tasks.amazonaws.com`).

    * **Push Dashboard Container Images:** Authenticate to ECR (`ecr:GetAuthorizationToken`) and push/inspect images in `arn:aws:ecr:us-east-2:<AWS_ACCOUNT_ID>:repository/fall-practicum-py-team4-dashboard`.

  * **Direct ETL Scheduling, Test Invocation & Observability (`EtlScheduleAndObservabilityAccess` inline policy on `POWERUSER`):** Grants teammates direct permissions using their default AWS credentials (no `sts:AssumeRole` required) to:

    * **Manage EventBridge Schedules:** List, inspect, create, update, enable, pause (`DisableRule`), and delete EventBridge rules and targets in `us-east-2` (`events:ListRules`, `events:DescribeRule`, `events:ListTargetsByRule`, `events:PutRule`, `events:PutTargets`, `events:EnableRule`, `events:DisableRule`, `events:RemoveTargets`, `events:DeleteRule`), and attach/remove the `events.amazonaws.com` invocation resource policy on `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline` (`lambda:GetPolicy`, `lambda:AddPermission`, `lambda:RemovePermission`).

    * **Run Manual Test Invocations:** Manually invoke `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline` (`lambda:InvokeFunction`) directly from the AWS Console or CLI to compare manual runs against scheduled EventBridge runs.

    * **Inspect Lambda Logs, Metrics & Alarms:** Read/filter CloudWatch log streams in `arn:aws:logs:us-east-2:<AWS_ACCOUNT_ID>:log-group:/aws/lambda/etl-pipeline:*` (`logs:DescribeLogGroups`, `logs:DescribeLogStreams`, `logs:GetLogEvents`, `logs:FilterLogEvents`) and inspect CloudWatch metrics and alarms (`cloudwatch:GetMetricData`, `cloudwatch:GetMetricStatistics`, `cloudwatch:ListMetrics`, `cloudwatch:DescribeAlarms`).

    * **Manage & Inspect ETL Dead-Letter Queues (SQS):** List queues in the console (`sqs:ListQueues`) and create, configure, tag, inspect, poll, purge, and delete `city-air-tracker-*` dead-letter queues (`sqs:CreateQueue`, `sqs:DeleteQueue`, `sqs:GetQueueUrl`, `sqs:GetQueueAttributes`, `sqs:SetQueueAttributes`, `sqs:TagQueue`, `sqs:ListQueueTags`, `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:PurgeQueue` on `arn:aws:sqs:us-east-2:<AWS_ACCOUNT_ID>:city-air-tracker-*`) to capture failed EventBridge rule invocations.

  * **Step Functions Orchestration & Enrichment Observability (`StepFunctionsTeamAccess` customer managed policy on `POWERUSER`):** Attached as a customer managed policy (to stay within the IAM group's 5,120-character inline policy limit), granting teammates direct permissions using their default AWS credentials to:

    * **Build, Run & Inspect Workflows:** List and validate state machines in Workflow Studio (`states:ListStateMachines`, `states:ListActivities`, `states:ValidateStateMachineDefinition`, `iam:ListRoles`) and create, update, delete, start, stop, and inspect executions on `arn:aws:states:us-east-2:<AWS_ACCOUNT_ID>:stateMachine:city-air-tracker-*`.

    * **Pass Scoped Orchestration Roles:** Pass `StepFunctionsPipelineRole` (to `states.amazonaws.com`) and `EventBridgeStartStepFunctionsRole` (to `events.amazonaws.com`) via `iam:PassRole`.

    * **Test & Monitor `enrichment-pipeline`:** Manually invoke `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:enrichment-pipeline` (`lambda:InvokeFunction`) and read/filter CloudWatch log streams in `arn:aws:logs:us-east-2:<AWS_ACCOUNT_ID>:log-group:/aws/lambda/enrichment-pipeline:*`.

  * **Scoped ETL Deployment Access (`EtlDeployRole` via Local STS & GitHub Actions OIDC):** Short-lived session credentials required for all ETL and enrichment code/infrastructure deployments—assumed locally by `POWERUSER` members (`sts:AssumeRole` via `--profile etl-deploy`) or federated from GitHub Actions (`sts:AssumeRoleWithWebIdentity` via `arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com` with `StringEquals` conditions requiring `token.actions.githubusercontent.com:aud = sts.amazonaws.com` and `token.actions.githubusercontent.com:sub = repo:Code-the-Dream-School@65357669/fall-practicum-py-team4@1396633356:ref:refs/heads/main`)—scoped strictly to:

    * Pushing container images to `arn:aws:ecr:us-east-2:<AWS_ACCOUNT_ID>:repository/fall-practicum-py-team4` (`ecr:GetAuthorizationToken`, layer upload, and `ecr:PutImage`).

    * Creating, updating, inspecting, and test-invoking `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline` and `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:enrichment-pipeline` (`lambda:CreateFunction`, `lambda:UpdateFunctionCode`, `lambda:UpdateFunctionConfiguration`, `lambda:GetFunction`, `lambda:InvokeFunction`).

    * Passing only the ETL runtime execution role (`iam:PassRole` on `arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlLambdaRole`).

* **Restrictions:** Long-lived IAM user credentials cannot push ETL container images, update `etl-pipeline`/`enrichment-pipeline` code or runtime configuration (`memory`, `timeout`, `CMD`), or bind `EtlLambdaRole` without assuming `EtlDeployRole`. GitHub Actions OIDC federation is restricted exclusively to pushes/workflows on `refs/heads/main` of `Code-the-Dream-School/fall-practicum-py-team4`—pull requests, forks, feature branches, and dashboard/unrelated AWS resources cannot assume `EtlDeployRole`. Developers cannot modify IAM roles or policies, read SSM Parameter Store secrets directly, or push/modify unrelated AWS resources. Secrets and static AWS access keys are never hardcoded in repositories, GitHub Secrets, or container images.

### 2. Runtime Execution — Batch ETL & Enrichment (`etl-pipeline`, `enrichment-pipeline` & `EtlLambdaRole`)

* **Who / What:** The `etl-pipeline` and `enrichment-pipeline` container Lambda functions (both `512 MB` memory, `900s` timeout, `1` reserved concurrency, `x86_64`) assuming `EtlLambdaRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlLambdaRole`) at runtime.

* **Can Access:**

  * **AWS Systems Manager (SSM) Parameter Store:** Read-only (`ssm:GetParameter` / `ssm:GetParameters`) access scoped strictly to the 5 pipeline secrets (encrypted via KMS `SecureString`), including Supabase credentials, OpenWeather API key, and OpenRouter API key/model.

  * **Amazon CloudWatch Logs:** Write-only (`logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents`) to `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline` to emit structured pipeline run logs.

  * **External APIs & Database:** Outbound HTTPS access to Open-Meteo, OpenWeather, OpenRouter (model configured via `OPENROUTER_MODEL` in SSM Parameter Store), and Supabase PostgreSQL.

* **What It Protects:** Prevents the running Lambda containers from modifying AWS infrastructure, reading unrelated SSM parameters, or pushing/deleting ECR images.

### 3. Runtime Execution — Streamlit Dashboard (`py4-dashboard` ECS Fargate & `EcsDashboardExecutionRole`)

* **Who / What:** Containerized Streamlit web dashboard deployed on AWS ECS Fargate (`py4-dashboard-cluster`, task definition `py4-dashboard-task`, service `py4-dashboard-task-service-k8ei2rie`, `0.5 vCPU`, `1 GB` RAM, `Linux/X86_64`, container port `8501`), using `EcsDashboardExecutionRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EcsDashboardExecutionRole`) during task startup and logging.

* **Can Access:**

  * **ECS Agent Infrastructure Permissions (`AmazonECSTaskExecutionRolePolicy`):** AWS managed execution policy granting the ECS Fargate agent permission to pull container images from `fall-practicum-py-team4-dashboard` in ECR and stream `stdout`/`stderr` container logs to CloudWatch Logs (`/ecs/py4-dashboard-task`).

  * **Scoped SSM Parameter Store Secrets (`ReadSupabaseSsmParams` inline policy):** Batch read-only (`ssm:GetParameters`) access restricted strictly to `arn:aws:ssm:us-east-2:<AWS_ACCOUNT_ID>:parameter/SUPABASE_URL` and `arn:aws:ssm:us-east-2:<AWS_ACCOUNT_ID>:parameter/SUPABASE_KEY`, injected as environment variables (`ValueFrom`) before container startup.

  * **Application Task Role (`None`):** No task IAM role is attached because the Streamlit application connects to Supabase exclusively over HTTPS (`supabase-py`) and makes zero AWS SDK/API calls at runtime.

  * **Network Security Group (`py4-dashboard-sg`):** Attached to the Fargate task's Elastic Network Interface (ENI) in the default VPC with public IPv4 enabled (direct access at `http://<PUBLIC_IP>:8501` without an Application Load Balancer), allowing inbound `Custom TCP` traffic solely on port `8501`.

* **What It Protects:** Isolates the web-facing dashboard from ETL-only secrets (`OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`), denies AWS API permissions inside the container, and exposes only Streamlit port `8501`.

### 4. Container Registries & Secrets Storage (ECR & SSM Parameter Store)

* **Amazon ECR — Batch ETL (`fall-practicum-py-team4`):** Protected by a repository resource policy (`LambdaECRImageRetrievalPolicy`) granting `lambda.amazonaws.com` read-only pull permissions (`ecr:BatchGetImage`, `ecr:GetDownloadUrlForLayer`) conditioned strictly on `aws:sourceArn` matching `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline`.

* **Amazon ECR — Streamlit Dashboard (`fall-practicum-py-team4-dashboard`):** Dedicated repository (`<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard`) configured with **immutable image tags** plus a **tag immutability exclusion filter for `latest`**. Because the dashboard scales to `0` tasks between demos, `py4-dashboard-task` (Revision `2+`) points directly to the `:latest` tag (`<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard:latest`) rather than pinning a `@sha256:` digest or incremental version tags—allowing every `0 -> 1` scale-up to pull the newest pushed image automatically without creating new task definition revisions. Pulled by `EcsDashboardExecutionRole` during Fargate task launch.

* **ECR Lifecycle Policies (3-Image Retention):** Both `fall-practicum-py-team4-dashboard` and `fall-practicum-py-team4` enforce a lifecycle policy (`rulePriority: 1`, `tagStatus: "any"`, `imageCountMoreThan: 3`, `action: "expire"`) that retains only the 3 most recently pushed images per repository and automatically deletes older or untagged layers left behind whenever `:latest` is overwritten (evaluated asynchronously by AWS within 24 hours).

* **SSM Parameter Store:** 5 root-level production secrets (`SUPABASE_URL`, `SUPABASE_KEY`, `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`) stored as `SecureString` parameters. Accessible only by `EtlLambdaRole` (all 5), `EcsDashboardExecutionRole` (`SUPABASE_URL` and `SUPABASE_KEY` only), and authorized IAM admins. Secrets are never baked into Docker images or committed to GitHub.

### 5. Automation, Monitoring & Cost Protection

* **Infrastructure as Code (AWS SAM / CloudFormation):** The production Lambdas, Step Functions state machine (`city-air-tracker-daily-pipeline`), EventBridge schedule (`city-air-tracker-daily-schedule`), and CloudWatch error alarms are provisioned via the `city-air-tracker-prod` stack ([`template.yaml`](../template.yaml); see [`sam_info.md`](./sam_info.md)), while IAM roles, SSM secrets, SNS alerts (`etl-pipeline-alerts`), and the SQS DLQ (`city-air-tracker-daily-dlq`) remain external shared account resources.

* **GitHub Actions CI/CD Federation (OIDC):** Uses the AWS IAM OpenID Connect provider (`arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com`) so workflows on `main` assume `EtlDeployRole` (`sts:AssumeRoleWithWebIdentity`) for temporary per-run credentials without long-lived IAM access keys.

* **Amazon EventBridge & Dead-Letter Queue (SQS):** Scheduled trigger rules managed via SAM (`city-air-tracker-prod`) or inspected by developers via `EtlScheduleAndObservabilityAccess` on `POWERUSER` (kept modest to stay within AWS Free Tier limits). Failed EventBridge target invocations (after EventBridge's built-in retry policy exhausts or on invocation/permission errors) are routed to `city-air-tracker-daily-dlq` (`arn:aws:sqs:us-east-2:<AWS_ACCOUNT_ID>:city-air-tracker-daily-dlq`), which authorizes `events.amazonaws.com` to call `sqs:SendMessage` via an SQS resource-based access policy.

* **AWS Step Functions (`StepFunctionsPipelineRole` & `EventBridgeStartStepFunctionsRole`):** Coordinates the daily 8:00 AM EST (`cron(0 13 * * ? *)` UTC) Standard workflow (`city-air-tracker-*`), invoking `etl-pipeline` first and transitioning to `enrichment-pipeline` (`max_batches: 12`) on both success and failure (`Catch` on `States.ALL`). EventBridge assumes `EventBridgeStartStepFunctionsRole` (`states:StartExecution` scoped to `city-air-tracker-*`), and Step Functions assumes `StepFunctionsPipelineRole` (`lambda:InvokeFunction` scoped to `etl-pipeline` and `enrichment-pipeline`). Stays within the AWS Free Tier (4,000 free Standard state transitions/month vs. ~124/month used).

* **Amazon CloudWatch Alarms & Logging:**

  * Monitors the `etl-pipeline` and `enrichment-pipeline` Lambda `Errors` metric (`Sum >= 1` over 5 minutes) and triggers an SNS email notification if an execution fails, protecting against silent pipeline outages.

  * Developers can inspect `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline` log streams and CloudWatch metric graphs directly under their `POWERUSER` credentials to verify healthy vs. failed runs.

  * Container Insights monitoring on `py4-dashboard-cluster` is disabled to avoid extra CloudWatch custom metric and performance log ingestion charges while retaining standard service metrics and `/ecs/py4-dashboard-task` container logs.

* **ECS Scale-to-Zero Cost Control (`py4-dashboard`):** Because ECS charges no idle cluster orchestration fee, `py4-dashboard-task-service-k8ei2rie` is scaled to `Desired tasks = 0` (`--desired-count 0`) between active demos and reviews—reducing Fargate vCPU, memory, and public IPv4 charges to **$0.00** while preserving the cluster, task definition, SSM secret mappings, and security group.

* **Lambda Reserved Concurrency (`1`):** Configured on both `etl-pipeline` and `enrichment-pipeline` to serialize executions (throttling overlapping triggers rather than spawning parallel containers) and cap concurrent Lambda spend.

* **ECR Storage Hygiene:** The 3-image lifecycle retention rule prevents unbounded ECR storage buildup from superseded `:latest` image digests.

* **AWS Budgets:** Configured with a **$10.00 monthly cost threshold alarm** to alert the team early against unexpected Lambda, Step Functions, Fargate, ECR, or CloudWatch spend.

---

## One-Time Developer CLI & CI/CD Authentication Setup

### 1. Configure `~/.aws/config` for Role Assumption

Dashboard commands, EventBridge schedule management, Step Functions operations, and Lambda log/test operations use `[default]` directly via the `POWERUSER` group's policies, while ETL image pushes and Lambda code/configuration deployments assume `EtlDeployRole` via `[profile etl-deploy]`:

```ini
[default]
region = us-east-2
output = json

[profile etl-deploy]
role_arn = arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlDeployRole
source_profile = default
region = us-east-2
output = json
```

### 2. Configure & Use `amazon-ecr-credential-helper` (`ecr-login`)

Map the account ECR registry under `credHelpers` in `~/.docker/config.json` so `docker push` fetches short-lived ECR tokens automatically via your active AWS CLI credentials (do **not** run `docker login`, as `ecr-login` intentionally leaves credential storage unimplemented):

```json
{
  "credsStore": "desktop",
  "credHelpers": {
    "<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com": "ecr-login"
  }
}
```

**How to use it when pushing images:**
* **Batch ETL (`fall-practicum-py-team4`):** Prefix the push command inline (`AWS_PROFILE=etl-deploy docker push ...`) so `ecr-login` assumes `EtlDeployRole` for that command only without leaving `AWS_PROFILE` set in your shell.

* **Dashboard (`fall-practicum-py-team4-dashboard`):** Leave `AWS_PROFILE` unset (or set to `default`) so `ecr-login` uses your `POWERUSER` credentials directly.

### 3. GitHub Actions CI/CD Authentication Reference (`EtlDeployRole` OIDC)

* **Configured IAM Identity Provider:** `arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com` (Audience: `sts.amazonaws.com`).
* **`EtlDeployRole` Trust Policy (`Version: 2012-10-17`):** Retains account-level `sts:AssumeRole` for local team deployments alongside `sts:AssumeRoleWithWebIdentity` scoped strictly to `main`:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::<AWS_ACCOUNT_ID>:root"
      },
      "Action": "sts:AssumeRole",
      "Condition": {}
    },
    {
      "Effect": "Allow",
      "Principal": {
        "Federated": "arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com"
      },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": {
          "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
          "token.actions.githubusercontent.com:sub": "repo:Code-the-Dream-School@65357669/fall-practicum-py-team4@1396633356:ref:refs/heads/main"
        }
      }
    }
  ]
}
```

* **Workflow Requirements:** GitHub Actions workflows assuming `arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlDeployRole` in `us-east-2` must set `permissions: { id-token: write, contents: read }`, trigger on `main`, and avoid named GitHub `environment:` blocks (which change the OIDC `sub` claim from `ref:refs/heads/main` to `environment:<name>`).