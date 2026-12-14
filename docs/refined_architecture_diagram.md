# City Air Tracker - System Architecture & Plan

This document outlines the implemented system architecture and data flow for the **City Air Tracker** project, detailing how data moves from external APIs through raw, gold, and LLM-enriched Supabase (PostgreSQL) storage, powers the Streamlit dashboard, and operates in both local and AWS cloud environments (`us-east-2`).

> *For deployment commands, IAM security guardrails, and operational runbooks, see [lambda_deployment.md](./lambda_deployment.md), [dashboard_deployment.md](./dashboard_deployment.md), [aws_iam_policies_team_setup.md](./aws_iam_policies_team_setup.md), and [deployment_notes.md](./deployment_notes.md).*

## Local System Architecture Diagram

The diagram below illustrates the major components and sequential data flow when running locally via `services/pipeline/run_flow.py`:

```mermaid
graph TD
    classDef table stroke:#01579b,stroke-width:2px;
    classDef api stroke:#2e7d32,stroke-width:2px;
    classDef process stroke:#e65100,stroke-width:2px;

    %% 1. Input & Orchestration
    Start([config/cities.txt]) --> Orch[<b>Orchestration</b><br>Prefect - run_flow.py]
    
    %% Pipeline Run Logging
    Orch --> LogRun[<b>Log Run</b><br>Record Execution Metadata]:::process
    LogRun --> PR[(<b>Load</b><br>Supabase<br>pipeline_runs)]:::table

    %% 2. Geocoding Cache Check
    Orch --> CheckDB{<b>Geocoding Cache</b><br>Exists in gold_cities?}:::process
    
    %% 3. API & Transformation (If Cache Miss)
    CheckDB -- No --> OM[<b>Extract</b><br>Open-Meteo Geocoding API]:::api
    OM --> TransCity[<b>Transform</b><br>Geocoding Data]:::process
    TransCity --> GC[(<b>Load</b><br>Supabase<br>gold_cities)]:::table
    
    %% 4. Cache Hit Path
    CheckDB -- Yes --> GC
    
    %% 5. Air Pollution Extraction & Transformation
    GC --> OW[<b>Extract</b><br>OpenWeather Air Pollution API]:::api
    OW --> TransAir[<b>Transform</b><br>Air Quality Data]:::process
    TransAir --> GA[(<b>Load</b><br>Supabase<br>gold_air_data)]:::table

    %% 6. LLM Enrichment Phase
    GA --> Enrich[<b>Phase 2: LLM Enrichment</b><br>llm_enrichment_flow]:::process
    Enrich <--> OR[<b>Enrich</b><br>OpenRouter API]:::api
    Enrich --> GE[(<b>Load</b><br>Supabase<br>Gold Air Insights)]:::table
    
    %% 7. Dashboard Consumption
    GC --> Dash[Streamlit Dashboard<br>localhost:8501]
    GA --> Dash
    GE --> Dash
```

## Component Breakdown

1. **City List (`services/pipeline/config/cities.txt`):**
   List of target global cities processed by the planner.

2. **Orchestration:**
   * **Local (`Prefect`):** `services/pipeline/run_flow.py` executes `main_etl_flow` (Phase 1) and `llm_enrichment_flow` (Phase 2).
   * **Cloud (`AWS Step Functions` + `Lambda`):** Containerized Lambda handlers (`etl-pipeline` and `enrichment-pipeline`) execute the planning, ingestion, and enrichment logic directly without Prefect overhead, chained via an AWS Step Functions Standard state machine.

3. **Logging (`pipeline_runs`):**
   Tracks and records execution metadata (run status, timestamps, row counts, and error details) for every pipeline run in Supabase for auditing and monitoring.

4. **Geocoding Cache (`gold_cities`):**
   Prevents redundant external API calls by checking Supabase for existing city coordinates before querying Open-Meteo.

5. **Data Sources & Extraction:**
   * **Open-Meteo API:** Feeds raw geocoding, population, and elevation data on cache misses.
   * **OpenWeather Air Pollution API:** Feeds raw historical air pollution metrics for missing date ranges identified by `AirPollutionPlanner`.
   * **OpenRouter API (`openrouter/free`):** Generates natural-language air quality summaries and insights during the enrichment phase.

6. **Raw Storage:**
   * **Supabase (PostgreSQL):** Stores immutable raw API response records before transformation.

7. **Transform, Rolling Averages & Gold Storage:**
   * **Transformation Logic:** Cleans, parses, and structures raw records, and computes 7-day rolling averages for AQI and PM2.5.
   * **Gold Dataset:** Normalized and aggregated Supabase tables (`gold_cities`, `gold_air_data`, and enriched insight records) powering downstream analytics.

8. **Dashboard (`Streamlit`):**
   * Interactive web application (`services/pipeline/dashboard/app.py`) querying Supabase directly over HTTPS (`supabase-py`) to display historical air quality metrics, rolling trends, city comparisons, and LLM-generated insights.

## Deployed AWS Cloud Architecture

The diagram below illustrates the deployed AWS cloud architecture:

```mermaid
graph TD
    classDef table stroke:#01579b,stroke-width:2px;
    classDef api stroke:#2e7d32,stroke-width:2px;
    classDef process stroke:#e65100,stroke-width:2px;
    classDef aws stroke:#232f3e,stroke-width:2px;

    %% External Sources & Secrets
    subgraph External_APIs [External APIs]
        A2[Open-Meteo Geocoding API]:::api
        A3[OpenWeather Air Pollution API]:::api
        A4[OpenRouter LLM API]:::api
    end

    %% AWS Cloud Environment
    subgraph AWS_Cloud [AWS Cloud Architecture - us-east-2]
        
        %% Scheduling & Workflow Orchestration
        EB[Amazon EventBridge<br/>Daily 8:00 AM EST Schedule]:::aws -->|Starts Execution| SFN[AWS Step Functions<br/>city-air-tracker-*]:::aws
        
        %% Compute (Containerized Lambdas)
        subgraph Batch_Compute [Serverless Batch Compute - ECR Image]
            L1[AWS Lambda: etl-pipeline<br/>512 MB / 900s]:::process
            L2[AWS Lambda: enrichment-pipeline<br/>512 MB / 900s]:::process
        end

        SFN -->|1. Invoke ETL| L1
        L1 -->|Success or Catch: States.ALL| SFN
        SFN -->|2. Invoke Enrichment| L2

        %% Secrets & Observability
        SSM[AWS SSM Parameter Store<br/>5 SecureString Secrets]:::aws
        CW[Amazon CloudWatch & SNS<br/>Logs, Error Alarms & Email Alerts]:::aws

        SSM -.->|Runtime Secrets| L1
        SSM -.->|Runtime Secrets| L2
        L1 -.->|Logs & Metrics| CW
        L2 -.->|Logs & Metrics| CW

        %% Presentation Layer (ECS Fargate)
        subgraph Frontend [Presentation Layer - ECS Fargate]
            ECS[ECS Fargate: py4-dashboard<br/>Scale-to-Zero 0/1 Tasks - Port 8501]:::aws
        end

        SSM -.->|SUPABASE_URL & KEY| ECS
        ECS -.->|Container Logs| CW
    end

    %% External Database (Supabase)
    subgraph Supabase_Cloud [Supabase PostgreSQL]
        RDS[(gold_cities, gold_air_data<br/>Raw & Enriched Tables)]:::table
        PR[(pipeline_runs<br/>Audit Table)]:::table
    end

    %% Data Flows
    L1 <-->|Check Cache & Write Raw/Gold| RDS
    L1 -->|Log Run Metadata| PR
    L1 <-->|Geocode Cache Misses| A2
    L1 <-->|Fetch Air Pollution| A3

    L2 <-->|Read Gold & Write Insights| RDS
    L2 -->|Log Run Metadata| PR
    L2 <-->|Generate Summaries| A4

    RDS -->|HTTPS Queries via supabase-py| ECS
```

### Deployed AWS Components

* **Database (`Supabase PostgreSQL`):** External managed PostgreSQL housing raw ingestion payloads, gold tables (`gold_cities`, `gold_air_data`), LLM-enriched summaries, and the `pipeline_runs` audit log.
* **Orchestration & Scheduling (`EventBridge` + `Step Functions`):** An Amazon EventBridge daily schedule (`cron(0 13 * * ? *)` UTC / 8:00 AM EST) triggers an AWS Step Functions Standard workflow (`city-air-tracker-*`), which runs `etl-pipeline` first and transitions to `enrichment-pipeline` on both success and failure (`Catch: States.ALL`).
* **Batch Compute (`AWS Lambda` + `Amazon ECR`):** Two containerized `x86_64` Lambda functions (`etl-pipeline` and `enrichment-pipeline`, `512 MB` memory, `900s` timeout) packaged from a shared Docker image in ECR (`fall-practicum-py-team4`) without Prefect dependencies, executing under least-privilege `EtlLambdaRole`.
* **Dashboard Hosting (`Amazon ECS Fargate`):** Containerized Streamlit web application (`py4-dashboard-cluster`, `0.5 vCPU`, `1 GB` RAM, port `8501`) pulling `:latest` from ECR (`fall-practicum-py-team4-dashboard`) under `EcsDashboardExecutionRole`, scaled to `0` tasks between demos for **$0.00** idle cost.
* **Secrets Management (`AWS SSM Parameter Store`):** Stores the 5 production `SecureString` parameters (`SUPABASE_URL`, `SUPABASE_KEY`, `OPENWEATHER_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`), isolating ETL-only API keys from the dashboard container.
* **Observability & Cost Controls (`CloudWatch`, `SNS` & `AWS Budgets`):** Execution logs stream to `/aws/lambda/etl-pipeline`, `/aws/lambda/enrichment-pipeline`, and `/ecs/py4-dashboard-task`, backed by Lambda `Errors >= 1` CloudWatch Alarms with SNS email alerts, 3-image ECR lifecycle retention policies, and a **$10.00/month** AWS Budgets alert.