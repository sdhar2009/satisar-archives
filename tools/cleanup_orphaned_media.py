"""Find and remove uploaded images that no database row references.

Photo and avatar files live in one public Supabase Storage bucket; the database
keeps only their short paths. This tool compares every media-looking column in
appdata (on Postgres) or the local SQLite files against the bucket. It never
touches static or starter assets: only ``profiles/<32 hex>.webp`` and
``stories/<32 hex>.webp`` can be considered.

Dry run (default)::

    python tools/cleanup_orphaned_media.py

Delete confirmed orphans::

    python tools/cleanup_orphaned_media.py --apply

Environment:
    DATABASE_URL                  Supabase Postgres URL (preferred)
    SATISAR_DATA_DIR              local SQLite fallback when DATABASE_URL is unset
    SUPABASE_URL                  project URL
    SUPABASE_SERVICE_ROLE_KEY     server key, needed to list and delete objects
    SUPABASE_BUCKET               defaults to archive-images

An empty reference set is refused unless --allow-empty is passed, because that
usually means the wrong database was opened, not that every image is orphaned.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MEDIA_RE = re.compile(r"^(?:profiles|stories)/[a-f0-9]{32}\.webp$")
COLUMN_RE = re.compile(r"(image|avatar|photo|media|cover|thumb)", re.I)
BATCH_SIZE = 100


def _setting(name, default=""):
    return (os.environ.get(name) or default).strip()


def _add_paths(value, found):
    """Collect upload paths from a scalar, a JSON string, a list or a dict."""
    if value is None:
        return
    if isinstance(value, bytes):
        value = value.decode("utf-8", "ignore")
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return
        if MEDIA_RE.fullmatch(text):
            found.add(text)
            return
        if text[:1] in ("[", "{"):
            try:
                _add_paths(json.loads(text), found)
            except (TypeError, ValueError):
                pass
        return
    if isinstance(value, dict):
        for item in value.values():
            _add_paths(item, found)
        return
    if isinstance(value, (list, tuple, set)):
        for item in value:
            _add_paths(item, found)


def _postgres_paths(url):
    import psycopg
    from psycopg import sql

    found = set()
    with psycopg.connect(url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select c.table_name, c.column_name from information_schema.columns c"
                " join information_schema.tables t"
                " on t.table_schema = c.table_schema and t.table_name = c.table_name"
                " where c.table_schema = 'appdata' and t.table_type = 'BASE TABLE'"
                " and c.data_type in ('text', 'character varying', 'json', 'jsonb')"
                " order by c.table_name, c.ordinal_position"
            )
            columns = [
                (table, column) for table, column in cur.fetchall()
                if COLUMN_RE.search(column)
            ]
            for table, column in columns:
                query = sql.SQL("select distinct {column} from appdata.{table} where {column} is not null").format(
                    column=sql.Identifier(column),
                    table=sql.Identifier(table),
                )
                cur.execute(query)
                for (value,) in cur.fetchall():
                    _add_paths(value, found)
    return found


def _sqlite_paths():
    data_dir = Path(_setting("SATISAR_DATA_DIR") or Path(__file__).resolve().parents[1] / "data")
    found = set()
    databases = [data_dir / "community.db", data_dir / "contributions.db"]
    for database in databases:
        if not database.exists():
            continue
        conn = sqlite3.connect(str(database))
        try:
            tables = [
                row[0] for row in conn.execute(
                    "select name from sqlite_master where type='table'"
                )
            ]
            for table in tables:
                columns = [
                    row[1] for row in conn.execute(f'pragma table_info("{table}")')
                    if COLUMN_RE.search(row[1])
                ]
                for column in columns:
                    query = 'select distinct "%s" from "%s" where "%s" is not null' % (
                        column, table, column
                    )
                    for (value,) in conn.execute(query):
                        _add_paths(value, found)
        finally:
            conn.close()
    return found


def _referenced_paths():
    database_url = _setting("DATABASE_URL")
    if database_url:
        return _postgres_paths(database_url), "Postgres appdata"
    return _sqlite_paths(), "local SQLite"


class Storage:
    def __init__(self, base_url, key, bucket):
        self.base_url = base_url.rstrip("/")
        self.key = key
        self.bucket = bucket

    def _request(self, method, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request_object = urllib.request.Request(
            self.base_url + path,
            data=data,
            method=method,
            headers={
                "Authorization": "Bearer " + self.key,
                "apikey": self.key,
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request_object, timeout=60) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else None

    def _list_prefix(self, prefix):
        objects = {}
        offset = 0
        while True:
            page = self._request(
                "POST",
                f"/storage/v1/object/list/{urllib.parse.quote(self.bucket)}",
                {"prefix": prefix, "limit": 100, "offset": offset},
            )
            if not page:
                break
            for item in page:
                name = item.get("name") or ""
                if "/" not in name:
                    name = prefix.rstrip("/") + "/" + name
                if not MEDIA_RE.fullmatch(name):
                    continue
                metadata = item.get("metadata") or {}
                size = metadata.get("size") or metadata.get("contentLength")
                try:
                    size = int(size or 0)
                except (TypeError, ValueError):
                    size = 0
                objects[name] = size
            if len(page) < 100:
                break
            offset += len(page)
        return objects

    def objects(self):
        found = {}
        for prefix in ("profiles/", "stories/"):
            found.update(self._list_prefix(prefix))
        return found

    def delete(self, paths):
        deleted = 0
        for start in range(0, len(paths), BATCH_SIZE):
            batch = paths[start:start + BATCH_SIZE]
            self._request(
                "DELETE",
                f"/storage/v1/object/{urllib.parse.quote(self.bucket)}",
                {"prefixes": batch},
            )
            deleted += len(batch)
        return deleted


def _human_size(size):
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete confirmed orphans")
    parser.add_argument("--allow-empty", action="store_true",
                        help="continue even when the database has no media references")
    parser.add_argument("--verbose", action="store_true", help="print every orphan path")
    args = parser.parse_args(argv)

    base_url = _setting("SUPABASE_URL")
    key = _setting("SUPABASE_SERVICE_ROLE_KEY")
    bucket = _setting("SUPABASE_BUCKET", "archive-images")
    if not base_url or not key:
        print("Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY first.", file=sys.stderr)
        return 2
    if not base_url.startswith("https://") and urllib.parse.urlsplit(base_url).hostname not in (
        "127.0.0.1", "localhost", "::1"
    ):
        print("SUPABASE_URL must use HTTPS.", file=sys.stderr)
        return 2

    try:
        referenced, source = _referenced_paths()
    except Exception as exc:
        print(f"Could not read media references: {exc}", file=sys.stderr)
        return 2
    storage = Storage(base_url, key, bucket)
    try:
        stored = storage.objects()
    except Exception as exc:
        print(f"Could not list the storage bucket: {exc}", file=sys.stderr)
        return 2

    if not referenced and stored and not args.allow_empty:
        print(
            "No media references were found. Refusing to treat the whole bucket"
            " as orphaned; pass --allow-empty only if the archive is truly empty.",
            file=sys.stderr,
        )
        return 2

    orphans = sorted(path for path in stored if path not in referenced)
    orphan_bytes = sum(stored[path] for path in orphans)
    missing = sorted(path for path in referenced if path not in stored)

    print(f"Reference source: {source}")
    print(f"Referenced uploads: {len(referenced)}")
    print(f"Stored uploads:     {len(stored)}")
    print(f"Orphaned uploads:   {len(orphans)} ({_human_size(orphan_bytes)})")
    if missing:
        print(f"Referenced but missing from the bucket: {len(missing)}")
    if args.verbose:
        for path in orphans:
            print(f"  orphan  {path}  {_human_size(stored[path])}")
        for path in missing:
            print(f"  missing {path}")

    if not orphans:
        print("Nothing to delete.")
        return 0
    if not args.apply:
        print("Dry run only. Add --apply to delete these files.")
        return 0

    try:
        deleted = storage.delete(orphans)
    except Exception as exc:
        print(f"Deletion failed after no more than {len(orphans)} files: {exc}", file=sys.stderr)
        return 2
    print(f"Deleted {deleted} orphaned uploads ({_human_size(orphan_bytes)}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
