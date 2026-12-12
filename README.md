# City Air Tracker

City Air Tracker is a batch data engineering and analytics application that monitors historical air quality. It collects weather and air pollution data, transforms raw API payloads into curated Supabase (PostgreSQL) tables, generates LLM-powered air quality summaries, and serves an interactive Streamlit dashboard.

## Architecture Overview

1. **Geocoding & Planning (`etl-pipeline`):** Reads cities from `services/pipeline/config/cities.txt`, geocodes new cities to latitude/longitude using Open-Meteo, and plans missing dates against existing Supabase records.
2. **Extraction & Transformation (`etl-pipeline`):** Pulls historical air pollution and weather data from OpenWeather, stores raw responses in Supabase, and loads transformed metrics and 7-day rolling averages into gold tables.
3. **LLM Enrichment (`enrichment-pipeline`):** Generates natural-language air quality insights and summaries via OpenRouter and persists them to Supabase.
4. **Cloud Orchestration & Dashboard:** Runs on AWS using containerized AWS Lambda functions orchestrated by AWS Step Functions + EventBridge, secrets stored in AWS Systems Manager (SSM) Parameter Store, and a Streamlit web dashboard hosted on AWS ECS Fargate.

---

## Run Locally

### 1. Clone & Set Up Python Environment

```bash
git clone https://github.com/Code-the-Dream-School/fall-practicum-py-team4.git
cd fall-practicum-py-team4

python -m venv .venv
source .venv/bin/activate        # macOS / Linux / Windows Git Bash
# .venv\Scripts\Activate.ps1     # Windows PowerShell

pip install -r requirements.txt
```

### 2. Configure Environment Variables

Create a `.env` file in the repository root with your Supabase, OpenWeather, and OpenRouter credentials (keep values **unquoted** so both Python and Docker `--env-file` parse them cleanly):

```env
SUPABASE_URL=https://<your-project>.supabase.co
SUPABASE_KEY=<your-supabase-key>
OPENWEATHER_API_KEY=<your-openweather-api-key>
OPENROUTER_API_KEY=<your-openrouter-api-key>
OPENROUTER_MODEL=openrouter/free
```

### 3. Run the ETL & LLM Enrichment Pipelines

Use `services/pipeline/run_flow.py` from the repository root to run the ETL phase, the LLM enrichment phase, or both sequentially:

```bash
# Run incremental ETL only (default)
python services/pipeline/run_flow.py --phase etl --mode incremental

# Run ETL for specific cities with a date cap
python services/pipeline/run_flow.py --phase etl --mode incremental --cities "Charlotte" "Tokyo" --max-dates 3

# Run LLM enrichment only
python services/pipeline/run_flow.py --phase enrichment --max-batches 5

# Run both ETL and LLM enrichment end-to-end
python services/pipeline/run_flow.py --phase all --mode incremental --max-dates 3 --max-batches 5
```

### 4. Run the Streamlit Dashboard Locally

```bash
python -m streamlit run services/pipeline/dashboard/app.py
```

Open `http://localhost:8501` in your browser. (To test the containerized dashboard locally via Docker instead, see [Dashboard Deployment & Operations](./docs/dashboard_deployment.md).)

### 5. Run Tests

Run the unit test suite (excluding live integration tests):

```bash
python -m pytest -m "not integration"
```

---

## Run on AWS Cloud (`us-east-2`)

Cloud deployment, IAM security guardrails, and operational runbooks are organized by responsibility under `./docs/`:

1. **One-Time IAM & CLI/Docker Authentication Setup:**  
   Configure `~/.aws/config` (`--profile etl-deploy`), `amazon-ecr-credential-helper` (`ecr-login`), and review least-privilege IAM roles and GitHub Actions OIDC policies in [AWS IAM Policies & Team Auth Setup](./docs/aws_iam_policies_team_setup.md).

2. **Deploy & Invoke ETL and Enrichment Lambdas (`etl-pipeline` & `enrichment-pipeline`):**  
   Build the shared `linux/amd64` container image, push to ECR (`fall-practicum-py-team4`), update both Lambda functions, and run manual verification invocations using [AWS Lambda Ingestion & Deployment](./docs/lambda_ingestion.md).

3. **Deploy, Start & Stop the Streamlit Dashboard (`py4-dashboard` on ECS Fargate):**  
   Build and push `:latest` to ECR (`fall-practicum-py-team4-dashboard`), scale the Fargate service between `0` and `1` tasks, retrieve the public IP, and inspect `/ecs/py4-dashboard-task` logs using [Streamlit Dashboard Deployment & Operations](./docs/dashboard_deployment.md).

4. **Cloud Inventory, Monitoring & Verification Runbook:**  
   Review deployed AWS resources, CloudWatch alarms, AWS Budgets alerts, local-vs-cloud differences, and database verification checks in [Deployment Notes](./docs/deployment_notes.md) and [CloudWatch Alarm Documentation](./docs/cloudwatch_alarm_documentation.md).

*Browse [Docs Table of Contents](./docs/docs_toc.md) for the full project documentation index.*