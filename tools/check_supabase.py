#!/usr/bin/env python3
"""
Standalone Supabase connectivity check for the Satisar Archives Flask app.

This only tests the Supabase path. It does not touch the local SQLite store.

Requires:
- DATABASE_URL set in the environment
- APP_SECRET_KEY set in the environment
- ADMIN_KEY set in the environment
- psycopg[binary] installed in the Python environment that runs this script
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATABASE_URL = (os.environ.get("DATABASE_URL") or "").strip()
APP_SECRET_KEY = (os.environ.get("APP_SECRET_KEY") or "").strip()
ADMIN_KEY = (os.environ.get("ADMIN_KEY") or "").strip()


def _ok(label, value="ok"):
    print(f"[ok] {label}: {value}")


def _bad(label, value):
    print(f"[fail] {label}: {value}")


def _env_summary():
    print("Environment variables present:")
    print(f"  DATABASE_URL   : {'set' if DATABASE_URL else 'empty'}")
    print(f"  APP_SECRET_KEY : {'set' if APP_SECRET_KEY else 'empty'}")
    print(f"  ADMIN_KEY      : {'set' if ADMIN_KEY else 'empty'}")
    print(f"  RENDER         : {os.environ.get('RENDER') or 'not set'}")
    print()


def _python_summary():
    print("Python environment:")
    import sys as _sys
    print(f"  executable : {_sys.executable}")
    print(f"  version    : {_sys.version.splitlines()[0]}")
    print()


def _psycopg_summary():
    print("psycopg availability:")
    try:
        import psycopg
        from psycopg.rows import dict_row
        print(f"  psycopg   : {psycopg.__version__}")
        print(f"  dict_row  : available")
        return dict_row
    except Exception as exc:
        print(f"  psycopg : unavailable ({exc})")
        return None


def _connect_readonly(row_factory):
    print("Supabase connection test:")
    try:
        conn = psycopg.connect(
            DATABASE_URL,
            row_factory=row_factory,
            connect_timeout=10,
        )
        with conn.cursor() as cur:
            cur.execute("select current_database(), inet_server_port()")
            db, port = cur.fetchone()
        _ok("connected", f"{db} on port {port}")
        return conn
    except Exception as exc:
        _bad("connection", exc)
        return None


def _schema_test(conn):
    print()
    print("appdata schema + table tests:")
    try:
        conn.execute("set local search_path to appdata")
    except Exception as exc:
        _bad("search_path", exc)
        return False

    rows = conn.execute(
        "select table_name from information_schema.tables where table_schema = 'appdata'"
    ).fetchall()
    names = {r["table_name"] for r in rows}
    want = {
        "profiles",
        "community_posts",
        "post_likes",
        "post_comments",
        "follows",
        "notifications",
    }
    missing = want - names
    if missing:
        _bad("tables present", f"missing = {', '.join(sorted(missing))}")
        return False
    _ok("tables present", ", ".join(sorted(names & want)))
    return True


def _profiles_columns_test(conn):
    print()
    print("appdata.profiles columns:")
    cols = {
        r["column_name"]: {"type": r["data_type"], "nullable": r["is_nullable"]}
        for r in conn.execute(
            "select column_name, data_type, is_nullable from information_schema.columns "
            "where table_schema = 'appdata' and table_name = 'profiles'"
        ).fetchall()
    }
    want = {
        "visitor_id",
        "handle",
        "display_name",
        "bio",
        "location",
        "family_name",
        "avatar_color",
        "avatar_path",
        "birthday",
        "email",
        "phone",
        "is_public",
        "show_birthday",
        "show_location",
        "show_family_name",
        "show_email",
        "show_dates_publicly",
        "archive_access",
        "email_reminders",
        "email_verified",
        "password_hash",
        "updated_at",
        "gotra",
        "bhairav",
        "show_gotra",
        "show_bhairav",
    }
    have = set(cols)
    missing = want - have
    extra = have - want
    for c in sorted(want):
        info = cols.get(c)
        if info:
            print(f"  [have] {c:20s} {info['type']:12s} nullable={info['nullable']}")
        else:
            print(f"  [MISS] {c}")
    if extra:
        print(f"  [extra] {', '.join(sorted(extra))}")
    if missing:
        print()
        _bad("profiles columns", f"missing = {', '.join(sorted(missing))}")
        return False
    _ok("profiles columns", f"{len(want)} expected columns present")
    return True


def _demo_profiles_test(conn):
    print()
    print("demo profiles in appdata.profiles:")
    rows = conn.execute(
        "select visitor_id, handle, gotra, bhairav, show_gotra, show_bhairav "
        "from appdata.profiles where visitor_id like 'demo-%' order by visitor_id"
    ).fetchall()
    if not rows:
        _bad("demo profiles", "none found")
        return False
    print(f"  {len(rows)} demo profiles present")
    for r in rows:
        print(
            f"  {r['visitor_id']:9s} {r['handle']:14s} "
            f"gotra={r['gotra'] or '(null)':9s} bhairav={r['bhairav'] or '(null)':16s} "
            f"show_gotra={r['show_gotra']} show_bhairav={r['show_bhairav']}"
        )
    _ok("demo profiles", f"{len(rows)} rows")
    return True


def _write_test(conn):
    print()
    print("write test (temporary super-shardi guest row):")
    test_handle = f"test-{os.urandom(4).hex()}"
    test_display = "Connectivity Test Account"
    try:
        conn.execute(
            "insert into appdata.profiles "
            "(visitor_id, handle, display_name, bio, is_public, show_location, "
            "show_gotra, show_bhairav, email_verified, updated_at) "
            "values (%s, %s, %s, %s, 0, 0, 1, 1, 0, "
            "to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"'))",
            (f"write-test-{os.urandom(4).hex()}", test_handle, test_display, "temp",),
        )
        conn.commit()
        row = conn.execute(
            "select visitor_id, handle, display_name, gotra, bhairav, show_gotra, show_bhairav "
            "from appdata.profiles where handle = %s",
            (test_handle,),
        ).fetchone()
        if row is None:
            _bad("write test", "row not visible after insert")
            return False
        print(f"  inserted test row: {row['visitor_id']} / {row['handle']}")
        print(f"  gotra={row['gotra']!r} bhairav={row['bhairav']!r} "
              f"show_gotra={row['show_gotra']} show_bhairav={row['show_bhairav']}")
        conn.execute("delete from appdata.profiles where handle = %s", (test_handle,))
        conn.commit()
        _ok("write test", "insert / read / delete succeeded")
        return True
    except Exception as exc:
        _bad("write test", exc)
        return False


def main():
    print("=" * 68)
    print("Satisar Archives — Supabase connectivity check")
    print("=" * 68)
    print()

    _env_summary()
    _python_summary()

    if not DATABASE_URL:
        _bad("DATABASE_URL", "not set; Supabase path is disabled in this environment")
        print()
        print("Set DATABASE_URL before running this check.")
        print("Example:")
        print(
            "  # Bash (temporary for one command):\n"
            "  DATABASE_URL='postgres://postgres.***:***@***.supabase.co:5432/postgres' "
            "APP_SECRET_KEY='***' ADMIN_KEY='***' python3 tools/check_supabase.py"
        )
        return 1

    if not APP_SECRET_KEY or not ADMIN_KEY:
        _bad("secrets", "APP_SECRET_KEY and ADMIN_KEY must both be set for this check")
        return 1

    dict_row = _psycopg_summary()
    if dict_row is None:
        print()
        print("Install psycopg[binary] in the environment that runs this script.")
        return 2

    conn = _connect_readonly(dict_row)
    if conn is None:
        return 3

    try:
        results = [
            _schema_test(conn),
            _profiles_columns_test(conn),
            _demo_profiles_test(conn),
            _write_test(conn),
        ]
    finally:
        conn.close()

    print()
    print("=" * 68)
    ok_count = sum(results)
    total = len(results)
    print(f"Result: {ok_count}/{total} checks passed")
    if ok_count == total:
        print("Supabase path is reachable from this environment and behaves as expected.")
        return 0
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
