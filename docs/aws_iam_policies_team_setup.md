# AWS IAM Policies & Team Deployment Setup (`City Air Tracker`)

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

  * **Step Functions Orchestration & Enrichment Observability (`StepFunctionsTeamAccess` customer managed policy on `POWERUSER`):** Attached as a customer managed policy (to stay within the IAM group's 5,120-character inline policy limit), granting teammates direct permissions using their default AWS credentials to:

    * **Build, Run & Inspect Workflows:** List and validate state machines in Workflow Studio (`states:ListStateMachines`, `states:ListActivities`, `states:ValidateStateMachineDefinition`, `iam:ListRoles`) and create, update, delete, start, stop, and inspect executions on `arn:aws:states:us-east-2:<AWS_ACCOUNT_ID>:stateMachine:city-air-tracker-*`.

    * **Pass Scoped Orchestration Roles:** Pass `StepFunctionsPipelineRole` (to `states.amazonaws.com`) and `EventBridgeStartStepFunctionsRole` (to `events.amazonaws.com`) via `iam:PassRole`.

    * **Test & Monitor `enrichment-pipeline`:** Manually invoke `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:enrichment-pipeline` (`lambda:InvokeFunction`) and read/filter CloudWatch log streams in `arn:aws:logs:us-east-2:<AWS_ACCOUNT_ID>:log-group:/aws/lambda/enrichment-pipeline:*`.

  * **Scoped ETL Deployment Access (`EtlDeployRole` via Local STS & GitHub Actions OIDC):** Short-lived session credentials required for all ETL and enrichment code/infrastructure deployments—assumed locally by `POWERUSER` members (`sts:AssumeRole` via `--profile etl-deploy`) or federated from GitHub Actions (`sts:AssumeRoleWithWebIdentity` via `arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com` with `StringEquals` conditions requiring `token.actions.githubusercontent.com:aud = sts.amazonaws.com` and `token.actions.githubusercontent.com:sub = repo:Code-the-Dream-School/fall-practicum-py-team4:ref:refs/heads/main`)—scoped strictly to:

    * Pushing container images to `arn:aws:ecr:us-east-2:<AWS_ACCOUNT_ID>:repository/fall-practicum-py-team4` (`ecr:GetAuthorizationToken`, layer upload, and `ecr:PutImage`).

    * Creating, updating, inspecting, and test-invoking `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:etl-pipeline` and `arn:aws:lambda:us-east-2:<AWS_ACCOUNT_ID>:function:enrichment-pipeline` (`lambda:CreateFunction`, `lambda:UpdateFunctionCode`, `lambda:UpdateFunctionConfiguration`, `lambda:GetFunction`, `lambda:InvokeFunction`).

    * Passing only the ETL runtime execution role (`iam:PassRole` on `arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlLambdaRole`).

* **Restrictions:** Long-lived IAM user credentials cannot push ETL container images, update `etl-pipeline`/`enrichment-pipeline` code or runtime configuration (`memory`, `timeout`, `CMD`), or bind `EtlLambdaRole` without assuming `EtlDeployRole`. GitHub Actions OIDC federation is restricted exclusively to pushes/workflows on `refs/heads/main` of `Code-the-Dream-School/fall-practicum-py-team4`—pull requests, forks, feature branches, and dashboard/unrelated AWS resources cannot assume `EtlDeployRole`. Developers cannot modify IAM roles or policies, read SSM Parameter Store secrets directly, or push/modify unrelated AWS resources. Secrets and static AWS access keys are never hardcoded in repositories, GitHub Secrets, or container images.

### 2. Runtime Execution — Batch ETL & Enrichment (`etl-pipeline`, `enrichment-pipeline` & `EtlLambdaRole`)

* **Who / What:** The `etl-pipeline` and `enrichment-pipeline` container Lambda functions (both `512 MB` memory, `900s` timeout, `x86_64`) assuming `EtlLambdaRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlLambdaRole`) at runtime.

* **Can Access:**

  * **AWS Systems Manager (SSM) Parameter Store:** Read-only (`ssm:GetParameter` / `ssm:GetParameters`) access scoped strictly to the 5 pipeline secrets (encrypted via KMS `SecureString`), including Supabase credentials, OpenWeather API key, and OpenRouter API key/model.

  * **Amazon CloudWatch Logs:** Write-only (`logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents`) to `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline` to emit structured pipeline run logs.

  * **External APIs & Database:** Outbound HTTPS access to Open-Meteo, OpenWeather, OpenRouter (`openrouter/free` model router), and Supabase PostgreSQL.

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

* **GitHub Actions CI/CD Federation (OIDC):** Uses the AWS IAM OpenID Connect provider (`arn:aws:iam::<AWS_ACCOUNT_ID>:oidc-provider/token.actions.githubusercontent.com`) so workflows on `main` assume `EtlDeployRole` (`sts:AssumeRoleWithWebIdentity`) for temporary per-run credentials without long-lived IAM access keys.

* **Amazon EventBridge:** Scheduled trigger rules managed by developers via `EtlScheduleAndObservabilityAccess` on `POWERUSER` (kept modest to stay within AWS Free Tier limits).

* **AWS Step Functions (`StepFunctionsPipelineRole` & `EventBridgeStartStepFunctionsRole`):** Coordinates the daily 8:00 AM EST (`cron(0 13 * * ? *)` UTC) Standard workflow (`city-air-tracker-*`), invoking `etl-pipeline` first and transitioning to `enrichment-pipeline` on both success and failure (`Catch` on `States.ALL`). EventBridge assumes `EventBridgeStartStepFunctionsRole` (`states:StartExecution` scoped to `city-air-tracker-*`), and Step Functions assumes `StepFunctionsPipelineRole` (`lambda:InvokeFunction` scoped to `etl-pipeline` and `enrichment-pipeline`). Stays within the AWS Free Tier (4,000 free Standard state transitions/month vs. ~100/month used).

* **Amazon CloudWatch Alarms & Logging:**

  * Monitors the `etl-pipeline` and `enrichment-pipeline` Lambda `Errors` metric (`Sum >= 1` over 5 minutes) and triggers an SNS email notification if an execution fails, protecting against silent pipeline outages.

  * Developers can inspect `/aws/lambda/etl-pipeline` and `/aws/lambda/enrichment-pipeline` log streams and CloudWatch metric graphs directly under their `POWERUSER` credentials to verify healthy vs. failed runs.

  * Container Insights monitoring on `py4-dashboard-cluster` is disabled to avoid extra CloudWatch custom metric and performance log ingestion charges while retaining standard service metrics and `/ecs/py4-dashboard-task` container logs.

* **ECS Scale-to-Zero Cost Control (`py4-dashboard`):** Because ECS charges no idle cluster orchestration fee, `py4-dashboard-task-service-k8ei2rie` is scaled to `Desired tasks = 0` (`--desired-count 0`) between active demos and reviews—reducing Fargate vCPU, memory, and public IPv4 charges to **\$0.00** while preserving the cluster, task definition, SSM secret mappings, and security group.

* **ECR Storage Hygiene:** The 3-image lifecycle retention rule prevents unbounded ECR storage buildup from superseded `:latest` image digests.

* **AWS Budgets:** Configured with a **\$10.00 monthly cost threshold alarm** to alert the team early against unexpected Lambda, Step Functions, Fargate, ECR, or CloudWatch spend.

## Developer CLI, GitHub Actions CI/CD & Docker Build Setup

*(All CLI commands below use standard **Bash** syntax, compatible with macOS, Linux, WSL, and Windows Git Bash.)*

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

### 2. Configure `amazon-ecr-credential-helper` (`ecr-login`)

Map the account ECR registry under `credHelpers` in `~/.docker/config.json` so `docker push` fetches short-lived ECR tokens automatically via active AWS CLI credentials (do **not** run `docker login`, as `ecr-login` intentionally leaves credential storage unimplemented):

```json
{
  "credsStore": "desktop",
  "credHelpers": {
    "<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com": "ecr-login"
  }
}
```

### 3. Build, Test & Push Batch ETL Lambda Images (`fall-practicum-py-team4`)

1. **Build a Lambda-Compatible Image Locally:**
   Builds a single-architecture `linux/amd64` image without multi-manifest OCI provenance/SBOM attestations (which Lambda rejects with `InvalidParameterValueException`) and loads it into your local Docker daemon (`--load`) instead of pushing immediately:

   ```bash
   docker buildx build \
     --platform linux/amd64 \
     --provenance=false \
     --sbom=false \
     -t <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --load .
   ```

2. **Test the Lambda Container Locally:**
   Overrides the container entrypoint with `python` to verify that the handler module and function resolve cleanly inside the built image:

   ```bash
   docker run --rm --entrypoint python \
     <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     -c "from pipeline.orchestration.lambda_handler import FUNCTION_NAME; print(lambda_handler)"
   ```

3. **Push the Tested Image to ECR:**
   Sets the active shell session to the short-lived `etl-deploy` STS profile (used automatically by `ecr-login`) and pushes the verified local image to ECR:

   ```bash
   docker push <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest
   ```

4. **Deploy the New Image Digest to `etl-pipeline`:**
   Because AWS Lambda stays locked to its previous `@sha256:` digest even after `:latest` is overwritten in ECR, run `update-function-code` to swap the function onto the newly pushed build:

   ```bash
   aws lambda update-function-code \
     --function-name etl-pipeline \
     --image-uri <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --profile etl-deploy \
     --region us-east-2
   ```

5. **Verify the Function Update Completed:**
   Lambda swaps container images asynchronously. Poll `get-function` until `State` reads `"Active"` and `LastUpdateStatus` reads `"Successful"` (confirming `900`s timeout and `512` MB memory) before triggering a test run:

   ```bash
   aws lambda get-function \
     --function-name etl-pipeline \
     --query "Configuration.{State:State,LastUpdateStatus:LastUpdateStatus,Timeout:Timeout,MemorySize:MemorySize}" \
     --profile etl-deploy \
     --region us-east-2
   ```

> **Important — Shared Image Requirement (`enrichment-pipeline`):**
> Both `etl-pipeline` and `enrichment-pipeline` share the `fall-practicum-py-team4` ECR image. Because AWS Lambda pins each function to a specific `@sha256:` digest rather than following `:latest` automatically—and the 3-image ECR lifecycle policy expires older untagged digests—**every time a new ETL image is pushed to ECR, you must update `enrichment-pipeline` as well** to prevent `StateReasonCode: ImageDeleted` errors.

6. **Deploy the Same Image Digest to `enrichment-pipeline`:**
   Update `enrichment-pipeline` immediately after pushing `:latest` (and include this step in any GitHub Actions deployment workflow alongside `etl-pipeline`):

   ```bash
   aws lambda update-function-code \
     --function-name enrichment-pipeline \
     --image-uri <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4:latest \
     --profile etl-deploy \
     --region us-east-2
   ```

### 4. Build, Test & Push Streamlit Dashboard Images (`fall-practicum-py-team4-dashboard`)

*(Note: Keep `SUPABASE_URL` and `SUPABASE_KEY` unquoted in the root `.env` file so `docker run --env-file` passes clean strings without literal quote characters. Ensure `AWS_PROFILE` is unset or set to `default` so `ecr-login` uses your `POWERUSER` credentials.)*

1. **Build & Sanity-Check Locally** (from `services/pipeline/dashboard`):

   ```bash
   docker build -f Docker.dashboard -t city-air-dashboard .
   docker run --rm -p 8501:8501 --env-file ../../../.env city-air-dashboard
   ```

2. **Tag & Push as `:latest` to ECR:**

   ```bash
   docker tag city-air-dashboard:latest <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard:latest
   docker push <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard:latest
   ```

   * **How updates take effect:** Because `py4-dashboard-task-service-k8ei2rie` stays scaled to `0` between sessions, scaling it back to `1` (`--desired-count 1`) automatically launches a fresh Fargate task using the newly pushed `:latest` image—no new task definition revision is required. *(If you ever push `:latest` while a task is already running at `desired-count 1`, append `--force-new-deployment` to `aws ecs update-service` to cycle the container.)*

   * **AWS Console caveat:** If editing `py4-dashboard-task` in the ECS Console, enter the `:latest` tag URI manually rather than accepting the ECR image picker's `@sha256:...` digest, which would permanently lock the task definition to a single build.

### 5. Start, Inspect, View Logs & Stop the ECS Fargate Dashboard (`py4-dashboard-cluster`)

```bash
# 1. Start the dashboard service (1 Fargate task, automatically pulling :latest)
aws ecs update-service --cluster py4-dashboard-cluster --service py4-dashboard-task-service-k8ei2rie --desired-count 1 --region us-east-2

# 2. Fetch the newly assigned ephemeral Public IP once the task reaches RUNNING (open http://<PUBLIC_IP>:8501)
TASK=$(aws ecs list-tasks --cluster py4-dashboard-cluster --region us-east-2 --query "taskArns[0]" --output text)
ENI=$(aws ecs describe-tasks --cluster py4-dashboard-cluster --tasks "$TASK" --region us-east-2 --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value" --output text)
aws ec2 describe-network-interfaces --network-interface-ids "$ENI" --region us-east-2 --query "NetworkInterfaces[0].Association.PublicIp" --output text

# 3. Inspect recent Streamlit container logs if troubleshooting issues
aws logs tail /ecs/py4-dashboard-task --since 30m --region us-east-2

# 4. Stop the dashboard service after demos/testing to pause Fargate billing ($0.00/hr)
aws ecs update-service --cluster py4-dashboard-cluster --service py4-dashboard-task-service-k8ei2rie --desired-count 0 --region us-east-2
```

### 6. ECR Image Lifecycle Policy Reference (`Keep Last 3 Images`)

Both ECR repositories (`fall-practicum-py-team4-dashboard` and `fall-practicum-py-team4`) enforce the following lifecycle rule to purge untagged/older images beyond the 3 most recent pushes:

```bash
cat << 'EOF' > lifecycle.json
{
  "rules": [
    {
      "rulePriority": 1,
      "description": "Keep only the 3 most recently pushed images",
      "selection": {
        "tagStatus": "any",
        "countType": "imageCountMoreThan",
        "countNumber": 3
      },
      "action": {
        "type": "expire"
      }
    }
  ]
}
EOF

aws ecr put-lifecycle-policy --repository-name fall-practicum-py-team4-dashboard --lifecycle-policy-text file://lifecycle.json --region us-east-2
aws ecr put-lifecycle-policy --repository-name fall-practicum-py-team4 --lifecycle-policy-text file://lifecycle.json --region us-east-2
rm -f lifecycle.json
```

### 7. GitHub Actions CI/CD Authentication Reference (`EtlDeployRole` OIDC)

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
          "token.actions.githubusercontent.com:sub": "repo:Code-the-Dream-School/fall-practicum-py-team4:ref:refs/heads/main"
        }
      }
    }
  ]
}
```

* **Workflow Requirements:** GitHub Actions workflows assuming `arn:aws:iam::<AWS_ACCOUNT_ID>:role/EtlDeployRole` in `us-east-2` must set `permissions: { id-token: write, contents: read }`, trigger on `main`, and avoid named GitHub `environment:` blocks (which change the OIDC `sub` claim from `ref:refs/heads/main` to `environment:<name>`).