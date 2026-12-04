import logging
from typing import Any

from pipeline.llm_enrich.enrich import run_enrichment
from pipeline.utils.configuration import load_configuration
from pipeline.utils.track_runs_lambda import (
    get_supabase_client,
    track_run,
)

logger = logging.getLogger(__name__)


def lambda_handler(
    event: dict[str, Any],
    context: Any
) -> dict[str, Any]:

    try:
        load_configuration((
            'SUPABASE_URL',
            'SUPABASE_KEY',
            'OPENROUTER_API_KEY',
            'OPENROUTER_MODEL',
        ))

        with track_run(
            process_name='City Air Tracker LLM Enrichment',
            run_id=getattr(context, 'aws_request_id', None)
        ) as tracker:

            max_batches = (event or {}).get('max_batches')

            client = get_supabase_client()

            if client is None:
                raise RuntimeError(
                    'Failed to initialize Supabase client'
                )

            result = run_enrichment(
                client,
                max_batches=max_batches
            )

            tracker.set_result(result)

            return result

    except Exception:
        logger.exception('Enrichment Lambda failed')
        raise