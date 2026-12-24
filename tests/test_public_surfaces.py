"""Isolated public-surface and input-handling checks.

Run from the project root with the venv Python:

    python -m unittest tests.test_public_surfaces -v

Every request uses Flask's test client against a throwaway data directory. The
mail relay is never called and the real databases/seeds are never opened.
"""

import json
import os
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# A throwaway data dir keeps the test away from the real databases. When the
# whole suite runs, an earlier module may already have set this.
os.environ.setdefault("SATISAR_DATA_DIR", tempfile.mkdtemp(prefix="satisar-public-"))
os.environ.setdefault("BASE_URL", "http://localhost")
os.environ.pop("DATABASE_URL", None)
os.environ.pop("RENDER", None)

import app as app_module  # noqa: E402

CSRF = "public-surface-csrf-token"
PRODUCTION = "https://satisar-archives.onrender.com"
HTML_ROUTES = ("/", "/stories", "/songs", "/calendar", "/contribute", "/community")


class PublicSurfaceTests(unittest.TestCase):
    def setUp(self):
        app_module._rate_log.clear()
        self.client = app_module.app.test_client()
        self.client.set_cookie("satisar_csrf", CSRF)
        self.api_headers = {
            "X-CSRF-Token": CSRF,
            "Accept": "application/json",
            "X-Requested-With": "fetch",
        }

    def tearDown(self):
        app_module._rate_log.clear()

    def _clean_production_env(self):
        return mock.patch.dict(os.environ, {"BASE_URL": "", "SITE_URL": ""})

    def _title(self, html):
        match = re.search(r"<title>(.*?)</title>", html, re.S)
        self.assertIsNotNone(match, "missing <title>")
        title = match.group(1).strip()
        self.assertTrue(title, "empty <title>")
        return title

    def _contribution_payload(self, **overrides):
        payload = {
            "contributorName": "Test Contributor",
            "email": "",
            "storyTitle": "A test memory",
            "category": app_module.CONTRIBUTION_CATEGORIES[0],
            "contributionType": "memory",
            "storyText": "A long enough memory for the validation rules to accept it.",
            "publicationPermission": True,
            "submissionConsent": True,
            "website": "",
        }
        payload.update(overrides)
        return payload

    def test_core_pages_return_200_with_title_and_production_canonical(self):
        with self._clean_production_env():
            for path in HTML_ROUTES:
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200)
                    html = response.get_data(as_text=True)
                    self._title(html)

                    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
                    self.assertIsNotNone(canonical, "missing canonical")
                    expected = f"{PRODUCTION}{path}"
                    self.assertEqual(canonical.group(1), expected)

                    og_url = re.search(r'<meta property="og:url" content="([^"]+)"', html)
                    self.assertIsNotNone(og_url, "missing og:url")
                    self.assertEqual(og_url.group(1), expected)

                    og_image = re.search(r'<meta property="og:image" content="([^"]+)"', html)
                    self.assertIsNotNone(og_image, "missing og:image")
                    self.assertTrue(og_image.group(1).startswith(PRODUCTION + "/"))
                    self.assertNotIn("vercel.app", html.lower())

    def test_robots_and_sitemap_are_public_and_use_production_urls(self):
        with self._clean_production_env():
            robots = self.client.get("/robots.txt")
            self.assertEqual(robots.status_code, 200)
            robots_body = robots.get_data(as_text=True)
            self.assertTrue(robots_body.strip())
            self.assertIn(f"Sitemap: {PRODUCTION}/sitemap.xml", robots_body)
            self.assertNotIn("vercel.app", robots_body.lower())

            sitemap = self.client.get("/sitemap.xml")
            self.assertEqual(sitemap.status_code, 200)
            sitemap_body = sitemap.get_data(as_text=True)
            self.assertIn("xml", (sitemap.content_type or "").lower())
            self.assertIn(f"<loc>{PRODUCTION}/</loc>", sitemap_body)
            self.assertIn(f"<loc>{PRODUCTION}/contribute</loc>", sitemap_body)
            self.assertIn(f"<loc>{PRODUCTION}/community</loc>", sitemap_body)
            self.assertNotIn("vercel.app", sitemap_body.lower())
            self.assertNotIn("http://localhost", sitemap_body.lower())

    def test_mobile_navigation_links_and_memories_label(self):
        for path in ("/", "/stories"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                html = response.get_data(as_text=True)
                nav_match = re.search(
                    r'<nav id="mobile-navigation"[^>]*>(.*?)</nav>', html, re.S
                )
                self.assertIsNotNone(nav_match, "missing mobile navigation")
                nav = nav_match.group(1)
                for href in ("/stories#interviews", "/contribute", "/community"):
                    self.assertIn(f'href="{href}"', nav)
                self.assertIn('href="/memories"', nav)
                self.assertIn(">Memories</a>", nav)

        stories_html = self.client.get("/stories").get_data(as_text=True)
        tab = re.search(
            r'<button[^>]*id="tab-interviews"[^>]*>(.*?)</button>', stories_html, re.S
        )
        self.assertIsNotNone(tab, "missing Memories collection tab")
        tab_text = re.sub(r"<[^>]+>", " ", tab.group(1))
        self.assertIn("Memories", tab_text)
        self.assertNotIn(">Interviews<", tab_text)

    def test_invalid_ids_and_missing_routes_return_404(self):
        for path in (
            "/stories/no-such-story-slug",
            "/songs/no-such-song-slug",
            "/memories/no-such-memory-slug",
            "/community/no-such-post-id",
            "/u/no-such-handle-xyz",
            "/definitely-not-a-route",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 404)
                self._title(response.get_data(as_text=True))

        api_missing = self.client.get(
            "/api/stories/no-such-story-slug/comments",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(api_missing.status_code, 404)
        self.assertIn("error", api_missing.get_json())

    def test_contribute_rejects_malformed_payloads_without_500(self):
        wrong_route = self.client.post(
            "/contribute",
            data={"csrf_token": CSRF, "contributorName": "x"},
            headers={"Accept": "*/*"},
        )
        self.assertNotEqual(wrong_route.status_code, 500)

        cases = (
            ("json-list", {"json": [1, 2, 3]}),
            ("json-empty", {"json": {}}),
            (
                "json-wrong-types",
                {
                    "json": {
                        "contributorName": ["not a string"],
                        "email": {"not": "an email"},
                        "storyTitle": 12,
                        "category": ["not a category"],
                        "contributionType": ["memory"],
                        "storyText": {"not": "text"},
                        "image_paths": {"not": "a list"},
                        "publicationPermission": "yes",
                        "submissionConsent": True,
                        "website": ["bot"],
                    }
                },
            ),
        )
        for label, kwargs in cases:
            with self.subTest(case=label):
                app_module._rate_log.clear()
                response = self.client.post(
                    "/api/contributions", headers=self.api_headers, **kwargs
                )
                self.assertIn(response.status_code, (400, 413), label)

        app_module._rate_log.clear()
        malformed = self.client.post(
            "/api/contributions",
            data="{not valid json",
            content_type="application/json",
            headers=self.api_headers,
        )
        self.assertEqual(malformed.status_code, 400)

        app_module._rate_log.clear()
        deeply_nested = self.client.post(
            "/api/contributions",
            data="[" * 1500 + "]" * 1500,
            content_type="application/json",
            headers=self.api_headers,
        )
        self.assertEqual(deeply_nested.status_code, 400)

    def test_contribute_rejects_oversized_payloads_without_500(self):
        app_module._rate_log.clear()
        too_long = self._contribution_payload(
            storyText="x" * (app_module.CONTRIBUTION_TEXT_MAX + 1)
        )
        response = self.client.post(
            "/api/contributions", json=too_long, headers=self.api_headers
        )
        self.assertEqual(response.status_code, 400)

        original_limit = app_module.app.config.get("MAX_CONTENT_LENGTH")
        try:
            app_module.app.config["MAX_CONTENT_LENGTH"] = 1024
            app_module._rate_log.clear()
            oversized = self._contribution_payload(storyText="x" * 4096)
            response = self.client.post(
                "/api/contributions", json=oversized, headers=self.api_headers
            )
            self.assertEqual(response.status_code, 413)
        finally:
            app_module.app.config["MAX_CONTENT_LENGTH"] = original_limit

    def test_public_json_endpoints_reject_malformed_shapes_without_500(self):
        folktale_slug = app_module.FOLKTALES[0]["slug"]
        endpoints = (
            "/api/subscribe",
            "/api/auth/send-code",
            "/api/auth/verify-code",
            "/api/auth/request-code",
            "/api/auth/password-login",
            "/api/auth/verify",
            "/api/profile/dates",
            f"/api/story-favorites/folktale/{folktale_slug}",
            f"/api/story-likes/folktale/{folktale_slug}",
            f"/api/story-comments/folktale/{folktale_slug}",
        )
        for path in endpoints:
            with self.subTest(path=path):
                app_module._rate_log.clear()
                response = self.client.post(
                    path, json=[1, 2, 3], headers=self.api_headers
                )
                self.assertLess(response.status_code, 500, path)

        app_module._rate_log.clear()
        bad_email = self.client.post(
            "/api/subscribe",
            json={"email": ["not-an-email"]},
            headers=self.api_headers,
        )
        self.assertEqual(bad_email.status_code, 400)

        app_module._rate_log.clear()
        bad_comment = self.client.post(
            f"/api/story-comments/folktale/{folktale_slug}",
            json={"authorName": {"x": 1}, "body": ["not", "text"]},
            headers=self.api_headers,
        )
        self.assertLess(bad_comment.status_code, 500)

    def test_private_api_responses_are_not_cacheable(self):
        for path in ("/api/notifications", "/api/profile/reminders"):
            with self.subTest(path=path):
                response = self.client.get(path, headers={"Accept": "application/json"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("Cache-Control"), "private, no-store")

    def test_cookie_flags_production_secure_and_local_usable(self):
        self.assertTrue(app_module.app.config["SESSION_COOKIE_HTTPONLY"])
        self.assertEqual(app_module.app.config["SESSION_COOKIE_SAMESITE"], "Lax")

        with self._clean_production_env():
            client = app_module.app.test_client()
            response = client.get("/")
            cookie = next(
                (c for c in response.headers.getlist("Set-Cookie")
                 if c.startswith(f"{app_module.CSRF_COOKIE}=")),
                "",
            )
            self.assertTrue(cookie)
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Lax", cookie)
            self.assertIn("Secure", cookie)

        with mock.patch.dict(os.environ, {"BASE_URL": "http://localhost", "SITE_URL": ""}):
            client = app_module.app.test_client()
            response = client.get("/")
            cookie = next(
                (c for c in response.headers.getlist("Set-Cookie")
                 if c.startswith(f"{app_module.CSRF_COOKIE}=")),
                "",
            )
            self.assertTrue(cookie)
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Lax", cookie)
            self.assertNotIn("Secure", cookie)

    def test_devlog_returns_json_backed_entries_with_production_canonical(self):
        source = json.loads(
            (Path(__file__).resolve().parents[1] / "data" / "devlog.json")
            .read_text(encoding="utf-8")
        )
        self.assertEqual(source, app_module.DEVLOG_ENTRIES)
        newest = [entry for entry in source if entry["date"] == "2026-12-22"]
        self.assertTrue(newest, "missing 2026-12-22 devlog entries")
        with self._clean_production_env():
            response = self.client.get("/devlog")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn(
                f'<link rel="canonical" href="{PRODUCTION}/devlog"', html
            )
            self.assertIn(f'content="{PRODUCTION}/devlog"', html)
            for entry in newest:
                self.assertIn(f'id="{entry["id"]}"', html)
                self.assertIn(entry["title"], html)
            self.assertNotIn("vercel.app", html.lower())

    def test_liveness_probe_and_static_headers(self):
        live = self.client.get("/livez")
        self.addCleanup(live.close)
        self.assertEqual(live.status_code, 200)
        self.assertEqual(live.get_data(as_text=True).strip(), "ok")
        self.assertTrue(live.content_type.startswith("text/plain"))
        self.assertEqual(live.headers.get("Cache-Control"), "no-store")
        self.assertIsNone(live.headers.get("Set-Cookie"))
        self.assertEqual(live.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(live.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertEqual(live.headers.get("X-Frame-Options"), "SAMEORIGIN")

        static = self.client.get("/static/css/globals.css")
        self.addCleanup(static.close)
        self.assertEqual(static.status_code, 200)
        self.assertEqual(static.headers.get("Cache-Control"), "public, max-age=86400")
        self.assertEqual(static.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(static.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertEqual(static.headers.get("X-Frame-Options"), "SAMEORIGIN")

        stamped = self.client.get("/static/css/globals.css?v=test")
        self.addCleanup(stamped.close)
        self.assertEqual(stamped.status_code, 200)
        self.assertEqual(
            stamped.headers.get("Cache-Control"),
            "public, max-age=31536000, immutable",
        )

    def test_jsonld_blocks_are_valid_and_typed_on_public_pages(self):
        archive_story = next(
            story for story in app_module.RECORDED_ARCHIVE_STORIES
            if story["id"] not in app_module.ARCHIVE_FOLKTALE_REDIRECTS
        )
        festival_slug = next(iter(app_module._festival_index()))
        contribution_id = "jsonld-test-memory"
        story_slug = "jsonld-test-story"

        conn = app_module._connect_contributions()
        try:
            conn.execute("delete from story_contributions where id = ?", (contribution_id,))
            conn.execute(
                "insert into story_contributions (id, created_at, status, contributor_name, "
                "story_title, category, contribution_type, story_text, public_text, "
                "submission_consent, publication_consent, publication_permission, credited_as, "
                "include_name, attribution_ok) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    contribution_id,
                    "2026-11-05T10:00:00.000Z",
                    "approved",
                    "Asha Dhar",
                    "A JSON-LD test memory",
                    "Memories",
                    "memory",
                    "A short memory body for JSON-LD validation.",
                    "A short memory body for JSON-LD validation.",
                    1, 1, 1, "Asha Dhar", 1, 1,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        conn = app_module._connect_community()
        try:
            conn.execute("delete from published_stories where slug = ?", (story_slug,))
            conn.execute(
                "insert into published_stories (slug, title, category, excerpt, body, "
                "author_name, published_at) values (?,?,?,?,?,?,?)",
                (
                    story_slug,
                    "A JSON-LD test story",
                    "Memories",
                    "An excerpt for JSON-LD validation.",
                    "A short story body for JSON-LD validation.",
                    "Asha Dhar",
                    "2026-10-12T10:00:00.000Z",
                ),
            )
            conn.commit()
        finally:
            conn.close()

        paths = [
            "/",
            "/about",
            "/stories",
            f"/folktales/{app_module.FOLKTALES[0]['slug']}",
            f"/songs/{app_module.SONGS[0]['slug']}",
            f"/stories/rajatarangini/{app_module.RAJATARANGINI_STORIES[0]['slug']}",
            f"/stories/archive/{archive_story['id']}",
            f"/memories/{app_module.INTERVIEW_MEMORIES[0]['slug']}",
            f"/memories/{contribution_id}",
            f"/stories/{story_slug}",
            f"/festivals/{festival_slug}",
        ]
        try:
            for path in paths:
                with self.subTest(path=path):
                    response = self.client.get(path)
                    self.assertEqual(response.status_code, 200, path)
                    html = response.get_data(as_text=True)
                    blocks = re.findall(
                        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                        html,
                        re.S,
                    )
                    self.assertTrue(blocks, f"missing JSON-LD on {path}")
                    parsed = []
                    for raw in blocks:
                        try:
                            data = json.loads(raw)
                        except json.JSONDecodeError as exc:
                            self.fail(f"{path}: invalid JSON-LD: {exc}")
                        self.assertIsInstance(data, dict, path)
                        self.assertEqual(data.get("@context"), "https://schema.org", path)
                        self.assertTrue(data.get("@type"), path)
                        parsed.append(data)
                    types = {data["@type"] for data in parsed}
                    if path == "/":
                        self.assertTrue({"WebSite", "Organization"} <= types, types)
                    elif path == "/about":
                        self.assertIn("AboutPage", types)
                    elif path not in ("/stories",):
                        self.assertTrue(types & {"Article", "CreativeWork", "MusicComposition"}, types)

        finally:
            conn = app_module._connect_contributions()
            try:
                conn.execute("delete from story_contributions where id = ?", (contribution_id,))
                conn.commit()
            finally:
                conn.close()
            conn = app_module._connect_community()
            try:
                conn.execute("delete from published_stories where slug = ?", (story_slug,))
                conn.commit()
            finally:
                conn.close()

    def test_feed_serves_valid_rss_with_public_items(self):
        with self._clean_production_env():
            response = self.client.get("/feed.xml")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertIn("application/rss+xml", response.content_type or "")
            body = response.get_data(as_text=True)
            self.assertNotIn("vercel.app", body.lower())
            root = ET.fromstring(body)
            self.assertEqual(root.tag, "rss")
            self.assertEqual(root.get("version"), "2.0")
            channel = root.find("channel")
            self.assertIsNotNone(channel, "missing channel")
            self.assertEqual(channel.findtext("title"), "Satisar Archives")
            self.assertEqual(channel.findtext("link"), f"{PRODUCTION}/")
            self.assertTrue(channel.findtext("description"))
            items = channel.findall("item")
            self.assertTrue(items, "feed has no items")
            for item in items:
                link = item.findtext("link") or ""
                self.assertTrue(link.startswith(PRODUCTION + "/"), link)
                self.assertTrue((item.findtext("title") or "").strip())
                self.assertEqual(item.findtext("guid"), link)
            folktale_slug = app_module.FOLKTALES[0]["slug"]
            self.assertIn(f"{PRODUCTION}/folktales/{folktale_slug}", body)

            home = self.client.get("/")
            self.addCleanup(home.close)
            self.assertIn(
                f'<link rel="alternate" type="application/rss+xml" '
                f'title="Satisar Archives" href="{PRODUCTION}/feed.xml"',
                home.get_data(as_text=True),
            )

    def test_llms_txt_lists_live_collections(self):
        with self._clean_production_env():
            response = self.client.get("/llms.txt")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(
                (response.content_type or "").startswith("text/plain"),
                response.content_type,
            )
            body = response.get_data(as_text=True)
            self.assertTrue(body.startswith("# Satisar Archives\n"))
            self.assertTrue(any(line.startswith("> ") for line in body.splitlines()))
            for path in (
                "/stories", "/songs", "/memories", "/festivals", "/calendar",
                "/places", "/glossary", "/about", "/sitemap.xml", "/feed.xml",
            ):
                self.assertIn(f"({PRODUCTION}{path})", body)
            urls = re.findall(r"\((https?://[^)]+)\)", body)
            self.assertTrue(urls)
            for url in urls:
                self.assertTrue(url.startswith(PRODUCTION + "/"), url)
                page = self.client.get(url[len(PRODUCTION):])
                self.addCleanup(page.close)
                self.assertEqual(page.status_code, 200, url)

    def test_web_manifest_and_icons_resolve(self):
        manifest = self.client.get("/static/site.webmanifest")
        self.addCleanup(manifest.close)
        self.assertEqual(manifest.status_code, 200)
        self.assertIn("application/manifest+json", manifest.content_type or "")
        data = manifest.get_json(force=True)
        self.assertEqual(data["name"], "Satisar Archives")
        self.assertEqual(data["short_name"], "Satisar")
        self.assertEqual(data["start_url"], "/")
        self.assertEqual(data["display"], "standalone")
        self.assertEqual(data["theme_color"], "#315d49")
        self.assertEqual(data["background_color"], "#315d49")
        self.assertTrue(data["icons"])
        for icon in data["icons"]:
            with self.subTest(icon=icon["src"]):
                self.assertTrue(icon["src"].endswith(".png"))
                response = self.client.get(icon["src"])
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.content_type, "image/png")

        home = self.client.get("/").get_data(as_text=True)
        for rel in ("icon", "apple-touch-icon", "manifest"):
            match = re.search(rf'<link rel="{rel}" href="([^"]+)"', home)
            self.assertIsNotNone(match, f"missing {rel} link")
            page = self.client.get(match.group(1))
            self.addCleanup(page.close)
            self.assertEqual(page.status_code, 200, match.group(1))

    def test_branded_404_has_noindex_and_recovery_links(self):
        response = self.client.get("/does-not-exist-404-check")
        self.addCleanup(response.close)
        self.assertEqual(response.status_code, 404)
        self.assertIn("noindex", (response.headers.get("X-Robots-Tag") or "").lower())
        html = response.get_data(as_text=True)
        self.assertIn('<meta name="robots" content="noindex" />', html)
        self.assertIn("That page isn\u2019t in the archive.", html)
        self.assertIn("<header", html)
        for expected in ('href="/"', 'href="/stories"', 'href="/songs"',
                         'href="/search"', 'action="/search"'):
            self.assertIn(expected, html)

    def test_detail_pages_expose_cite_entry_control(self):
        archive_story = next(
            story for story in app_module.RECORDED_ARCHIVE_STORIES
            if story["id"] not in app_module.ARCHIVE_FOLKTALE_REDIRECTS
        )
        festival_slug = next(iter(app_module._festival_index()))
        contribution_id = "cite-test-memory"
        story_slug = "cite-test-story"
        conn = app_module._connect_contributions()
        try:
            conn.execute("delete from story_contributions where id = ?", (contribution_id,))
            conn.execute(
                "insert into story_contributions (id, created_at, status, contributor_name, "
                "story_title, category, contribution_type, story_text, public_text, "
                "submission_consent, publication_consent, publication_permission, credited_as, "
                "include_name, attribution_ok) values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (contribution_id, "2026-11-05T10:00:00.000Z", "approved", "Asha Dhar",
                 "A citation test memory", "Memories", "memory",
                 "A short memory body for the citation check.",
                 "A short memory body for the citation check.",
                 1, 1, 1, "Asha Dhar", 1, 1),
            )
            conn.commit()
        finally:
            conn.close()
        conn = app_module._connect_community()
        try:
            conn.execute("delete from published_stories where slug = ?", (story_slug,))
            conn.execute(
                "insert into published_stories (slug, title, category, excerpt, body, "
                "author_name, published_at) values (?,?,?,?,?,?,?)",
                (story_slug, "A citation test story", "Memories",
                 "An excerpt for the citation check.",
                 "A short story body for the citation check.",
                 "Asha Dhar", "2026-10-12T10:00:00.000Z"),
            )
            conn.commit()
        finally:
            conn.close()

        paths = [
            f"/folktales/{app_module.FOLKTALES[0]['slug']}",
            f"/songs/{app_module.SONGS[0]['slug']}",
            f"/memories/{app_module.INTERVIEW_MEMORIES[0]['slug']}",
            f"/memories/{contribution_id}",
            f"/stories/archive/{archive_story['id']}",
            f"/stories/rajatarangini/{app_module.RAJATARANGINI_STORIES[0]['slug']}",
            f"/stories/{story_slug}",
            f"/festivals/{festival_slug}",
        ]
        try:
            with self._clean_production_env():
                for path in paths:
                    with self.subTest(path=path):
                        response = self.client.get(path)
                        self.assertEqual(response.status_code, 200, path)
                        html = response.get_data(as_text=True)
                        self.assertIn("data-cite-entry", html, path)
                        self.assertIn("Cite entry", html, path)
                        self.assertIn(f'data-cite-url="{PRODUCTION}{path}"', html, path)
                        self.assertRegex(html, r'data-cite-title="[^"]+"')
        finally:
            conn = app_module._connect_contributions()
            try:
                conn.execute("delete from story_contributions where id = ?", (contribution_id,))
                conn.commit()
            finally:
                conn.close()
            conn = app_module._connect_community()
            try:
                conn.execute("delete from published_stories where slug = ?", (story_slug,))
                conn.commit()
            finally:
                conn.close()

        site_js = (Path(__file__).resolve().parents[1] / "static" / "js" / "site.js").read_text(
            encoding="utf-8"
        )
        self.assertIn("data-cite-entry", site_js)
        self.assertIn("Citation copied", site_js)
        self.assertIn("Satisar Archives. ", site_js)

    def test_feed_degrades_gracefully_when_database_is_down(self):
        with self._clean_production_env():
            with mock.patch.object(
                app_module, "_published_stories", side_effect=RuntimeError("db down")
            ), mock.patch.object(
                app_module, "_connect_contributions", side_effect=RuntimeError("db down")
            ):
                response = self.client.get("/feed.xml")
                self.addCleanup(response.close)
                self.assertEqual(response.status_code, 200)
                self.assertIn("application/rss+xml", response.content_type or "")
                root = ET.fromstring(response.get_data(as_text=True))
                self.assertEqual(root.tag, "rss")
                channel = root.find("channel")
                self.assertIsNotNone(channel)
                items = channel.findall("item")
                self.assertTrue(items, "feed has no curated items when the DB is down")
                for item in items:
                    self.assertTrue((item.findtext("link") or "").startswith(PRODUCTION + "/"))

    def test_security_txt_serves_contact_and_expiry(self):
        with self._clean_production_env():
            response = self.client.get("/.well-known/security.txt")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertTrue((response.content_type or "").startswith("text/plain"))
            body = response.get_data(as_text=True)
            self.assertIn("Contact: mailto:", body)
            self.assertIn("Expires: ", body)
            self.assertIn(f"Canonical: {PRODUCTION}/.well-known/security.txt", body)

    def test_citation_meta_tags_on_detail_pages(self):
        archive_story = next(
            story for story in app_module.RECORDED_ARCHIVE_STORIES
            if story["id"] not in app_module.ARCHIVE_FOLKTALE_REDIRECTS
        )
        paths = [
            f"/folktales/{app_module.FOLKTALES[0]['slug']}",
            f"/songs/{app_module.SONGS[0]['slug']}",
            f"/memories/{app_module.INTERVIEW_MEMORIES[0]['slug']}",
            f"/stories/archive/{archive_story['id']}",
            f"/stories/rajatarangini/{app_module.RAJATARANGINI_STORIES[0]['slug']}",
        ]
        with self._clean_production_env():
            for path in paths:
                with self.subTest(path=path):
                    html = self.client.get(path).get_data(as_text=True)
                    self.assertRegex(html, r'<meta name="citation_title" content="[^"]+"')
                    self.assertIn(
                        f'<meta name="citation_public_url" content="{PRODUCTION}{path}"',
                        html,
                    )
                    self.assertRegex(html, r'<meta name="citation_author" content="[^"]+"')

    def test_collection_and_glossary_jsonld_are_valid_and_absolute(self):
        expected = {
            "/songs": "CollectionPage",
            "/stories": "CollectionPage",
            "/places": "CollectionPage",
            "/festivals": "CollectionPage",
            "/glossary": "DefinedTermSet",
        }
        with self._clean_production_env():
            for path, schema_type in expected.items():
                with self.subTest(path=path):
                    html = self.client.get(path).get_data(as_text=True)
                    blocks = re.findall(
                        r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>',
                        html,
                        re.S,
                    )
                    self.assertTrue(blocks, f"missing JSON-LD on {path}")
                    nodes = []
                    for raw in blocks:
                        data = json.loads(raw)
                        nodes.extend(data if isinstance(data, list) else [data])
                    node = next(
                        (n for n in nodes
                         if isinstance(n, dict) and n.get("@type") == schema_type),
                        None,
                    )
                    self.assertIsNotNone(node, f"missing {schema_type} on {path}")
                    if schema_type == "CollectionPage":
                        items = node["mainEntity"]["itemListElement"]
                        self.assertTrue(items)
                        for item in items:
                            self.assertTrue(item["url"].startswith("https://"), item)
                    else:
                        terms = node["hasDefinedTerm"]
                        self.assertTrue(terms)
                        for term in terms:
                            self.assertTrue(term["url"].startswith("https://"), term)
                    self.assertEqual(node["isPartOf"]["@id"], f"{PRODUCTION}/#website")

    def test_search_keeps_robots_noindex_and_clean_canonical(self):
        with self._clean_production_env():
            response = self.client.get("/search?q=kashmir")
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn('<meta name="robots" content="noindex, follow"', html)
            canonical = re.search(r'<link rel="canonical" href="([^"]+)"', html)
            self.assertIsNotNone(canonical, "missing canonical")
            self.assertEqual(canonical.group(1), f"{PRODUCTION}/search")

    def test_safe_next_only_allows_same_site_paths(self):
        valid = "/stories/himal-nagrai#reflections"
        self.assertEqual(app_module._safe_next(valid), valid)
        self.assertEqual(app_module._safe_next("/profile?tab=dates"), "/profile?tab=dates")
        for bad in (
            "https://evil.example/",
            "//evil.example/path",
            "/\\evil.example/path",
            "javascript:alert(1)",
            "/stories\r\nSet-Cookie: injected=1",
            "/stories\nnext",
            "",
        ):
            with self.subTest(value=bad):
                self.assertEqual(app_module._safe_next(bad), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
