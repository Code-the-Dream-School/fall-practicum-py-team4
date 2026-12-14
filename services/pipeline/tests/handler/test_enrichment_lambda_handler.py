from unittest.mock import MagicMock
import pytest
from pipeline.orchestration import enrichment_lambda_handler as handler

pytestmark = pytest.mark.unit

@pytest.fixture
def context():
    context = MagicMock()
    context.aws_request_id = 'test-request-id'
    return context


@pytest.fixture
def mocked_configuration(monkeypatch):
    load_configuration = MagicMock()

    monkeypatch.setattr(
        handler,
        'load_configuration',
        load_configuration
    )

    return load_configuration


@pytest.fixture
def mocked_tracking(monkeypatch):
    tracker = MagicMock()
    track_run = MagicMock()

    track_run.return_value.__enter__.return_value = tracker
    track_run.return_value.__exit__.return_value = False

    monkeypatch.setattr(
        handler,
        'track_run',
        track_run
    )

    return track_run, tracker


@pytest.fixture
def supabase_client(monkeypatch):
    client = MagicMock()

    monkeypatch.setattr(
        handler,
        'get_supabase_client',
        MagicMock(return_value=client)
    )

    return client


# Successful Lambda invocation

def test_lambda_handler_success(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking,
    supabase_client
):
    track_run, tracker = mocked_tracking

    expected = {
        'success': 48,
        'llm_model': 'test-gemma',
        'prompt_version': 'v2'
    }

    run_enrichment = MagicMock(return_value=expected)

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    result = handler.lambda_handler(
        {'max_batches': 24},
        context
    )

    assert result == expected

    mocked_configuration.assert_called_once_with((
        'SUPABASE_URL',
        'SUPABASE_KEY',
        'OPENROUTER_API_KEY',
        'OPENROUTER_MODEL',
    ))

    run_enrichment.assert_called_once_with(
        supabase_client,
        max_batches=24
    )

    track_run.assert_called_once_with(
        process_name='City Air Tracker LLM Enrichment',
        run_id='test-request-id'
    )

    tracker.set_result.assert_called_once_with(expected)


# Missing Lambda context

@pytest.mark.parametrize('local_context', [None, object()])
def test_lambda_handler_missing_context(
    monkeypatch,
    mocked_configuration,
    mocked_tracking,
    supabase_client,
    local_context
):
    track_run, tracker = mocked_tracking

    expected = {
        'success': 24,
        'llm_model': 'test-gemma',
        'prompt_version': 'v2'
    }

    run_enrichment = MagicMock(return_value=expected)

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    result = handler.lambda_handler(
        {'max_batches': 1},
        local_context
    )

    assert result == expected

    track_run.assert_called_once_with(
        process_name='City Air Tracker LLM Enrichment',
        run_id=None
    )

    run_enrichment.assert_called_once_with(
        supabase_client,
        max_batches=1
    )

    tracker.set_result.assert_called_once_with(expected)


# Missing Supabase client

def test_lambda_handler_missing_supabase_client(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking
):
    _, tracker = mocked_tracking

    monkeypatch.setattr(
        handler,
        'get_supabase_client',
        MagicMock(return_value=None)
    )

    run_enrichment = MagicMock()

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    with pytest.raises(
        RuntimeError,
        match='Failed to initialize Supabase client'
    ):
        handler.lambda_handler(
            {'max_batches': 24},
            context
        )

    run_enrichment.assert_not_called()
    tracker.set_result.assert_not_called()


# Missing max_batches

@pytest.mark.parametrize(
    'event',
    [{}, None, {'max_batches': None}]
)
def test_lambda_handler_missing_max_batches(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking,
    supabase_client,
    event
):
    _, tracker = mocked_tracking

    expected = {
        'success': 0,
        'llm_model': None,
        'prompt_version': 'v2'
    }

    run_enrichment = MagicMock(return_value=expected)

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    result = handler.lambda_handler(event, context)

    assert result == expected

    run_enrichment.assert_called_once_with(
        supabase_client,
        max_batches=None
    )

    tracker.set_result.assert_called_once_with(expected)


# Invalid max_batches

@pytest.mark.parametrize(
    'max_batches',
    ['abc', '24', '1.5', '', 0, -1, 1.5, True]
)
def test_lambda_handler_invalid_max_batches(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking,
    supabase_client,
    max_batches
):
    _, tracker = mocked_tracking

    monkeypatch.setenv(
        'OPENROUTER_API_KEY',
        'test-openrouter-key'
    )

    monkeypatch.setenv(
        'OPENROUTER_MODEL',
        'test-gemma'
    )

    with pytest.raises(
        ValueError,
        match='max_batches must be a positive integer or None'
    ):
        handler.lambda_handler(
            {'max_batches': max_batches},
            context
        )

    supabase_client.table.assert_not_called()
    tracker.set_result.assert_not_called()


# Configuration failure

def test_lambda_handler_configuration_failure(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking
):
    track_run, tracker = mocked_tracking

    mocked_configuration.side_effect = RuntimeError(
        'SSM unavailable'
    )

    run_enrichment = MagicMock()

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    with pytest.raises(
        RuntimeError,
        match='SSM unavailable'
    ):
        handler.lambda_handler(
            {'max_batches': 24},
            context
        )

    track_run.assert_not_called()
    tracker.set_result.assert_not_called()
    run_enrichment.assert_not_called()


# Enrichment failure

def test_lambda_handler_enrichment_failure(
    monkeypatch,
    mocked_configuration,
    context,
    mocked_tracking,
    supabase_client,
    caplog
):
    _, tracker = mocked_tracking

    error = RuntimeError('Enrichment failed')

    error.partial_result = {
        'success': 24,
        'llm_model': 'test-gemma',
        'prompt_version': 'v2'
    }

    run_enrichment = MagicMock(side_effect=error)

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    with pytest.raises(RuntimeError) as exc_info:
        handler.lambda_handler(
            {'max_batches': 24},
            context
        )

    assert exc_info.value is error

    assert exc_info.value.partial_result == {
        'success': 24,
        'llm_model': 'test-gemma',
        'prompt_version': 'v2'
    }

    run_enrichment.assert_called_once_with(
        supabase_client,
        max_batches=24
    )

    tracker.set_result.assert_not_called()

    assert 'Enrichment Lambda failed' in caplog.text
