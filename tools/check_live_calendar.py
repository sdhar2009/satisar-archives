#!/usr/bin/env python3
"""Read-only smoke check of the live Satisar Archives calendar.

Fetches the production site and answers three questions the archive must never
get wrong:

* do the main calendar surfaces answer HTTP 200?
* does "Today" on /calendar name the real current date in IST (not UTC, which
  rolls over five and a half hours early)?
* is /calendar.ics a valid RFC 5545 calendar with no retired "Tiky Mavas" entry
  and all five verified Navreh dates?

Usage
-----
    python tools/check_live_calendar.py
    python tools/check_live_calendar.py --base-url http://127.0.0.1:5000
    python tools/check_live_calendar.py --json --markdown-out live.md

Exit status: 0 when every check passes, 1 when any check fails.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_BASE_URL = "https://satisar-archives.onrender.com"
PAGES = ("/", "/calendar", "/festivals", "/calendar.ics")
NAVREH_DATES = ("20260319", "20270407", "20280327", "20290414", "20300404")


def fetch(base_url: str, path: str, timeout: float, retries: int):
    """GET one path with a few patient retries. Returns (status, headers, text)."""
    url = base_url.rstrip("/") + path
    last_error = ""
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": "SatisarPanchangMonitor/1.0 (+github actions)",
                "Accept": "text/html,text/calendar;q=0.9,*/*;q=0.8",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                body = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
                return response.status, response.headers, body.decode(charset, "replace")
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")
            if error.code < 500 or attempt == retries:
                return error.code, error.headers, body
            last_error = f"HTTP {error.code}"
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last_error = str(error)
            if attempt == retries:
                return None, None, ""
        time.sleep(2 ** attempt)
    return None, None, last_error


def parse_today_href(html: str) -> str | None:
    match = re.search(r'href="([^"]*?[?&]date=(\d{4}-\d{2}-\d{2})[^"]*)"[^>]*data-today-link', html)
    if not match:
        match = re.search(r'data-today-link[^>]*href="([^"]*?[?&]date=(\d{4}-\d{2}-\d{2})[^"]*)"', html)
    if match:
        return match.group(2)
    return None


def validate_ics(text: str) -> list[str]:
    problems = []
    stripped = text.strip()
    if not stripped.startswith("BEGIN:VCALENDAR"):
        problems.append("ICS does not start with BEGIN:VCALENDAR")
    if not stripped.endswith("END:VCALENDAR"):
        problems.append("ICS does not end with END:VCALENDAR")
    for required in ("VERSION:2.0", "PRODID"):
        if required not in text:
            problems.append(f"ICS is missing {required}")
    if text.count("BEGIN:VEVENT") != text.count("END:VEVENT"):
        problems.append("ICS has unbalanced VEVENT blocks")
    if "Tiky Mavas" in text:
        problems.append('ICS still carries the retired "Tiky Mavas" entry')
    missing = [day for day in NAVREH_DATES if f"DTSTART;VALUE=DATE:{day}" not in text]
    if missing:
        problems.append("ICS is missing Navreh DTSTART " + ", ".join(missing))
    return problems


def run(base_url: str, timeout: float, retries: int) -> dict:
    results = {"base_url": base_url, "pages": [], "problems": [], "notes": []}
    bodies = {}
    for path in PAGES:
        status, headers, text = fetch(base_url, path, timeout, retries)
        bodies[path] = text
        ok = status == 200
        results["pages"].append({"path": path, "status": status, "ok": ok})
        if not ok:
            results["problems"].append(f"{path} did not answer 200 (got {status})")

    today_ist = datetime.now(IST).date().isoformat()
    calendar_html = bodies.get("/calendar", "")
    shown = parse_today_href(calendar_html)
    results["today_ist"] = today_ist
    results["calendar_today"] = shown
    if shown is None:
        results["problems"].append("/calendar has no Today link with a date")
    elif shown != today_ist:
        results["problems"].append(
            f"/calendar Today is {shown}, but the real IST date is {today_ist}"
        )
    else:
        results["notes"].append(f"/calendar Today matches IST {today_ist}")

    feed = bodies.get("/calendar.ics", "")
    if feed:
        problems = validate_ics(feed)
        results["problems"].extend(problems)
        if not problems:
            results["notes"].append("ICS is valid RFC 5545 and carries all five Navreh dates")
    return results


def markdown(results: dict) -> str:
    lines = [
        "## Live calendar smoke check",
        "",
        f"- Base URL: `{results['base_url']}`",
        f"- IST date at run time: **{results.get('today_ist', '—')}**",
        f"- `/calendar` Today link: **{results.get('calendar_today') or '—'}**",
        "",
        "| Page | HTTP |",
        "| --- | --- |",
    ]
    for page in results["pages"]:
        lines.append(f"| `{page['path']}` | {page['status'] if page['status'] is not None else 'no response'} |")
    lines.append("")
    if results["problems"]:
        lines += ["### Problems", ""]
        lines += [f"- {problem}" for problem in results["problems"]]
    else:
        lines.append("Every live check passed.")
    lines.append("")
    for note in results.get("notes", []):
        lines.append(f"- {note}")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown-out", default=None)
    args = parser.parse_args(argv)

    results = run(args.base_url, args.timeout, args.retries)
    report = markdown(results)
    if args.markdown_out:
        Path(args.markdown_out).write_text(report, encoding="utf-8")
    if args.json:
        print(json.dumps(results, indent=2, ensure_ascii=False))
    else:
        print(report)
    return 1 if results["problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
