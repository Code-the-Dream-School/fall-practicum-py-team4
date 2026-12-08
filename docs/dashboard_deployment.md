# Streamlit Dashboard Deployment & Operations (`py4-dashboard`)

The City Air Tracker web dashboard is a containerized Streamlit application deployed on **AWS ECS Fargate** in `us-east-2`. It connects directly to Supabase over HTTPS (`supabase-py`) and scales to `0` tasks between demos to keep idle hosting costs at **$0.00**.

> *See `aws_iam_policies_team_setup.md` for IAM policies (`DashboardTeamAccess`, `EcsDashboardExecutionRole`) and one-time `~/.aws/config` / `ecr-login` setup. See `deployment_notes.md` for the full deployed resource inventory.*
>
> *Deployment Scope: The dashboard intentionally uses a manual ECR `:latest` push workflow (excluded from GitHub Actions CI/CD) since the service stays scaled to `0` between demos and `EtlDeployRole` is scoped strictly to the batch Lambdas.*

## AWS Configuration (`us-east-2`)

### 1. Runtime & Compute

* **ECS Cluster:** `py4-dashboard-cluster`
* **ECS Service:** `py4-dashboard-task-service-k8ei2rie`
* **Task Definition:** `py4-dashboard-task` (Revision `2+` points to `:latest`)
* **Compute Settings:** `0.5 vCPU`, `1 GB` RAM, `Linux/X86_64`, container port `8501`
* **ECR Repository:** `fall-practicum-py-team4-dashboard` (`<AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard`)
  * Configured with immutable image tags + an exclusion filter for `latest`, and a **3-image lifecycle retention policy**.
* **Network & Access:** Default VPC with public IPv4 enabled (direct access at `http://<PUBLIC_IP>:8501`, no Application Load Balancer). Each `0 -> 1` scale-up assigns a new ephemeral public IP. Security Group `py4-dashboard-sg` allows inbound `Custom TCP` traffic solely on port `8501`.
* **Logging:** Container `stdout`/`stderr` streams to `/ecs/py4-dashboard-task` (Container Insights disabled to avoid extra CloudWatch charges).

### 2. IAM & Secrets (SSM Parameter Store)

* **Execution Role:** `EcsDashboardExecutionRole` (`arn:aws:iam::<AWS_ACCOUNT_ID>:role/EcsDashboardExecutionRole`) — pulls images from ECR, writes logs to `/ecs/py4-dashboard-task`, and injects only the two Supabase secrets from SSM Parameter Store (`ValueFrom`) at container startup:
  * `SUPABASE_URL`
  * `SUPABASE_KEY`
* **Task Role:** `None` (the Streamlit app makes zero AWS SDK/API calls at runtime and is isolated from ETL-only secrets like `OPENWEATHER_API_KEY` and `OPENROUTER_API_KEY`).

## Build, Test & Push Dashboard Image

*(All CLI commands below use standard **Bash** syntax, compatible with macOS, Linux, WSL, and Windows Git Bash.)*

> **Prerequisites:**
> * Keep `SUPABASE_URL` and `SUPABASE_KEY` **unquoted** in the root `.env` file so `docker run --env-file` passes clean strings without literal quote characters.
> * Ensure `AWS_PROFILE` is **unset** (or set to `default`) so `ecr-login` uses your `POWERUSER` credentials directly.

### 1. Build & Sanity-Check Locally

Run from `services/pipeline/dashboard`:

```bash
docker build -f Docker.dashboard -t city-air-dashboard .
docker run --rm -p 8501:8501 --env-file ../../../.env city-air-dashboard
```

Verify the dashboard loads at `http://localhost:8501`.

### 2. Tag & Push `:latest` to ECR

```bash
docker tag city-air-dashboard:latest <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard:latest
docker push <AWS_ACCOUNT_ID>.dkr.ecr.us-east-2.amazonaws.com/fall-practicum-py-team4-dashboard:latest
```

* **How updates take effect:** Because `py4-dashboard-task-service-k8ei2rie` stays scaled to `0` between sessions, scaling it back to `1` (`--desired-count 1`) automatically launches a fresh Fargate task using the newly pushed `:latest` image—no new task definition revision is required.
* **Updating a running task:** If you push `:latest` while a task is already running at `desired-count 1`, append `--force-new-deployment` to `aws ecs update-service` to cycle the container.
* **AWS Console caveat:** If editing `py4-dashboard-task` in the ECS Console, enter the `:latest` tag URI manually rather than accepting the ECR image picker's `@sha256:...` digest, which would permanently lock the task definition to a single build.

## Start, Inspect, View Logs & Stop (ECS Fargate)

All commands below use your default `POWERUSER` AWS credentials (`--region us-east-2`):

```bash
# 1. Start the dashboard service (1 Fargate task, automatically pulling :latest)
aws ecs update-service \
  --cluster py4-dashboard-cluster \
  --service py4-dashboard-task-service-k8ei2rie \
  --desired-count 1 \
  --region us-east-2

# 2. Fetch the newly assigned ephemeral Public IP once the task reaches RUNNING (open http://<PUBLIC_IP>:8501)
TASK=$(aws ecs list-tasks --cluster py4-dashboard-cluster --region us-east-2 --query "taskArns[0]" --output text)
ENI=$(aws ecs describe-tasks --cluster py4-dashboard-cluster --tasks "$TASK" --region us-east-2 --query "tasks[0].attachments[0].details[?name=='networkInterfaceId'].value" --output text)
aws ec2 describe-network-interfaces --network-interface-ids "$ENI" --region us-east-2 --query "NetworkInterfaces[0].Association.PublicIp" --output text

# 3. Inspect recent Streamlit container logs if troubleshooting issues
aws logs tail /ecs/py4-dashboard-task --since 30m --region us-east-2

# 4. Stop the dashboard service after demos/testing to pause Fargate billing ($0.00/hr)
aws ecs update-service \
  --cluster py4-dashboard-cluster \
  --service py4-dashboard-task-service-k8ei2rie \
  --desired-count 0 \
  --region us-east-2
```