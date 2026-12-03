
import os
from unittest.mock import MagicMock, call

import pytest

from pipeline.orchestration import enrichment_lambda_handler as handler


@pytest.fixture
def configured_env(monkeypatch):
    monkeypatch.setenv(
        'SUPABASE_URL_SSM_PARAMETER', 'SUPABASE_URL'
    )
    monkeypatch.setenv(
        'SUPABASE_KEY_SSM_PARAMETER', 'SUPABASE_KEY'
    )
    monkeypatch.setenv(
        'OPENROUTER_API_KEY_SSM_PARAMETER', 'OPENROUTER_API_KEY'
    )
    monkeypatch.setenv(
        'OPENROUTER_MODEL_SSM_PARAMETER', 'OPENROUTER_MODEL'
    )
    monkeypatch.setenv('ENRICHMENT_MAX_BATCHES', '24')

    # Restore runtime environment variables after each test.
    for name in (
        'SUPABASE_URL',
        'SUPABASE_KEY',
        'OPENROUTER_API_KEY',
        'OPENROUTER_MODEL',
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def context():
    context = MagicMock()
    context.aws_request_id = 'test-request-id'
    return context


@pytest.fixture
def ssm_client(monkeypatch):
    client = MagicMock()

    secrets = {
        'SUPABASE_URL': 'https://example.supabase.co',
        'SUPABASE_KEY': 'test-supabase-key',
        'OPENROUTER_API_KEY': 'test-openrouter-key',
        'OPENROUTER_MODEL': 'test-gemma',
    }

    def get_parameter(Name, WithDecryption):
        return {
            'Parameter': {
                'Value': secrets[Name]
            }
        }

    client.get_parameter.side_effect = get_parameter

    boto_client = MagicMock(return_value=client)

    monkeypatch.setattr(
        handler.boto3, 'client', boto_client
    )

    return client


@pytest.fixture
def mocked_tracking(monkeypatch):
    tracker = MagicMock()
    track_run = MagicMock()

    track_run.return_value.__enter__.return_value = tracker
    track_run.return_value.__exit__.return_value = False

    monkeypatch.setattr(
        handler, 'track_run', track_run
    )

    # Bypass the STEP tracking decorator so handler tests
    # do not make actual Supabase audit requests.
    monkeypatch.setattr(
        handler,
        '_execute_enrichment',
        handler._execute_enrichment.__wrapped__
    )

    return track_run, tracker


# SSM parameter retrieval

def test_read_ssm_parameter(configured_env, ssm_client):
    result = handler._read_ssm_parameter(
        ssm_client,
        'SUPABASE_URL_SSM_PARAMETER'
    )

    assert result == 'https://example.supabase.co'

    ssm_client.get_parameter.assert_called_once_with(
        Name='SUPABASE_URL',
        WithDecryption=True
    )


def test_read_ssm_parameter_missing_env(monkeypatch):
    monkeypatch.delenv(
        'SUPABASE_URL_SSM_PARAMETER',
        raising=False
    )

    client = MagicMock()

    with pytest.raises(
        ValueError,
        match='SUPABASE_URL_SSM_PARAMETER is not configured'
    ):
        handler._read_ssm_parameter(
            client,
            'SUPABASE_URL_SSM_PARAMETER'
        )

    client.get_parameter.assert_not_called()


def test_read_ssm_parameter_empty(configured_env):
    client = MagicMock()

    client.get_parameter.return_value = {
        'Parameter': {'Value': ''}
    }

    with pytest.raises(
        ValueError,
        match='SSM parameter SUPABASE_URL is empty'
    ):
        handler._read_ssm_parameter(
            client,
            'SUPABASE_URL_SSM_PARAMETER'
        )


# Configuration loading

def test_load_configuration(configured_env, ssm_client):
    handler._load_configuration()

    assert os.environ['SUPABASE_URL'] == (
        'https://example.supabase.co'
    )

    assert os.environ['SUPABASE_KEY'] == 'test-supabase-key'

    assert os.environ['OPENROUTER_API_KEY'] == (
        'test-openrouter-key'
    )

    assert os.environ['OPENROUTER_MODEL'] == 'test-gemma'

    handler.boto3.client.assert_called_once_with('ssm')

    assert ssm_client.get_parameter.call_args_list == [
        call(Name='SUPABASE_URL', WithDecryption=True),
        call(Name='SUPABASE_KEY', WithDecryption=True),
        call(Name='OPENROUTER_API_KEY', WithDecryption=True),
        call(Name='OPENROUTER_MODEL', WithDecryption=True),
    ]


# Successful Lambda invocation

def test_lambda_handler_success(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking
):
    track_run, tracker = mocked_tracking

    client = MagicMock()

    monkeypatch.setattr(
        handler,
        'get_supabase_client',
        MagicMock(return_value=client)
    )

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

    result = handler.lambda_handler({}, context)

    assert result == expected

    run_enrichment.assert_called_once_with(
        client,
        max_batches=24
    )

    track_run.assert_called_once_with(
        process_name='City Air Tracker LLM Enrichment',
        run_id='test-request-id'
    )

    tracker.set_result.assert_called_once_with(expected)


# Missing Supabase client

def test_lambda_handler_missing_supabase_client(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking
):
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
        handler.lambda_handler({}, context)

    run_enrichment.assert_not_called()


# Missing max_batches configuration

def test_lambda_handler_missing_max_batches(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking
):
    monkeypatch.delenv(
        'ENRICHMENT_MAX_BATCHES',
        raising=False
    )

    run_enrichment = MagicMock()

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    with pytest.raises(
        KeyError,
        match='ENRICHMENT_MAX_BATCHES'
    ):
        handler.lambda_handler({}, context)

    run_enrichment.assert_not_called()


# Invalid max_batches configuration

@pytest.mark.parametrize(
    'max_batches',
    ['abc', '1.5', '']
)
def test_lambda_handler_invalid_max_batches(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking,
    max_batches
):
    monkeypatch.setenv(
        'ENRICHMENT_MAX_BATCHES',
        max_batches
    )

    run_enrichment = MagicMock()

    monkeypatch.setattr(
        handler,
        'run_enrichment',
        run_enrichment
    )

    with pytest.raises(ValueError):
        handler.lambda_handler({}, context)

    run_enrichment.assert_not_called()


# SSM failure

def test_lambda_handler_ssm_failure(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking
):
    track_run, tracker = mocked_tracking

    ssm_client.get_parameter.side_effect = RuntimeError(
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
        handler.lambda_handler({}, context)

    track_run.assert_not_called()
    tracker.set_result.assert_not_called()
    run_enrichment.assert_not_called()


# Enrichment failure

def test_lambda_handler_enrichment_failure(
    monkeypatch,
    configured_env,
    ssm_client,
    context,
    mocked_tracking,
    caplog
):
    _, tracker = mocked_tracking

    client = MagicMock()

    monkeypatch.setattr(
        handler,
        'get_supabase_client',
        MagicMock(return_value=client)
    )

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
        handler.lambda_handler({}, context)

    assert exc_info.value is error

    assert exc_info.value.partial_result == {
        'success': 24,
        'llm_model': 'test-gemma',
        'prompt_version': 'v2'
    }

    run_enrichment.assert_called_once_with(
        client,
        max_batches=24
    )

    tracker.set_result.assert_not_called()

    assert 'Enrichment Lambda failed' in caplog.text
