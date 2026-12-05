# AWS Lambda ingestion

`pipeline.orchestration.lambda_handler.lambda_handler` is the Lambda entry point. It reads city names from `config/cities.txt`, uses the existing `AirPollutionPlanner` to select missing dates, and calls the existing geocoding/cache, raw-load, gold-city, air-extraction, air-transform, rolling-average, and gold-air loaders. It does not depend on Prefect. A city not already in `gold_cities` is geocoded and inserted before air-pollution processing.

The handler returns a JSON-serializable result with counts for planning, extraction, raw loads, transforms, rolling-average updates, and gold loads. It calculates seven-day averages for AQI and PM2.5 using historical gold readings, applies the current 144-reading minimum, and upserts current readings plus downstream readings whose rolling averages changed. On failure it logs the failed city/stage and partial counts, then re-raises so Lambda and EventBridge report a failed invocation. LLM enrichment is intentionally separate and is not called here.

## Event shape

The city list is packaged from `services/pipeline/config/cities.txt`, with one city per line. Blank lines and lines beginning with `#` are ignored. Rebuild and upload the package whenever the city list changes.

The EventBridge target may use an empty JSON object for incremental planning, or pass optional planner settings:

```json
{
  "mode": "incremental",
  "max_dates_per_city": 3
}
```

The same settings may be placed under the EventBridge event's `detail` property. `mode` defaults to `incremental` and can be set to `backfill`; the planner's backfill window defaults to 67 days. `max_dates_per_city` is optional and must be a positive integer when provided. The planner uses the Supabase data to determine which dates are missing or incomplete, ending at yesterday UTC. A single invocation processes all configured cities, so set `max_dates_per_city` to a small value when needed to keep execution within the Lambda timeout.

## Configure AWS

1. Create SecureString parameters in Systems Manager Parameter Store for the OpenWeather API key, Supabase URL, and Supabase service key. Use names appropriate to the environment, for example `/city-air/dev/openweather-api-key`, `/city-air/dev/supabase-url`, and `/city-air/dev/supabase-key`.
2. Set these Lambda environment variables to those parameter names:
   - `OPENWEATHER_API_KEY_SSM_PARAMETER`
   - `SUPABASE_URL_SSM_PARAMETER`
   - `SUPABASE_KEY_SSM_PARAMETER`
3. Give the Lambda execution role `ssm:GetParameter` on only those parameter ARNs and `kms:Decrypt` for the customer-managed key if the SecureStrings use one. The role also needs the standard CloudWatch Logs permissions.
4. Ensure the function can reach OpenWeather and Supabase. If it runs in a private VPC, configure appropriate outbound network access (for example, NAT).
5. Upload the deployment ZIP, set the handler to `pipeline.orchestration.lambda_handler.lambda_handler`, choose a Python runtime matching the package build (Python 3.12), and set an adequate timeout/memory for planning and the planned city/date work.
6. Create an EventBridge schedule rule, choose this Lambda as the target, and provide the planner settings above (or `{}`). Configure the target's retry policy and a dead-letter queue to retain events that exhaust retries.

Secrets are fetched at invocation time from SSM and are not logged. The OpenWeather key is set in the process environment because the extractor reads it there; Supabase credentials are passed directly to the client constructor. The `_SSM_PARAMETER` environment variables remain unchanged across warm Lambda invocations. Do not add a `.env` file to the Lambda package.

## Build and upload the package

The package includes the `pipeline`, `contracts`, and `config` trees and only the Lambda-specific Python dependencies. Native dependencies must be built for the same operating system, Python version, and CPU architecture as the Lambda. For the standard `x86_64` Python 3.12 runtime, run from the repository root:

```sh
docker run --rm --platform linux/amd64 --entrypoint python \
  -v "$PWD":/var/task -w /var/task/services/pipeline \
  public.ecr.aws/lambda/python:3.12 \
  build_lambda_package.py
```

For an `arm64` Lambda, use `--platform linux/arm64` instead. The generated ZIP is `services/pipeline/build/city_air_tracker_lambda.zip`; upload it through the Lambda console, AWS CLI, or your deployment pipeline. Re-run the command after changing application code or `requirements-lambda.txt`.

## Local checks

Install the project's test dependencies and run the handler tests from the repository root:

```sh
python -m pip install -r requirements.txt -r services/pipeline/requirements-lambda.txt
python -m pytest services/pipeline/tests/handler/test_lambda_handler.py -q
```

These tests call the handler with sample planner settings while mocking SSM, Supabase, and the external APIs/stages, so they do not require AWS credentials or modify a database. To exercise a live invocation, configure valid AWS credentials and the three SSM-name environment variables, then call `lambda_handler` with the planner settings shown above; this performs real API and database operations.
