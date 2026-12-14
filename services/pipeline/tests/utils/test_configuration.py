import os
from unittest.mock import MagicMock, call
import pytest
from pipeline.utils import configuration

pytestmark = pytest.mark.unit


PARAMETER_NAMES = (
    'SUPABASE_URL',
    'SUPABASE_KEY',
    'OPENROUTER_API_KEY',
    'OPENROUTER_MODEL',
)


@pytest.fixture
def configured_env(monkeypatch):
    for name in PARAMETER_NAMES:
        monkeypatch.setenv(
            f'{name}_SSM_PARAMETER',
            name
        )

        # Ensure runtime variables are restored after testing.
        monkeypatch.setenv(name, '')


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

    monkeypatch.setattr(
        configuration.boto3,
        'client',
        MagicMock(return_value=client)
    )

    return client


# SSM parameter retrieval

def test_read_ssm_parameter(configured_env, ssm_client):
    result = configuration._read_ssm_parameter(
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
        configuration._read_ssm_parameter(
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
        configuration._read_ssm_parameter(
            client,
            'SUPABASE_URL_SSM_PARAMETER'
        )


# Configuration loading

def test_load_configuration(configured_env, ssm_client):
    configuration.load_configuration(PARAMETER_NAMES)

    assert os.environ['SUPABASE_URL'] == (
        'https://example.supabase.co'
    )

    assert os.environ['SUPABASE_KEY'] == 'test-supabase-key'

    assert os.environ['OPENROUTER_API_KEY'] == (
        'test-openrouter-key'
    )

    assert os.environ['OPENROUTER_MODEL'] == 'test-gemma'

    configuration.boto3.client.assert_called_once_with('ssm')

    assert ssm_client.get_parameter.call_args_list == [
        call(Name='SUPABASE_URL', WithDecryption=True),
        call(Name='SUPABASE_KEY', WithDecryption=True),
        call(Name='OPENROUTER_API_KEY', WithDecryption=True),
        call(Name='OPENROUTER_MODEL', WithDecryption=True),
    ]


# Load only the parameters required by a Lambda

def test_load_configuration_subset(
    configured_env,
    ssm_client
):
    configuration.load_configuration((
        'SUPABASE_URL',
        'SUPABASE_KEY',
    ))

    assert os.environ['SUPABASE_URL'] == (
        'https://example.supabase.co'
    )

    assert os.environ['SUPABASE_KEY'] == 'test-supabase-key'

    assert os.environ['OPENROUTER_API_KEY'] == ''
    assert os.environ['OPENROUTER_MODEL'] == ''

    assert ssm_client.get_parameter.call_args_list == [
        call(Name='SUPABASE_URL', WithDecryption=True),
        call(Name='SUPABASE_KEY', WithDecryption=True),
    ]


# SSM failure

def test_load_configuration_ssm_failure(
    configured_env,
    ssm_client
):
    ssm_client.get_parameter.side_effect = RuntimeError(
        'SSM unavailable'
    )

    with pytest.raises(
        RuntimeError,
        match='SSM unavailable'
    ):
        configuration.load_configuration(PARAMETER_NAMES)
