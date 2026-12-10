import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from pipeline.transform.rolling_average import (
    add_rolling_average,
    fetch_historical_readings,
    prepare_rolling_average_updates,
)


@pytest.mark.unit
def test_rolling_average_warm_up_and_calculation():
    """Verifies the warm-up period behavior"""
    base_time = datetime(2026, 10, 1, 12, 0, tzinfo=timezone.utc)
    
    readings = []
    for i in range(8):
        readings.append({
            "date_time": base_time + timedelta(days=i),
            "aqi": 10.0 if i < 7 else 20.0
        })

    enriched = add_rolling_average(readings, field="aqi")

    # Indices 0 through 6 (first 7 readings spanning 6 days) should be 0 during warm-up
    for i in range(7):
        assert enriched[i]["aqi_rolling_7d"] == 0, f"Row {i} should be 0 during warm-up"

    # Index 7 (reaching a full 7-day time span) should calculate the average
    assert enriched[7]["aqi_rolling_7d"] > 0


@pytest.mark.unit
def test_rolling_average_math_accuracy():
    """Verifies mathematical precision"""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    
    readings = [
        {"date_time": base_time + timedelta(days=i), "aqi": 10.0} 
        for i in range(8)
    ]

    enriched = add_rolling_average(readings, field="aqi")
    assert enriched[7]["aqi_rolling_7d"] == 10.0


@pytest.mark.unit
def test_rolling_average_handles_unsorted_input():
    """Verifies sorting and ordering"""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    
    readings = [
        {"date_time": base_time + timedelta(days=2), "aqi": 15.0},
        {"date_time": base_time + timedelta(days=0), "aqi": 5.0},
        {"date_time": base_time + timedelta(days=1), "aqi": 10.0},
    ]

    enriched = add_rolling_average(readings, field="aqi")
    assert enriched[0]["date_time"] == base_time + timedelta(days=0)


@pytest.mark.unit
def test_rolling_average_raises_on_duplicates():
    """Verifies error handling and data integrity"""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    readings = [
        {"date_time": base_time, "aqi": 10.0},
        {"date_time": base_time, "aqi": 20.0},
    ]

    with pytest.raises(ValueError, match="Duplicate reading time"):
        add_rolling_average(readings, field="aqi")


@pytest.mark.unit
def test_fetch_historical_readings_success():
    """Verifies successful query construction, timestamp parsing, and combination."""
    base_time = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)
    
    # Mock Supabase client response
    mock_supabase = MagicMock()
    mock_response = MagicMock()
    mock_response.data = [
        {"date_time": "2026-11-08T12:00:00+00:00", "city_id": 1, "aqi": 12.0}
    ]
    mock_supabase.table.return_value.select.return_value.eq.return_value.gte.return_value.lte.return_value.order.return_value.execute.return_value = mock_response

    current_readings = [
        {"date_time": base_time, "city_id": 1, "aqi": 15.0}
    ]

    result = fetch_historical_readings(
        supabase_client=mock_supabase,
        city_id=1,
        current_readings=current_readings,
        city_name="Charlotte",
        table_name="gold_air_data"
    )

    # Verify history was parsed into datetime and prepended
    assert len(result) == 2
    assert isinstance(result[0]["date_time"], datetime)
    assert result[0]["aqi"] == 12.0
    assert result[1]["aqi"] == 15.0


@pytest.mark.unit
def test_fetch_historical_readings_empty_input():
    """Verifies empty current readings returns early without querying Supabase."""
    mock_supabase = MagicMock()
    result = fetch_historical_readings(
        supabase_client=mock_supabase,
        city_id=1,
        current_readings=[],
        city_name="Charlotte"
    )
    assert result == []
    mock_supabase.table.assert_not_called()


@pytest.mark.unit
def test_fetch_historical_readings_raises_runtime_error():
    """Verifies Supabase exceptions are caught and wrapped in a RuntimeError."""
    base_time = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)
    mock_supabase = MagicMock()
    
    # Simulate a database crash / exception
    mock_supabase.table.return_value.select.return_value.eq.return_value.gte.return_value.lte.return_value.order.return_value.execute.side_effect = Exception("DB Connection timeout")

    current_readings = [{"date_time": base_time, "city_id": 1, "aqi": 15.0}]

    with pytest.raises(RuntimeError, match="Failed to fetch historical readings for Charlotte"):
        fetch_historical_readings(
            supabase_client=mock_supabase,
            city_id=1,
            current_readings=current_readings,
            city_name="Charlotte"
        )

@pytest.mark.unit
def test_fetch_historical_readings_dedupes_and_strips_extra_columns():
    """Verifies bidirectional window, DB column stripping (PGRST102), and timestamp deduplication."""
    base_time = datetime(2026, 11, 9, 12, 0, tzinfo=timezone.utc)
    future_time = base_time + timedelta(days=2)

    mock_supabase = MagicMock()
    mock_response = MagicMock()
    mock_response.data = [
        # Duplicate of current_readings (should be dropped)
        {"id": 1, "date_time": base_time.isoformat(), "city_id": 1, "aqi": 99.0, "llm_summary": "old"},
        # Existing future row with extra DB columns (should be kept, extra keys stripped)
        {"id": 2, "date_time": future_time.isoformat(), "city_id": 1, "aqi": 18.0, "llm_summary": "keep"},
    ]
    mock_supabase.table.return_value.select.return_value.eq.return_value.gte.return_value.lte.return_value.order.return_value.execute.return_value = mock_response

    current_readings = [{"date_time": base_time, "city_id": 1, "aqi": 15.0}]

    result = fetch_historical_readings(
        supabase_client=mock_supabase,
        city_id=1,
        current_readings=current_readings,
        city_name="Charlotte",
    )

    assert len(result) == 2
    assert set(result[0].keys()) == {"date_time", "city_id", "aqi", "_prev_rolling"}
    assert result[0]["date_time"] == future_time
    assert result[1]["aqi"] == 15.0


@pytest.mark.unit
def test_rolling_average_hourly_168h_boundary():
    """Verifies 7 full days of hourly data (6d 23h span) produces a valid average on hour 168."""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    readings = [
        {"date_time": base_time + timedelta(hours=i), "aqi": 10.0}
        for i in range(168)
    ]

    enriched = add_rolling_average(readings, field="aqi", min_readings=144)

    assert enriched[166]["aqi_rolling_7d"] == 0
    assert enriched[167]["aqi_rolling_7d"] == 10.0


@pytest.mark.unit
def test_rolling_average_blocks_sparse_gap_with_min_readings():
    """Verifies out-of-order chunks with a mid-window gap stay 0 until min_readings is met."""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    readings = [
        {"date_time": base_time, "aqi": 10.0},
        {"date_time": base_time + timedelta(days=7), "aqi": 20.0},
    ]

    enriched = add_rolling_average(readings, field="aqi", min_readings=144)
    assert enriched[-1]["aqi_rolling_7d"] == 0

@pytest.mark.unit
def test_prepare_rolling_average_updates_empty_batch():
    """Returns an empty list when current_batch is empty."""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)
    full_dataset = [{"date_time": base_time, "aqi": 10.0}]

    result = prepare_rolling_average_updates(
        full_dataset=full_dataset,
        current_batch=[],
        fields=["aqi"],
        min_readings=1,
    )
    assert result == []


@pytest.mark.unit
def test_prepare_rolling_average_updates_filters_history_and_unchanged_future():
    """Discards pre-batch history, keeps current batch, and keeps only changed downstream rows."""
    base_time = datetime(2026, 10, 1, 0, 0, tzinfo=timezone.utc)

    # 7 days of historical data before the current batch
    history = [
        {
            "date_time": base_time + timedelta(days=i),
            "aqi": 10.0,
            "pm2_5": 5.0,
            "_prev_rolling": {"aqi_rolling_7d": 0, "pm2_5_rolling_7d": 0},
        }
        for i in range(7)
    ]

    # Current batch at day 7
    current_batch = [
        {"date_time": base_time + timedelta(days=7), "aqi": 20.0, "pm2_5": 15.0}
    ]

    # Downstream row at day 8 whose rolling average changed (prev was 10.0, new will be > 10.0)
    future_changed = {
        "date_time": base_time + timedelta(days=8),
        "aqi": 20.0,
        "pm2_5": 15.0,
        "_prev_rolling": {"aqi_rolling_7d": 10.0, "pm2_5_rolling_7d": 5.0},
    }

    # Downstream row at day 9 whose rolling average matches _prev_rolling (should be skipped)
    # Window for day 9 covers days 3..9 -> [10, 10, 10, 10, 20, 20, 20] -> avg = 100/7 = 14.29
    # pm2_5 covers [5, 5, 5, 5, 15, 15, 15] -> avg = 65/7 = 9.29
    future_unchanged = {
        "date_time": base_time + timedelta(days=9),
        "aqi": 20.0,
        "pm2_5": 15.0,
        "_prev_rolling": {"aqi_rolling_7d": 14.29, "pm2_5_rolling_7d": 9.29},
    }

    full_dataset = history + current_batch + [future_changed, future_unchanged]

    updates = prepare_rolling_average_updates(
        full_dataset=full_dataset,
        current_batch=current_batch,
        fields=["aqi", "pm2_5"],
        min_readings=1,
    )

    assert len(updates) == 2
    assert [u["date_time"] for u in updates] == [
        base_time + timedelta(days=7),
        base_time + timedelta(days=8),
    ]

    for row in updates:
        assert "_prev_rolling" not in row
        assert row["llm_response"] is None
        assert "aqi_rolling_7d" in row
        assert "pm2_5_rolling_7d" in row

    # Verify original input dicts were not mutated
    assert "_prev_rolling" in future_changed