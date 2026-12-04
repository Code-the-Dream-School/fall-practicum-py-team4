import os
from collections.abc import Iterable
from typing import Any

import boto3


def _read_ssm_parameter(
    ssm_client: Any,
    environment_variable: str
) -> str:
    parameter_name = os.getenv(environment_variable)

    if not parameter_name:
        raise ValueError(
            f'{environment_variable} is not configured'
        )

    response = ssm_client.get_parameter(
        Name=parameter_name,
        WithDecryption=True
    )

    value = response.get('Parameter', {}).get('Value')

    if not value:
        raise ValueError(
            f'SSM parameter {parameter_name} is empty'
        )

    return value


def load_configuration(parameter_names: Iterable[str]) -> None:
    ssm_client = boto3.client('ssm')

    for name in parameter_names:
        os.environ[name] = _read_ssm_parameter(
            ssm_client,
            f'{name}_SSM_PARAMETER'
        )