import json
import logging
import os
import re
from pathlib import Path
import time

from .openrouter_client import generate_summary

PROMPT = (
    Path(__file__).resolve().parent
    / 'air_quality_summary.txt'
).read_text(encoding='utf-8')

PROMPT_VERSION = 'v2'
BATCH_SIZE = 24
QUERY_SIZE = 1000

FIELDS = (
    'aqi',
    'sentiment_label',
    'co',
    'pm2_5',
    'aqi_rolling_7d',
    'pm2_5_rolling_7d',
)


class EnrichmentBatchError(Exception):
    """LLM batch failed validation."""


class EnrichmentDatabaseError(Exception):
    """Database operation failed."""


class EnrichmentConfigurationError(Exception):
    """Required enrichment configuration is missing."""


def valid_summary(summary):
    if not isinstance(summary, str):
        return False

    if not 1 <= len(summary.strip()) <= 500:
        return False

    text = re.sub(r'(?<=\d)\.(?=\d)', '', summary)
    sentences = re.findall(r'[.!?]+', text)

    return 1 <= len(sentences) <= 3


def parse_response(response):
    if isinstance(response, str):
        cleaned = response.strip()

        if cleaned.startswith('```'):
            cleaned = re.sub(
                r'^```(?:json)?\s*',
                '',
                cleaned,
                flags=re.IGNORECASE
            )
            cleaned = re.sub(r'\s*```$', '', cleaned)

        response = json.loads(cleaned)

    if not isinstance(response, dict):
        raise ValueError('Expected JSON object')

    return response


def enrich_batch(batch):
    if not batch or len(batch) > BATCH_SIZE:
        raise ValueError('Invalid batch size')

    records = [
        {
            'position': position,
            **{
                key: row[key]
                for key in FIELDS
                if row.get(key) is not None
            }
        }
        for position, row in enumerate(batch)
    ]

    prompt = (
        f'{PROMPT}\n\nMeasurements:\n'
        f'{json.dumps({"records": records})}'
    )

    expected_positions = set(range(len(batch)))

    try:
        response, llm_model = generate_summary(prompt)
        response_data = parse_response(response)

        items = response_data.get('results')

        if not isinstance(items, list):
            raise ValueError('Missing results array')

        if len(items) != len(batch):
            raise ValueError(
                f'Expected {len(batch)} results, '
                f'received {len(items)}'
            )

        summaries = {}

        for item in items:
            if not isinstance(item, dict):
                raise ValueError('Invalid result object')

            position = item.get('position')
            summary = item.get('llm_response')

            if (
                type(position) is not int
                or position not in expected_positions
            ):
                raise ValueError(
                    f'Unexpected position: {position}'
                )

            if position in summaries:
                raise ValueError(
                    f'Duplicate position: {position}'
                )

            if not valid_summary(summary):
                raise ValueError(
                    f'Invalid summary at position {position}'
                )

            summaries[position] = summary.strip()

        if set(summaries) != expected_positions:
            raise ValueError('Missing expected positions')

        responses = [
            {
                'id': row['id'],
                'llm_response': summaries[position]
            }
            for position, row in enumerate(batch)
        ]

        return responses, llm_model

    except (ValueError, KeyError) as exc:
        logging.exception('LLM batch validation failed')
        raise EnrichmentBatchError(
            f'LLM batch validation failed: {exc}'
        ) from exc


def update_batch(supabase, responses):
    if not responses:
        raise ValueError('Empty batch')

    if len(responses) > BATCH_SIZE:
        raise ValueError('Maximum 24 records per batch')

    ids = [row['id'] for row in responses]

    if len(ids) != len(set(ids)):
        raise ValueError('Duplicate row IDs')

    if any(
        not valid_summary(row.get('llm_response'))
        for row in responses
    ):
        raise ValueError('Invalid summary in batch')

    try:
        supabase.rpc(
            'save_enrichment_batch',
            {'p_responses': responses}
        ).execute()

    except Exception as exc:
        logging.exception('Failed to save enrichment batch')
        raise EnrichmentDatabaseError(
            f'Failed to save enrichment batch: {exc}'
        ) from exc


def fetch_records(supabase, last_id, query_limit=QUERY_SIZE):
    try:
        query = (
            supabase.table('gold_air_data')
            .select(
                'id,aqi,sentiment_label,co,pm2_5,'
                'aqi_rolling_7d,pm2_5_rolling_7d'
            )
            .or_('llm_response.is.null,llm_response.eq.')
            .order('id')
            .limit(query_limit)
        )

        if last_id is not None:
            query = query.gt('id', last_id)

        response = query.execute()

        if response.data is None:
            raise ValueError('Supabase returned no data payload')

        return response.data

    except Exception as exc:
        logging.exception('Failed to fetch enrichment records')
        raise EnrichmentDatabaseError(
            f'Failed to fetch enrichment records: {exc}'
        ) from exc


def run_enrichment(supabase, max_batches=None):
    success = 0
    last_id = None
    batches_processed = 0
    models_used = set()

    try:
        if not os.environ.get('OPENROUTER_MODEL'):
            raise EnrichmentConfigurationError(
                'OPENROUTER_MODEL is not configured'
            )

        if not os.environ.get('OPENROUTER_API_KEY'):
            raise EnrichmentConfigurationError(
                'OPENROUTER_API_KEY is not configured'
            )

        if max_batches is not None and (
            type(max_batches) is not int or max_batches < 1
        ):
            raise ValueError(
                'max_batches must be a positive integer or None'
            )

        while max_batches is None or batches_processed < max_batches:

            # Limit the query to the remaining batch allowance.
            query_limit = QUERY_SIZE

            if max_batches is not None:
                remaining_batches = max_batches - batches_processed

                query_limit = min(
                    QUERY_SIZE,
                    remaining_batches * BATCH_SIZE
                )

            rows = fetch_records(supabase, last_id, query_limit)

            if not rows:
                break

            last_id = rows[-1]['id']

            total_batches = (len(rows) + BATCH_SIZE - 1) // BATCH_SIZE

            if max_batches is not None:
                total_batches = min(
                    total_batches,
                    max_batches - batches_processed
                )

            for batch_idx, start in enumerate(
                range(0, len(rows), BATCH_SIZE),
                start=1
            ):
                if (
                    max_batches is not None
                    and batches_processed >= max_batches
                ):
                    break

                batch = rows[start:start + BATCH_SIZE]

                print(
                    f"Batch {batch_idx}/{total_batches}: "
                    f"calling OpenRouter ({len(batch)} rows)..."
                )

                t0 = time.monotonic()
                responses, llm_model = enrich_batch(batch)

                print(
                    f"Batch {batch_idx}/{total_batches}: "
                    f"OpenRouter responded in "
                    f"{time.monotonic() - t0:.1f}s. "
                    f"Saving to Supabase..."
                )

                t1 = time.monotonic()
                update_batch(supabase, responses)

                success += len(responses)
                batches_processed += 1
                models_used.add(llm_model)

                print(
                    f"Batch {batch_idx}/{total_batches}: "
                    f"saved in {time.monotonic() - t1:.1f}s "
                    f"(total saved: {success})."
                )

    except Exception as e:
        logging.exception(
            'Enrichment failed after %s successfully saved records',
            success
        )

        e.partial_result = {
            'success': success,
            'llm_model': ', '.join(sorted(models_used)) or None,
            'prompt_version': PROMPT_VERSION
        }

        raise

    return {
        'success': success,
        'llm_model': ', '.join(sorted(models_used)) or None,
        'prompt_version': PROMPT_VERSION
    }
