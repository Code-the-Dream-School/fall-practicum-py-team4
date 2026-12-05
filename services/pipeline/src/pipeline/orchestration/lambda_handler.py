import json
import logging
import math
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import boto3
from supabase import create_client

from pipeline.extract.extract import extract
from pipeline.extract.geocoding import geocodes
from pipeline.extract.geocoding_cache import get_city_from_cache
from pipeline.load.load_gold import load_gold_air_data, load_gold_cities
from pipeline.load.load_raw import load_raw_air_pollution, load_raw_cities
from pipeline.utils.configuration import load_configuration
from pipeline.transform.rolling_average import (
    add_rolling_average,
    fetch_historical_readings,
    get_timestamp,
)
from pipeline.transform.transform_to_gold import transform_air_data, transform_city_data
from pipeline.utils.planner import AirPollutionPlanner
from pipeline.utils.track_runs_lambda import track_run

logger = logging.getLogger(__name__)

_MODULE_PATH = Path(__file__).resolve()
CITIES_FILE = _MODULE_PATH.parents[2] / "config" / "cities.txt"
if not CITIES_FILE.is_file():
    CITIES_FILE = _MODULE_PATH.parents[3] / "config" / "cities.txt"


def load_cities(filepath: Path = CITIES_FILE) -> list[str]:
    if not filepath.is_file():
        raise FileNotFoundError(f"Cities file not found: {filepath}")
    return [
        line.strip()
        for line in filepath.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _read_ssm_parameter(ssm_client: Any, environment_variable: str) -> str:
    parameter_name = os.getenv(environment_variable)
    if not parameter_name:
        raise ValueError(f"Missing required environment variable {environment_variable}.")

    response = ssm_client.get_parameter(Name=parameter_name, WithDecryption=True)
    value = response.get("Parameter", {}).get("Value")
    if not value:
        raise ValueError(f"SSM parameter configured by {environment_variable} is empty.")
    return value


def _parse_event(event: dict[str, Any]) -> tuple[list[str], str, int | None]:
    if not isinstance(event, dict):
        raise ValueError("Lambda event must be a JSON object.")

    details = event.get("detail", event)
    if not isinstance(details, dict):
        raise ValueError("Event detail must be a JSON object.")

    cities = details.get("cities")
    if cities is None:
        cities = load_cities()

    mode = details.get("mode", "incremental")
    if mode not in ("incremental", "backfill"):
        raise ValueError("Event 'mode' must be 'incremental' or 'backfill'.")

    max_dates_per_city = details.get("max_dates_per_city")
    if max_dates_per_city is not None and (
        isinstance(max_dates_per_city, bool)
        or not isinstance(max_dates_per_city, int)
        or max_dates_per_city <= 0
    ):
        raise ValueError("Event 'max_dates_per_city' must be a positive integer.")

    return cities, mode, max_dates_per_city
        

def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        load_configuration((
            'SUPABASE_URL',
            'SUPABASE_KEY',
        ))
        run_id = getattr(context, "aws_request_id", None)
        with track_run("City Air Tracker ETL", run_id=run_id) as run_tracker:
            result = _run_pipeline(event)
            run_tracker.set_result(result["counts"]["load_gold_air_records"])
            return result
    except Exception:
        logger.exception('Enrichment Lambda failed')
        raise


def _run_pipeline(event: dict[str, Any]) -> dict[str, Any]:
    """Plan and ingest missing air-pollution dates for configured cities."""
    cities, mode, max_dates_per_city = _parse_event(event)
    counts = {
        "planning_cities": 0,
        "planning_dates": 0,
        "extract_geocoding": 0,
        "load_raw_cities": 0,
        "transform_cities": 0,
        "load_gold_cities": 0,
        "extract_air_pollution": 0,
        "load_raw_air_pollution": 0,
        "transform_air_records": 0,
        "transform_rolling_records": 0,
        "load_gold_air_records": 0,
    }
    stage = "configuration"
    result: dict[str, Any] = {
        "status": "RUNNING",
        "mode": mode,
        "max_dates_per_city": max_dates_per_city,
        "cities": [],
        "counts": counts,
        "succeeded_cities": [],
        "failed_cities": [],
    }

    try:
        ssm_client = boto3.client("ssm")
        os.environ["OPENWEATHER_API_KEY"] = _read_ssm_parameter(
            ssm_client, "OPENWEATHER_API_KEY"
        )
        supabase_url = _read_ssm_parameter(ssm_client, "SUPABASE_URL")
        supabase_key = _read_ssm_parameter(ssm_client, "SUPABASE_KEY")
        supabase_client = create_client(supabase_url, supabase_key)

        stage = "load_cities"
        cities = load_cities()
        if not cities:
            raise ValueError(f"No cities configured in {CITIES_FILE}.")
        result["cities"] = cities

        stage = "planning"
        planner = AirPollutionPlanner(
            cities=cities,
            mode=mode,
            supabase_client=supabase_client,
        )
        if max_dates_per_city is None:
            execution_plan = planner.create_execution_plan()
        else:
            execution_plan = planner.create_execution_plan(
                max_dates_per_city=max_dates_per_city
            )
        counts["planning_cities"] = len(execution_plan)
        counts["planning_dates"] = sum(
            len(item["missing_dates"]) for item in execution_plan
        )

        if not execution_plan:
            result["status"] = "NO_OP"
            logger.info(json.dumps(result, sort_keys=True))
            return result

        for item in execution_plan:
            city = item["city_name"]
            missing_dates = item["missing_dates"]
            stage = f"check_geocoding_cache ({city})"

            try:
                city_data = get_city_from_cache(city, supabase_client)
                if not city_data:
                    stage = f"extract_geocoding ({city})"
                    city_data = geocodes(city)
                    counts["extract_geocoding"] += 1

                    stage = f"load_raw_cities ({city})"
                    counts["load_raw_cities"] += load_raw_cities(
                        supabase_client, city_data
                    )

                    stage = f"transform_city ({city})"
                    gold_city = transform_city_data(city_data)
                    counts["transform_cities"] += 1

                    stage = f"load_gold_cities ({city})"
                    counts["load_gold_cities"] += load_gold_cities(
                        supabase_client, gold_city
                    )
                    city = gold_city["city"]

                    stage = f"recheck_geocoding_cache ({city})"
                    city_data = get_city_from_cache(city, supabase_client)
                    if not city_data:
                        raise RuntimeError(
                            f"Geocoding cache still empty for '{city}' after gold load."
                        )

                city = city_data["city"]
                city_id = city_data["city_id"]
                latitude = city_data.get("latitude")
                longitude = city_data.get("longitude")
                
                if (
                    isinstance(city_id, bool)
                    or not isinstance(city_id, int)
                    or city_id < 1
                ):
                    raise ValueError(
                        f"Geocoding cache returned an invalid city_id for '{city}'."
                    )

                if (
                    isinstance(latitude, bool)
                    or not isinstance(latitude, (int, float))
                ):
                    raise ValueError(
                        f"Geocoding cache returned an invalid latitude for '{city}'."
                    )

                if (
                    isinstance(longitude, bool)
                    or not isinstance(longitude, (int, float))
                ):
                    raise ValueError(
                        f"Geocoding cache returned an invalid latitude for '{city}'."
                    )

                if (
                    isinstance(longitude, bool)
                    or not isinstance(longitude, (int, float))
                    or longitude < -180
                    or longitude > 180
                ):
                    raise ValueError(
                        f"Geocoding cache returned an invalid city_id for '{city}'."
                    )

                for target_date in missing_dates:
                    stage = f"extract_air_pollution ({city} @ {target_date})"
                    raw_data = extract(city, latitude, longitude, target_date)
                    if not raw_data:
                        raise ValueError(
                            f"Empty air pollution payload returned for {city} on {target_date}."
                        )
                    counts["extract_air_pollution"] += 1

                    stage = f"load_raw_air_pollution ({city} @ {target_date})"
                    counts["load_raw_air_pollution"] += load_raw_air_pollution(
                        supabase_client, raw_data
                    )

                    stage = f"transform_air_pollution ({city} @ {target_date})"
                    current_batch: list[Mapping[str, Any]] = [
                        reading
                        for reading in transform_air_data(raw_data, city_id)
                    ]
                    counts["transform_air_records"] += len(current_batch)

                    if not current_batch:
                        continue

                    stage = f"fetch_historical_air_data ({city} @ {target_date})"
                    full_dataset: list[Mapping[str, Any]] = [
                        reading
                        for reading in fetch_historical_readings(
                            supabase_client=supabase_client,
                            city_id=city_id,
                            current_readings=current_batch,
                            city_name=city,
                            table_name="gold_air_data",
                        )
                    ]

                    stage = f"calculate_rolling_averages ({city} @ {target_date})"
                    enriched_dataset: list[Mapping[str, Any]] = full_dataset
                    fields = ("aqi", "pm2_5")
                    for field in fields:
                        enriched_dataset = [
                            reading
                            for reading in add_rolling_average(
                                enriched_dataset,
                                field=field,
                                min_readings=144,
                            )
                        ]

                    batch_start = min(
                        get_timestamp(reading, index)
                        for index, reading in enumerate(current_batch)
                    )
                    current_timestamps = {
                        get_timestamp(reading, index)
                        for index, reading in enumerate(current_batch)
                    }
                    rolling_data = []
                    for reading in enriched_dataset:
                        updated_reading = dict(reading)
                        previous_rolling = updated_reading.pop("_prev_rolling", None)
                        if updated_reading["date_time"] < batch_start:
                            continue

                        is_current = updated_reading["date_time"] in current_timestamps
                        rolling_changed = any(
                            previous_rolling is None
                            or previous_rolling.get(f"{field}_rolling_7d")
                            != updated_reading[f"{field}_rolling_7d"]
                            for field in fields
                        )
                        if is_current or rolling_changed:
                            rolling_data.append({**updated_reading, "llm_response": None})
                    counts["transform_rolling_records"] += len(rolling_data)

                    if rolling_data:
                        stage = f"load_gold_air_pollution ({city} @ {target_date})"
                        counts["load_gold_air_records"] += load_gold_air_data(
                            supabase_client, rolling_data
                        )

                result["succeeded_cities"].append(city)
            except Exception as error:
                failure = {
                    "city": city,
                    "failed_stage": stage,
                    "error_type": type(error).__name__,
                    "error_message": str(error),
                }
                result["failed_cities"].append(failure)
                logger.exception(
                    "[CITY FAILED] %s",
                    json.dumps(failure, sort_keys=True),
                )

        if result["failed_cities"]:
            result["status"] = "FAILED"
            result["failed_stage"] = result["failed_cities"][0]["failed_stage"]
            result["error"] = f"{len(result['failed_cities'])} city(s) failed"
            raise RuntimeError(
                f"ETL failed for {len(result['failed_cities'])} city(s): "
                f"{result['failed_cities']}"
            )

        result["status"] = "SUCCESS"
        logger.info(json.dumps(result, sort_keys=True))
        return result
    except Exception as error:
        result["status"] = "FAILED"
        result.setdefault("failed_stage", stage)
        result.setdefault("error_type", type(error).__name__)
        result.setdefault("error", str(error))
        setattr(error, "partial_result", counts["load_gold_air_records"])
        logger.exception("%s", json.dumps(result, sort_keys=True))
        raise
