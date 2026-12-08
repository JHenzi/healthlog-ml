"""Coupling guards (risks.md A1-A6): read-only on HealthLog, no dependencies on it, one read module."""

from __future__ import annotations

import re
import shutil
import subprocess

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app import upstream
from tests.conftest import COMPANION_DIR, REPO_DIR


def test_no_dependencies_on_public(admin_engine, companion_db_url):
    """No companion object (view, FK, function body, ...) depends on a public object (A1)."""
    with admin_engine.connect() as conn:
        deps = conn.execute(
            text(
                """
                SELECT DISTINCT dep.classid::regclass::text, dep.objid
                FROM pg_depend dep
                JOIN pg_class ref ON dep.refclassid = 'pg_class'::regclass AND dep.refobjid = ref.oid
                JOIN pg_namespace refns ON refns.oid = ref.relnamespace
                LEFT JOIN pg_rewrite rw ON dep.classid = 'pg_rewrite'::regclass AND rw.oid = dep.objid
                LEFT JOIN pg_class rwc ON rwc.oid = rw.ev_class
                LEFT JOIN pg_namespace rwns ON rwns.oid = rwc.relnamespace
                LEFT JOIN pg_constraint con ON dep.classid = 'pg_constraint'::regclass AND con.oid = dep.objid
                LEFT JOIN pg_namespace conns ON conns.oid = con.connamespace
                LEFT JOIN pg_proc pr ON dep.classid = 'pg_proc'::regclass AND pr.oid = dep.objid
                LEFT JOIN pg_namespace prns ON prns.oid = pr.pronamespace
                WHERE refns.nspname = 'public'
                  AND 'companion' IN (rwns.nspname, conns.nspname, prns.nspname)
                """
            )
        ).all()
    assert deps == []


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO public.metric_samples (time, metric, source) VALUES (now(), 'x', '')",
        "UPDATE public.metric_samples SET qty = 0",
        "DELETE FROM public.metric_samples",
        "TRUNCATE public.metric_samples",
        "CREATE TABLE public.companion_was_here (id int)",
        "DROP TABLE public.metric_registry",
    ],
)
def test_role_cannot_write_public(companion_engine, statement):
    """A5: Postgres itself enforces read-only, whatever our code does."""
    with companion_engine.connect() as conn:
        with pytest.raises(DBAPIError, match="permission denied|must be owner"):
            conn.execute(text(statement))
        conn.rollback()


def test_future_upstream_tables_are_not_readable(admin_engine, companion_db_url):
    """A4: a table HealthLog adds later stays closed until it's in the read contract (upstream #107)."""
    with admin_engine.begin() as conn:
        conn.execute(text("CREATE TABLE public.future_table_test (id int)"))
    try:
        engine = create_engine(companion_db_url)
        with engine.connect() as conn:
            with pytest.raises(DBAPIError, match="permission denied"):
                conn.execute(text("SELECT count(*) FROM public.future_table_test"))
        engine.dispose()
    finally:
        with admin_engine.begin() as conn:
            conn.execute(text("DROP TABLE public.future_table_test"))


def test_grants_are_exactly_the_contract(admin_engine):
    """bootstrap.sql grants SELECT on the contracted columns of the contracted tables, and nothing else in public."""
    with admin_engine.connect() as conn:
        readable = conn.execute(
            text(
                "SELECT c.relname, a.attname FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace AND n.nspname = 'public' "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
                "WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') "
                "AND has_column_privilege('companion', c.oid, a.attnum, 'SELECT')"
            )
        ).all()
    granted: dict[str, set[str]] = {}
    for table, column in readable:
        granted.setdefault(table, set()).add(column)
    assert set(granted) == set(upstream.CONTRACT)
    for table, columns in upstream.CONTRACT.items():
        if table == "raw_ingest":
            assert granted[table] == set(columns)  # column-level grant: arrival only, never the payloads
        else:
            assert set(columns) <= granted[table]  # whole table, so columns HealthLog adds stay readable


def test_raw_payloads_are_not_readable(companion_engine):
    with companion_engine.connect() as conn:
        conn.execute(text("SELECT max(id), max(received_at) FROM public.raw_ingest"))
        with pytest.raises(DBAPIError, match="permission denied"):
            conn.execute(text("SELECT payload FROM public.raw_ingest LIMIT 1"))
        conn.rollback()


def test_bootstrap_rerun_takes_back_an_old_broad_grant(admin_engine):
    """An install bootstrapped before the narrowing loses the extra grants when the new script is re-run."""
    from tests.conftest import _run_bootstrap

    with admin_engine.begin() as conn:
        conn.execute(text("GRANT SELECT ON ALL TABLES IN SCHEMA public TO companion"))
        conn.execute(text("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO companion"))
    _run_bootstrap(admin_engine)
    with admin_engine.connect() as conn:
        assert not conn.execute(
            text("SELECT has_column_privilege('companion', 'public.raw_ingest', 'payload', 'SELECT')")
        ).scalar_one()
        assert not conn.execute(
            text("SELECT has_table_privilege('companion', 'public.findings', 'SELECT')")
        ).scalar_one()
        defaults = conn.execute(
            text("SELECT count(*) FROM pg_default_acl WHERE array_to_string(defaclacl, ',') LIKE '%companion=%'")
        ).scalar_one()
    assert defaults == 0


def test_contract_reports_missing_table_and_column(db, monkeypatch):
    monkeypatch.setitem(upstream.CONTRACT, "no_such_table", ("x",))
    monkeypatch.setitem(upstream.CONTRACT, "metric_samples", ("time", "no_such_column"))
    problems = {str(p) for p in upstream.check_upstream(db)}
    assert "no_such_table: table missing or not visible to this role" in problems
    assert "metric_samples.no_such_column: column missing" in problems


def test_contract_reports_an_ungranted_column(db, monkeypatch):
    monkeypatch.setitem(upstream.CONTRACT, "raw_ingest", ("id", "received_at", "payload"))
    problems = {str(p) for p in upstream.check_upstream(db)}
    assert problems == {"raw_ingest.payload: no SELECT privilege (re-run bootstrap.sql)"}


def test_upstream_reads_only_in_contract_module():
    """A3: no module other than app/upstream.py queries a HealthLog table or references schema public."""
    tables = "|".join(re.escape(t) for t in upstream.CONTRACT)
    pattern = re.compile(rf"\b(from|join|into|update)\s+(public\.)?({tables})\b|\bpublic\.\w", re.IGNORECASE)
    offenders = [
        str(path.relative_to(COMPANION_DIR))
        for path in (COMPANION_DIR / "app").rglob("*.py")
        if path.name != "upstream.py" and pattern.search(path.read_text())
    ]
    assert offenders == []


def test_contract_guard_catches_a_stray_query():
    tables = "|".join(re.escape(t) for t in upstream.CONTRACT)
    pattern = re.compile(rf"\b(from|join|into|update)\s+(public\.)?({tables})\b|\bpublic\.\w", re.IGNORECASE)
    assert pattern.search('db.execute(text("SELECT * FROM metric_samples"))')
    assert pattern.search("select x from public.anything")
    assert not pattern.search("# workouts and sleep become daily features")


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_branch_touches_only_allowlisted_paths():
    """A6 / R1: on companion branches, upstream-owned files stay untouched."""
    base = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "upstream/main"], cwd=REPO_DIR, capture_output=True, text=True
    )
    if base.returncode != 0:
        pytest.skip("no upstream/main ref (add the upstream remote and fetch it)")
    result = subprocess.run(
        ["sh", str(COMPANION_DIR / "scripts" / "check_paths.sh"), "upstream/main"],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
