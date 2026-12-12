<<<<<<< HEAD
CREATE TABLE public.gold_air_data (
    id bigint DEFAULT nextval('gold_table_id_seq'::regclass) NOT NULL,
    co double precision,
    pm2_5 double precision,
    no2 double precision,
    retrieve_date date,
    aqi integer,
    sentiment_label text,
    city_id bigint,
    date_time timestamp with time zone,
    aqi_rolling_7d double precision,
    pm2_5_rolling_7d double precision,
    llm_response text
);

CREATE TABLE public.gold_cities (
    id bigint DEFAULT nextval('gold_cities_id_seq'::regclass) NOT NULL,
    city text,
    state text,
    lat double precision,
    lon double precision,
    population bigint,
    elevation double precision,
    country text
);

CREATE TABLE public.pipeline_runs (
    id text DEFAULT ''::text NOT NULL,
    status text NOT NULL,
    records_added integer DEFAULT 0,
    runs_time double precision,
    created_at timestamp with time zone DEFAULT now(),
    message text DEFAULT ''::text,
    process text DEFAULT ''::text,
    llm_model text,
    prompt_version text,
    run_type text
);

CREATE TABLE public.raw_air_pollution (
    id bigint DEFAULT nextval('raw_table_id_seq'::regclass) NOT NULL,
    payload jsonb,
    city text,
    extracted_at date DEFAULT now(),
    target_date date,
    request_params jsonb
);

CREATE TABLE public.raw_cities (
    id bigint DEFAULT nextval('raw_cities_id_seq'::regclass) NOT NULL,
    city text,
    payload jsonb,
    extracted_at date DEFAULT now()
);

CREATE OR REPLACE FUNCTION public.aqi_to_sentiment(aqi integer)
 RETURNS text
 LANGUAGE plpgsql
AS $function$
=======
--
-- PostgreSQL database dump
--

\restrict 1KGuKSYI1QK2ONedzQVtIrczngBO5HPC3vfZs6AckuOmV6NoTWhfF9eMDgNNMfT

-- Dumped from database version 17.11
-- Dumped by pg_dump version 17.11

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

--
-- Name: public; Type: SCHEMA; Schema: -; Owner: -
--

CREATE SCHEMA public;


--
-- Name: SCHEMA public; Type: COMMENT; Schema: -; Owner: -
--

COMMENT ON SCHEMA public IS 'standard public schema';


--
-- Name: aqi_to_sentiment(integer); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.aqi_to_sentiment(aqi integer) RETURNS text
    LANGUAGE plpgsql
    AS $$
>>>>>>> 96e27410bb0438ce7cd0d2683679dd9ac6a22426
BEGIN
    RETURN CASE aqi
        WHEN 1 THEN 'Good'
        WHEN 2 THEN 'Fair'
        WHEN 3 THEN 'Moderate'
        WHEN 4 THEN 'Poor'
        WHEN 5 THEN 'Very Poor'
        ELSE NULL
    END;
END;
<<<<<<< HEAD
$function$
;

CREATE OR REPLACE FUNCTION public.purge_air_pollution_data_older_than_67_days()
 RETURNS TABLE(gold_rows_deleted bigint, raw_rows_deleted bigint)
 LANGUAGE plpgsql
AS $function$DECLARE
    cutoff_date date := (now() AT TIME ZONE 'UTC')::date - 67;cutoff_timestamp timestamptz := cutoff_date::timestamp AT TIME ZONE 'UTC';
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
END;$function$
;

CREATE OR REPLACE FUNCTION public.save_enrichment_batch(p_responses jsonb)
 RETURNS void
 LANGUAGE plpgsql
AS $function$
DECLARE
    expected_count INTEGER;
    updated_count INTEGER;
BEGIN
    -- Validate input
    IF p_responses IS NULL
       OR jsonb_typeof(p_responses) <> 'array'
       OR jsonb_array_length(p_responses) = 0
       OR jsonb_array_length(p_responses) > 24 THEN
        RAISE EXCEPTION 'Invalid enrichment batch size';
    END IF;

    expected_count := jsonb_array_length(p_responses);

    -- Update records
    UPDATE public.gold_air_data AS g
    SET llm_response = r.llm_response
    FROM jsonb_to_recordset(p_responses)
        AS r(id BIGINT, llm_response TEXT)
    WHERE g.id = r.id
      AND g.llm_response IS NULL;

    GET DIAGNOSTICS updated_count = ROW_COUNT;

    -- Ensure all records were updated
    IF updated_count <> expected_count THEN
        RAISE EXCEPTION
            'Enrichment batch incomplete: expected % updates, got %',
            expected_count,
            updated_count;
    END IF;
END;
$function$
;

CREATE OR REPLACE FUNCTION public.update_pm25_running_average()
 RETURNS void
 LANGUAGE sql
AS $function$
=======
$$;


--
-- Name: update_pm25_running_average(); Type: FUNCTION; Schema: public; Owner: -
--

CREATE FUNCTION public.update_pm25_running_average() RETURNS void
    LANGUAGE sql
    AS $$
>>>>>>> 96e27410bb0438ce7cd0d2683679dd9ac6a22426
    WITH rolling AS (
        SELECT
            id,
            AVG(pm2_5) OVER (
                PARTITION BY city
                ORDER BY date_time
                RANGE BETWEEN INTERVAL '10 days' PRECEDING
                AND CURRENT ROW
            ) AS avg_pm25
        FROM public.gold_air_data
    )
    UPDATE public.gold_air_data AS g
    SET running_average = r.avg_pm25
    FROM rolling AS r
    WHERE g.id = r.id
      AND g.running_average IS DISTINCT FROM r.avg_pm25;
<<<<<<< HEAD
$function$
;

ALTER TABLE gold_air_data ADD CONSTRAINT gold_air_data_city_id_date_time_unique UNIQUE (city_id, date_time);

ALTER TABLE gold_air_data ADD CONSTRAINT gold_air_data_city_id_fkey FOREIGN KEY (city_id) REFERENCES gold_cities(id);

ALTER TABLE gold_air_data ADD CONSTRAINT gold_table_pkey PRIMARY KEY (id);

ALTER TABLE gold_cities ADD CONSTRAINT gold_cities_city_name_unique UNIQUE (city);

ALTER TABLE gold_cities ADD CONSTRAINT gold_cities_pkey PRIMARY KEY (id);

ALTER TABLE pipeline_runs ADD CONSTRAINT pipeline_runs_pkey PRIMARY KEY (id);

ALTER TABLE raw_air_pollution ADD CONSTRAINT raw_air_pollution_city_target_date_unique UNIQUE (city, target_date);

ALTER TABLE raw_air_pollution ADD CONSTRAINT raw_table_pkey PRIMARY KEY (id);

ALTER TABLE raw_cities ADD CONSTRAINT raw_cities_city_unique UNIQUE (city);

ALTER TABLE raw_cities ADD CONSTRAINT raw_cities_pkey PRIMARY KEY (id);
=======
$$;


SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: gold_air_data; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gold_air_data (
    id bigint NOT NULL,
    co double precision,
    pm2_5 double precision,
    no2 double precision,
    retrieve_date date,
    aqi integer,
    sentiment_label text,
    city_id bigint,
    date_time timestamp with time zone,
    aqi_rolling_7d double precision,
    pm2_5_rolling_7d double precision
);


--
-- Name: gold_cities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.gold_cities (
    id bigint NOT NULL,
    city text,
    state text,
    lat double precision,
    lon double precision,
    population bigint,
    elevation double precision,
    country text
);


--
-- Name: gold_cities_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gold_cities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gold_cities_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gold_cities_id_seq OWNED BY public.gold_cities.id;


--
-- Name: gold_table_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.gold_table_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: gold_table_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.gold_table_id_seq OWNED BY public.gold_air_data.id;


--
-- Name: pipeline_runs; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.pipeline_runs (
    id bigint NOT NULL,
    status text NOT NULL,
    records_added integer DEFAULT 0,
    runs_time double precision,
    created_at timestamp with time zone DEFAULT now()
);


--
-- Name: pipeline_runs_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.pipeline_runs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: pipeline_runs_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.pipeline_runs_id_seq OWNED BY public.pipeline_runs.id;


--
-- Name: raw_air_pollution; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.raw_air_pollution (
    id bigint NOT NULL,
    payload jsonb,
    city text,
    extracted_at date DEFAULT now(),
    target_date date
);


--
-- Name: raw_cities; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.raw_cities (
    id bigint NOT NULL,
    city text,
    payload jsonb,
    extracted_at date DEFAULT now()
);


--
-- Name: raw_cities_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.raw_cities_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: raw_cities_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.raw_cities_id_seq OWNED BY public.raw_cities.id;


--
-- Name: raw_table_id_seq; Type: SEQUENCE; Schema: public; Owner: -
--

CREATE SEQUENCE public.raw_table_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;


--
-- Name: raw_table_id_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -
--

ALTER SEQUENCE public.raw_table_id_seq OWNED BY public.raw_air_pollution.id;


--
-- Name: gold_air_data id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_air_data ALTER COLUMN id SET DEFAULT nextval('public.gold_table_id_seq'::regclass);


--
-- Name: gold_cities id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_cities ALTER COLUMN id SET DEFAULT nextval('public.gold_cities_id_seq'::regclass);


--
-- Name: pipeline_runs id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pipeline_runs ALTER COLUMN id SET DEFAULT nextval('public.pipeline_runs_id_seq'::regclass);


--
-- Name: raw_air_pollution id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_air_pollution ALTER COLUMN id SET DEFAULT nextval('public.raw_table_id_seq'::regclass);


--
-- Name: raw_cities id; Type: DEFAULT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_cities ALTER COLUMN id SET DEFAULT nextval('public.raw_cities_id_seq'::regclass);


--
-- Name: gold_cities gold_cities_city_name_unique; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_cities
    ADD CONSTRAINT gold_cities_city_name_unique UNIQUE (city);


--
-- Name: gold_cities gold_cities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_cities
    ADD CONSTRAINT gold_cities_pkey PRIMARY KEY (id);


--
-- Name: gold_air_data gold_table_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_air_data
    ADD CONSTRAINT gold_table_pkey PRIMARY KEY (id);


--
-- Name: pipeline_runs pipeline_runs_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.pipeline_runs
    ADD CONSTRAINT pipeline_runs_pkey PRIMARY KEY (id);


--
-- Name: raw_cities raw_cities_city_unique; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_cities
    ADD CONSTRAINT raw_cities_city_unique UNIQUE (city);


--
-- Name: raw_cities raw_cities_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_cities
    ADD CONSTRAINT raw_cities_pkey PRIMARY KEY (id);


--
-- Name: raw_air_pollution raw_table_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.raw_air_pollution
    ADD CONSTRAINT raw_table_pkey PRIMARY KEY (id);


--
-- Name: gold_air_data gold_air_data_city_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.gold_air_data
    ADD CONSTRAINT gold_air_data_city_id_fkey FOREIGN KEY (city_id) REFERENCES public.gold_cities(id);


--
-- PostgreSQL database dump complete
--

\unrestrict 1KGuKSYI1QK2ONedzQVtIrczngBO5HPC3vfZs6AckuOmV6NoTWhfF9eMDgNNMfT

>>>>>>> 96e27410bb0438ce7cd0d2683679dd9ac6a22426
