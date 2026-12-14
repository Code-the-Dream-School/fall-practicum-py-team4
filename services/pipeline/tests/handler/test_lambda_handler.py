import json
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, Mock

import pytest

from pipeline.orchestration import lambda_handler as handler
from pipeline.transform.transform_to_gold import IncompleteAirDataError
from pipeline.utils import configuration


pytestmark = pytest.mark.unit

EVENT = {
    "mode": "incremental",
    "max_dates_per_city": 3,
}
EXECUTION_PLAN = [
    {
        "city_name": "new york",
        "city_id": 7,
        "missing_dates": ["2025-01-01"],
    }
]
CACHED_CITY = {
    "city": "new york",
    "city_id": 7,
    "latitude": 40.7128,
    "longitude": -74.006,
}


@pytest.fixture
def lambda_dependencies(monkeypatch):
    parameter_values = {
        "/app/openweather-key": "test-openweather-key",
        "/app/supabase-url": "https://example.supabase.co",
        "/app/supabase-key": "test-supabase-key",
    }
    ssm = Mock()
    ssm.get_parameter.side_effect = lambda Name, WithDecryption: {
        "Parameter": {"Value": parameter_values[Name]}
    }
    monkeypatch.setattr(configuration.boto3, "client", Mock(return_value=ssm))
    monkeypatch.setenv("OPENWEATHER_API_KEY_SSM_PARAMETER", "/app/openweather-key")
    monkeypatch.setenv("SUPABASE_URL_SSM_PARAMETER", "/app/supabase-url")
    monkeypatch.setenv("SUPABASE_KEY_SSM_PARAMETER", "/app/supabase-key")
    supabase = Mock()
    monkeypatch.setattr(handler, "create_client", Mock(return_value=supabase))
    monkeypatch.setattr(handler, "load_cities", Mock(return_value=["New York"]))
    track_run = MagicMock()
    tracker = Mock()
    track_run.return_value.__enter__.return_value = tracker
    track_run.return_value.__exit__.return_value = False
    monkeypatch.setattr(handler, "track_run", track_run)
    planner = Mock()
    planner.create_execution_plan.return_value = EXECUTION_PLAN
    planner_factory = Mock(return_value=planner)
    monkeypatch.setattr(handler, "AirPollutionPlanner", planner_factory)
    monkeypatch.setattr(
        handler, "get_city_from_cache", Mock(return_value=CACHED_CITY)
    )
    return ssm, supabase, planner, planner_factory


def test_lambda_handler_plans_and_runs_stages(lambda_dependencies, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    _, supabase, planner, planner_factory = lambda_dependencies
    raw_data = {"city": "new york", "payload": {"list": []}}
    current_batch = [
        {
            "date_time": datetime(2025, 1, 1, hour, tzinfo=timezone.utc),
            "aqi": 2,
            "pm2_5": 8.5,
        }
        for hour in range(2)
    ]
    expected_gold_rows = [
        {
            **reading,
            "aqi_rolling_7d": 12.5,
            "pm2_5_rolling_7d": 12.5,
            "llm_response": None,
        }
        for reading in current_batch
    ]
    monkeypatch.setattr(handler, "extract", Mock(return_value=raw_data))
    monkeypatch.setattr(handler, "load_raw_air_pollution", Mock(return_value=1))
    monkeypatch.setattr(handler, "transform_air_data", Mock(return_value=current_batch))
    monkeypatch.setattr(
        handler, "fetch_historical_readings", Mock(return_value=current_batch)
    )
    monkeypatch.setattr(
        handler,
        "prepare_rolling_average_updates",
        Mock(return_value=expected_gold_rows),
    )
    monkeypatch.setattr(handler, "load_gold_air_data", Mock(return_value=2))

    result = handler.lambda_handler(EVENT, Mock(aws_request_id="lambda-request-id"))

    assert result == {
        "status": "SUCCESS",
        "mode": "incremental",
        "max_dates_per_city": 3,
        "cities": ["New York"],
        "counts": {
            "planning_cities": 1,
            "planning_dates": 1,
            "extract_geocoding": 0,
            "load_raw_cities": 0,
            "transform_cities": 0,
            "load_gold_cities": 0,
            "extract_air_pollution": 1,
            "skipped_pollution_days": 0,
            "load_raw_air_pollution": 1,
            "transform_air_records": 2,
            "transform_rolling_records": 2,
            "load_gold_air_records": 2,
        },
        "succeeded_cities": ["new york"],
        "failed_cities": [],
        "skipped_dates": [],
    }
    planner_factory.assert_called_once_with(
        cities=["New York"],
        mode="incremental",
        supabase_client=supabase,
    )
    planner.create_execution_plan.assert_called_once_with(max_dates_per_city=3)
    handler.extract.assert_called_once_with(
        "new york", 40.7128, -74.006, "2025-01-01"
    )
    handler.prepare_rolling_average_updates.assert_called_once_with(
        full_dataset=current_batch,
        current_batch=current_batch,
        fields=["aqi", "pm2_5"],
        min_readings=144,
    )
    handler.load_gold_air_data.assert_called_once_with(supabase, expected_gold_rows)
    handler.track_run.assert_called_once_with(
        "City Air Tracker ETL", run_id="lambda-request-id"
    )
    handler.track_run.return_value.__enter__.return_value.set_result.assert_called_once_with(
        2
    )
    assert json.loads(caplog.records[-1].message)["status"] == "SUCCESS"


def test_lambda_handler_skips_incomplete_air_data_day(
    lambda_dependencies, monkeypatch, caplog
):
    caplog.set_level(logging.WARNING)
    _, _, planner, _ = lambda_dependencies
    planner.create_execution_plan.return_value = [
        {
            "city_name": "new york",
            "city_id": 7,
            "missing_dates": ["2025-01-01", "2025-01-02"],
        }
    ]
    valid_batch = [
        {
            "date_time": datetime(2025, 1, 2, hour, tzinfo=timezone.utc),
            "aqi": 2,
            "pm2_5": 8.5,
        }
        for hour in range(2)
    ]
    expected_gold_rows = [
        {
            **reading,
            "aqi_rolling_7d": 12.5,
            "pm2_5_rolling_7d": 12.5,
            "llm_response": None,
        }
        for reading in valid_batch
    ]
    monkeypatch.setattr(
        handler,
        "extract",
        Mock(return_value={"city": "new york", "payload": {"list": []}}),
    )
    monkeypatch.setattr(handler, "load_raw_air_pollution", Mock(return_value=1))
    monkeypatch.setattr(
        handler,
        "transform_air_data",
        Mock(
            side_effect=[
                IncompleteAirDataError(
                    "Incomplete air pollution data for city_id=7 on 2025-01-01: got 18/24 readings."
                ),
                valid_batch,
            ]
        ),
    )
    monkeypatch.setattr(
        handler, "fetch_historical_readings", Mock(return_value=valid_batch)
    )
    monkeypatch.setattr(
        handler,
        "prepare_rolling_average_updates",
        Mock(return_value=expected_gold_rows),
    )
    monkeypatch.setattr(handler, "load_gold_air_data", Mock(return_value=2))

    result = handler.lambda_handler(EVENT, None)

    assert result["status"] == "SUCCESS"
    assert result["counts"]["extract_air_pollution"] == 2
    assert result["counts"]["load_raw_air_pollution"] == 2
    assert result["counts"]["skipped_pollution_days"] == 1
    assert result["counts"]["load_gold_air_records"] == 2
    assert result["succeeded_cities"] == ["new york"]
    assert result["failed_cities"] == []
    assert result["skipped_dates"] == [
        {
            "city": "new york",
            "date": "2025-01-01",
            "reason": "Incomplete air pollution data for city_id=7 on 2025-01-01: got 18/24 readings.",
        }
    ]
    assert any("[SKIP_INCOMPLETE_DAY]" in rec.message for rec in caplog.records)


def test_cache_miss_loads_gold_city_before_processing(
    lambda_dependencies, monkeypatch
):
    _, supabase, _, _ = lambda_dependencies
    monkeypatch.setattr(
        handler, "get_city_from_cache", Mock(side_effect=[None, CACHED_CITY])
    )
    city_data = {"city": "new york", "payload": {"results": [{}]}}
    gold_city = {"city": "new york", "lat": 40.7128, "lon": -74.006}
    monkeypatch.setattr(handler, "geocodes", Mock(return_value=city_data))
    monkeypatch.setattr(handler, "load_raw_cities", Mock(return_value=1))
    monkeypatch.setattr(handler, "transform_city_data", Mock(return_value=gold_city))
    monkeypatch.setattr(handler, "load_gold_cities", Mock(return_value=1))
    monkeypatch.setattr(
        handler,
        "extract",
        Mock(return_value={"city": "new york", "payload": {"list": []}}),
    )
    monkeypatch.setattr(handler, "load_raw_air_pollution", Mock(return_value=1))
    monkeypatch.setattr(handler, "transform_air_data", Mock(return_value=[]))

    result = handler.lambda_handler(EVENT, None)

    assert result["counts"]["extract_geocoding"] == 1
    assert result["counts"]["load_raw_cities"] == 1
    assert result["counts"]["transform_cities"] == 1
    assert result["counts"]["load_gold_cities"] == 1
    handler.load_raw_cities.assert_called_once_with(supabase, city_data)
    handler.load_gold_cities.assert_called_once_with(supabase, gold_city)


def test_rolling_average_updates_passed_to_gold_loader(
    lambda_dependencies, monkeypatch
):
    _, supabase, _, _ = lambda_dependencies
    batch_start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    current = {
        "date_time": batch_start,
        "aqi": 2,
        "pm2_5": 8.5,
    }
    historical_dataset = [
        {
            "date_time": batch_start - timedelta(hours=1),
            "aqi": 2,
            "pm2_5": 8.5,
            "_prev_rolling": {"aqi_rolling_7d": 3.0, "pm2_5_rolling_7d": 4.0},
        },
        current,
        {
            "date_time": batch_start + timedelta(days=2),
            "aqi": 2,
            "pm2_5": 8.5,
            "_prev_rolling": {"aqi_rolling_7d": 3.0, "pm2_5_rolling_7d": 4.0},
        },
    ]
    prepared_updates = [
        {
            "date_time": batch_start,
            "aqi": 2,
            "pm2_5": 8.5,
            "aqi_rolling_7d": 0.0,
            "pm2_5_rolling_7d": 0.0,
            "llm_response": None,
        },
        {
            "date_time": batch_start + timedelta(days=2),
            "aqi": 2,
            "pm2_5": 8.5,
            "aqi_rolling_7d": 3.0,
            "pm2_5_rolling_7d": 5.0,
            "llm_response": None,
        },
    ]
    monkeypatch.setattr(
        handler,
        "extract",
        Mock(return_value={"city": "new york", "payload": {"list": []}}),
    )
    monkeypatch.setattr(handler, "load_raw_air_pollution", Mock(return_value=1))
    monkeypatch.setattr(handler, "transform_air_data", Mock(return_value=[current]))
    monkeypatch.setattr(
        handler,
        "fetch_historical_readings",
        Mock(return_value=historical_dataset),
    )
    monkeypatch.setattr(
        handler,
        "prepare_rolling_average_updates",
        Mock(return_value=prepared_updates),
    )
    monkeypatch.setattr(handler, "load_gold_air_data", Mock(return_value=2))

    result = handler.lambda_handler(EVENT, None)

    handler.fetch_historical_readings.assert_called_once()
    handler.prepare_rolling_average_updates.assert_called_once_with(
        full_dataset=historical_dataset,
        current_batch=[current],
        fields=["aqi", "pm2_5"],
        min_readings=144,
    )
    handler.load_gold_air_data.assert_called_once_with(supabase, prepared_updates)
    assert result["counts"]["transform_rolling_records"] == 2
    assert result["counts"]["load_gold_air_records"] == 2


def test_rolling_average_empty_updates_skips_gold_load(
    lambda_dependencies, monkeypatch
):
    _, _, _, _ = lambda_dependencies
    current = {
        "date_time": datetime(2025, 1, 1, tzinfo=timezone.utc),
        "aqi": 2,
        "pm2_5": 8.5,
    }
    monkeypatch.setattr(
        handler,
        "extract",
        Mock(return_value={"city": "new york", "payload": {"list": []}}),
    )
    monkeypatch.setattr(handler, "load_raw_air_pollution", Mock(return_value=1))
    monkeypatch.setattr(handler, "transform_air_data", Mock(return_value=[current]))
    monkeypatch.setattr(
        handler, "fetch_historical_readings", Mock(return_value=[current])
    )
    monkeypatch.setattr(
        handler, "prepare_rolling_average_updates", Mock(return_value=[])
    )
    monkeypatch.setattr(handler, "load_gold_air_data", Mock())

    result = handler.lambda_handler(EVENT, None)

    handler.load_gold_air_data.assert_not_called()
    assert result["counts"]["transform_rolling_records"] == 0
    assert result["counts"]["load_gold_air_records"] == 0


def test_load_cities_ignores_blank_lines_and_comments(tmp_path):
    city_file = tmp_path / "cities.txt"
    city_file.write_text("# comment\n New York \n\nBogota\n", encoding="utf-8")

    assert handler.load_cities(city_file) == ["New York", "Bogota"]


def test_load_cities_uses_pipeline_config_by_default():
    assert handler.CITIES_FILE.is_file()
    assert "New York" in handler.load_cities()


def test_lambda_handler_returns_no_op_when_plan_is_empty(
    lambda_dependencies,
):
    _, _, planner, _ = lambda_dependencies
    planner.create_execution_plan.return_value = []

    result = handler.lambda_handler(EVENT, None)

    assert result["status"] == "NO_OP"
    assert result["counts"]["planning_cities"] == 0
    assert result["counts"]["planning_dates"] == 0
    handler.track_run.return_value.__enter__.return_value.set_result.assert_called_once_with(
        0
    )


def test_planning_failure_is_logged_as_failed(
    lambda_dependencies, caplog
):
    _, _, planner, _ = lambda_dependencies
    planner.create_execution_plan.side_effect = RuntimeError("planner unavailable")

    with pytest.raises(RuntimeError, match="planner unavailable"):
        handler.lambda_handler(EVENT, None)

    tracking_error = handler.track_run.return_value.__exit__.call_args.args[1]
    assert tracking_error.partial_result == 0
    failure = next(
        json.loads(record.message)
        for record in reversed(caplog.records)
        if record.message.startswith("{")
    )
    assert failure["status"] == "FAILED"
    assert failure["failed_stage"] == "planning"


def test_lambda_handler_logs_stage_and_reraises_failure(
    lambda_dependencies, monkeypatch, caplog
):
    monkeypatch.setattr(
        handler, "extract", Mock(side_effect=RuntimeError("upstream failed"))
    )

    with pytest.raises(RuntimeError, match="ETL failed for 1 city"):
        handler.lambda_handler(EVENT, None)

    failure = next(
        json.loads(record.message)
        for record in reversed(caplog.records)
        if record.message.startswith("{")
    )
    assert failure["status"] == "FAILED"
    assert failure["failed_stage"] == "extract_air_pollution (new york @ 2025-01-01)"
    assert failure["counts"]["extract_air_pollution"] == 0


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("mode", "invalid"),
        ("max_dates_per_city", 0),
        ("max_dates_per_city", True),
        ("cities", []),
        ("cities", "New York"),
    ],
)
def test_lambda_handler_rejects_invalid_planner_options(
    lambda_dependencies, field, value
):
    event = {**EVENT, field: value}

    with pytest.raises(ValueError):
        handler.lambda_handler(event, None)


def test_lambda_handler_accepts_eventbridge_detail(
    lambda_dependencies, monkeypatch
):
    monkeypatch.setattr(lambda_dependencies[2], "create_execution_plan", Mock(return_value=[]))

    result = handler.lambda_handler({"detail": EVENT}, None)

    assert result["status"] == "NO_OP"