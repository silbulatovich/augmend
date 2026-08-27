-- Runs once, on first container init, alongside the default `clinician_portal`
-- database (created via POSTGRES_DB). A separate physical database for tests
-- means the test suite can freely TRUNCATE everything between tests without
-- ever touching dev data, using the exact same Postgres — no SQLite stand-in
-- that could let a Postgres-specific query (e.g. the `FOR UPDATE` row locks
-- used for signoff/edit concurrency) pass in tests but behave differently
-- in production.
CREATE DATABASE clinician_portal_test;
