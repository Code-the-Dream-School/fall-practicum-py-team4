# Supabase data retention

Use [purge_old_data.sql](./purge_old_data.sql) in the Supabase SQL Editor to create a database-side 67-day retention function and schedule it to run daily at midnight UTC.

The function deletes:

- `gold_air_data` rows whose `date_time` is more than 67 days old.
- `raw_air_pollution` rows whose `target_date` is more than 67 calendar days old. Because this column is a date rather than a timestamp, the cutoff is conservative by up to one day.

It does not delete city records or pipeline run history. The function returns the number of deleted rows from each air-pollution table. The scheduled job runs as the database role that installs it.

## Setup

1. In Supabase Dashboard, enable the `pg_cron` database extension.
2. Before installing the schedule, review the candidate row counts:

   ```sql
   SELECT count(*) AS gold_rows_to_purge
   FROM public.gold_air_data
   WHERE date_time < now() - interval '67 days';

   SELECT count(*) AS raw_rows_to_purge
   FROM public.raw_air_pollution
   WHERE target_date < (now() AT TIME ZONE 'UTC')::date - 67;
   ```

3. Run the full [purge_old_data.sql](./purge_old_data.sql) script in the SQL Editor. Its schedule block replaces an existing job with the same name, avoiding duplicate schedules.
4. Confirm the job is installed:

   ```sql
   SELECT jobid, jobname, schedule, command
   FROM cron.job
   WHERE jobname = 'purge-air-pollution-67-day-retention';
   ```

To run the purge immediately, call `SELECT * FROM public.purge_air_pollution_data_older_than_67_days();`. This permanently deletes matching records; review the counts first. Do not schedule the old Python purge script alongside this database job.
