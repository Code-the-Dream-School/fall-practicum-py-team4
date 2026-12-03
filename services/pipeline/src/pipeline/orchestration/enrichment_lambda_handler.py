import logging
import os
from typing import Any

import boto3

from pipeline.llm_enrich.enrich import run_enrichment
from pipeline.utils.track_runs_lambda import (
    get_supabase_client,
    track,
    track_run,
)

logger = logging.getLogger(__name__)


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


def _load_configuration():
    ssm_client = boto3.client('ssm')

    for name in (
        'SUPABASE_URL',
        'SUPABASE_KEY',
        'OPENROUTER_API_KEY',
        'OPENROUTER_MODEL',
    ):
        os.environ[name] = _read_ssm_parameter(
            ssm_client,
            f'{name}_SSM_PARAMETER'
        )


@track(name='LLM Enrichment')
def _execute_enrichment(client, max_batches):
    return run_enrichment(
        client,
        max_batches=max_batches
    )


def lambda_handler(
    event: dict[str, Any],
    context: Any
) -> dict[str, Any]:

    try:
        _load_configuration()

        with track_run(
            process_name='City Air Tracker LLM Enrichment',
            run_id=context.aws_request_id
        ) as tracker:

            max_batches = int(
                os.environ['ENRICHMENT_MAX_BATCHES']
            )

            client = get_supabase_client()

            if client is None:
                raise RuntimeError(
                    'Failed to initialize Supabase client'
                )

            result = _execute_enrichment(
                client,
                max_batches
            )

            tracker.set_result(result)

            return result

    except Exception:
        logger.exception('Enrichment Lambda failed')
        raise
