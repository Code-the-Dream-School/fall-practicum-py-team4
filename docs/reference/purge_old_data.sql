-- Deletes air-pollution observations older than 67 days.
-- gold_air_data.date_time is timestamptz; raw_air_pollution.target_date is date.
CREATE OR REPLACE FUNCTION public.purge_air_pollution_data_older_than_67_days()
RETURNS TABLE (
    gold_rows_deleted bigint,
    raw_rows_deleted bigint
)
LANGUAGE plpgsql
AS $function$
DECLARE
    cutoff_timestamp timestamptz := now() - interval '67 days';
    cutoff_date date := (now() AT TIME ZONE 'UTC')::date - 67;
    deleted_gold_rows bigint;
    deleted_raw_rows bigint;
BEGIN
    DELETE FROM public.gold_air_data
    WHERE date_time < cutoff_timestamp;
    GET DIAGNOSTICS deleted_gold_rows = ROW_COUNT;

    DELETE FROM public.raw_air_pollution
    WHERE target_date < cutoff_date;
    GET DIAGNOSTICS deleted_raw_rows = ROW_COUNT;

    RETURN QUERY SELECT deleted_gold_rows, deleted_raw_rows;
END;
$function$;

-- Enable the pg_cron extension in Supabase before running this schedule block.
-- Re-running the block replaces the existing job with the same name.
DO $schedule$
DECLARE
    existing_job_id bigint;
BEGIN
    SELECT jobid
    INTO existing_job_id
    FROM cron.job
    WHERE jobname = 'purge-air-pollution-67-day-retention';

    IF existing_job_id IS NOT NULL THEN
        PERFORM cron.unschedule(existing_job_id);
    END IF;

    PERFORM cron.schedule(
        'purge-air-pollution-67-day-retention',
        '0 0 * * *',
        'SELECT * FROM public.purge_air_pollution_data_older_than_67_days();'
    );
END;
$schedule$;
