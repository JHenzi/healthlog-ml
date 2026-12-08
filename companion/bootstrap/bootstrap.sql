-- One-time database bootstrap for the Companion. Run as HealthLog's database
-- owner (the POSTGRES_USER superuser), e.g.:
--
--   docker exec -i healthlog-db psql -U healthlog -d healthlog \
--     -v companion_password="$COMPANION_DB_PASSWORD" < companion/bootstrap/bootstrap.sql
--
-- Idempotent: safe to re-run (it also resets the role's password and the grants).
-- Re-run it after a change to the read contract (app/upstream.py CONTRACT):
-- `companion check-upstream` names the table or column it can't read.
--
-- What it sets up (design §8.3, risks.md A1/A4/A5):
--   * role `companion` (login), owner of schema `companion`;
--   * SELECT on exactly the HealthLog tables in the read contract, and on
--     `raw_ingest` only its `id` and `received_at` (never the raw payloads);
--     tables HealthLog adds later are not readable until they're contracted;
--   * pgvector inside schema `companion` (diary embeddings, milestone M8).
-- Nothing here creates an object that depends on `public` (R2).

-- "SELECT FROM": no columns in the output, so psql never prints the password.
SELECT FROM set_config('companion.bootstrap_password', :'companion_password', false);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'companion') THEN
        EXECUTE format('CREATE ROLE companion LOGIN PASSWORD %L', current_setting('companion.bootstrap_password'));
    ELSE
        EXECUTE format('ALTER ROLE companion LOGIN PASSWORD %L', current_setting('companion.bootstrap_password'));
    END IF;
END
$$;

SELECT FROM set_config('companion.bootstrap_password', '', false);

CREATE SCHEMA IF NOT EXISTS companion AUTHORIZATION companion;
ALTER ROLE companion SET search_path = companion, public;

-- Read-only on HealthLog, and only what the read contract lists (app/upstream.py CONTRACT;
-- tests/contract/test_isolation.py checks the two match). No write privileges anywhere in `public`.
GRANT USAGE ON SCHEMA public TO companion;
REVOKE CREATE ON SCHEMA public FROM companion;
-- Start from nothing, so a re-run also takes back what an older bootstrap granted
-- (revoking a table privilege revokes its column privileges too).
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM companion;
DO $$
BEGIN
    -- Older bootstraps made every future HealthLog table readable; take that back.
    EXECUTE format('ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public REVOKE SELECT ON TABLES FROM companion',
                   current_user);
END
$$;
-- A table HealthLog hasn't created yet (its migrations haven't run) is skipped with a notice:
-- start HealthLog once and re-run this script. `companion check-upstream` reports what's missing.
DO $$
DECLARE
    t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['metric_samples', 'metric_registry', 'sleep_sessions', 'stress_intraday',
                             'body_battery_intraday', 'workouts', 'state_of_mind'] LOOP
        IF to_regclass('public.' || t) IS NULL THEN
            RAISE NOTICE 'public.% does not exist yet: start HealthLog, then re-run bootstrap.sql', t;
        ELSE
            EXECUTE format('GRANT SELECT ON public.%I TO companion', t);
        END IF;
    END LOOP;
    IF to_regclass('public.raw_ingest') IS NULL THEN
        RAISE NOTICE 'public.raw_ingest does not exist yet: start HealthLog, then re-run bootstrap.sql';
    ELSE
        GRANT SELECT (id, received_at) ON public.raw_ingest TO companion;
    END IF;
END
$$;

CREATE EXTENSION IF NOT EXISTS vector SCHEMA companion;
