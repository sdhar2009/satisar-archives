#!/usr/bin/env python3
"""Submit Satisar Archives sitemap URLs to IndexNow using only the stdlib.

IndexNow distributes submissions to participating search engines, including
Bing and Yandex. Use --dry-run to inspect the payload without any network call.
"""

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# Keep these values in step with app.py and the IndexNow key route.
INDEXNOW_KEY = "a8c5cf2ac7c0421c8f60da489dd2abe9"
PRODUCTION_BASE_URL = "https://satisar-archives.onrender.com"
PRODUCTION_SITEMAP_URL = f"{PRODUCTION_BASE_URL}/sitemap.xml"
INDEXNOW_HOST = urllib.parse.urlsplit(PRODUCTION_BASE_URL).netloc
INDEXNOW_KEY_LOCATION = f"{PRODUCTION_BASE_URL}/{INDEXNOW_KEY}.txt"
INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"
USER_AGENT = "SatisarArchives-IndexNow/1.0"
REQUEST_TIMEOUT = 30


def clean_urls(raw_urls):
    """Return unique, stripped URLs and reject anything that is not absolute."""
    urls = []
    for raw in raw_urls:
        url = str(raw or "").strip()
        if not url:
            continue
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise ValueError(f"not an absolute HTTP(S) URL: {raw!r}")
        if url not in urls:
            urls.append(url)
    return urls


def extract_sitemap_urls(xml_bytes):
    """Read every <loc> URL from sitemap XML, keeping document order."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"could not parse sitemap XML: {exc}") from exc
    urls = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1] if isinstance(element.tag, str) else ""
        if tag == "loc" and element.text:
            url = element.text.strip()
            if url and url not in urls:
                urls.append(url)
    return urls


def fetch_live_sitemap(url=PRODUCTION_SITEMAP_URL, timeout=REQUEST_TIMEOUT):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_local_sitemap():
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import app as app_module

    client = app_module.app.test_client()
    response = client.get("/sitemap.xml")
    if response.status_code != 200:
        raise RuntimeError(f"local /sitemap.xml returned HTTP {response.status_code}")
    return response.get_data()


def build_payload(urls):
    return {
        "host": INDEXNOW_HOST,
        "key": INDEXNOW_KEY,
        "keyLocation": INDEXNOW_KEY_LOCATION,
        "urlList": list(urls),
    }


def print_dry_run(payload, source):
    urls = payload["urlList"]
    print(f"Source: {source}")
    print(f"Host: {payload['host']}")
    print(f"Key location: {payload['keyLocation']}")
    print(f"URL count: {len(urls)}")
    sample_urls = urls if len(urls) <= 3 else urls[:3]
    sample_payload = {
        "host": payload["host"],
        "key": payload["key"],
        "keyLocation": payload["keyLocation"],
        "urlList": sample_urls,
    }
    print("Sample payload:")
    print(json.dumps(sample_payload, indent=2, ensure_ascii=False))
    if len(urls) > len(sample_urls):
        print(f"(sample shows first {len(sample_urls)} of {len(urls)} URLs)")


def post_to_indexnow(payload, timeout=REQUEST_TIMEOUT):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        INDEXNOW_ENDPOINT,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": USER_AGENT,
        },
    )
    print(f"Posting {len(payload['urlList'])} URLs to {INDEXNOW_ENDPOINT}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status = response.status
            body = response.read().decode("utf-8", "replace").strip()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace").strip()
        print(f"HTTP status: {exc.code}")
        if body:
            print(body)
        return 1
    except urllib.error.URLError as exc:
        print(f"IndexNow request failed: {exc.reason}", file=sys.stderr)
        return 1
    print(f"HTTP status: {status}")
    if body:
        print(body)
    return 0 if 200 <= status < 300 else 1


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Submit Satisar Archives URLs to IndexNow (Bing, Yandex and other engines)."
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="read URLs from the local app.test_client() /sitemap.xml route",
    )
    parser.add_argument(
        "--url",
        action="append",
        default=[],
        metavar="URL",
        help="ping this URL instead of the sitemap; may be repeated",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the payload details without making any external HTTP request",
    )
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        if args.url:
            urls = clean_urls(args.url)
            source = "--url"
        else:
            if args.local:
                xml_bytes = fetch_local_sitemap()
                source = "local /sitemap.xml"
            else:
                xml_bytes = fetch_live_sitemap()
                source = PRODUCTION_SITEMAP_URL
            urls = extract_sitemap_urls(xml_bytes)
        if not urls:
            raise ValueError("no URLs found to submit")
        payload = build_payload(urls)
        if args.dry_run:
            print_dry_run(payload, source)
            return 0
        return post_to_indexnow(payload)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (RuntimeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
