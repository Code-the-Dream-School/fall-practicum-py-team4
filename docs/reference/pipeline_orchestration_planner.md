# Pipeline Execution Planner (`AirPollutionPlanner`)

### Execution planner for the Air Pollution Pipeline (used by both local Prefect flows and the AWS Lambda `etl-pipeline`).

`AirPollutionPlanner` inspects Supabase data layers to detect and batch missing or incomplete daily air pollution records.

* Maps each normalized city name to its corresponding primary key (`id`) in the `gold_cities` table.
* If a city does not yet exist in `gold_cities`, sets `city_id` to `None` and generates candidate dates based on the active execution mode.
* Queries hourly timestamp data (`date_time`) in `gold_air_data` using progressive date chunks (`chunk_size`, default `15` days, max `40`) to safely stay under Supabase's 1,000-row limit, flagging any calendar date up to yesterday (UTC) with fewer than 24 hourly records as incomplete or missing.
* Optionally filters out known upstream incomplete dates (`skip_upstream_gaps=True`, default) where `raw_air_pollution` already contains fewer than 24 hourly readings for that city and date.
* Sorts missing dates in ascending chronological order (oldest-first) across all modes—and optionally caps the batch via `max_dates_per_city`—to guarantee that sequential 7-day rolling average calculations have preceding historical data loaded in the database.
* `create_execution_plan()` returns a `list[dict]` containing `{"city_name": str, "city_id": int | str | None, "missing_dates": list[str]}` for each city with pending dates.

### Modes & Selection Guide

`AirPollutionPlanner` supports two operational modes, configured via the `mode` initialization parameter:

* **Backfill Mode (`mode="backfill"`):**
  * **How it is chosen:** Explicitly initialized with `mode="backfill"` (e.g., during historical bootstrapping, initial data loads, or manual remediation).
  * **Behavior:** Ignores past `pipeline_runs` logs and inspects the full historical lookback window (`window_days`, defaulting to `67` days up to yesterday UTC) to identify and schedule missing daily records.

* **Incremental Mode (`mode="incremental"`):**
  * **How it is chosen:** Configured as the default (`mode="incremental"`), used by automated daily scheduled runs (EventBridge → Step Functions → `etl-pipeline` Lambda, or local Prefect deployments).
  * **Behavior:** Queries `pipeline_runs` for the most recent successful run timestamp (`created_at` where `status == 'SUCCESS'` and `process == 'City Air Tracker ETL'`), using that run's UTC date as the start boundary (or falling back to yesterday UTC if no prior successful run exists).