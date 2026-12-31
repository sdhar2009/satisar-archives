"""Regression checks for the launch wave: calendar, corrections, media, sharing.

Run from the repository root:

    python test_regressions.py

Every check uses a throwaway data directory and Flask's own test client; the
real databases, storage bucket and mail relay are never touched. The suite is
deliberately standalone (no pytest) so it runs beside test_controls.py and
test_profile_otp.py with the same command shape.
"""

import html as html_lib
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ["SATISAR_DATA_DIR"] = tempfile.mkdtemp(prefix="satisar-regressions-")
os.environ.setdefault("BASE_URL", "http://localhost")

import app as app_module  # noqa: E402

CSRF = "regressions-csrf-token"
SENT = []
CHECKS = []


def _capture_email(to_email, subject, body_text, kind="general"):
    SENT.append((to_email, subject, body_text, kind))
    return "smtp"


app_module._send_email = _capture_email


def check(label, condition, detail=""):
    if not condition:
        raise AssertionError(f"{label}: {detail}")
    CHECKS.append(label)
    print(f"  ok  {label}")


def css_rule(css_text, selector):
    match = re.search(
        r"(?:^|[\r\n])\s*" + re.escape(selector) + r"\s*\{([^}]*)\}",
        css_text,
        re.S,
    )
    return match.group(1) if match else ""


def code_for(email):
    for to, _subject, body, _kind in reversed(SENT):
        if to == email:
            match = re.search(r"\b(\d{6})\b", body)
            if match:
                return match.group(1)
    raise AssertionError(f"no code for {email}")


def rows(sql, params=(), db="community"):
    if db == "community":
        conn = app_module._connect_community()
    elif db == "trinity":
        conn = app_module._sqlite_connect(app_module.TRINITY_DB_PATH)
    else:
        conn = app_module._connect_contributions()
    try:
        return [dict(row) for row in conn.execute(sql, params)]
    finally:
        conn.close()


def make_member(email, handle, display, visitor_id):
    client = app_module.app.test_client()
    client.set_cookie("satisar_csrf", CSRF)
    client.set_cookie("satisar_vid", app_module._sign_visitor_id(visitor_id))
    client.post("/auth/send-code", json={"email": email, "action": "register"},
                headers={"X-CSRF-Token": CSRF})
    code = code_for(email)
    client.post("/auth/verify-code", json={"email": email, "code": code},
                headers={"X-CSRF-Token": CSRF})
    created = client.post("/profile", data={
        "csrf_token": CSRF, "display_name": display, "handle": handle,
        "password": "a-long-test-password-123", "email": email,
        "bio": "For the regression suite.", "is_public": "1",
        "verification_code": code,
    })
    assert created.status_code == 200, created.status_code
    return client


def first_plain_archive():
    return next(
        story for story in app_module.RECORDED_ARCHIVE_STORIES
        if story["id"] not in app_module.ARCHIVE_FOLKTALE_REDIRECTS
    )


def og_tags(html):
    def content(prop):
        match = re.search(
            r'<meta property="%s" content="([^"]*)"' % re.escape(prop), html
        )
        return html_lib.unescape(match.group(1)).strip() if match else ""

    def named(name):
        match = re.search(
            r'<meta name="%s" content="([^"]*)"' % re.escape(name), html
        )
        return html_lib.unescape(match.group(1)).strip() if match else ""

    canonical = re.search(r'<link rel="canonical" href="([^"]*)"', html)
    return {
        "title": content("og:title"),
        "description": content("og:description"),
        "image": content("og:image"),
        "image_width": content("og:image:width"),
        "image_height": content("og:image:height"),
        "image_alt": content("og:image:alt"),
        "url": content("og:url"),
        "type": content("og:type"),
        "site_name": content("og:site_name"),
        "twitter_card": named("twitter:card"),
        "twitter_title": named("twitter:title"),
        "twitter_description": named("twitter:description"),
        "twitter_image": named("twitter:image"),
        "canonical": html_lib.unescape(canonical.group(1)).strip() if canonical else "",
    }


def main():
    member = make_member("wave@example.com", "wave_one", "Wave One", "vid-wave-0001")
    keeper = app_module.app.test_client()
    keeper.set_cookie("satisar_csrf", CSRF)
    login = keeper.post("/admin/login", data={
        "csrf_token": CSRF, "key": app_module._admin_key(), "next": "/review",
    })
    assert login.status_code in (302, 303), login.status_code

    print("\n1. Calendar and Navreh invariants")
    calendar = json.loads(
        (Path(__file__).resolve().parent / "calendar_multiyear.json").read_text(encoding="utf-8")
    )
    navreh = [
        row for row in calendar
        if "navreh" in (row.get("name") or "").lower()
        or "kashmiri new year" in (row.get("name") or "").lower()
    ]
    check("five genuine Navreh dates are curated", len(navreh) == 5, len(navreh))
    check(
        "no monthly Navreh entry anywhere in the data",
        all(row["date"][5:7] in ("03", "04") for row in navreh),
        [row["date"] for row in navreh],
    )
    expected = ["2026-03-19", "2027-04-07", "2028-03-27", "2029-04-14", "2030-04-04"]
    check("Navreh dates span 2026-2030", sorted(row["date"] for row in navreh) == expected,
          sorted(row["date"] for row in navreh))
    check(
        "every Navreh entry is Chaitra Shukla Pratipada",
        all("chaitra" in (row.get("name") or "").lower()
            and "shukla" in (row.get("tithi") or "").lower()
            and "prathama" in (row.get("tithi") or "").lower() for row in navreh),
        [(row.get("name"), row.get("tithi")) for row in navreh],
    )

    ics = member.get("/calendar.ics")
    check("the calendar feed answers", ics.status_code == 200, ics.status_code)
    ics_text = ics.get_data(as_text=True)
    check("the feed is a valid VCALENDAR", ics_text.startswith("BEGIN:VCALENDAR")
          and ics_text.rstrip().endswith("END:VCALENDAR"))
    check("every VEVENT is closed", ics_text.count("BEGIN:VEVENT") == ics_text.count("END:VEVENT"))
    starts = set(re.findall(r"DTSTART;VALUE=DATE:(\d{8})", ics_text))
    navreh_starts = {row["date"].replace("-", "") for row in navreh}
    check("all five Navreh dates are in the feed", navreh_starts <= starts, sorted(navreh_starts))
    check("the feed carries no false Chaitra label",
          "Chaitra Nav Varsh" not in ics_text)

    festivals = member.get("/festivals").get_data(as_text=True)
    check("festivals lists all five Navreh dates", "5 dates" in festivals)
    check("festivals names the next Navreh", "Navreh" in festivals)

    home = member.get("/").get_data(as_text=True)
    import datetime
    if datetime.date.today().month not in (3, 4):
        check("home does not surface Navreh outside spring", "Navreh" not in home)

    print("\n2. Reader corrections")
    entry = first_plain_archive()
    before = next(
        row for row in app_module._trinity_records("stories") if row["id"] == entry["id"]
    )["title"]
    approved_title = "A corrected title for the regression suite."
    sent = member.post("/suggest", data={
        "csrf_token": CSRF, "target": f"stories:{entry['id']}", "field_name": "title",
        "suggested_value": approved_title,
        "rationale": "Regression check.", "contributor_name": "Wave One",
        "email": "wave@example.com",
    })
    check("a suggestion is accepted", sent.status_code in (200, 302), sent.status_code)
    pending = rows("select * from correction_suggestions where status = 'pending' order by created_at desc",
                   db="trinity")
    check("the suggestion is stored, not just flashed", bool(pending))
    decision = keeper.post(f"/review/corrections/{pending[0]['id']}/status",
                           data={"csrf_token": CSRF, "status": "approved"})
    check("the keeper can approve", decision.status_code in (200, 302), decision.status_code)
    after = next(
        row for row in app_module._trinity_records("stories") if row["id"] == entry["id"]
    )["title"]
    check("approval updates live content", after == approved_title, after)

    rejected_title = "This title must never reach the archive."
    member.post("/suggest", data={
        "csrf_token": CSRF, "target": f"stories:{entry['id']}", "field_name": "title",
        "suggested_value": rejected_title,
        "contributor_name": "Wave One",
    })
    pending = rows("select * from correction_suggestions where status = 'pending' order by created_at desc",
                   db="trinity")
    keeper.post(f"/review/corrections/{pending[0]['id']}/status",
                data={"csrf_token": CSRF, "status": "rejected"})
    after_reject = next(
        row for row in app_module._trinity_records("stories") if row["id"] == entry["id"]
    )["title"]
    check("rejection leaves content untouched", after_reject == approved_title, after_reject)
    check("the rejection is recorded",
          rows("select status from correction_suggestions where id = ?", (pending[0]["id"],),
               db="trinity")[0]["status"] == "rejected")

    print("\n2b. Suggestion JSON submit, draft handling and storage errors")
    json_reply = member.post(
        "/suggest",
        json={
            "target": f"stories:{entry['id']}", "field_name": "title",
            "suggested_value": "A JSON-submitted title correction.",
            "rationale": "Checks the fetch flow.", "contributor_name": "Wave One",
            "email": "wave@example.com",
        },
        headers={"X-CSRF-Token": CSRF, "Accept": "application/json"},
    )
    json_payload = json_reply.get_json(silent=True) or {}
    check("the JSON suggestion route answers ok",
          json_reply.status_code == 200 and json_payload.get("ok") is True,
          (json_reply.status_code, json_payload))
    check("the JSON suggestion carries a confirmation message",
          "archive team" in (json_payload.get("message") or "").lower(),
          json_payload.get("message"))
    json_stored = rows("select * from correction_suggestions where suggested_value = ?",
                       ("A JSON-submitted title correction.",), db="trinity")
    check("the JSON suggestion commits to the correction table", bool(json_stored))

    before_bad = len(rows("select id from correction_suggestions", db="trinity"))
    bad_reply = member.post(
        "/suggest",
        json={"target": f"stories:{entry['id']}", "field_name": "title",
              "suggested_value": "x", "contributor_name": ""},
        headers={"X-CSRF-Token": CSRF, "Accept": "application/json"},
    )
    bad_payload = bad_reply.get_json(silent=True) or {}
    check("a validation failure returns JSON errors and stores nothing",
          bad_reply.status_code == 400 and bad_payload.get("ok") is False
          and bool(bad_payload.get("errors"))
          and len(rows("select id from correction_suggestions", db="trinity")) == before_bad,
          (bad_reply.status_code, bad_payload))

    old_url = app_module.DATABASE_URL
    old_connect_pg = app_module._postgres_connect
    old_backoff = app_module._POSTGRES_BACKOFF_UNTIL
    old_secret = os.environ.get("APP_SECRET_KEY")
    current_secret = app_module._app_secret().decode("utf-8")
    before_fail = len(rows("select id from correction_suggestions", db="trinity"))

    def _fail_postgres():
        raise RuntimeError("simulated Supabase outage")

    try:
        app_module.DATABASE_URL = "postgresql://unit-test"
        os.environ["APP_SECRET_KEY"] = current_secret
        app_module._POSTGRES_BACKOFF_UNTIL = 0.0
        app_module._postgres_connect = _fail_postgres
        failed_reply = member.post(
            "/suggest",
            json={
                "target": f"stories:{entry['id']}", "field_name": "title",
                "suggested_value": "Must never fall back to ephemeral SQLite.",
                "contributor_name": "Wave One",
            },
            headers={"X-CSRF-Token": CSRF, "Accept": "application/json"},
        )
        failed_payload = failed_reply.get_json(silent=True) or {}
        after_fail = len(rows("select id from correction_suggestions", db="trinity"))
    finally:
        app_module.DATABASE_URL = old_url
        app_module._postgres_connect = old_connect_pg
        app_module._POSTGRES_BACKOFF_UNTIL = old_backoff
        if old_secret is None:
            os.environ.pop("APP_SECRET_KEY", None)
        else:
            os.environ["APP_SECRET_KEY"] = old_secret
    check("a storage failure is reported instead of hidden by SQLite fallback",
          failed_reply.status_code == 502 and failed_payload.get("ok") is False
          and bool(failed_payload.get("errors")) and after_fail == before_fail,
          (failed_reply.status_code, failed_payload, after_fail, before_fail))

    class _FakeCorrectionConnection:
        def __init__(self):
            self.calls = []
            self.committed = False
            self.rolled_back = False
            self.closed = False

        def execute(self, query, parameters=None):
            self.calls.append((query, parameters))
            return self

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    fake_conn = _FakeCorrectionConnection()
    old_connect_corrections = app_module._connect_corrections
    try:
        app_module._connect_corrections = lambda require_postgres=False: fake_conn
        app_module._store_correction_suggestion(
            "id-check", "stories", "story-1", "Story", "title", "Old",
            "New", "Why", "Wave One", None,
        )
    finally:
        app_module._connect_corrections = old_connect_corrections
    check("the correction writer inserts, commits and closes",
          fake_conn.committed and fake_conn.closed and not fake_conn.rolled_back
          and fake_conn.calls and "insert into correction_suggestions" in fake_conn.calls[0][0]
          and fake_conn.calls[0][1][0] == "id-check" and fake_conn.calls[0][1][6] == "New",
          fake_conn.calls)

    suggest_html = member.get("/suggest").get_data(as_text=True)
    check("the suggest form uses its own draft handler",
          "data-suggest-form" in suggest_html and "data-draft-managed" in suggest_html)
    check("the suggest page has a draft notice, status line and script",
          "data-draft-pill" in suggest_html and "data-suggest-status" in suggest_html
          and "/static/js/suggest.js" in suggest_html)
    site_js = (Path(__file__).resolve().parent / "static" / "js" / "site.js").read_text(encoding="utf-8")
    check("site.js skips forms that manage their own draft",
          "hasAttribute('data-draft-managed')" in site_js)
    draft_section = site_js[site_js.index("// B. Universal Form Draft Auto-Save"):]
    check("a successful community composer submission clears its draft before restore",
          "window.location.search).has('posted')" in draft_section
          and draft_section.index("window.location.search).has('posted')")
          < draft_section.index("forms.forEach(function(form, idx)")
          and "url_for(\"community\", posted=1)" in
          (Path(__file__).resolve().parent / "app.py").read_text(encoding="utf-8"))
    check("shared AJAX forms clear drafts only on success",
          "window.satisarClearDraft(noteForm)" in site_js
          and "window.satisarClearDraft(dateForm)" in site_js
          and "window.satisarClearDraft(reflectionForm)" in
          (Path(__file__).resolve().parent / "static" / "js" / "story-interactions.js").read_text(encoding="utf-8"))
    suggest_js = (Path(__file__).resolve().parent / "static" / "js" / "suggest.js").read_text(encoding="utf-8")
    check("suggest.js clears the draft before resetting the form on success",
          bool(re.search(r"clearDraft\(\);\s*form\.reset\(\);\s*say\(result\.message", suggest_js)))
    check("suggest.js keeps the draft when validation or storage fails",
          suggest_js.count("saveDraft();") >= 2
          and bool(re.search(r"catch \(error\) \{\s*// Validation, network or storage failure: keep the draft intact\.\s*saveDraft\(\);", suggest_js)))
    check("suggest.js clears the saved draft on the no-JS sent page",
          "if (sentPage)" in suggest_js and "clearLegacyDrafts" in suggest_js)

    conn = app_module._sqlite_connect(app_module.TRINITY_DB_PATH)
    try:
        conn.execute(
            """insert into correction_suggestions
               (id, target_table, target_id, target_label, field_name, current_value,
                suggested_value, contributor_name)
               values (?,?,?,?,?,?,?,?)""",
            ("missing-target-1", "stories", "no-such-story", "Missing", "title",
             "", "An orphaned correction", "Wave One"),
        )
        conn.commit()
    finally:
        conn.close()
    orphan = keeper.post("/review/corrections/missing-target-1/status",
                         data={"csrf_token": CSRF, "status": "approved"})
    check("a missing target does not explode", orphan.status_code in (200, 302), orphan.status_code)
    check("a missing target stays pending and unapplied",
          rows("select status, reviewed_at from correction_suggestions where id = ?",
               ("missing-target-1",), db="trinity")[0]["status"] == "pending")

    # Leave the throwaway database tidy even though it is discarded.
    conn = app_module._sqlite_connect(app_module.TRINITY_DB_PATH)
    try:
        conn.execute("update stories set title = ? where id = ?", (before, entry["id"]))
        conn.commit()
    finally:
        conn.close()

    print("\n3. PostgreSQL parity of the correction schema")
    from app import COMMUNITY_SCHEMA, _PostgresConnection, _postgres_schema_script
    table = re.search(
        r"create table if not exists correction_suggestions.*?\n\);",
        COMMUNITY_SCHEMA, re.S | re.I,
    )
    check("the correction table exists in the shared schema", bool(table))
    translated = _PostgresConnection._sql(table.group(0))
    check("no SQLite strftime survives translation", "strftime" not in translated.lower(), translated[:200])
    check("no SQLite autoincrement survives translation",
          "autoincrement" not in translated.lower())
    check("the default timestamp becomes Postgres to_char", "to_char" in translated)
    check("the translated DDL has no leftover ? placeholders", "?" not in translated)
    index = re.search(
        r"create index if not exists idx_correction_suggestions_status.*?;",
        COMMUNITY_SCHEMA, re.S | re.I,
    )
    check("the correction index translates cleanly",
          index is not None and "?" not in _PostgresConnection._sql(index.group(0)))
    script = _postgres_schema_script()
    check("the whole appdata schema is Postgres-safe",
          "correction_suggestions" in script and "strftime" not in script.lower()
          and "autoincrement" not in script.lower())

    print("\n4. Avatar resize and metadata stripping")
    from PIL import Image
    original_images_enabled = app_module._images_enabled
    original_upload = app_module._storage_upload
    original_delete = app_module._storage_delete
    captured = {}
    try:
        app_module._images_enabled = lambda: True
        app_module._storage_upload = lambda path, payload: (
            captured.update(path=path, payload=payload) or True
        )
        source = Image.new("RGB", (1000, 800), (120, 40, 30))
        exif = Image.Exif()
        exif[0x0112] = 6  # rotate on display — the uploader must normalise it
        buffer = BytesIO()
        source.save(buffer, format="JPEG", exif=exif)
        uploaded = member.post(
            "/profile",
            data={"csrf_token": CSRF, "display_name": "Wave One",
                  "handle": "wave_one",
                  "avatar_image": (BytesIO(buffer.getvalue()), "me.jpg")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        check("profile photo saves with the profile", uploaded.status_code == 200,
              uploaded.get_data(as_text=True)[:160])
        first_avatar = captured.get("path", "")
        check("avatar is filed under profiles/", first_avatar.startswith("profiles/"),
              first_avatar)
        stored = Image.open(BytesIO(captured["payload"]))
        check("avatar is resized to PROFILE_AVATAR_EDGE",
              max(stored.size) == app_module.PROFILE_AVATAR_EDGE, stored.size)
        check("EXIF metadata is stripped", len(stored.getexif()) == 0, dict(stored.getexif()))
        check("the new avatar path is saved",
              rows("select avatar_path from profiles where handle = ?",
                   ("wave_one",))[0]["avatar_path"] == first_avatar)

        deleted = []
        app_module._storage_delete = lambda path: deleted.append(path) or None
        replacement = Image.new("RGB", (700, 700), (40, 80, 120))
        second_buffer = BytesIO()
        replacement.save(second_buffer, format="PNG")
        replaced = member.post(
            "/profile",
            data={"csrf_token": CSRF, "display_name": "Wave One",
                  "handle": "wave_one",
                  "avatar_image": (BytesIO(second_buffer.getvalue()), "new.png")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        check("a replacement photo saves", replaced.status_code == 200,
              replaced.get_data(as_text=True)[:160])
        check("the replaced avatar is deleted", first_avatar in deleted, deleted)
        second_avatar = rows(
            "select avatar_path from profiles where handle = ?", ("wave_one",)
        )[0]["avatar_path"]
        check("the replacement path is saved", second_avatar != first_avatar, second_avatar)

        removed = member.post(
            "/profile/photo/remove", data={"csrf_token": CSRF},
            headers={"X-CSRF-Token": CSRF},
        )
        check("removing the photo redirects", removed.status_code in (200, 302),
              removed.status_code)
        check("the removed avatar is deleted", second_avatar in deleted, deleted)
        check("the profile no longer names an avatar",
              rows("select avatar_path from profiles where handle = ?",
                   ("wave_one",))[0]["avatar_path"] is None)
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._storage_upload = original_upload

    print("\n5. Contribution photographs upload only on submit")
    submitted_paths = []
    removed_paths = []
    try:
        app_module._images_enabled = lambda: True
        app_module._storage_upload = lambda path, payload: (
            submitted_paths.append(path) or True
        )
        app_module._storage_delete = lambda path: removed_paths.append(path) or None
        first_photo = Image.new("RGB", (640, 480), (90, 120, 60))
        second_photo = Image.new("RGB", (480, 640), (30, 60, 120))
        first_bytes = BytesIO()
        second_bytes = BytesIO()
        first_photo.save(first_bytes, format="PNG")
        second_photo.save(second_bytes, format="PNG")
        title = "Photographs arrive with the form"
        response = member.post(
            "/api/contributions",
            data={
                "csrf_token": CSRF,
                "contributorName": "Wave One",
                "email": "wave@example.com",
                "storyTitle": title,
                "category": app_module.CONTRIBUTION_CATEGORIES[0],
                "storyText": "A memory long enough to pass the contribution minimum length.",
                "submissionConsent": "true",
                "images": [
                    (BytesIO(first_bytes.getvalue()), "one.png"),
                    (BytesIO(second_bytes.getvalue()), "two.png"),
                ],
            },
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        check("photos submit with the contribution", response.status_code in (200, 201),
              response.get_data(as_text=True)[:160])
        check("both photos are stored under stories/",
              len(submitted_paths) == 2 and all(
                  path.startswith("stories/") for path in submitted_paths
              ), submitted_paths)
        saved = rows(
            "select id, image_path, image_paths from story_contributions where story_title = ?",
            (title,), db="contributions",
        )
        check("the contribution keeps every uploaded path",
              len(saved) == 1 and json.loads(saved[0]["image_paths"]) == submitted_paths,
              saved)
        check("the legacy image_path names the first photo",
              saved and saved[0]["image_path"] == submitted_paths[0], saved)
        if saved:
            deleted = keeper.post(
                f"/review/{saved[0]['id']}/delete", data={"csrf_token": CSRF}
            )
            check("the uploaded contribution is deleted", deleted.status_code in (200, 302),
                  deleted.status_code)
            check("its uploaded photos are deleted too",
                  all(path in removed_paths for path in submitted_paths), removed_paths)
            check("no row still names the photos",
                  not rows("select 1 from story_contributions where id = ?",
                           (saved[0]["id"],), db="contributions"))
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._storage_upload = original_upload
        app_module._storage_delete = original_delete

    print("\n5b. Member Memories page and contribution photo upload")
    from PIL import Image as _ContributionImage
    original_images_enabled = app_module._images_enabled
    original_upload = app_module._storage_upload
    original_delete = app_module._storage_delete
    original_supabase_url = os.environ.get("SUPABASE_URL")
    photo_paths = []
    deleted_photo_paths = []
    try:
        app_module._images_enabled = lambda: True
        app_module._storage_upload = lambda path, payload: (
            photo_paths.append(path) or True
        )
        app_module._storage_delete = lambda path: deleted_photo_paths.append(path) or None
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        memories_guest = app_module.app.test_client()
        memories_guest.set_cookie("satisar_csrf", CSRF)

        contribute_html = member.get("/contribute").get_data(as_text=True)
        check("/contribute offers an optional photo upload and caption",
              'name="photo"' in contribute_html
              and 'name="photo_caption"' in contribute_html
              and 'accept="image/jpeg,image/png,image/webp"' in contribute_html)
        check("/contribute links to published member memories",
              'href="/memories"' in contribute_html
              and "View published memories" in contribute_html)

        png = _ContributionImage.new("RGB", (320, 240), (120, 80, 40))
        png_bytes = BytesIO()
        png.save(png_bytes, format="PNG")
        title_with_photo = "Member memory with a photo 28"
        photo_response = member.post(
            "/api/contributions",
            data={
                "csrf_token": CSRF,
                "contributorName": "Wave One",
                "storyTitle": title_with_photo,
                "category": "Places",
                "storyText": "A memory about an old lane and the temple at its end.\n\nThe second paragraph lives only on the full memory page.",
                "submissionConsent": "true",
                "publicationPermission": "true",
                "photo_caption": "The old lane near our house, 1974",
                "photo": (BytesIO(png_bytes.getvalue()), "old-lane.png"),
            },
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        check("a contribution with a photo saves",
              photo_response.status_code in (200, 201),
              photo_response.get_data(as_text=True)[:200])
        check("the contribution photo travels to contributions/<uuid>.webp",
              len(photo_paths) == 1
              and photo_paths[0].startswith("contributions/")
              and photo_paths[0].endswith(".webp"),
              photo_paths)
        photo_saved = rows(
            "select * from story_contributions where story_title = ?",
            (title_with_photo,), db="contributions",
        )
        check("the photo path and caption are stored on the contribution",
              len(photo_saved) == 1
              and photo_saved[0]["photo_path"] == (photo_paths[0] if photo_paths else None)
              and photo_saved[0]["photo_caption"] == "The old lane near our house, 1974",
              photo_saved)
        if photo_saved:
            photo_id = photo_saved[0]["id"]
            review_html = keeper.get("/review").get_data(as_text=True)
            check("the review desk previews the uploaded contribution photo",
                  (photo_paths[0] if photo_paths else "photo-missing") in review_html
                  and "The old lane near our house, 1974" in review_html)
            approved_photo = keeper.post(
                f"/review/{photo_id}/status",
                data={"csrf_token": CSRF, "status": "approved"},
            )
            check("the photo contribution can be approved",
                  approved_photo.status_code in (200, 302), approved_photo.status_code)
            memories_html = memories_guest.get("/memories").get_data(as_text=True)
            check("/memories shows the approved photo entry with its caption",
                  title_with_photo in memories_html
                  and "The old lane near our house, 1974" in memories_html
                  and (photo_paths[0] if photo_paths else "photo-missing") in memories_html
                  and 'loading="lazy"' in memories_html)
            check("/memories photo banner links to its full memory page",
                  f'href="/memories/{photo_id}"' in memories_html
                  and "Read memory" in memories_html
                  and "memory-card-link" in memories_html
                  and "memory-banner-card has-photo" in memories_html
                  and "memory-banner-body" in memories_html
                  and "memories-photo-grid" not in memories_html
                  and "memories-rows" not in memories_html)
            detail_page = memories_guest.get(f"/memories/{photo_id}")
            detail_html = detail_page.get_data(as_text=True)
            check("an approved memory detail page returns 200",
                  detail_page.status_code == 200, detail_page.status_code)
            check("the memory detail page shows the full untruncated text",
                  "The second paragraph lives only on the full memory page." in detail_html
                  and "The second paragraph lives only on the full memory page." not in memories_html)
            check("the memory detail page shows the photo, caption and back link",
                  (photo_paths[0] if photo_paths else "photo-missing") in detail_html
                  and "The old lane near our house, 1974" in detail_html
                  and "Back to Member Memories" in detail_html)
            check("the memory detail page shows its credit and date row",
                  "memory-detail-meta" in detail_html
                  and "memory-detail-badge" in detail_html)
            check("the memory detail page has the editorial feature layout and utilities",
                  "memory-feature-grid" in detail_html
                  and "memory-feature-prose" in detail_html
                  and "data-reading-progress" in detail_html
                  and "data-memory-share" in detail_html
                  and "data-memory-print" in detail_html)
            check("the memory detail photo has a click-to-zoom dialog plate",
                  "data-plate-zoom" in detail_html
                  and "data-plate-dialog" in detail_html)
            check("the memory detail shows a human date and reading time",
                  bool(re.search(r"\d{1,2} [A-Z][a-z]+ \d{4}", detail_html))
                  and "min read" in detail_html)
            check("an anonymous memory detail leaks no handle link",
                  "/u/" not in detail_html
                  and "@wave_one" not in detail_html
                  and "memory-contributor-linked" not in detail_html)
            filtered_html = memories_guest.get("/memories?filter=places").get_data(as_text=True)
            check("/memories filter pills narrow to Temples & Places",
                  title_with_photo in filtered_html
                  and "Temples &amp; Places" in filtered_html)
            keeper.post(f"/review/{photo_id}/delete", data={"csrf_token": CSRF})

        no_photo_title = "Member memory without a photo 28"
        no_photo = member.post(
            "/api/contributions",
            json={
                "contributorName": "Wave One",
                "storyTitle": no_photo_title,
                "category": "Family & home",
                "storyText": "A plain written memory that has no photograph attached.",
                "submissionConsent": True,
                "publicationPermission": True,
            },
            headers={"X-CSRF-Token": CSRF},
        )
        check("a contribution without a photo still saves",
              no_photo.status_code == 201, no_photo.get_data(as_text=True)[:200])
        no_photo_rows = rows(
            "select * from story_contributions where story_title = ?",
            (no_photo_title,), db="contributions",
        )
        check("a contribution without a photo leaves photo_path empty",
              len(no_photo_rows) == 1 and not no_photo_rows[0]["photo_path"],
              no_photo_rows)
        if no_photo_rows:
            keeper.post(
                f"/review/{no_photo_rows[0]['id']}/status",
                data={"csrf_token": CSRF, "status": "approved"},
            )
            text_memories_html = memories_guest.get("/memories").get_data(as_text=True)
            check("/memories renders a text-only approved memory as the same banner card",
                  no_photo_title in text_memories_html
                  and "memory-banner-card" in text_memories_html
                  and "memory-banner-body" in text_memories_html
                  and "memory-row" not in text_memories_html
                  and "memories-photo-grid" not in text_memories_html
                  and "memories-rows" not in text_memories_html)
            text_id = no_photo_rows[0]["id"]
            check("/memories text banner links to its full memory page",
                  f'href="/memories/{text_id}"' in text_memories_html
                  and "memory-banner-card" in text_memories_html)
            text_detail = memories_guest.get(f"/memories/{text_id}")
            text_detail_html = text_detail.get_data(as_text=True)
            check("a text-only memory detail page returns 200 with its full text",
                  text_detail.status_code == 200
                  and "A plain written memory that has no photograph attached." in text_detail_html,
                  text_detail.status_code)
            check("a text-only anonymous memory detail leaks no handle link",
                  "/u/" not in text_detail_html
                  and "@wave_one" not in text_detail_html)
            keeper.post(f"/review/{text_id}/delete", data={"csrf_token": CSRF})

        handle_title = "Handle credited member memory 28"
        handle_response = member.post(
            "/api/contributions",
            json={
                "contributorName": "Wave One",
                "storyTitle": handle_title,
                "category": "Places",
                "storyText": "A memory shared with public handle credit.\n\n1. The First Exodus (14th Century)\n\nThe second section keeps its heading and lead-in.",
                "submissionConsent": True,
                "publicationPermission": True,
                "include_name": True,
                "include_handle": True,
            },
            headers={"X-CSRF-Token": CSRF},
        )
        handle_rows = rows(
            "select * from story_contributions where story_title = ?",
            (handle_title,), db="contributions",
        )
        check("a handle-credited contribution saves",
              handle_response.status_code == 201 and len(handle_rows) == 1,
              (handle_response.status_code, handle_rows[:1]))
        if handle_response.status_code == 201 and handle_rows:
            handle_id = handle_rows[0]["id"]
            wave_profile = rows(
                "select visitor_id from profiles where handle = 'wave_one'"
            )[0]
            check("a handle-credited contribution stores the profile link",
                  handle_rows[0]["contributor_handle"] == "wave_one"
                  and handle_rows[0]["contributor_visitor_id"] == wave_profile["visitor_id"],
                  handle_rows[0])
            keeper.post(f"/review/{handle_id}/status",
                        data={"csrf_token": CSRF, "status": "approved"})
            handle_detail = memories_guest.get(f"/memories/{handle_id}")
            handle_html = handle_detail.get_data(as_text=True)
            check("a handle-credited memory detail returns 200",
                  handle_detail.status_code == 200, handle_detail.status_code)
            check("a handle-credited memory links to the contributor profile",
                  'href="/u/wave_one"' in handle_html
                  and "@wave_one" in handle_html
                  and "memory-contributor-linked" in handle_html
                  and "View profile" in handle_html)
            check("the contributor card shows avatar, date and keeper review note",
                  "memory-contributor-avatar" in handle_html
                  and "Reviewed by a keeper" in handle_html
                  and "Share your own memory" in handle_html)
            check("numbered section openings render as an escaped heading",
                  "memory-section-heading" in handle_html
                  and "memory-section-number" in handle_html
                  and "The First Exodus (14th Century)" in handle_html)
            check("memory detail matches the story header and utility strip",
                  "archive-story-header" in handle_html
                  and "archive-story-breadcrumb" in handle_html
                  and "reader-tools-strip" in handle_html
                  and "data-reader-tools" in handle_html)
            check("memory detail has one bottom navigation row and no drop cap",
                  handle_html.count("Back to Member Memories") == 1
                  and "Share a memory" in handle_html
                  and "memory-detail-footer" not in handle_html
                  and "memory-detail-back" not in handle_html
                  and "memory-opening" not in handle_html)
            keeper.post(f"/review/{handle_id}/delete", data={"csrf_token": CSRF})

        name_title = "Name only member memory 28"
        name_response = member.post(
            "/api/contributions",
            json={
                "contributorName": "Name Only Contributor",
                "storyTitle": name_title,
                "category": "Family & home",
                "storyText": "A memory shared with name credit only and no handle.",
                "submissionConsent": True,
                "publicationPermission": True,
                "include_name": True,
                "include_handle": False,
            },
            headers={"X-CSRF-Token": CSRF},
        )
        name_rows = rows(
            "select * from story_contributions where story_title = ?",
            (name_title,), db="contributions",
        )
        if name_response.status_code == 201 and name_rows:
            name_id = name_rows[0]["id"]
            keeper.post(f"/review/{name_id}/status",
                        data={"csrf_token": CSRF, "status": "approved"})
            name_detail = memories_guest.get(f"/memories/{name_id}")
            name_html = name_detail.get_data(as_text=True)
            check("a name-only memory shows its static credit without a handle",
                  name_detail.status_code == 200
                  and "Name Only Contributor" in name_html
                  and "/u/wave_one" not in name_html
                  and "@wave_one" not in name_html
                  and "memory-contributor-static" in name_html)
            keeper.post(f"/review/{name_id}/delete", data={"csrf_token": CSRF})

        pending_title = "Pending memory that stays private 28"
        pending_response = member.post(
            "/api/contributions",
            json={
                "contributorName": "Wave One",
                "storyTitle": pending_title,
                "category": "Family & home",
                "storyText": "A submitted memory that has not been approved yet.",
                "submissionConsent": True,
                "publicationPermission": True,
            },
            headers={"X-CSRF-Token": CSRF},
        )
        pending_rows = rows(
            "select * from story_contributions where story_title = ?",
            (pending_title,), db="contributions",
        )
        if pending_response.status_code == 201 and pending_rows:
            pending_id = pending_rows[0]["id"]
            pending_detail = memories_guest.get(f"/memories/{pending_id}")
            check("an unapproved submission cannot be opened on /memories/<id>",
                  pending_detail.status_code == 404
                  and pending_title not in pending_detail.get_data(as_text=True),
                  pending_detail.status_code)
            keeper.post(f"/review/{pending_id}/delete", data={"csrf_token": CSRF})
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._storage_upload = original_upload
        app_module._storage_delete = original_delete
        if original_supabase_url is None:
            os.environ.pop("SUPABASE_URL", None)
        else:
            os.environ["SUPABASE_URL"] = original_supabase_url
        for rate_key in [k for k in list(app_module._rate_log)
                         if str(k).startswith("contribution:")]:
            app_module._rate_log.pop(rate_key, None)

    print("\n6. Deleting a submission clears every photograph")
    legacy = "stories/" + "a" * 32 + ".webp"
    extra = "stories/" + "b" * 32 + ".webp"
    conn = app_module._connect_contributions()
    try:
        conn.execute(
            """insert into story_contributions
               (id, contributor_name, story_title, category, story_text,
                submission_consent, publication_consent, publication_permission,
                attribution_ok, image_path, image_paths)
               values (?,?,?,?,?,?,?,?,?,?,?)""",
            ("del-regression", "Wave One", "Photos to clear", "Family & home",
             "A memory whose photographs must be removed with it.",
             1, 1, 0, 0, legacy, json.dumps([extra, legacy])),
        )
        conn.commit()
    finally:
        conn.close()
    deleted = []
    try:
        app_module._images_enabled = lambda: True
        app_module._storage_delete = lambda path: deleted.append(path) or None
        response = keeper.post("/review/del-regression/delete", data={"csrf_token": CSRF})
        check("deleting a submission redirects", response.status_code in (200, 302),
              response.status_code)
        check("legacy image_path is removed", legacy in deleted, deleted)
        check("every image_paths entry is removed", extra in deleted, deleted)
        check("the submission row is gone",
              not rows("select 1 from story_contributions where id = ?",
                       ("del-regression",), db="contributions"))
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._storage_delete = original_delete

    import urllib.request
    original_urlopen = urllib.request.urlopen

    def _missing(*_args, **_kwargs):
        raise OSError("object already gone")

    original_base = os.environ.get("SUPABASE_URL")
    try:
        os.environ["SUPABASE_URL"] = "http://localhost"
        app_module._images_enabled = lambda: True
        urllib.request.urlopen = _missing
        app_module._storage_delete("stories/" + "c" * 32 + ".webp")
        check("a missing storage object never blocks a delete", True)
    finally:
        urllib.request.urlopen = original_urlopen
        app_module._images_enabled = original_images_enabled
        if original_base is None:
            os.environ.pop("SUPABASE_URL", None)
        else:
            os.environ["SUPABASE_URL"] = original_base

    print("\n7. Sharing metadata and error pages")
    for path in ("/", "/stories", "/places", "/calendar",
                 "/contribute", "/impact", "/about"):
        page = member.get(path)
        check(f"{path} answers", page.status_code == 200, page.status_code)
        tags = og_tags(page.get_data(as_text=True))
        check(f"{path} has og:title", bool(tags["title"]), tags)
        check(f"{path} has og:description", bool(tags["description"]), tags)
        check(f"{path} has an absolute og:image", tags["image"].startswith("http"),
              tags["image"])
        check(f"{path} declares a card type",
              tags["type"] in ("website", "article"), tags["type"])
    page = member.get("/stories/archive/" + first_plain_archive()["id"])
    tags = og_tags(page.get_data(as_text=True))
    check("archive story previews as an article", tags["type"] == "article", tags)
    check("archive story has an absolute share image", tags["image"].startswith("http"),
          tags["image"])
    check("twitter card is declared",
          'name="twitter:card" content="summary_large_image"' in page.get_data(as_text=True))

    og_core_paths = [
        "/", "/stories", "/memories", "/calendar", "/devlog",
        f"/folktales/{app_module.FOLKTALES[0]['slug']}",
        f"/stories/rajatarangini/{app_module.RAJATARANGINI_STORIES[0]['slug']}",
        f"/memories/{app_module.INTERVIEW_MEMORIES[0]['slug']}",
    ]
    og_titles = {}
    for path in og_core_paths:
        og_page = member.get(path)
        og_html = og_page.get_data(as_text=True)
        tags = og_tags(og_html)
        og_titles[path] = tags["title"]
        check(f"{path} has complete Open Graph and Twitter metadata",
              og_page.status_code == 200
              and bool(tags["title"])
              and bool(tags["description"])
              and tags["twitter_card"] == "summary_large_image"
              and tags["image"].startswith(("http://", "https://"))
              and tags["twitter_image"] == tags["image"]
              and tags["twitter_title"] == tags["title"]
              and tags["image_width"].isdigit()
              and tags["image_height"].isdigit()
              and bool(tags["image_alt"])
              and tags["site_name"] == "Satisar Archives"
              and tags["url"].startswith(("http://", "https://"))
              and tags["canonical"].startswith(("http://", "https://"))
              and "<" not in tags["description"]
              and ">" not in tags["description"],
              tags)
    primary_og_paths = ("/", "/stories", "/memories", "/calendar", "/devlog")
    check("primary pages have distinct og:title values",
          len({og_titles[path] for path in primary_og_paths}) == 5,
          {path: og_titles.get(path) for path in primary_og_paths})
    check("primary pages have concise plain-text og:description values",
          all(80 <= len(og_tags(member.get(path).get_data(as_text=True))["description"]) <= 165
              for path in primary_og_paths))
    check("hub pages are website type and detail pages are article type",
          all(og_tags(member.get(path).get_data(as_text=True))["type"] == "website"
              for path in primary_og_paths)
          and all(og_tags(member.get(path).get_data(as_text=True))["type"] == "article"
                  for path in og_core_paths[5:]))
    default_og_image = og_tags(member.get("/").get_data(as_text=True))["image"]
    default_og_path = urllib.parse.urlsplit(default_og_image).path
    default_og_asset = member.get(default_og_path)
    check("the default OG card is the 1200x630 PNG and answers as an image",
          default_og_image.endswith("/static/img/og-card.png")
          and default_og_asset.status_code == 200
          and default_og_asset.headers.get("Content-Type", "").startswith("image/"),
          (default_og_image, default_og_asset.status_code,
           default_og_asset.headers.get("Content-Type")))
    check("Rajatarangini detail uses its verified archival plate as og:image",
          og_tags(member.get(og_core_paths[6]).get_data(as_text=True))["image"].endswith(
              "/static/img/rajatarangini/queen-didda.jpg"))

    missing = member.get("/this-address-does-not-exist")
    body = missing.get_data(as_text=True)
    check("unknown route returns 404", missing.status_code == 404, missing.status_code)
    check("404 is branded and explains itself", "That page isn’t in the archive." in body)
    check("404 links home, stories and calendar",
          'href="/"' in body and 'href="/stories"' in body and 'href="/calendar"' in body)
    check("404 extends the base layout",
          "site-header" in body and "site-footer" in body and "header-search" in body)
    check("404 carries its own title and noindex",
          "Page not found · Satisar Archives" in body and 'name="robots" content="noindex"' in body)
    check("404 offers a search bar",
          'action="/search"' in body and 'name="q"' in body)
    check("404 handler is registered",
          404 in app_module.app.error_handler_spec.get(None, {}))
    check("500 handler is registered",
          500 in app_module.app.error_handler_spec.get(None, {}))

    from werkzeug.exceptions import InternalServerError
    with app_module.app.test_request_context("/broken"):
        rendered, status = app_module._http_error(InternalServerError())
    check("500 uses the branded page", status == 500 and "Something went wrong" in rendered)
    check("500 never leaks a traceback", "Traceback" not in rendered and "Error 500" not in rendered)

    print("\n7. Mobile markup and cache boundaries")
    base = member.get("/").get_data(as_text=True)
    check("drawer keeps its three groups", base.count("mobile-nav-group") >= 3)
    check("drawer label is shortened to Suggest a fix", "Suggest a fix" in base)
    check("profile is the drawer footer row", "mobile-nav-footer" in base)
    check("drawer has a scrim", "data-menu-scrim" in base)
    check("places still collapse on mobile",
          member.get("/places").get_data(as_text=True).count("data-collapse-on-mobile") == 15)
    contribute = member.get("/contribute").get_data(as_text=True)
    check("contribute disclosure survives",
          "data-collapse-on-mobile" in contribute and "contribute-guidelines-body" in contribute)
    check("the archive link lives inside the disclosure",
          contribute.index("contribute-guidelines-link") > contribute.index("</summary>"))
    profile = member.get("/profile").get_data(as_text=True)
    panel_tags = re.findall(r'<section class="profile-panel"[^>]*>', profile)
    check("profile panels are present", len(panel_tags) >= 4, len(panel_tags))
    check("no panel is hardcoded hidden", all(" hidden" not in tag for tag in panel_tags), panel_tags)

    asset = member.get("/static/css/globals.css?v=1")
    check("stamped assets are immutable",
          "immutable" in asset.headers.get("Cache-Control", ""),
          asset.headers.get("Cache-Control"))
    feed = member.get("/calendar.ics")
    check("the public feed is cacheable", "public" in feed.headers.get("Cache-Control", ""),
          feed.headers.get("Cache-Control"))
    teller = pt = member.get("/api/folktales")
    check("public JSON is cacheable", "public" in pt.headers.get("Cache-Control", ""),
          pt.headers.get("Cache-Control"))
    desk = keeper.get("/review")
    check("the review desk is never stored",
          "no-store" in desk.headers.get("Cache-Control", ""),
          desk.headers.get("Cache-Control"))
    profile_page = member.get("/profile")
    check("a member's profile is never stored",
          "no-store" in profile_page.headers.get("Cache-Control", ""),
          profile_page.headers.get("Cache-Control"))
    check("CSRF cookie accompanies the session", profile_page.status_code == 200)

    print("\n7b. Guided tour steps and bar links")
    check("the tour has ten steps", len(app_module.TOUR_STEPS) == 10,
          len(app_module.TOUR_STEPS))
    guest = app_module.app.test_client()
    tour = guest.get("/tour")
    tour_body = tour.get_data(as_text=True)
    check("/tour answers", tour.status_code == 200, tour.status_code)
    check("/tour lists every step", all(
        f'href="{step["path"]}?tour={index}"' in tour_body
        for index, step in enumerate(app_module.TOUR_STEPS, 1)
    ))
    for index, step in enumerate(app_module.TOUR_STEPS, 1):
        url = f"{step['path']}?tour={index}"
        expected_prev = ("/tour" if index == 1 else
                         f"{app_module.TOUR_STEPS[index - 2]['path']}?tour={index - 1}")
        expected_next = (f"{app_module.TOUR_STEPS[index]['path']}?tour={index + 1}"
                         if index < len(app_module.TOUR_STEPS) else None)
        for label, client in (("guest", guest), ("member", member)):
            page = client.get(url)
            body = page.get_data(as_text=True)
            check(f"{label} {url} answers", page.status_code == 200, page.status_code)
            check(f"{label} {url} shows the tour bar", 'class="tour-bar"' in body)
            check(f"{label} {url} has a working Back link",
                  f'href="{expected_prev}"' in body and ">Back</a>" in body)
            if expected_next:
                check(f"{label} {url} has a working Next link",
                      f'href="{expected_next}"' in body and "Next page" in body)
            else:
                check(f"{label} {url} finishes the tour",
                      'href="/tour?done=1"' in body and "Finish tour" in body)

    print("\n8. Reader experience, SEO and the keeper's engine bar")
    conn = app_module._connect_community()
    try:
        conn.execute(
            """insert into published_stories
               (slug, title, category, excerpt, body, is_starter)
               values (?,?,?,?,?,0)""",
            (
                "wave-reader-story",
                "A temple at Angār",
                "Places",
                "The spring near Angār, and the Śāradā peeth above it.",
                "The old spring at Angār is remembered by every family. "
                "Above it stands the Śāradā peeth, kept in memory if not in stone.",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    robots = member.get("/robots.txt")
    robots_text = robots.get_data(as_text=True)
    check("robots.txt answers", robots.status_code == 200, robots.status_code)
    check("robots.txt points at the sitemap", "Sitemap:" in robots_text and "/sitemap.xml" in robots_text)
    for path in ("/review", "/profile", "/auth", "/login"):
        check(f"robots.txt disallows {path}", f"Disallow: {path}" in robots_text)

    sitemap = member.get("/sitemap.xml")
    sitemap_text = sitemap.get_data(as_text=True)
    check("sitemap answers", sitemap.status_code == 200, sitemap.status_code)
    import xml.etree.ElementTree as ET
    root = ET.fromstring(sitemap_text)
    namespace = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [node.text or "" for node in root.findall("sm:url/sm:loc", namespace)]
    check("sitemap is valid XML with entries", len(locs) > 20, len(locs))
    check("sitemap URLs are absolute", all(loc.startswith("http") for loc in locs))
    check("sitemap includes the published story",
          "http://localhost/stories/wave-reader-story" in locs)
    check("sitemap includes the festivals index", "http://localhost/festivals" in locs)
    check("sitemap includes the public memories page",
          "http://localhost/memories" in locs)
    check("sitemap excludes the retired interviews shelf",
          "http://localhost/interviews" not in locs)
    check("sitemap never lists the keeper desk",
          not any("/review" in loc for loc in locs))
    check("sitemap never lists a profile",
          not any("/profile" in loc for loc in locs))

    home_html = member.get("/").get_data(as_text=True)
    check("home has a canonical URL",
          '<link rel="canonical" href="http://localhost/"' in home_html)
    check("home carries WebSite JSON-LD",
          'application/ld+json' in home_html and '"@type": "WebSite"' in home_html)

    story_page = member.get("/stories/wave-reader-story")
    story_html = story_page.get_data(as_text=True)
    check("story detail answers", story_page.status_code == 200, story_page.status_code)
    check("story detail has a canonical URL",
          '<link rel="canonical" href="http://localhost/stories/wave-reader-story"' in story_html)
    check("story detail carries Article JSON-LD",
          'application/ld+json' in story_html and '"@type": "Article"' in story_html)
    check("story detail shows a reading time", "min read" in story_html)
    check("story detail offers A-/A/A+",
          all(f'data-reading-size="{size}"' in story_html for size in ("sm", "md", "lg")))
    check("story detail has a Keep reading strip", "Keep reading" in story_html)

    for query, expected in (("Angar", "Angār"), ("Sharda", "Śāradā")):
        found = member.get("/search", query_string={"q": query})
        body = found.get_data(as_text=True)
        check(f"search '{query}' folds diacritics",
              found.status_code == 200 and expected in body, found.status_code)

    desk = keeper.get("/review")
    desk_html = desk.get_data(as_text=True)
    check("the keeper sees the engine bar", "Archive engine" in desk_html)
    check("the engine bar names each subsystem",
          all(label in desk_html for label in
              ("Profiles", "Story contributions", "Reader corrections")))
    check("the engine bar shows both row counts",
          "story_contributions" in desk_html and "correction_suggestions" in desk_html)
    check("the engine bar reports SQLite in the test run", "SQLite" in desk_html)
    outsider_desk = app_module.app.test_client().get("/review")
    check("an unauthenticated visitor is stopped at the desk",
          outsider_desk.status_code == 401, outsider_desk.status_code)
    check("no engine diagnostics leak to the public",
          "Archive engine" not in outsider_desk.get_data(as_text=True))

    print("\n9. Security boundaries")
    no_token = app_module.app.test_client().post(
        "/community/post", data={"body": "no csrf here"}
    )
    check("a state-changing POST without CSRF is refused", no_token.status_code == 400,
          no_token.status_code)
    offsite = app_module.app.test_client()
    offsite.set_cookie("satisar_csrf", CSRF)
    redirect_attempt = offsite.post("/admin/login", data={
        "csrf_token": CSRF, "key": app_module._admin_key(), "next": "//evil.example/steal",
    })
    location = redirect_attempt.headers.get("Location", "")
    check("an off-site next= can never become a redirect off-site",
          "evil.example" not in location and location.startswith("/review"),
          (redirect_attempt.status_code, location))
    safe = offsite.post("/admin/login", data={
        "csrf_token": CSRF, "key": app_module._admin_key(), "next": "/review",
    })
    check("a local next= still signs in", safe.status_code in (302, 303), safe.status_code)

    print("\n10. Heritage fields, social links and member-search privacy")
    folktale = app_module.FOLKTALES[0]
    heritage = member.post("/profile", data={
        "csrf_token": CSRF,
        "display_name": "Wave One",
        "handle": "wave_one",
        "bio": "For the regression suite.",
        "email": "wave@example.com",
        "is_public": "1",
        "gotra": "Kashkawan",
        "bhairav": "Batuk Bhairav",
        "isht_deity": "Sharika Bhagawati",
        "show_gotra": "1",
        "show_bhairav": "1",
        "show_isht_deity": "1",
        "social_instagram": "@waveone",
        "social_linkedin": "linkedin.com/in/wave-one",
        "social_medium": "waveone",
        "social_x": "waveone",
        "social_website": "waveone.example",
        "show_social_links": "1",
    })
    check("the heritage profile saves", heritage.status_code == 200, heritage.status_code)
    stored = rows("select isht_deity, social_links, show_isht_deity, show_social_links"
                  " from profiles where handle = 'wave_one'")[0]
    check("isht_deity is stored", stored["isht_deity"] == "Sharika Bhagawati", stored["isht_deity"])
    check("both heritage privacy switches are stored as shown",
          stored["show_isht_deity"] == 1 and stored["show_social_links"] == 1, stored)
    links = json.loads(stored["social_links"] or "{}")
    check("@handle normalises to a canonical address",
          links.get("instagram") == "https://instagram.com/waveone", links)
    check("a bare domain gains https://",
          links.get("linkedin") == "https://linkedin.com/in/wave-one", links)
    check("a bare handle on Medium becomes a profile address",
          links.get("medium") == "https://medium.com/@waveone", links)
    check("a bare handle on X becomes a profile address",
          links.get("x") == "https://x.com/waveone", links)
    check("a personal site gains https://",
          links.get("website") == "https://waveone.example", links)
    check("every stored link is https",
          all(value.startswith("https://") for value in links.values()), links)

    for unsafe in ("javascript:alert(1)", "data:text/html,hi"):
        refused = member.post("/profile", data={
            "csrf_token": CSRF, "display_name": "Wave One", "handle": "wave_one",
            "email": "wave@example.com", "is_public": "1",
            "social_website": unsafe,
        })
        body = refused.get_data(as_text=True)
        kept = json.loads(rows(
            "select social_links from profiles where handle = 'wave_one'"
        )[0]["social_links"] or "{}")
        check(f"a {unsafe.split(':')[0]}: link is refused",
              refused.status_code == 400 and "https" in body, refused.status_code)
        check(f"a {unsafe.split(':')[0]}: link never reaches the database",
              unsafe not in json.dumps(kept), kept)
        check("a refused link leaves the earlier good links intact",
              kept.get("instagram") == "https://instagram.com/waveone", kept)

    wrong_host = member.post("/profile", data={
        "csrf_token": CSRF, "display_name": "Wave One", "handle": "wave_one",
        "email": "wave@example.com", "is_public": "1",
        "social_instagram": "https://example.com/not-instagram",
    })
    check("a link on the wrong host is refused", wrong_host.status_code == 400,
          wrong_host.status_code)

    upgraded = member.post("/profile", data={
        "csrf_token": CSRF, "display_name": "Wave One", "handle": "wave_one",
        "email": "wave@example.com", "is_public": "1",
        "social_instagram": "@waveone",
        "social_linkedin": "http://linkedin.com/in/wave-one",
        "social_medium": "waveone", "social_x": "waveone",
        "social_website": "https://waveone.example",
        "isht_deity": "Sharika Bhagawati", "show_isht_deity": "1",
        "show_social_links": "1",
    })
    check("http:// is upgraded rather than rejected", upgraded.status_code == 200,
          upgraded.status_code)
    upgraded_links = json.loads(rows(
        "select social_links from profiles where handle = 'wave_one'"
    )[0]["social_links"] or "{}")
    check("the upgraded link is stored as https",
          upgraded_links.get("linkedin") == "https://linkedin.com/in/wave-one", upgraded_links)

    public = member.get("/u/wave_one").get_data(as_text=True)
    check("the public page shows the Isht Devi chip",
          "Isht Devi / Devta · Sharika Bhagawati" in public)
    check("the public page shows social pills", "public-social" in public)
    check("social pills open in a new tab without leaking a referrer",
          'rel="noopener noreferrer nofollow"' in public and 'target="_blank"' in public)
    check("the social pills carry the normalised address",
          'href="https://instagram.com/waveone"' in public)

    hidden = make_member("hidden@example.com", "wave_hidden", "Wave Hidden", "vid-wave-0003")
    hidden.post("/profile", data={
        "csrf_token": CSRF, "display_name": "Wave Hidden", "handle": "wave_hidden",
        "email": "hidden@example.com", "is_public": "1",
        "gotra": "Kram", "bhairav": "Nandikeshwar",
        "isht_deity": "Ragnya Devi",
        "show_gotra": "0", "show_bhairav": "0", "show_isht_deity": "0",
        "social_instagram": "@wavesecret", "show_social_links": "1",
    })
    viewer = make_member("viewer@example.com", "wave_viewer", "Wave Viewer", "vid-wave-0004")
    for needle, field in (("Kram", "gotra"), ("Nandikeshwar", "bhairav"),
                          ("Ragnya", "isht"), ("Ragnya", "any")):
        page = viewer.get("/people", query_string={"q": needle, "field": field})
        body = page.get_data(as_text=True)
        check(f"a hidden {field} field never matches in /people ({needle})",
              "wave_hidden" not in body, field)
    visible_page = viewer.get("/people", query_string={"q": "Sharika", "field": "isht"})
    visible_html = visible_page.get_data(as_text=True)
    check("a shared Isht Devi is searchable",
          visible_page.status_code == 200 and "wave_one" in visible_html,
          visible_page.status_code)
    check("the identical hidden value stays invisible in the same search",
          "wave_hidden" not in visible_html)
    hidden_page = viewer.get("/people").get_data(as_text=True)
    check("hidden heritage values never render on a card",
          "Kram" not in hidden_page and "Ragnya" not in hidden_page
          and "Nandikeshwar" not in hidden_page)
    check("social links never render on a member card", "wavesecret" not in hidden_page)
    hidden_public = viewer.get("/u/wave_hidden").get_data(as_text=True)
    check("a hidden Isht Devi is absent from the public page",
          "Ragnya" not in hidden_public and "Kram" not in hidden_public
          and "Nandikeshwar" not in hidden_public)

    print("\n11. Story interactions — likes, saves and reflections")
    archive = first_plain_archive()
    interview_memory = app_module.INTERVIEW_MEMORIES[0]
    like_url = f"/api/story-likes/folktale/{folktale['slug']}"
    first = member.post(like_url, json={"liked": True}, headers={"X-CSRF-Token": CSRF})
    check("a member can appreciate a story", first.status_code == 200, first.status_code)
    check("the appreciation counts once", first.get_json().get("count") == 1, first.get_json())
    again = member.post(like_url, json={"liked": True}, headers={"X-CSRF-Token": CSRF})
    check("appreciating twice is still one appreciation",
          again.get_json().get("count") == 1, again.get_json())
    check("one row per member per story",
          rows("select count(*) n from story_likes where story_key = ?",
               (f"folktale:{folktale['slug']}",))[0]["n"] == 1)
    other = make_member("liker@example.com", "wave_liker", "Wave Liker", "vid-wave-0005")
    second = other.post(like_url, json={"liked": True}, headers={"X-CSRF-Token": CSRF})
    check("a second member adds the second appreciation",
          second.get_json().get("count") == 2, second.get_json())
    removed = member.post(like_url, json={"liked": False}, headers={"X-CSRF-Token": CSRF})
    check("withdrawing an appreciation decrements it",
          removed.get_json().get("count") == 1 and removed.get_json().get("liked") is False,
          removed.get_json())
    no_csrf = app_module.app.test_client().post(like_url, json={"liked": True})
    check("an appreciation without CSRF is refused", no_csrf.status_code == 400,
          no_csrf.status_code)
    guest_like = app_module.app.test_client()
    guest_like.set_cookie("satisar_csrf", CSRF)
    guest_like.set_cookie("satisar_vid", app_module._sign_visitor_id("vid-wave-guest"))
    refused = guest_like.post(like_url, json={"liked": True},
                              headers={"X-CSRF-Token": CSRF})
    check("a guest is asked to sign in", refused.status_code == 403 and
          refused.get_json().get("needProfile") is True, refused.status_code)
    page_html = member.get(f"/folktales/{folktale['slug']}").get_data(as_text=True)
    check("the detail page renders the appreciation bar", "interaction-bar" in page_html)
    check("the detail page is never cached",
          "no-store" in member.get(f"/folktales/{folktale['slug']}").headers
          .get("Cache-Control", ""))
    limit_before = app_module.STORY_LIKE_RATE_LIMIT
    try:
        app_module.STORY_LIKE_RATE_LIMIT = 3
        codes = [
            other.post(like_url, json={"liked": True},
                       headers={"X-CSRF-Token": CSRF}).status_code
            for _ in range(4)
        ]
        check("a burst of appreciations is rate-limited", 429 in codes, codes)
    finally:
        app_module.STORY_LIKE_RATE_LIMIT = limit_before

    for collection, key, href in (
        ("archive", archive["id"], f"/stories/archive/{archive['id']}"),
        ("interview", interview_memory["slug"], f"/memories/{interview_memory['slug']}"),
    ):
        saved = member.post(f"/api/story-favorites/{collection}/{key}", json={"saved": True},
                            headers={"X-CSRF-Token": CSRF})
        check(f"a {collection} story saves", saved.status_code == 200 and
              saved.get_json().get("saved") is True, saved.get_data(as_text=True)[:120])
        shelf = member.get("/profile").get_data(as_text=True)
        check(f"the saved {collection} story reaches the reading shelf",
              f'href="{href}"' in shelf, href)
    archive_page = member.get(f"/stories/archive/{archive['id']}").get_data(as_text=True)
    check("the archive page knows it is saved", 'data-saved="true"' in archive_page)
    interview_page = member.get(f"/memories/{interview_memory['slug']}").get_data(as_text=True)
    check("an interview page offers save, listen and share",
          all(marker in interview_page for marker in
              ("interaction-bar", "data-listen", "data-share-toggle")))

    comment_url = f"/api/story-comments/archive/{archive['id']}"
    posted = member.post(comment_url, json={"body": "My family kept this one at home."},
                         headers={"X-CSRF-Token": CSRF})
    check("a reflection is accepted", posted.status_code == 201, posted.status_code)
    reflection_id = (posted.get_json() or {}).get("comment", {}).get("id")
    check("the reflection is stored against the story key",
          rows("select 1 from story_comments where id = ? and story_key = ?",
               (reflection_id, f"archive:{archive['id']}")))
    xss = "<script>alert('x')</script>"
    escaped = member.post(comment_url, json={"body": xss}, headers={"X-CSRF-Token": CSRF})
    xss_id = (escaped.get_json() or {}).get("comment", {}).get("id")
    rendered = member.get(f"/stories/archive/{archive['id']}").get_data(as_text=True)
    check("a reflection renders escaped, never as markup",
          "&lt;script&gt;" in rendered and "<script>alert('x')</script>" not in rendered)
    too_short = member.post(comment_url, json={"body": "x"}, headers={"X-CSRF-Token": CSRF})
    check("a one-character reflection is refused", too_short.status_code == 400,
          too_short.status_code)
    too_long = member.post(comment_url, json={"body": "x" * 1501},
                           headers={"X-CSRF-Token": CSRF})
    check("a reflection over 1,500 characters is refused", too_long.status_code == 400,
          too_long.status_code)
    no_token = app_module.app.test_client().post(
        comment_url, json={"body": "no csrf here"}
    )
    check("a reflection without CSRF is refused", no_token.status_code == 400,
          no_token.status_code)
    foreign = other.post(f"{comment_url}/{reflection_id}/delete", json={},
                         headers={"X-CSRF-Token": CSRF})
    check("another member cannot delete a reflection", foreign.status_code == 403,
          foreign.status_code)
    own_delete = member.post(f"{comment_url}/{reflection_id}/delete", json={},
                             headers={"X-CSRF-Token": CSRF})
    check("the author can withdraw their reflection", own_delete.status_code == 200,
          own_delete.status_code)
    check("a withdrawn reflection is soft-deleted, not erased",
          rows("select deleted_at from story_comments where id = ?",
               (reflection_id,))[0]["deleted_at"])
    check("a withdrawn reflection leaves the page",
          "My family kept this one at home." not in
          member.get(f"/stories/archive/{archive['id']}").get_data(as_text=True))
    desk_html = keeper.get("/review").get_data(as_text=True)
    check("the desk lists recent story reflections",
          "story-comments" in desk_html and "Recent story reflections" in desk_html)
    check("the engine bar counts story reflections", "story_comments" in desk_html)
    check("the desk links a reflection back to its story",
          f'href="/stories/archive/{archive["id"]}#reflections"' in desk_html)
    keeper_delete = keeper.post(f"/review/story-comments/{xss_id}/delete",
                                data={"csrf_token": CSRF})
    check("a keeper can delete a reflection from the desk",
          keeper_delete.status_code in (200, 302), keeper_delete.status_code)
    check("the keeper's delete removes the row",
          not rows("select 1 from story_comments where id = ?", (xss_id,)))

    print("\n12. Postgres parity for the new tables and columns")
    shared = app_module.COMMUNITY_SCHEMA
    for table in ("story_likes", "story_comments"):
        fragment = re.search(
            rf"create table if not exists {table}.*?\n\);", shared, re.S | re.I
        )
        check(f"{table} is in the shared schema", bool(fragment))
        translated = app_module._PostgresConnection._sql(fragment.group(0))
        check(f"{table} translates with no SQLite timestamp default",
              "strftime" not in translated.lower(), translated[:160])
        check(f"{table} translates with no ? placeholder", "?" not in translated)
        check(f"{table} keeps a real timestamp default", "to_char" in translated)
    profiles_ddl = re.search(
        r"create table if not exists profiles.*?\n\);\s*\ncreate table if not exists personal_dates",
        shared, re.S | re.I,
    ).group(0)
    for column in ("isht_deity", "kuldevi", "social_links", "show_isht_deity",
                   "show_kuldevi", "show_social_links"):
        check(f"profiles declares {column}", column in profiles_ddl)
        check(f"{column} survives Postgres translation",
              column in app_module._PostgresConnection._sql(profiles_ddl))
    script = app_module._postgres_schema_script()
    check("the whole appdata schema stays Postgres-safe",
          "story_likes" in script and "story_comments" in script
          and "strftime" not in script.lower() and "autoincrement" not in script.lower())
    source = (Path(__file__).resolve().parent / "app.py").read_text(encoding="utf-8")
    for column in ("isht_deity", "kuldevi", "social_links", "show_isht_deity",
                   "show_kuldevi", "show_social_links"):
        check(f"the runtime migration adds {column} on Postgres",
              f"alter table appdata.profiles add column if not exists {column}" in source)
        check(f"the runtime migration adds {column} on SQLite",
              f"alter table profiles add column {column}" in source)

    print("\n13. Story cards, icons and the read-aloud control")
    listing = member.get("/stories").get_data(as_text=True)
    curated_cards = re.findall(
        r'<article class="story-editorial-card">(.*?)</article>', listing, re.S)
    expected_cards = (len(app_module.INTERVIEW_MEMORIES)
                      + len(app_module.RAJATARANGINI_STORIES)
                      + len(app_module.RECORDED_ARCHIVE_STORIES)
                      + len(app_module.FOLKTALES))
    check("sections 01-05 share one editorial card",
          len(curated_cards) == expected_cards, len(curated_cards))
    pairs = []
    for card in curated_cards:
        title = re.search(r'<h3 class="story-card-title"><a href="([^"]+)"', card)
        action = re.search(r'<a class="story-card-action" href="([^"]+)"', card)
        if title and action:
            pairs.append((title.group(1), action.group(1)))
    check("every curated card has one title link and one action link",
          len(pairs) == len(curated_cards), len(pairs))
    check("every curated card opens its story directly",
          all(title == action for title, action in pairs))
    check("Rajatarangini no longer opens inline accordions",
          "rajatarangini-reading" not in listing and "<details" not in listing)
    check("curated cards use uniform action labels",
          all(f'>{label} <span aria-hidden="true">↗</span>' in listing
              for label in ("Read memory", "Read story")))
    check("the icon registry ships and is loaded",
          "icons.js" in listing and "heart" in open(
              Path(__file__).resolve().parent / "static" / "js" / "icons.js",
              encoding="utf-8").read())
    for path, extras in (
        (f"/folktales/{folktale['slug']}", ()),
        (f"/stories/archive/{archive['id']}", ()),
        (f"/memories/{interview_memory['slug']}", ()),
    ):
        body = member.get(path).get_data(as_text=True)
        check(f"{path} offers Listen beside the text-size controls",
              "data-listen" in body and "data-listen-stop" in body
              and "data-speech-target" in body)
        check(f"{path} pairs the listen control with A-/A/A+",
              'data-reading-size="sm"' in body and 'data-reading-size="lg"' in body)
        check(f"{path} hides the listen control until speech is confirmed",
              "listen-cluster" in body and "is-supported" not in body)

    print("\n14. Notification bell — a reply reaches the person it answers")
    author = make_member("bell_a@example.com", "bell_asha", "Bell Asha", "vid-wave-0006")
    replier = make_member("bell_b@example.com", "bell_bilal", "Bell Bilal", "vid-wave-0007")
    author.post("/community/post", data={
        "csrf_token": CSRF, "body": "A memory of the lake at dawn.",
    })
    post_id = rows(
        "select p.id from community_posts p join profiles pr"
        " on pr.visitor_id = p.visitor_id where pr.handle = 'bell_asha'"
        " order by p.created_at desc limit 1"
    )[0]["id"]
    first = replier.post(
        f"/community/{post_id}/comment",
        data={"csrf_token": CSRF, "body": "My grandmother told it this way too."},
        headers={"Accept": "application/json"},
    )
    parent_comment = (first.get_json() or {}).get("comment", {}).get("id")
    check("a community reply is accepted", bool(parent_comment), first.status_code)
    author.post(
        f"/community/{post_id}/comment",
        data={"csrf_token": CSRF, "body": "That detail about the lamp, yes.",
              "parent_id": parent_comment},
        headers={"Accept": "application/json"},
    )
    bell = replier.get("/api/notifications").get_json()
    check("a reply notifies the member whose comment it answers",
          any(item["line"] == "replied to your comment" for item in bell["items"]), bell)
    check("the new notification arrives unread", bell["unread"] >= 1, bell["unread"])
    check("the post's author still hears that someone replied to the post",
          any(item["line"] == "replied to your post"
              for item in author.get("/api/notifications").get_json()["items"]))
    read_response = replier.post("/api/notifications/read",
                                 headers={"X-CSRF-Token": CSRF})
    after_read = replier.get("/api/notifications").get_json()
    author.post(
        f"/community/{post_id}/comment",
        data={"csrf_token": CSRF, "body": "One more reply for the live bell.",
              "parent_id": parent_comment},
        headers={"Accept": "application/json"},
    )
    refreshed = replier.get("/api/notifications").get_json()
    check("/api/notifications returns fresh unread counts for signed-in users",
          read_response.status_code == 200
          and after_read.get("ok") is True
          and after_read.get("unread") == 0
          and after_read.get("items", [])[0].get("read") is True
          and refreshed.get("ok") is True
          and refreshed.get("unread") == 1
          and refreshed.get("items", [])[0].get("read") is False
          and refreshed.get("items", [])[0].get("actor_name") == "Bell Asha",
          (after_read.get("unread"), refreshed.get("unread"), refreshed.get("items", [])[:1]))
    live_site_js = (Path(__file__).resolve().parent / "static" / "js" / "site.js").read_text(encoding="utf-8")
    live_contribute_js = (Path(__file__).resolve().parent / "static" / "js" / "contribute.js").read_text(encoding="utf-8")
    guest_html = guest.get("/").get_data(as_text=True)
    signed_html = replier.get("/").get_data(as_text=True)
    check("only signed-in pages mark the notification bell for live polling",
          "data-bell-signed-in" in signed_html
          and "data-bell-signed-in" not in guest_html)
    check("site.js live-polls the bell with visibility pause, backoff and scroll preservation",
          all(token in live_site_js for token in (
              "visibilitychange", "document.hidden", "POLL_MS = 45000",
              "MAX_BACKOFF_MS = 300000", "RESUME_COOLDOWN_MS = 5000",
              "Math.min(delay * 2, MAX_BACKOFF_MS)", "inFlight", "pendingRefresh",
              "data-bell-signed-in", "body.scrollTop", "cache: 'no-store'",
              "satisar:contribution-submitted", "setTimeout", "clearTimeout",
          )))
    check("contribute.js announces a successful submission for an immediate bell refresh",
          "new CustomEvent('satisar:contribution-submitted')" in live_contribute_js)

    print("\n15. Kuldevi, instant privacy switches and the refreshed walkthrough")
    heritage = member.post("/profile", data={
        "csrf_token": CSRF, "display_name": "Wave One", "handle": "wave_one",
        "email": "wave@example.com", "is_public": "1",
        "gotra": "Kashkawan", "bhairav": "Batuk Bhairav",
        "isht_deity": "Sharika Bhagawati", "kuldevi": "Ragnya Devi",
        "show_gotra": "1", "show_bhairav": "1",
        "show_isht_deity": "1", "show_kuldevi": "1",
        "social_instagram": "@waveone", "show_social_links": "1",
    })
    check("a Kuldevi / Kuldevta saves beside the other heritage fields",
          heritage.status_code == 200, heritage.status_code)
    row = rows("select kuldevi, show_kuldevi from profiles where handle = 'wave_one'")[0]
    check("kuldevi is stored", row["kuldevi"] == "Ragnya Devi", row["kuldevi"])
    check("show_kuldevi is stored as shown", row["show_kuldevi"] == 1, row["show_kuldevi"])
    public = member.get("/u/wave_one").get_data(as_text=True)
    check("a shared kuldevi renders as a heritage chip",
          "Kuldevi / Kuldevta · Ragnya Devi" in public)
    check("the profile form offers the Kuldevi field",
          'name="kuldevi"' in member.get("/profile").get_data(as_text=True))

    found = viewer.get("/people", query_string={"q": "Ragnya", "field": "kuldevi"})
    found_html = found.get_data(as_text=True)
    check("a shared kuldevi is searchable on /people",
          found.status_code == 200 and "wave_one" in found_html, found.status_code)
    check("a kuldevi search is also offered in the every-field mode",
          "wave_one" in viewer.get("/people", query_string={"q": "Ragnya"})
          .get_data(as_text=True))
    check("the search filter lists Kuldevi",
          "Kuldevi / Kuldevta" in viewer.get("/people").get_data(as_text=True))

    hidden = member.post("/profile", data={
        "csrf_token": CSRF, "display_name": "Wave One", "handle": "wave_one",
        "email": "wave@example.com", "is_public": "1",
        "gotra": "Kashkawan", "bhairav": "Batuk Bhairav",
        "isht_deity": "Sharika Bhagawati", "kuldevi": "Ragnya Devi",
        "show_gotra": "1", "show_bhairav": "1",
        "show_isht_deity": "1", "show_kuldevi": "0",
        "social_instagram": "@waveone", "show_social_links": "1",
    })
    check("a hidden kuldevi saves like any other switch", hidden.status_code == 200,
          hidden.status_code)
    hidden_public = viewer.get("/u/wave_one").get_data(as_text=True)
    check("a hidden kuldevi leaves the public page", "Ragnya" not in hidden_public)
    for field in ("kuldevi", "any"):
        body = viewer.get("/people", query_string={"q": "Ragnya", "field": field})
        body = body.get_data(as_text=True)
        check(f"a hidden kuldevi is never matched in /people ({field})",
              "wave_one" not in body, field)
    check("a hidden kuldevi never renders on a member card",
          "Ragnya" not in viewer.get("/people").get_data(as_text=True))

    guest = app_module.app.test_client()
    guest.set_cookie("satisar_csrf", CSRF)
    guest.set_cookie("satisar_vid", app_module._sign_visitor_id("vid-wave-0008"))
    anonymous = guest.post("/api/profile/privacy",
                           json={"field": "show_gotra", "value": True},
                           headers={"X-CSRF-Token": CSRF})
    check("the instant switch needs a profile",
          anonymous.status_code == 403 and
          anonymous.get_json().get("needProfile") is True, anonymous.status_code)
    no_token = member.post("/api/profile/privacy",
                           json={"field": "show_gotra", "value": True})
    check("the instant switch is CSRF protected", no_token.status_code == 400,
          no_token.status_code)
    bad_field = member.post("/api/profile/privacy",
                            json={"field": "handle", "value": True},
                            headers={"X-CSRF-Token": CSRF})
    check("the instant switch refuses an unknown field name",
          bad_field.status_code == 400, bad_field.status_code)
    check("a refused field name changes nothing",
          rows("select handle from profiles where handle = 'wave_one'"))
    bad_value = member.post("/api/profile/privacy",
                            json={"field": "show_gotra", "value": "yes"},
                            headers={"X-CSRF-Token": CSRF})
    check("the instant switch refuses a non-boolean", bad_value.status_code == 400,
          bad_value.status_code)
    flipped = member.post("/api/profile/privacy",
                          json={"field": "show_kuldevi", "value": True},
                          headers={"X-CSRF-Token": CSRF})
    check("the instant switch answers ok",
          flipped.status_code == 200 and flipped.get_json().get("ok") is True,
          flipped.status_code)
    check("the instant switch persists before the page is reloaded",
          rows("select show_kuldevi from profiles where handle = 'wave_one'")[0]
          ["show_kuldevi"] == 1)
    restored = member.get("/u/wave_one").get_data(as_text=True)
    check("the flipped switch is live on the public page", "Ragnya Devi" in restored)
    member.post("/api/profile/privacy",
                json={"field": "show_kuldevi", "value": False},
                headers={"X-CSRF-Token": CSRF})
    check("the instant switch turns a field off too",
          rows("select show_kuldevi from profiles where handle = 'wave_one'")[0]
          ["show_kuldevi"] == 0)
    check("the profile page loads the instant-switch script",
          "profile-privacy.js" in member.get("/profile").get_data(as_text=True))
    check("the save button sits above the privacy switches",
          member.get("/profile").get_data(as_text=True).find('data-save-label')
          < member.get("/profile").get_data(as_text=True).find('privacy-title'))

    print("\n16. The refreshed walkthrough")
    walk = member.get("/tour")
    walk_html = walk.get_data(as_text=True)
    check("the walkthrough page answers", walk.status_code == 200, walk.status_code)
    for expected in ("Five years of the Kashmiri panchang", "Navreh",
                     "Kuldevi / Kuldevta", "Listen", "keeps your draft as you type",
                     "What the archive has gathered"):
        check(f"the walkthrough mentions {expected!r}", expected in walk_html)
    for path in ("/impact", "/places", "/contribute", "/people", "/profile"):
        check(f"the walkthrough still links {path}", f'href="{path}?tour=' in walk_html
              or f'href="{path}"' in walk_html)
    check("the walkthrough keeps a single, short sequence",
          len(app_module.TOUR_STEPS) == 10, len(app_module.TOUR_STEPS))
    bar = member.get("/calendar", query_string={"tour": "2"}).get_data(as_text=True)
    check("the tour bar renders the panchang step",
          "its tithi, its paksha and any observance" in bar
          and "tour-bar" in bar)

    print("\n17. Srinagar panchang anchors (udaya tithi, lunar month, observances)")
    from datetime import date as _date, timedelta as _timedelta

    import observances as obs
    import panchang as pch

    def day_info(key):
        return pch.panchang(_date.fromisoformat(key))

    def label(key):
        return pch.label(_date.fromisoformat(key))

    dec8 = day_info("2026-12-08")
    check("8 December 2026 rises near 07:23 IST in Srinagar",
          7 * 60 <= dec8["sunrise"].hour * 60 + dec8["sunrise"].minute <= 7 * 60 + 45,
          dec8["sunrise"].strftime("%H:%M"))
    check("8 December 2026 is Margashirsha, not Pausha, at sunrise",
          dec8["month"] == "Margashirsha", label("2026-12-08"))
    check("8 December 2026 is Krishna Amavasya, not Chaturdashi",
          (dec8["paksha"], dec8["tithi_name"]) == ("Krishna", "Amavasya"),
          label("2026-12-08"))
    check("the Amavasya ends on the morning of 9 December",
          (dec8["tithi_end"].date().isoformat(), dec8["tithi_end"].hour) == ("2026-12-09", 6),
          dec8["tithi_end"].strftime("%d %b %H:%M"))

    dec9 = day_info("2026-12-09")
    check("9 December 2026 is Margashirsha Shukla Pratipada",
          (dec9["month"], dec9["paksha"], dec9["tithi_name"])
          == ("Margashirsha", "Shukla", "Pratipada"), label("2026-12-09"))
    check("9 December 2026 is not Amavasya", dec9["tithi_name"] != "Amavasya", label("2026-12-09"))
    check("the Pratipada runs to 08:46 on 10 December",
          (dec9["tithi_end"].date().isoformat(), dec9["tithi_end"].hour) == ("2026-12-10", 8),
          dec9["tithi_end"].strftime("%d %b %H:%M"))

    dec23 = day_info("2026-12-23")
    check("23 December 2026 is Margashirsha, still not Pausha",
          dec23["month"] == "Margashirsha", label("2026-12-23"))
    check("Purnima is current on 23 December 2026 (kshaya tithi)",
          dec23["purnima_today"] and dec23["paksha"] == "Shukla", label("2026-12-23"))
    check("Purnima begins at 10:47 on 23 December",
          dec23["tithi_end"].strftime("%d %b %H:%M") == "23 Dec 10:47",
          dec23["tithi_end"].strftime("%d %b %H:%M"))
    check("Pausha only begins after that Purnima, on 24 December",
          day_info("2026-12-24")["month"] == "Pausha"
          and day_info("2026-12-24")["paksha"] == "Krishna",
          label("2026-12-24"))

    nov8 = day_info("2026-11-08")
    check("8 November 2026 is Kartika Krishna Amavasya (Diwali)",
          (nov8["month"], nov8["paksha"]) == ("Kartika", "Krishna")
          and nov8["amavasya_today"], label("2026-11-08"))
    check("24 November 2026 is Kartika Shukla Purnima",
          (day_info("2026-11-24")["month"], day_info("2026-11-24")["paksha"],
           day_info("2026-11-24")["tithi_name"]) == ("Kartika", "Shukla", "Purnima"),
          label("2026-11-24"))

    navreh_day = day_info("2026-03-19")
    check("19 March 2026 is in Chaitra", navreh_day["month"] == "Chaitra", label("2026-03-19"))
    check("the Chaitra Shukla Pratipada begins on 19 March 2026 (Navreh)",
          1 in navreh_day["tithi_starts_today"], label("2026-03-19"))
    check("7 April 2027 is Chaitra Shukla Pratipada (Navreh)",
          (day_info("2027-04-07")["month"], day_info("2027-04-07")["paksha"],
           day_info("2027-04-07")["tithi_name"]) == ("Chaitra", "Shukla", "Pratipada"),
          label("2027-04-07"))

    adhik_window = [
        (_date(2026, 5, 17) + _timedelta(days=offset)).isoformat()
        for offset in range((_date(2026, 6, 15) - _date(2026, 5, 17)).days + 1)
    ]
    check("Adhik Jyeshtha runs from 17 May to 15 June 2026",
          all(day_info(key)["amanta_month"] == "Jyeshtha" and day_info(key)["adhik"]
              for key in adhik_window),
          [key for key in adhik_window
           if not (day_info(key)["amanta_month"] == "Jyeshtha" and day_info(key)["adhik"])][:3])
    check("16 June 2026 is no longer Adhik Jyeshtha",
          day_info("2026-06-16")["amanta_month"] == "Jyeshtha"
          and not day_info("2026-06-16")["adhik"], label("2026-06-16"))
    check("the month count does not run ahead after the Adhik month",
          day_info("2026-06-25")["month"] == "Jyeshtha", label("2026-06-25"))

    navreh_rows = [row for row in obs.rows() if row["slug"].startswith("navreh")]
    check("the five verified Navreh dates are unchanged",
          [row["date"] for row in navreh_rows] == sorted(app_module.observances.NAVREH.values()),
          [row["date"] for row in navreh_rows])

    monjehar = [row["date"] for row in obs.rows() if row["slug"] == "monjehar-taher"]
    check("Monjehar Taher falls once a year, on Pausha Krishna Pratipada",
          monjehar[:1] == ["2026-12-24"] and len(monjehar) == 5, monjehar)
    check("Monjehar Taher does not fall on the December Sundays that used to carry it",
          not {"2026-11-22", "2026-11-29", "2026-12-06", "2026-12-13", "2026-12-20"}
          & set(monjehar), monjehar)
    gaad = [row["date"] for row in obs.rows() if row["slug"] == "gaad-batt"]
    check("Gaad Batt is a Pausha Krishna weekday, not the 8 December Amavasya",
          "2026-12-08" not in gaad and "2026-12-26" in gaad, gaad)
    check("Gaad Batt 2026 is a Saturday in Pausha Krishna paksha",
          _date(2026, 12, 26).weekday() == 5
          and day_info("2026-12-26")["month"] == "Pausha"
          and day_info("2026-12-26")["paksha"] == "Krishna", label("2026-12-26"))
    check("8 December 2026 carries Mavas and no Tiky Mavas stamp",
          obs.labels_for("2026-12-08") == "Mavas"
          and not any(row["slug"] == "tiky-mavas" for row in obs.rows()),
          obs.labels_for("2026-12-08"))
    check("Diwali 2026 is 8 November",
          [row["date"] for row in obs.rows() if row["slug"] == "diwali"][:1] == ["2026-11-08"],
          [row["date"] for row in obs.rows() if row["slug"] == "diwali"][:2])

    grid = member.get("/api/calendar/month/12", query_string={"year": 2026}).get_json()
    cells = {cell["day"]: cell for cell in grid["days"]}
    check("the December grid shows Margashirsha on the 8th",
          cells[8]["lunarMonth"] == "Margashirsha", cells[8]["lunarMonth"])
    check("the December grid shows Amavasya on the 8th and Pratipada on the 9th",
          cells[8]["lunarDay"] == "Amavasya" and cells[9]["lunarDay"] == "Pratipada",
          (cells[8]["lunarDay"], cells[9]["lunarDay"]))
    check("the December grid shows Pausha only from the 24th",
          cells[23]["lunarMonth"] == "Margashirsha" and cells[24]["lunarMonth"] == "Pausha",
          (cells[23]["lunarMonth"], cells[24]["lunarMonth"]))

    day8 = member.get("/api/calendar/day/2026-12-08").get_json()
    check("the day API reports the corrected 8 December label",
          day8["tithi"] == "Krishna Paksha Amavasya" and day8["lunarMonth"] == "Margashirsha",
          (day8["tithi"], day8["lunarMonth"]))

    feed = member.get("/calendar.ics").get_data(as_text=True)
    for stamp, name in (("20260319", "Navreh"), ("20261224", "Monjehar"),
                        ("20261226", "Gaad"), ("20261108", "Diwali")):
        check(f"the feed carries the corrected {name} date {stamp}",
              f"DTSTART;VALUE=DATE:{stamp}" in feed)
    check("the feed no longer carries a Monjehar on 6 or 13 December",
          "DTSTART;VALUE=DATE:20261206" not in feed
          and "DTSTART;VALUE=DATE:20261213" not in feed)


    print("\n18. Purnimanta Adhik boundaries and the 2026-2027 Vijeshwar anchors")
    import time as _time

    # --- Adhik Jyeshtha 2026: bounded Amanta-style, inserted between the nija
    # month's Krishna and Shukla pakshas.
    for key, month, adhik in (
        ("2026-05-10", "Jyeshtha", False),
        ("2026-05-02", "Jyeshtha", False),
        ("2026-05-16", "Jyeshtha", False),
        ("2026-05-20", "Jyeshtha", True),
        ("2026-06-10", "Jyeshtha", True),
        ("2026-06-20", "Jyeshtha", False),
        ("2026-06-30", "Jyeshtha", False),
    ):
        got = day_info(key)
        check(f"{key} is {month}{' (Adhik)' if adhik else ''} and is_adhik={adhik}",
              (got["month"], got["adhik"]) == (month, adhik),
              (got["month"], got["adhik"], label(key)))
    check("2-16 May 2026 is regular Jyeshtha Krishna, not Adhik",
          all(day_info(key)["adhik"] is False and day_info(key)["paksha"] == "Krishna"
              for key in ("2026-05-02", "2026-05-10", "2026-05-16")),
          [label(k) for k in ("2026-05-02", "2026-05-10", "2026-05-16")])
    check("17-31 May 2026 is Adhik Jyeshtha Shukla",
          all(day_info(key)["adhik"] and day_info(key)["paksha"] == "Shukla"
              for key in ("2026-05-17", "2026-05-24", "2026-05-31")))
    check("1-15 June 2026 is Adhik Jyeshtha Krishna",
          all(day_info(key)["adhik"] and day_info(key)["paksha"] == "Krishna"
              for key in ("2026-06-01", "2026-06-10", "2026-06-15")))

    # --- Adhik Chaitra 2029
    check("10 March 2029 is regular Chaitra Krishna, before Adhik Chaitra",
          (day_info("2029-03-10")["month"], day_info("2029-03-10")["adhik"],
           day_info("2029-03-10")["paksha"]) == ("Chaitra", False, "Krishna"),
          label("2029-03-10"))
    check("16 March 2029 begins Adhik Chaitra on Shukla Pratipada",
          (day_info("2029-03-16")["month"], day_info("2029-03-16")["adhik"],
           day_info("2029-03-16")["tithi_name"]) == ("Chaitra", True, "Pratipada"),
          label("2029-03-16"))
    check("13 April 2029 closes Adhik Chaitra on Amavasya",
          day_info("2029-04-13")["adhik"]
          and day_info("2029-04-13")["tithi_name"] == "Amavasya",
          label("2029-04-13"))
    check("Navreh 2029 is the nija Chaitra Pratipada on 14 April",
          (day_info("2029-04-14")["month"], day_info("2029-04-14")["adhik"],
           day_info("2029-04-14")["tithi_name"]) == ("Chaitra", False, "Pratipada"),
          label("2029-04-14"))
    check("Navreh 2029 is 14 April in the observance rules",
          [row["date"] for row in obs.rows() if row["slug"].startswith("navreh")][3:4]
          == ["2029-04-14"])
    check("no month-qualified observance fires inside Adhik Chaitra 2029",
          not [row for row in obs.rows()
               if "2029-03-16" <= row["date"] <= "2029-04-13"
               and row["slug"] not in ("punam", "mavas")],
          [row["date"] + " " + row["slug"] for row in obs.rows()
           if "2029-03-16" <= row["date"] <= "2029-04-13"][:4])

    # --- Verified Vijeshwar anchors, Srinagar IST
    anchors = (
        # Navreh: the Pratipada is kshaya, so sunrise still shows Amavasya and
        # the new year is kept the day the Pratipada begins (checked below).
        ("2026-03-19", "Chaitra", "Krishna", "Amavasya"),
        ("2026-11-08", "Kartika", "Krishna", "Chaturdashi"),
        ("2026-11-24", "Kartika", "Shukla", "Purnima"),
        ("2026-12-08", "Margashirsha", "Krishna", "Amavasya"),
        ("2026-12-09", "Margashirsha", "Shukla", "Pratipada"),
        ("2026-12-23", "Margashirsha", "Shukla", "Chaturdashi"),
        ("2026-12-24", "Pausha", "Krishna", "Pratipada"),
        ("2026-12-26", "Pausha", "Krishna", "Tritiya"),
        ("2027-01-07", "Pausha", "Krishna", "Amavasya"),
        ("2027-02-10", "Magha", "Shukla", "Chaturthi"),
        ("2027-02-20", "Magha", "Shukla", "Chaturdashi"),
        ("2027-03-05", "Phalguna", "Krishna", "Dwadashi"),
        ("2027-03-08", "Phalguna", "Krishna", "Amavasya"),
        ("2027-04-07", "Chaitra", "Shukla", "Pratipada"),
        ("2027-06-11", "Jyeshtha", "Shukla", "Ashtami"),
        ("2027-07-11", "Ashadha", "Shukla", "Ashtami"),
        ("2027-08-17", "Shravana", "Shukla", "Purnima"),
    )
    for key, month, paksha, tithi in anchors:
        got = day_info(key)
        check(f"{key} is {month} {paksha} {tithi} at sunrise",
              (got["month"], got["paksha"], got["tithi_name"]) == (month, paksha, tithi),
              label(key))

    # --- The festival anchored to each of those days
    expected_festivals = (
        ("2026-03-19", "Navreh"),
        ("2026-11-08", "Diwali"),
        ("2026-12-08", "Mavas"),
        ("2026-12-23", "Punam"),
        ("2026-12-24", "Monjehar Taher"),
        ("2026-12-26", "Gaad Batt"),
        ("2027-01-07", "Khetsimavas"),
        ("2027-02-10", "Tiky Tsoram"),
        ("2027-02-20", "Kaw Punim"),
        ("2027-03-05", "Herath"),
        ("2027-03-08", "Duni Amavasi"),
        ("2027-04-07", "Navreh"),
        ("2027-06-11", "Zyeth Aetham"),
        ("2027-07-11", "Haar Aetham"),
        ("2027-08-17", "Shravan Punim"),
    )
    for key, name in expected_festivals:
        check(f"{key} carries {name}", name in obs.labels_for(key), obs.labels_for(key))

    check("the Chaitra Shukla Pratipada begins on 19 March 2026 (Navreh)",
          1 in day_info("2026-03-19")["tithi_starts_today"])
    check("9 December 2026 carries no observance", obs.labels_for("2026-12-09") == "",
          obs.labels_for("2026-12-09"))
    check("8 December 2026 carries Mavas only (no Tiky Mavas)",
          obs.labels_for("2026-12-08") == "Mavas", obs.labels_for("2026-12-08"))
    check("16 December 2026 is inside Panchak", day_info("2026-12-16")["panchak"])
    check("Panchak covers 14-19 December 2026",
          [d for d in range(10, 22)
           if day_info(f"2026-12-{d:02d}")["panchak"]] == [14, 15, 16, 17, 18, 19],
          [d for d in range(10, 22) if day_info(f"2026-12-{d:02d}")["panchak"]])
    check("23 December 2026 is kshaya: Purnima begins 10:47 and ends before the next sunrise",
          day_info("2026-12-23")["tithi_kshaya"]
          and day_info("2026-12-23")["tithi_end"].strftime("%d %b %H:%M") == "23 Dec 10:47",
          day_info("2026-12-23")["tithi_end"].strftime("%d %b %H:%M"))
    check("26 December 2026 is a Saturday outside Panchak",
          _date(2026, 12, 26).weekday() == 5 and not day_info("2026-12-26")["panchak"])
    check("7 January 2027 closes its Amavasya at 01:53 on the 8th",
          day_info("2027-01-07")["tithi_end"].strftime("%d %b %H:%M") == "08 Jan 01:54",
          day_info("2027-01-07")["tithi_end"].strftime("%d %b %H:%M"))

    # --- Cross-surface agreement
    grid_dec = member.get("/api/calendar/month/12", query_string={"year": 2026}).get_json()
    cells = {cell["day"]: cell for cell in grid_dec["days"]}
    check("the December grid shows Monjehar Taher on the 24th",
          "Monjehar Taher" in (cells[24]["observance"] or ""), cells[24]["observance"])
    check("the December grid shows no observance on the 9th",
          not cells[9]["observance"], cells[9]["observance"])
    check("the December grid marks the Panchak days",
          all(cells[d].get("panchak") for d in (14, 16, 19))
          and not cells[20].get("panchak"),
          [d for d in range(1, 32) if cells[d].get("panchak")])
    day24 = member.get("/api/calendar/day/2026-12-24").get_json()
    check("the day API gives the Kashmiri month and paksha names",
          day24["lunarMonthKashmiri"].startswith("Poh (Pausha)")
          and day24["pakshaKashmiri"] == "Gattpachh",
          (day24.get("lunarMonthKashmiri"), day24.get("pakshaKashmiri")))
    check("the day API reports the Saptarshi Samvat year",
          day24["saptarshi"] == 5102, day24.get("saptarshi"))
    check("the day API explains the kshaya Purnima on 23 December",
          "kshaya" in (member.get("/api/calendar/day/2026-12-23").get_json().get("kshayaNote") or "").lower())
    festivals_page = member.get("/festivals").get_data(as_text=True)
    for name in ("Monjehar Taher", "Khetsimavas", "Tiky Tsoram", "Herath", "Shravan Punim"):
        check(f"/festivals lists {name}", name in festivals_page)

    feed = member.get("/calendar.ics").get_data(as_text=True)
    check("the feed carries Khetsimavas on 7 January 2027",
          "DTSTART;VALUE=DATE:20270107" in feed and "Khetsimavas" in feed)
    check("the feed carries Monjehar Taher on 24 December 2026",
          "DTSTART;VALUE=DATE:20261224" in feed)
    check("the feed no longer carries Tiky Mavas anywhere", "Tiky Mavas" not in feed)
    check("the feed carries no Monjehar on 9 December 2026",
          "DTSTART;VALUE=DATE:20261209" not in feed)
    check("the feed keeps all five Navreh dates",
          all(f"DTSTART;VALUE=DATE:{value.replace('-', '')}" in feed
              for value in app_module.observances.NAVREH.values()))
    uids = re.findall(r"^UID:(.+)$", feed, flags=re.M)
    check("the feed has no duplicate UIDs", len(uids) == len(set(uids)),
          len(uids) - len(set(uids)))
    check("the feed is still a valid VCALENDAR",
          feed.startswith("BEGIN:VCALENDAR") and feed.rstrip().endswith("END:VCALENDAR"))

    # --- Warm render timing: the year table is cached, so pages stay quick.
    for path in ("/calendar?year=2026&month=12", "/festivals", "/calendar.ics", "/"):
        member.get(path)  # warm
        started = _time.perf_counter()
        response = member.get(path)
        elapsed = _time.perf_counter() - started
        check(f"{path} answers in under 300ms warm ({elapsed * 1000:.0f}ms)",
              response.status_code == 200 and elapsed < 0.3, f"{elapsed:.3f}s")

    print("\n19. Observance timing rules: pradosh, madhyahna, strict Poh, Herath night")

    def feed_dates(name):
        dates = []
        for block in feed.split("BEGIN:VEVENT"):
            match = re.search(r"DTSTART;VALUE=DATE:(\d{8})", block)
            if match and name in block:
                dates.append(match.group(1))
        return sorted(dates)

    khetsi_rule = next(rule for rule in obs.RULES if rule["slug"] == "khetsimavas")
    check("Khetsimavas has no month fallback", "month_fallback" not in khetsi_rule)
    khetsi_2026 = [row["date"] for row in obs.rows(years=(2026,)) if row["slug"] == "khetsimavas"]
    check("2026 carries no Khetsimavas: it has no Pausha Krishna Amavasya",
          khetsi_2026 == [], khetsi_2026)
    check("18 January 2026 does not carry Khetsimavas",
          "Khetsimavas" not in obs.labels_for("2026-01-18"), obs.labels_for("2026-01-18"))
    khetsi_2027 = [row["date"] for row in obs.rows(years=(2027,)) if row["slug"] == "khetsimavas"]
    check("2027 carries two Poh Amavasyas: 7 January and 27 December",
          khetsi_2027 == ["2027-01-07", "2027-12-27"], khetsi_2027)
    check("every Khetsimavas it does keep sits in Pausha, never Magha",
          all(day_info(row["date"])["month"] == "Pausha"
              for row in obs.rows(years=(2026, 2027, 2028, 2029, 2030))
              if row["slug"] == "khetsimavas"),
          [(row["date"], day_info(row["date"])["month"])
           for row in obs.rows() if row["slug"] == "khetsimavas"])
    check("2029 does not shift Khetsimavas into Magha",
          [row["date"] for row in obs.rows(years=(2029,))
           if row["slug"] == "khetsimavas" and day_info(row["date"])["month"] == "Magha"] == [],
          [(row["date"], day_info(row["date"])["month"])
           for row in obs.rows(years=(2029,)) if row["slug"] == "khetsimavas"])

    diwali = feed_dates("Diwali")
    check("Diwali 2026 is 8 November (Amavasya holds at pradosh)",
          "Diwali" in obs.labels_for("2026-11-08"), obs.labels_for("2026-11-08"))
    check("Diwali 2027 is 29 October, not the 28th (Amavasya begins 20:47)",
          "Diwali" in obs.labels_for("2027-10-29")
          and "Diwali" not in obs.labels_for("2027-10-28"),
          (obs.labels_for("2027-10-28"), obs.labels_for("2027-10-29")))
    check("the feed carries Diwali on 20261108 and 20271029",
          diwali[:2] == ["20261108", "20271029"], diwali)

    check("Pann 2026 is 14 September (Chaturthi holds at midday)",
          "Pann Puja / Vinayak Tsoram" in obs.labels_for("2026-09-14"),
          obs.labels_for("2026-09-14"))
    check("Pann 2027 is 4 September, not the 3rd (Chaturthi begins 14:18)",
          "Pann Puja / Vinayak Tsoram" in obs.labels_for("2027-09-04")
          and "Pann Puja / Vinayak Tsoram" not in obs.labels_for("2027-09-03"),
          (obs.labels_for("2027-09-03"), obs.labels_for("2027-09-04")))

    check("Herath 2026 is the Trayodashi night of 14 February",
          "Herath" in obs.labels_for("2026-02-14")
          and "Herath" not in obs.labels_for("2026-02-15"),
          (obs.labels_for("2026-02-14"), obs.labels_for("2026-02-15")))
    check("Herath 2027 stays on 5 March", "Herath" in obs.labels_for("2027-03-05"),
          obs.labels_for("2027-03-05"))
    herath = feed_dates("Herath")
    check("the feed carries Herath on 20260214 and 20270305",
          herath[:2] == ["20260214", "20270305"], herath)

    print("\n20. The ritual timeline is dated by the engine, not by its prose")
    page = member.get("/calendar?year=2026&month=12").get_data(as_text=True)
    check("the calendar page carries no Tiky Mavas card", "Tiky Mavas" not in page)
    calendar_visible = re.sub(
        r'<script type="application/ld\+json">.*?</script>', "", page, flags=re.S
    )
    check("no Khetsimavas card claims January 2026",
          "18 January 2026" not in page and "Khetsimavas" not in calendar_visible)
    check("the timeline dates Gaad Batt to 26 December 2026",
          "Saturday, 26 December 2026" in page)
    check("the timeline dates Herath 2026 to 14 February (Trayodashi night)",
          "Saturday, 14 February 2026" in page)
    check("the timeline keeps Diwali on 8 November 2026",
          "Sunday, 8 November 2026" in page)
    timeline_labels = re.findall(r'<span class="ritual-date">\s*([A-Z][a-z]+, \d{1,2} [A-Z][a-z]+ \d{4})', page)
    check("the timeline does not repeat a day",
          len(timeline_labels) > 10 and len(timeline_labels) == len(set(timeline_labels)),
          timeline_labels)

    print("\n21. Wave 1: reading order, profile balance, sharing and Hur Ashtami")

    def order(label, html, first, second):
        i, j = html.find(first), html.find(second)
        check(label, i != -1 and j != -1 and i < j, (first, i, second, j))

    archive_story = first_plain_archive()
    raj_story = app_module.RAJATARANGINI_STORIES[0]
    memory = app_module.INTERVIEW_MEMORIES[0]
    folktale = app_module.FOLKTALES[0]
    community = rows("select slug from published_stories limit 1")
    check("a community story exists for the reading-order checks", bool(community))
    community_url = f"/stories/{community[0]['slug']}"

    reading_pages = (
        ("community story", community_url, 'id="story-body"', 'class="interaction-bar"', 'id="reflections"'),
        ("archive folktales", f"/stories/archive/{archive_story['id']}", 'id="story-prose"', 'class="interaction-bar"', 'id="reflections"'),
        ("Rajatarangini", f"/stories/rajatarangini/{raj_story['slug']}", 'id="story-prose"', 'class="interaction-bar"', 'id="reflections"'),
        ("interview memory", f"/memories/{memory['slug']}", 'id="story-prose"', 'class="interaction-bar"', 'id="reflections"'),
        ("folktale", f"/folktales/{folktale['slug']}", 'id="story-prose"', 'class="interaction-bar"', 'id="reflections"'),
    )
    for label, url, prose, bar, reflections in reading_pages:
        page = member.get(url)
        html = page.get_data(as_text=True)
        check(f"{label} page answers 200", page.status_code == 200, page.status_code)
        order(f"{label}: prose comes before the interaction bar", html, prose, bar)
        order(f"{label}: the interaction bar comes before reflections", html, bar, reflections)
        check(f"{label}: reading time is said once at most", html.count("min read") <= 1,
              html.count("min read"))
        check(f"{label}: the prose sits on the reading sheet", 'story-sheet' in html)

    interview_page = member.get(f"/memories/{memory['slug']}").get_data(as_text=True)
    check("the interview hero does not repeat the sidebar themes",
          interview_page.count("interview-memory-tags") == 0)

    profile_html = member.get("/profile").get_data(as_text=True)
    check("the privacy card is its own card", 'class="profile-card privacy-card"' in profile_html)
    check("the dates tab is labelled for reminders",
          'data-profile-tab="dates">Dates &amp; reminders</button>' in profile_html)
    check("the privacy card appears before the dates panel",
          profile_html.find('class="profile-card privacy-card"')
          < profile_html.find('data-profile-panel="dates"'))
    check("the privacy card keeps every switch inside one small form",
          'class="privacy-form"' in profile_html and 'name="show_isht_deity"' in profile_html)
    check("a no-script privacy submit exists", "<noscript>" in profile_html
          and "Save privacy" in profile_html)
    noscript_text = " ".join(re.findall(r"<noscript>(.*?)</noscript>", profile_html, re.S))
    check("the no-script privacy hint sits strictly inside <noscript>",
          "On a browser without scripts" in noscript_text
          and "On a browser without scripts" not in profile_html.split("<noscript>")[0],
          noscript_text)
    check("the always-on privacy hint still says each switch saves itself",
          "Each switch saves the moment you flip it." in profile_html)

    # Centred reading blocks: the strip, interactions and provenance sit on one
    # 760px column. Before this they carried margin-left: 0 and hugged the edge.
    css_text = (Path(__file__).resolve().parent / "static"
                / "css" / "globals.css").read_text(encoding="utf-8")

    def css_rules(selector):
        return re.findall(re.escape(selector) + r"\s*\{([^}]*)\}", css_text)

    def centred_rule(selector):
        return any("760px" in body and "auto" in body for body in css_rules(selector))

    check("the reading utility strip is centred at 760px", centred_rule(".reader-tools-strip"))
    check("the interaction region is centred at 760px", centred_rule(".story-interaction-region"))
    check("the shared interaction and reflections block is centred at 760px",
          centred_rule(".story-interactions") and centred_rule(".story-reflections"))
    check("the provenance strip is centred at 760px", centred_rule(".story-provenance"))
    check("no centred reading block keeps margin-left: 0",
          not any("margin-left: 0" in body for selector in
                  (".reader-tools-strip", ".story-interactions", ".story-provenance")
                  for body in css_rules(selector)))

    column_rules = css_rules(".profile-column")
    check("the desktop profile column stacks from the top",
          any("flex-direction: column" in body
              and "justify-content: flex-start" in body
              and "space-between" not in body for body in column_rules), column_rules)
    check("the profile column uses a 1.25rem gap",
          any("1.25rem" in body for body in column_rules), column_rules)
    check("the profile column holds no margin-top: auto",
          all("margin-top: auto" not in body for body in column_rules), column_rules)
    check("the header carries a CSRF-protected sign-out form",
          'action="/api/auth/signout"' in profile_html)
    check("Account & Data is a full-width strip", 'account-actions-card account-strip' in profile_html)
    delete_form_match = re.search(
        r'<form[^>]*action="/profile/delete"[^>]*>(.*?)</form>', profile_html, re.S
    )
    delete_form_html = delete_form_match.group(1) if delete_form_match else ""
    check("the profile delete form is a CSRF-protected POST with a hold-to-delete button",
          delete_form_match is not None
          and 'name="csrf_token"' in delete_form_html
          and 'data-hold-delete' in delete_form_html
          and 'type="button"' in delete_form_html
          and 'Hold to delete account' in delete_form_html
          and re.search(r'<noscript>.*type="submit".*Delete profile permanently.*</noscript>',
                        delete_form_html, re.S) is not None,
          delete_form_html[:400])
    check("the hold-to-delete labels cover idle, holding and deleting",
          'data-label-idle="Hold to delete account"' in delete_form_html
          and 'data-label-holding="Keep holding..."' in delete_form_html
          and 'data-label-done="Deleting..."' in delete_form_html)
    account_js = (Path(__file__).resolve().parent / "static" / "js"
                  / "account-actions.js").read_text(encoding="utf-8")
    check("hold-to-delete uses pointer and keyboard events for 2500ms",
          'pointerdown' in account_js and 'pointerup' in account_js
          and 'pointerleave' in account_js and 'pointercancel' in account_js
          and 'contextmenu' in account_js and 'HOLD_MS = 2500' in account_js
          and 'requestSubmit' in account_js and 'Enter' in account_js)
    hold_css = " ".join(css_rules(".hold-to-delete"))
    check("the hold-to-delete button blocks mobile selection and callouts",
          "user-select: none" in hold_css and "-webkit-user-select: none" in hold_css
          and "-webkit-touch-callout: none" in hold_css
          and "touch-action: manipulation" in hold_css)
    desktop_css = next((m.group(1) for m in
                        re.finditer(r"@media \(min-width: 901px\) \{(.*?)\r?\n\}", css_text, re.S)
                        if 'data-profile-panel="overview"' in m.group(1)), "")
    check("on desktop the overview panel hands its children to the grid",
          re.search(r'\.profile-panel\[data-profile-panel="overview"\]:not\(\[hidden\]\)\s*\{[^}]*display:\s*contents', desktop_css) is not None,
          desktop_css[:400])
    check("on desktop Account & Data sits in the last grid row, full width",
          re.search(r'\.profile-panel\[data-profile-panel="overview"\] > \.account-strip\s*\{[^}]*grid-row:\s*5', desktop_css) is not None,
          desktop_css[:400])
    check("Account & Data is a card like the other profile cards",
          re.search(r'\.account-actions-card\s*\{[^}]*border:\s*1px solid var\(--line\)[^}]*border-radius:\s*22px', css_text) is not None)
    check("the hold-to-delete border is a muted red, not green",
          re.search(r'\.hold-to-delete\s*\{[^}]*border:[^}]*var\(--danger-solid\)', css_text) is not None)
    check("the delete button keeps a red focus ring",
          re.search(r'\.hold-to-delete:focus-visible[^{]*\{[^}]*outline:[^}]*var\(--danger-solid\)', css_text) is not None)
    check("the heritage fields use the 2x2 grid", 'form-row form-row-heritage' in profile_html
          and "form-row-4" not in profile_html)

    # Non-JS privacy fallback: the small form posts to /profile and saves.
    before = rows("select show_location from profiles where handle = ?", ("wave_one",))[0]["show_location"]
    saved = member.post("/profile", data={"csrf_token": CSRF, "show_location": "0"})
    after = rows("select show_location from profiles where handle = ?", ("wave_one",))[0]["show_location"]
    check("the privacy form saves without scripts", saved.status_code == 200 and after == 0, after)
    member.post("/profile", data={"csrf_token": CSRF, "show_location": "1" if before else "0"})

    # Saved stories: a story can be saved and then removed from the shelf.
    save = member.post(
        f"/api/story-favorites/folktale/{folktale['slug']}", json={"saved": True},
        headers={"X-CSRF-Token": CSRF},
    )
    check("a story can be saved for the shelf", save.status_code == 200, save.status_code)
    shelf = member.get("/profile").get_data(as_text=True)
    check("the saved card offers a Remove form", 'action="/profile/saved/remove"' in shelf)
    removed = member.post("/profile/saved/remove", data={
        "csrf_token": CSRF, "story_key": f"folktale:{folktale['slug']}",
    })
    still_there = rows(
        "select 1 from story_favorites where story_key = ?", (f"folktale:{folktale['slug']}",)
    )
    check("Remove takes the story off the shelf", removed.status_code in (302, 303) and not still_there)

    # Calendar deep links and the share button.
    shared = member.get("/calendar?date=2026-12-24")
    shared_html = shared.get_data(as_text=True)
    check("/calendar?date= opens the right month", shared.status_code == 200
          and "December" in shared_html and "data-month-name" in shared_html)
    check("the deep link pre-selects 24 December 2026",
          "data-detail-heading" in shared_html and "24 December 2026" in shared_html)
    check("the shared day names Monjehar Taher", "Monjehar Taher" in shared_html)
    check("the sidebar offers Share this day", "Share this day" in shared_html
          and 'data-share-date="2026-12-24"' in shared_html)
    bad_date = member.get("/calendar?date=not-a-date")
    check("a malformed ?date= is ignored without an error", bad_date.status_code == 200)
    other_month = member.get("/calendar?date=2027-03-05")
    check("a deep link from another month still loads its own month",
          other_month.status_code == 200 and "5 March 2027" in other_month.get_data(as_text=True))

    # Keeper jump pills.
    desk_html = keeper.get("/review").get_data(as_text=True)
    check("the keeper sees compact jump pills", "review-jumps" in desk_html)
    for target in ("#pending-stories", "#corrections", "#story-reflections", "#engine"):
        check(f"the jump pill {target} points at a real section", f'href="{target}"' in desk_html
              and f'id="{target[1:]}"' in desk_html)
    guest_desk = app_module.app.test_client().get("/review")
    check("a guest never sees the jump pills",
          guest_desk.status_code in (302, 303, 401, 403)
          or "review-jumps" not in guest_desk.get_data(as_text=True))

    # Hur Ashtami is Phalguna Krishna Ashtami, not Saptami.
    check("Hur Ashtami 2026 is 9 February (Phalguna Krishna Ashtami)",
          "Hur Ashtami" in obs.labels_for("2026-02-09"), obs.labels_for("2026-02-09"))
    check("Hur Ashtami 2027 is 28 February",
          "Hur Ashtami" in obs.labels_for("2027-02-28"), obs.labels_for("2027-02-28"))
    check("Hur Ashtami does not repeat on the second Ashtami sunrise",
          "Hur Ashtami" not in obs.labels_for("2026-02-10"), obs.labels_for("2026-02-10"))
    hur_rule = next(rule for rule in obs.RULES if rule["slug"] == "hur-ashtami")
    check("the Hur Ashtami rule names the Ashtami, not the Saptami",
          hur_rule["tithi"] == "Ashtami" and hur_rule["paksha"] == "Krishna"
          and hur_rule["month"] == "Phalguna")

    print("\n22. Wave 1b: dynamic share previews, privacy, workflows and audit tools")

    shared_day = member.get("/calendar?date=2026-12-24")
    shared_html = shared_day.get_data(as_text=True)
    shared_og = og_tags(shared_html)
    check("a shared day answers 200", shared_day.status_code == 200, shared_day.status_code)
    check("the shared day title names the observance",
          "Monjehar Taher" in shared_og["title"] and "Thu, 24 Dec 2026" in shared_og["title"],
          shared_og["title"])
    check("the shared day description names the Kashmiri month",
          "Poh (Pausha)" in shared_og["description"], shared_og["description"])
    check("the shared day Nakshatra is in the description",
          "Nakshatra:" in shared_og["description"], shared_og["description"])
    check("the shared day og:image is an absolute URL",
          shared_og["image"].startswith(("http://", "https://"))
          and shared_og["image"].endswith("/static/img/og-card.png"),
          shared_og["image"])
    check("the shared day og:url names the date",
          shared_og["url"].startswith(("http://", "https://"))
          and "date=2026-12-24" in shared_og["url"],
          shared_og["url"])

    amavasya_og = og_tags(member.get("/calendar?date=2026-12-08").get_data(as_text=True))
    check("8 December preview names Monjhor and Amavasya",
          "Monjhor" in amavasya_og["description"] or "Monjhor" in amavasya_og["title"],
          amavasya_og)
    check("8 December preview names the Amavasya",
          "Amavasya" in amavasya_og["description"], amavasya_og["description"])

    bad_og = og_tags(member.get("/calendar?date=bad").get_data(as_text=True))
    check("a malformed date falls back to the calendar OG title",
          bad_og["title"] == "Kashmiri Calendar & Lunar Dates — Satisar Archives"
          and "date=" not in bad_og["url"],
          (bad_og["title"], bad_og["url"]))

    for label, url, _prose, _bar, _reflections in reading_pages:
        tags = og_tags(member.get(url).get_data(as_text=True))
        check(f"{label}: og:title is present and single-line",
              bool(tags["title"]) and "\n" not in tags["title"], tags["title"])
        check(f"{label}: og:description is present and single-line",
              bool(tags["description"]) and "\n" not in tags["description"], tags["description"])
        check(f"{label}: og:image and og:url are absolute",
              tags["image"].startswith(("http://", "https://"))
              and tags["url"].startswith(("http://", "https://")),
              (tags["image"], tags["url"]))

    festival_slug = next(iter(app_module._festival_index()))
    festival_response = member.get(f"/festivals/{festival_slug}")
    festival_tags = og_tags(festival_response.get_data(as_text=True))
    check("a festival page answers 200", festival_response.status_code == 200)
    check("a festival page carries absolute OG tags",
          festival_response.status_code == 200
          and festival_tags["image"].startswith(("http://", "https://"))
          and festival_tags["url"].startswith(("http://", "https://"))
          and bool(festival_tags["title"]) and bool(festival_tags["description"]),
          festival_tags)

    # Privacy invariant: a hidden heritage field or a private page never
    # reaches a <meta> tag.
    secret_gotra, secret_deity = "TESTGOTRA-XY", "TESTDEITY-XY"
    secret_email = "test-secret-xy@example.com"
    private_values = (
        "TESTBIO-XY", "TESTLOCATION-XY", "TESTFAMILY-XY", "TESTPHONE-XY",
        "TESTBIRTHDAY-XY", "TESTSOCIAL-XY",
    )
    conn = app_module._connect_community()
    try:
        conn.execute(
            """update profiles set gotra = ?, bhairav = ?, isht_deity = ?, kuldevi = ?,
               email = ?, bio = ?, location = ?, family_name = ?, phone = ?,
               birthday = ?, social_links = ?, show_gotra = 1, show_bhairav = 1,
               show_isht_deity = 1, show_kuldevi = 1, show_location = 1,
               show_family_name = 1, show_email = 1, show_birthday = 1,
               show_dates_publicly = 1, show_social_links = 1, is_public = 1
               where handle = ?""",
            (secret_gotra, secret_deity, secret_deity, secret_gotra,
             secret_email, *private_values, "wave_one"),
        )
        conn.commit()
    finally:
        conn.close()
    public_html = member.get("/u/wave_one").get_data(as_text=True)
    check("a public profile answers 200", "wave_one" in public_html)
    meta_region = " ".join(re.findall(r"<meta[^>]*>", public_html))
    for secret in (secret_gotra, secret_deity, secret_email):
        check(f"a hidden field ({secret}) never appears in <meta>",
              secret not in meta_region)
    check("the profile meta description never dumps heritage chips",
          "Kuldevi" not in meta_region and "Isht Devi" not in meta_region)

    conn = app_module._connect_community()
    try:
        conn.execute("update profiles set is_public = 0 where handle = ?", ("wave_one",))
        conn.commit()
    finally:
        conn.close()
    guest = app_module.app.test_client()
    hidden = guest.get("/u/wave_one")
    hidden_html = hidden.get_data(as_text=True)
    check("a private profile returns a minimal page to a guest", hidden.status_code == 200,
          hidden.status_code)
    check("private profile exposes only identity and privacy notice",
          all(marker in hidden_html for marker in (
              "Wave One", "@wave_one", "This member keeps their profile private.",
              "Back to Community",
          )) and "public-stats" not in hidden_html and "Recent posts" not in hidden_html)
    for secret in (secret_gotra, secret_deity, secret_email, *private_values):
        check(f"private profile does not expose {secret}", secret not in hidden_html)
    private_directory = guest.get("/people?q=Wave").get_data(as_text=True)
    check("private profiles stay out of member search", "wave_one" not in private_directory)
    missing = guest.get("/u/no-such-profile-xy")
    check("a missing profile still returns 404", missing.status_code == 404,
          missing.status_code)
    owner_preview = member.get("/u/wave_one").get_data(as_text=True)
    owner_meta = " ".join(re.findall(r"<meta[^>]*>", owner_preview))
    check("a private profile preview keeps its name out of <meta>",
          "Wave One" not in owner_meta and secret_gotra not in owner_meta
          and "@wave_one " not in owner_meta)
    conn = app_module._connect_community()
    try:
        conn.execute("update profiles set is_public = 1 where handle = ?", ("wave_one",))
        conn.commit()
    finally:
        conn.close()

    # Workflow files must be valid YAML with the promised triggers.
    root = Path(__file__).resolve().parent
    try:
        import yaml
    except ImportError:  # pragma: no cover - CI installs it
        yaml = None
    check("pyyaml is available to validate the workflows", yaml is not None)
    workflows = {}
    for name in ("ci.yml", "panchang-monitor.yml"):
        path = root / ".github" / "workflows" / name
        check(f"{name} exists", path.is_file())
        loaded = yaml.safe_load(path.read_text(encoding="utf-8")) if yaml else None
        check(f"{name} is valid YAML", isinstance(loaded, dict) and "jobs" in loaded)
        workflows[name] = loaded or {}

    ci_doc = workflows["ci.yml"]
    ci_triggers = ci_doc.get(True) or ci_doc.get("on") or {}
    check("ci.yml runs on pull requests and on main",
          "pull_request" in ci_triggers
          and "main" in str((ci_triggers.get("push") or {}).get("branches", "")),
          ci_triggers)
    ci_steps = ci_doc["jobs"]["verify"]["steps"]
    ci_text = " ".join(str(step.get("run", "")) for step in ci_steps)
    check("CI uses the repository root", "python-app/" not in path.read_text(encoding="utf-8")
          and all("working-directory" not in step for step in ci_steps))
    for suite in ("test_regressions.py", "tests/test_controls.py",
                  "tests/test_profile_otp.py", "tests/test_postgres_adapter.py",
                  "tests/audit_buttons.py", "py_compile"):
        check(f"ci.yml runs {suite}", suite in ci_text)
    check("ci.yml pins Python", any(step.get("with", {}).get("python-version") == "3.13"
                                    for step in ci_steps))

    monitor = workflows["panchang-monitor.yml"]
    monitor_triggers = monitor.get(True) or monitor.get("on") or {}
    check("the monitor runs weekly at 02:30 UTC on Sunday",
          monitor_triggers.get("schedule") == [{"cron": "30 2 * * 0"}],
          monitor_triggers)
    check("the monitor can be dispatched by hand",
          "workflow_dispatch" in monitor_triggers)
    check("the monitor may write issues",
          (monitor.get("permissions") or {}).get("issues") == "write")
    monitor_steps = monitor["jobs"]["audit"]["steps"]
    check("the monitor pins Python 3.12 for the Linux pyswisseph wheel",
          any(step.get("with", {}).get("python-version") == "3.12"
              for step in monitor_steps))
    monitor_text = " ".join(str(step.get("run", "")) for step in monitor_steps)
    check("the monitor cross-checks the ephemeris for 35 days",
          "verify_panchang_ephemeris.py" in monitor_text and "--days 35" in monitor_text)
    check("the monitor checks the live calendar", "check_live_calendar.py" in monitor_text)
    check("the monitor reuses one issue script", "panchang_issue.sh" in monitor_text)

    # The audit tools are import-safe without a C compiler, and their logic is
    # covered with mocked values here. The real Swiss run happens in Actions.
    sys.path.insert(0, str(root / "tools"))
    import verify_panchang_ephemeris as ephemeris
    import check_live_calendar as live_check
    check("ephemeris script imports without pyswisseph",
          hasattr(ephemeris, "classify_tithi"))
    check("classifier: the same tithi is a match",
          ephemeris.classify_tithi(8, 8, None) == "match")
    check("classifier: a transition 6 minutes from sunrise is borderline",
          ephemeris.classify_tithi(8, 9, 6.0) == "borderline")
    check("classifier: a transition 40 minutes from sunrise is hard",
          ephemeris.classify_tithi(8, 9, 40.0) == "hard")
    check("classifier: no boundary data is treated as hard",
          ephemeris.classify_tithi(8, 9, None) == "hard")
    check("the live check reads the Today link",
          live_check.parse_today_href(
              '<a class="today-button" data-today-link '
              'href="/calendar?year=2026&month=12&date=2026-12-09">Today</a>'
          ) == "2026-12-09")
    valid_ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Satisar//EN\r\n"
        + "".join(
            f"BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:{day}\r\nSUMMARY:Navreh\r\nEND:VEVENT\r\n"
            for day in live_check.NAVREH_DATES
        )
        + "END:VCALENDAR\r\n"
    )
    check("the live check accepts a valid feed", live_check.validate_ics(valid_ics) == [])
    check("the live check rejects the retired Tiky Mavas entry",
          any("Tiky Mavas" in problem
              for problem in live_check.validate_ics(valid_ics.replace("SUMMARY:Navreh",
                                                                      "SUMMARY:Tiky Mavas"))))

    print("\nSongbook integrity")
    guest = app_module.app.test_client()
    songs_path = Path(__file__).resolve().parent / "data" / "songs.json"
    try:
        raw_songs = json.loads(songs_path.read_text(encoding="utf-8"))
        parsed = True
    except (OSError, ValueError) as error:
        raw_songs, parsed = [], False
        check("songs.json parses as JSON", False, str(error))
    if parsed:
        check("songs.json parses as JSON", isinstance(raw_songs, list) and bool(raw_songs))
    published = [song for song in raw_songs if song.get("status") == "published"]
    check("the songbook holds thirteen published songs", len(published) == 13, len(published))
    check("the app serves the same songbook",
          [song.get("slug") for song in app_module.SONGS]
          == [song.get("slug") for song in sorted(raw_songs, key=lambda s: s.get("sortOrder", 0))])
    check("every song is published",
          all(song.get("status") == "published" for song in raw_songs),
          [song.get("slug") for song in raw_songs if song.get("status") != "published"])
    check("song slugs are unique",
          len({song.get("slug") for song in published}) == len(published))
    check("sortOrder is contiguous from 1",
          [song.get("sortOrder") for song in published] == list(range(1, len(published) + 1)),
          [song.get("sortOrder") for song in published])

    listing = guest.get("/songs")
    listing_html = listing.get_data(as_text=True)
    check("the songs shelf is served", listing.status_code == 200, listing.status_code)
    check("every published song has a card",
          listing_html.count("data-song data-song-category") == len(published),
          listing_html.count("data-song data-song-category"))
    check("no draft badge on the songs shelf", "Draft placeholder" not in listing_html)

    titles, descriptions = {}, {}
    for song in published:
        slug = song["slug"]
        check(f"{slug}: has a slug and a title", bool(slug) and bool(song.get("title")))
        check(f"{slug}: has stanzas", bool(song.get("stanzas")), len(song.get("stanzas") or []))
        check(f"{slug}: has history and a category",
              bool(song.get("history_and_tradition")) and bool(song.get("category")))
        for number, stanza in enumerate(song.get("stanzas") or [], 1):
            original = [line for line in stanza.get("original") or [] if line.strip()]
            meaning = [line for line in stanza.get("meaning") or [] if line.strip()]
            check(f"{slug} stanza {number}: original and meaning line counts match",
                  len(original) == len(meaning) and bool(original),
                  f"{len(original)} vs {len(meaning)}")

        page = guest.get(f"/songs/{slug}")
        page_html = page.get_data(as_text=True)
        check(f"{slug}: page returns 200", page.status_code == 200, page.status_code)
        check(f"{slug}: no draft banner", "Draft placeholder" not in page_html)
        title = re.search(r"<title>(.*?)</title>", page_html, re.S)
        description = re.search(r'<meta name="description" content="([^"]*)"', page_html)
        check(f"{slug}: has a title", bool(title and title.group(1).strip()))
        check(f"{slug}: has a meta description", bool(description and description.group(1).strip()))
        if title and description:
            titles.setdefault(title.group(1).strip(), []).append(slug)
            text = description.group(1).strip()
            check(f"{slug}: description is 155 characters or fewer", len(text) <= 155, len(text))
            descriptions.setdefault(text, []).append(slug)
        check(f"{slug}: holds every stanza",
              page_html.count('class="song-stanza"') == len(song.get("stanzas") or []),
              page_html.count('class="song-stanza"'))
        check(f"{slug}: carries the copy live region",
              "aria-live=\"polite\" data-song-copy-status" in page_html)
        check(f"{slug}: offers a Print button",
              'type="button" class="song-copy-button" data-song-print' in page_html)
        check(f"{slug}: carries the sticky reading rail",
              'class="song-rail" id="song-rail" data-song-rail' in page_html
              and 'data-reader-tools' in page_html)
        check(f"{slug}: numbers every stanza for the index",
              all(f'id="stanza-{n}"' in page_html
                  for n in range(1, len(song.get("stanzas") or []) + 1)))
        check(f"{slug}: the verse index links each stanza",
              page_html.count("data-song-index-link=") == len(song.get("stanzas") or [])
              and 'href="#song-history"' in page_html)
        check(f"{slug}: carries the in-song search",
              'placeholder="Search verses or meaning..."' in page_html
              and 'data-song-search' in page_html
              and 'data-song-search-clear' in page_html)
        check(f"{slug}: carries A− / A / A+ size controls",
              all(f'data-reading-size="{size}"' in page_html for size in ("sm", "md", "lg")))
        check(f"{slug}: shows real archive metadata in the rail",
              all(label in page_html for label in ("Category", "When sung", "Attribution")))

    reader_js = (Path(__file__).resolve().parent / "static" / "js" / "song-reader.js").read_text(
        encoding="utf-8")
    check("song-reader.js wires the Print button without inline handlers",
          'querySelector("[data-song-print]")' in reader_js and "window.print()" in reader_js
          and "onclick" not in reader_js)

    check("song page titles are unique",
          all(len(slugs) == 1 for slugs in titles.values()),
          {title: slugs for title, slugs in titles.items() if len(slugs) > 1})
    check("song page descriptions are unique",
          all(len(slugs) == 1 for slugs in descriptions.values()),
          {text[:40]: slugs for text, slugs in descriptions.items() if len(slugs) > 1})

    for song in published:
        for link in song.get("related_links") or []:
            href = link.get("href") or ""
            if not href.startswith("/"):
                continue
            target = guest.get(href)
            check(f"{song['slug']}: related link {href} returns 200",
                  target.status_code == 200, target.status_code)

    ordered = sorted(published, key=lambda s: s["sortOrder"])
    for index, song in enumerate(ordered):
        page_html = guest.get(f"/songs/{song['slug']}").get_data(as_text=True)
        previous = re.search(r'class="song-step song-step-prev" href="([^"]+)"', page_html)
        following = re.search(r'class="song-step song-step-next" href="([^"]+)"', page_html)
        expected_previous = (
            f"/songs/{ordered[index - 1]['slug']}" if index > 0 else None
        )
        expected_next = (
            f"/songs/{ordered[index + 1]['slug']}" if index < len(ordered) - 1 else None
        )
        check(f"{song['slug']}: Previous is {expected_previous}",
              (previous.group(1) if previous else None) == expected_previous,
              previous.group(1) if previous else None)
        check(f"{song['slug']}: Next is {expected_next}",
              (following.group(1) if following else None) == expected_next,
              following.group(1) if following else None)

    tail = guest.get(f"/songs/{ordered[-1]['slug']}").get_data(as_text=True)
    check(f"the last song is {ordered[-1]['slug']}", ordered[-1]["slug"] == "lal-ded-three-vakhs")
    check("the last song links back to Rind Poshmaal",
          f'/songs/{ordered[-2]["slug"]}"' in tail and ordered[-2]["slug"] == "rind-poshmaal")
    check("the last song has no Next step", "song-step-next" not in tail)

    for term in ("tulamulla", "kheer", "khrew"):
        found = guest.get("/search", query_string={"q": term})
        check(f"search finds the new song for {term}",
              found.status_code == 200 and "/songs/tulamulli-nagas-lagay-paer-paeri" in found.get_data(as_text=True),
              found.status_code)

    print("\nCalendar merge, routes and discovery files")
    kheer_day = guest.get("/calendar", query_string={"date": "2026-06-23"})
    kheer_html = kheer_day.get_data(as_text=True)
    check("the Kheer Bhawani day is served", kheer_day.status_code == 200, kheer_day.status_code)
    check("23 June 2026 carries the Kheer Bhawani mela",
          "Mata Kheer Bhawani Mela" in kheer_html)
    check("23 June 2026 credits Jyeshtha Ashtami and Tulmulla",
          "Jyeshtha Ashtami" in kheer_html and "Tulmulla" in kheer_html)
    check("the Kheer Bhawani day has an archive-link slot",
          "data-observance-links" in kheer_html)
    site_js = (Path(__file__).resolve().parent / "static" / "js" / "site.js").read_text(
        encoding="utf-8")
    check("site.js links the Kheer Bhawani family to the Tulamulla song",
          '"kheer bhawani", "jyeshtha", "zyeshtha", "tulamulla"' in site_js
          and '"/songs/tulamulli-nagas-lagay-paer-paeri"' in site_js)

    jwala_day = guest.get("/calendar", query_string={"date": "2026-06-28"})
    jwala_html = jwala_day.get_data(as_text=True)
    check("the Jwala Mukhi day is served", jwala_day.status_code == 200)
    check("28 June 2026 carries the Jwala Mukhi mela at Khrew",
          "Jwala Mukhi Mela" in jwala_html and "Khrew" in jwala_html)
    check("site.js links the Khrew family to the Tulamulla song",
          '"jwala", "khrew", "haar chodish"' in site_js)

    ganga_day = guest.get("/calendar", query_string={"date": "2026-09-19"})
    ganga_html = ganga_day.get_data(as_text=True)
    check("19 September 2026 is served", ganga_day.status_code == 200)
    check("19 September 2026 carries Ganga Ashtami", "Ganga Ashtami" in ganga_html)
    check("site.js links Ganga Ashtami to Harmukh Bartal and Gangabal",
          '"ganga ashtami", "haramukh", "gangabal"' in site_js
          and '"/songs/harmukh-bartal"' in site_js
          and '"/places/gangabal"' in site_js)
    check("the Gangabal anchor exists on /places",
          'id="gangabal"' in guest.get("/places").get_data(as_text=True))

    navami_day = guest.get("/calendar", query_string={"date": "2026-10-19"})
    navami_html = navami_day.get_data(as_text=True)
    check("19 October 2026 is served", navami_day.status_code == 200)
    check("19 October 2026 carries Mahanavami", "Mahanavami" in navami_html)
    check("site.js links the Navratri family to two Devi songs",
          '"navratri", "navaratri", "mahanavami"' in site_js
          and '"/songs/gauri-amba-gauri-dashakam"' in site_js
          and '"/songs/be-maejey-kyeh-ti-zaanay-ne-pooz-chaeni"' in site_js)

    print_style = (Path(__file__).resolve().parent / "static" / "css" / "globals.css").read_text(
        encoding="utf-8")
    check("the stylesheet carries a print block", "@media print" in print_style)
    print_block = print_style[print_style.find("@media print"):]
    check("print hides the header, footer and song controls",
          ".site-header" in print_block and ".site-footer" in print_block
          and ".song-book-bar" in print_block)
    check("print keeps stanzas whole", "break-inside: avoid" in print_block)
    check("print sets page margins", "@page" in print_block and "margin:" in print_block)
    check("print hides the sticky rail and search UI",
          ".song-rail" in print_block and ".song-search-empty" in print_block
          and ".song-search-row" in print_block)
    check("print forces every stanza visible",
          ".song-stanza[hidden] { display: block !important; }" in print_block)
    check("print forces the two-column line grid",
          ".song-sheet .song-line" in print_block)
    check("the reading rail is sticky on desktop and scrollable",
          "position: sticky" in print_style and ".song-rail" in print_style
          and "max-height: calc(100vh - 112px)" in print_style)
    check("the song layout is a two-column grid from 1024px",
          "grid-template-columns: 264px minmax(0, 1fr)" in print_style
          and "max-width: 1220px" in print_style and "max-width: 900px" in print_style)
    check("song-reader.js wires search, index and scroll-spy",
          "data-song-search" in reader_js and "data-song-index-link" in reader_js
          and "IntersectionObserver" in reader_js and "data-song-search-reset" in reader_js)

    herath = guest.get("/calendar", query_string={"date": "2026-02-14"}).get_data(as_text=True)
    check("Herath 2026 is unchanged", "Herath / Shivratri" in herath)
    navreh = guest.get("/calendar", query_string={"date": "2026-03-19"}).get_data(as_text=True)
    check("Navreh 2026 is unchanged", "Navreh" in navreh)
    check("the retired Tiky Mavas stamp stays hidden",
          "Tiky Mavas" not in guest.get("/calendar", query_string={"date": "2026-12-09"})
          .get_data(as_text=True))
    check("2027 rows are untouched by the merge",
          "2027" in guest.get("/calendar", query_string={"date": "2027-04-07"}).get_data(
              as_text=True))
    no_leak = guest.get("/calendar", query_string={"date": "2027-06-23"}).get_data(as_text=True)
    check("a 2027 day does not borrow the 2026 Kheer Bhawani label",
          "Mata Kheer Bhawani Mela" not in no_leak)

    for retired in ("/interviews",):
        response = guest.get(retired)
        check(f"{retired} redirects with 302", response.status_code == 302,
              response.status_code)
        check(f"{retired} points at /stories#interviews",
              response.headers.get("Location", "").endswith("/stories#interviews"),
              response.headers.get("Location"))
    memories_page = guest.get("/memories")
    check("/memories returns 200", memories_page.status_code == 200,
          memories_page.status_code)
    check("/memories is the Member Memories page",
          "Member" in memories_page.get_data(as_text=True)
          and "Share a memory" in memories_page.get_data(as_text=True))

    stories_html = guest.get("/stories").get_data(as_text=True)
    check("the stories page carries the #interviews anchor",
          'id="interviews"' in stories_html
          and 'aria-controls="interviews"' in stories_html
          and 'data-story-tab="interviews"' in stories_html)
    check("/stories names the folktale shelf consistently and keeps its anchors",
          f"<strong>{len(app_module.RECORDED_ARCHIVE_STORIES)}</strong> folktales" in stories_html
          and "<span>03</span> Folktales" in stories_html
          and "03 / FOLKTALES" in stories_html
          and "Recorded archive" not in stories_html
          and "recorded tales" not in stories_html
          and 'id="recorded-archive"' in stories_html
          and 'id="tab-recorded"' in stories_html
          and 'data-story-tab="recorded-archive"' in stories_html)
    folktale = app_module.FOLKTALES[0]
    folktale_page = guest.get(f"/folktales/{folktale['slug']}")
    folktale_html = folktale_page.get_data(as_text=True)
    check("/folktales/<slug> keeps its approved layout and source card",
          folktale_page.status_code == 200
          and 'class="story-reading-column"' in folktale_html
          and '<aside class="story-source-card">' in folktale_html
          and "About this telling" in folktale_html
          and "Source &amp; story type" in folktale_html
          and 'class="archive-glossary-link" href="/glossary"' in folktale_html
          and "Explore the glossary" in folktale_html,
          folktale_page.status_code)

    for memory in app_module.INTERVIEW_MEMORIES:
        memory_path = f"/memories/{memory['slug']}"
        memory_page = guest.get(memory_path)
        memory_html = memory_page.get_data(as_text=True)
        check(f"{memory_path} returns 200", memory_page.status_code == 200,
              memory_page.status_code)
        check(f"{memory_path} breadcrumb links Interviews to /stories#interviews",
              '<a href="/stories#interviews">Interviews</a>' in memory_html)
        check(f"{memory_path} breadcrumb marks the current item",
              '<span class="archive-story-breadcrumb-current" aria-current="page">Memories of home</span>'
              in memory_html)
        check(f"{memory_path} back link points at /stories#interviews",
              '<a href="/stories#interviews"><span aria-hidden="true">←</span> Back to interviews</a>'
              in memory_html)
        check(f"{memory_path} has no link to the retired /interviews shelf",
              'href="/interviews"' not in memory_html)
        check(f"{memory_path} has the boxed interview sidebar card",
              'class="interview-sidebar-card"' in memory_html
              and "About this interview" in memory_html
              and "Voice &amp; oral history" in memory_html
              and "<dt>TOLD BY</dt>" in memory_html
              and f"<dd>{memory['byline']}</dd>" in memory_html
              and "<dt>ARCHIVE SERIES</dt>" in memory_html
              and "Memories of home" in memory_html
              and "Oral history collection" in memory_html
              and memory["place"] in memory_html
              and 'class="archive-glossary-link" href="/glossary"' in memory_html
              and "Explore the glossary" in memory_html
              and "archive-source-note" not in memory_html)
        check(f"{memory_path} shows the interviewer in the sidebar card",
              memory.get("interviewer") == "Saideep Sharma"
              and "<dt>INTERVIEWED BY</dt>" in memory_html
              and "<dd>Saideep Sharma</dd>" in memory_html)

    sitemap = guest.get("/sitemap.xml")
    sitemap_text = sitemap.get_data(as_text=True)
    check("/sitemap.xml returns 200", sitemap.status_code == 200, sitemap.status_code)
    check("/sitemap.xml is served as XML",
          "xml" in (sitemap.headers.get("Content-Type") or ""), sitemap.headers.get("Content-Type"))
    try:
        import xml.etree.ElementTree as ET
        sitemap_root = ET.fromstring(sitemap_text)
        parsed_xml = True
    except Exception as error:
        sitemap_root, parsed_xml = None, False
        check("/sitemap.xml parses as XML", False, str(error))
    if parsed_xml:
        check("/sitemap.xml parses as XML", True)
        locs = [
            node.text for node in sitemap_root.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")
            if node.text
        ]
        paths = [urllib.parse.urlsplit(url).path for url in locs]
        check("the sitemap is not empty", len(paths) > 20, len(paths))
        check("the sitemap excludes /interviews", "/interviews" not in paths)
        check("the sitemap includes the public /memories page", "/memories" in paths)
        for song in published:
            check(f"the sitemap lists /songs/{song['slug']}",
                  f"/songs/{song['slug']}" in paths)
        broken = [path for path in paths if guest.get(path).status_code != 200]
        check("every sitemap URL returns 200", not broken, broken[:5])

    robots = guest.get("/robots.txt")
    robots_text = robots.get_data(as_text=True)
    check("/robots.txt returns 200", robots.status_code == 200, robots.status_code)
    check("/robots.txt is plain text",
          "text/plain" in (robots.headers.get("Content-Type") or ""),
          robots.headers.get("Content-Type"))
    check("/robots.txt allows crawling", "User-agent: *" in robots_text and "Allow: /" in robots_text)
    check("/robots.txt names the sitemap", "Sitemap:" in robots_text and "/sitemap.xml" in robots_text)

    for path in ("/", "/songs", "/calendar", "/culture", "/about"):
        page_html = guest.get(path).get_data(as_text=True)
        match = re.search(r'<link rel="canonical" href="([^"]+)"', page_html)
        check(f"{path} carries a canonical link", bool(match))
        if match:
            check(f"{path} canonical has no query string", "?" not in match.group(1),
                  match.group(1))
            check(f"{path} canonical names its own path",
                  urllib.parse.urlsplit(match.group(1)).path == path or path == "/",
                  match.group(1))

    missing = guest.get("/this-page-is-not-here")
    missing_html = missing.get_data(as_text=True)
    check("a bogus URL returns 404", missing.status_code == 404, missing.status_code)
    check("the 404 page is styled and navigable",
          "Back to the home page" in missing_html and "/songs" in missing_html)

    print("\n19. Full-site QA: data integrity, metadata, links, forms and CSS guards")

    html_unescape = html_lib.unescape
    data_dir = Path(__file__).resolve().parent / "data"
    mojibake_markers = ("Ã", "Â", "â€", "ðŸ", "\ufffd", "\u00c3\u00a2")
    json_files = sorted(data_dir.glob("*.json"))
    check("the data directory has JSON files to audit", bool(json_files), len(json_files))
    for path in json_files:
        raw = path.read_text(encoding="utf-8")
        try:
            json.loads(raw)
            parsed_ok = True
        except Exception as error:
            parsed_ok = False
            check(f"{path.name} parses as JSON", False, str(error))
        if parsed_ok:
            check(f"{path.name} parses as JSON", True)
        bad = [m for m in mojibake_markers if m in raw]
        check(f"{path.name} has no mojibake markers", not bad, bad)

    song_data = json.loads((data_dir / "songs.json").read_text(encoding="utf-8"))
    long_excerpts = [s.get("slug") for s in song_data
                     if len((s.get("excerpt") or "").strip()) > 155]
    check("every song excerpt is 155 characters or fewer", not long_excerpts, long_excerpts)
    song_titles = [s.get("title", "").strip() for s in song_data]
    check("song titles are unique", len(song_titles) == len(set(song_titles)), song_titles)
    check("every song has a title, category and stanzas", all(
        s.get("title") and s.get("category") and s.get("stanzas") for s in song_data))

    sm_text = guest.get("/sitemap.xml").get_data(as_text=True)
    sm_paths = [urllib.parse.urlsplit(url).path
                for url in re.findall(r"<loc>(.*?)</loc>", sm_text)]
    check("the sitemap has pages to audit", len(sm_paths) > 20, len(sm_paths))

    titles = {}
    descriptions_too_long = []
    missing_descriptions = []
    h1_counts = []
    missing_canonical = []
    broken_internal = set()
    internal_links = set()
    for path in sm_paths:
        response = guest.get(path)
        if response.status_code != 200:
            continue
        page_html = response.get_data(as_text=True)
        title_match = re.search(r"<title>(.*?)</title>", page_html, re.S)
        title = (title_match.group(1).strip() if title_match else "")
        titles.setdefault(title, []).append(path)
        desc = re.search(r'<meta name="description" content="([^"]*)"', page_html)
        if not desc or not desc.group(1).strip():
            missing_descriptions.append(path)
        elif len(html_unescape(desc.group(1).strip())) > 155:
            descriptions_too_long.append((path, len(html_unescape(desc.group(1).strip()))))
        h1s = len(re.findall(r"<h1[\s>]", page_html))
        if h1s != 1:
            h1_counts.append((path, h1s))
        if not re.search(r'<link rel="canonical" href="[^"]+"', page_html):
            missing_canonical.append(path)
        for href in re.findall(r'href="(/[^"#?]*)"', page_html):
            if href.startswith("/static/") or href in ("/logout", "/auth/") or href.startswith("/auth/"):
                continue
            internal_links.add(href)

    for retired_href in ("/interviews",):
        check(f"no sitemap page links to {retired_href}",
              retired_href not in internal_links,
              sorted(href for href in internal_links if href == retired_href))
    duplicate_titles = {t: p for t, p in titles.items() if len(p) > 1}
    check("every sitemap page has a unique title", not duplicate_titles, list(duplicate_titles.items())[:4])
    check("every sitemap page has a meta description", not missing_descriptions, missing_descriptions[:6])
    check("every sitemap meta description is 155 characters or fewer",
          not descriptions_too_long, descriptions_too_long[:6])
    check("every sitemap page has exactly one h1", not h1_counts, h1_counts[:6])
    check("every sitemap page has a canonical link", not missing_canonical, missing_canonical[:6])
    for href in sorted(internal_links):
        if guest.get(href).status_code not in (200, 302):
            broken_internal.add(href)
    check("every internal link on sitemap pages resolves", not broken_internal, sorted(broken_internal)[:8])

    home_html = guest.get("/").get_data(as_text=True)
    check("home has the More menu control", 'data-more-toggle' in home_html and 'id="more-menu"' in home_html)
    check("home has the mobile menu control", 'data-menu-toggle' in home_html and 'id="mobile-navigation"' in home_html)
    check("home has the theme toggle", 'data-theme-toggle' in home_html)
    check("footer logo alt is Satisar Archives", 'class="footer-logo"' in home_html and 'alt="Satisar Archives"' in home_html)

    search_html = guest.get("/search").get_data(as_text=True)
    check("/search returns 200 with the search form", 'id="search-page-q"' in search_html
          and 'action="/search"' in search_html and search_html.count("<h1") == 1)
    for term in ("sharika", "tulamulla", "herath", "harmukh"):
        result = guest.get("/search", query_string={"q": term})
        result_html = result.get_data(as_text=True)
        check(f"/search?q={term} returns 200 with results",
              result.status_code == 200 and "search-group" in result_html, result.status_code)
    empty_html = guest.get("/search", query_string={"q": "zyzzxq-none"}).get_data(as_text=True)
    check("/search shows the empty state for a zero result",
          "Nothing found" in empty_html and "empty-archive" in empty_html)

    contribute_html = guest.get("/contribute").get_data(as_text=True)
    check("/contribute returns 200 with its form", 'data-contribution-form' in contribute_html
          and 'name="storyText"' in contribute_html and contribute_html.count("<h1") == 1)
    suggest_html = guest.get("/suggest").get_data(as_text=True)
    check("/suggest returns 200 with its form", 'id="suggestion-form-title"' in suggest_html
          and 'name="suggested_value"' in suggest_html and suggest_html.count("<h1") == 1)

    css_text = (Path(__file__).resolve().parent / "static" / "css" / "globals.css").read_text(encoding="utf-8")
    check("stanza, notes and history have header-clearing scroll margins",
          ".song-stanza, .song-notes, .song-history { scroll-margin-top: 104px; }" in css_text)
    check("stories anchors, #folktales and #interviews have scroll margins",
          ".stories-page [id], #folktales, #interviews { scroll-margin-top: 96px; }" in css_text)
    check("the current breadcrumb item stays muted, not link green",
          ".archive-story-breadcrumb [aria-current=\"page\"], .archive-story-breadcrumb-current { color: var(--subtle); font-weight: 600; }"
          in css_text)
    check("light input border token is present", "--input-border: #857f74;" in css_text)
    check("dark input border token is present", "--input-border: #7d776d;" in css_text)
    check("form controls use the input border token",
          ".form-field input, .form-field select, .form-field textarea { width: 100%; min-height: 44px; border: 1px solid var(--input-border);" in css_text)
    check("header search uses the input border and placeholder tokens",
          "border: 1px solid var(--input-border); border-radius: 999px; background: var(--input-bg);" in css_text
          and ".header-search input::placeholder { color: var(--input-placeholder); opacity: 1; }" in css_text)

    print("\n20. Song rail: confined sticky region and hide/show controls")
    reader_js = (Path(__file__).resolve().parent / "static" / "js" / "song-reader.js").read_text(encoding="utf-8")
    check("song-reader.js wires the rail hide button",
          "data-song-rail-hide" in reader_js and "is-rail-hidden" in reader_js)
    check("song-reader.js wires the rail show button", "data-song-rail-show" in reader_js)
    check("song-reader.js has no inline onclick handler", "onclick" not in reader_js)
    check("song-reader.js guards the stored rail choice",
          "localStorage" in reader_js and "catch" in reader_js)
    check("the collapsed rail keeps a centered single column",
          ".song-layout.is-rail-hidden {" in css_text
          and "max-width: 900px;" in css_text and "margin-inline: auto;" in css_text)
    check("the rail is capped to the viewport and does not scroll as a whole",
          "max-height: calc(100vh - 112px);" in css_text
          and ".song-layout.is-rail-hidden .song-rail { display: none; }" in css_text)
    check("verse index entries stay on one line with an ellipsis",
          "white-space: nowrap;" in css_text and "text-overflow: ellipsis;" in css_text
          and ".song-index-list {\n    flex: 1 1 auto;\n    min-height: 0;" in css_text)
    check("hide/show buttons are hidden on mobile and in print",
          ".song-rail-hide,\n.song-rail-show {\n  display: none;" in css_text
          and ".song-rail-jump, .song-rail-hide, .song-rail-show," in css_text)
    search_input_block = css_text[css_text.find(".song-search-input {"):][:260]
    check("song search input keeps the --input-border styling",
          "border: 1px solid var(--input-border);" in search_input_block,
          search_input_block[:120])
    check("verse, word-notes and history anchors keep the 104px scroll margin",
          ".song-stanza, .song-notes, .song-history { scroll-margin-top: 104px; }" in css_text
          and "#word-notes, #history { scroll-margin-top: 104px; }" in css_text)

    for song in published:
        path = f"/songs/{song['slug']}"
        page_html = guest.get(path).get_data(as_text=True)
        check(f"{path}: hide/show rail buttons render",
              "data-song-rail-hide" in page_html and "data-song-rail-show" in page_html
              and "aria-label=\"Hide reading sidebar\"" in page_html
              and "aria-label=\"Show reading sidebar\"" in page_html)
        check(f"{path}: rail buttons have no inline onclick",
              not re.search(r'<button[^>]*data-song-rail-(?:hide|show)[^>]*onclick', page_html))
        layout_pos = page_html.find('class="song-layout"')
        after_pos = page_html.find('class="song-after"')
        history_pos = page_html.find('class="song-history"')
        segment = page_html[layout_pos:after_pos] if layout_pos != -1 and after_pos > layout_pos else ""
        depth = 0
        for tag in re.findall(r"<div\b|</div>", segment):
            depth += 1 if tag != "</div>" else -1
        check(f"{path}: History & tradition sits outside the sticky-rail grid",
              layout_pos != -1 and after_pos > layout_pos and history_pos > after_pos
              and depth == 0 and "History &amp; tradition" in page_html[history_pos:])

    print("\n21. Rajatarangini archival images")
    from PIL import Image as PILImage
    raja_expected = {
        "queen-didda": (
            "/static/img/rajatarangini/queen-didda.jpg",
            "Copper coins struck during the reign of Queen Didda of Kashmir (979–1003 CE), showing seated and standing figures",
            "Copper coinage struck in the name of Queen Didda (979–1003 CE).",
            "Old India Coins · CC BY-SA 4.0 · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Queen_Didda_coin.jpg",
        ),
        "mihirakula": (
            "/static/img/rajatarangini/mihirakula.jpg",
            "Archival 1905 halftone view of the snow-covered Pir Panjal mountain range rising above Kashmir",
            "The Pir Panjal range (c. 1905 archival halftone)—the high mountain wall associated with Kalhana's account of Mihirakula's march.",
            "F. Hartmann, London (c. 1905) · CC BY 4.0 · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Pir-panjal-range_0.jpg",
        ),
        "destruction-of-narapura": (
            "/static/img/rajatarangini/destruction-of-narapura.jpg",
            "1868 archival photograph by John Burke showing excavated stone columns of ruined ancient temple architecture along the Jhelum in Kashmir",
            "Excavated stone temple ruins along the Vitasta (Jhelum) valley, photographed by John Burke in 1868.",
            "John Burke (1868) · British Library · Public Domain · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Ruins_of_a_9th_century_Hindu_temple_in_Kashmir,_1868_photo.jpg",
        ),
        "suyya": (
            "/static/img/rajatarangini/suyya.jpg",
            "Archival nineteenth-century photograph of a wooden bridge crossing the Jhelum (Vitasta) river at Baramulla in Kashmir",
            "The Vitasta (Jhelum) at Baramulla (19th-century archival view)—near the gorge Suyya cleared to drain the valley.",
            "Samuel Bourne / Wellcome Collection · CC BY 4.0 · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Baramula,_Kashmir;_a_bridge_over_the_river_Jehlum_with_a_Wellcome_V0037801.jpg",
        ),
        "lalitaditya-muktapida": (
            "/static/img/rajatarangini/lalitaditya-muktapida.jpg",
            "1864 archival photograph of the stone ruins of the Martand Sun Temple in Kashmir built by Lalitaditya Muktapida",
            "Ruins of the Martand Sun Temple near Anantnag (c. 1864 archival photograph), raised by Lalitaditya Muktapida.",
            "Attributed to Samuel Bourne / J. Paul Getty Museum · Public Domain (CC0) · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Martand_Sun_Temple_in_1864.jpg",
        ),
        "avantivarman": (
            "/static/img/rajatarangini/avantivarman.jpg",
            "1868 archival photograph by John Burke of the carved stone ruins of the Avantiswami Temple at Avantipura in Kashmir",
            "Ruins of the Avantiswami Temple at Avantipura (1868 archival photograph by John Burke), raised by King Avantivarman.",
            "John Burke / British Library (1868) · Public Domain (CC0) · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Avantiswami_temple_wall_ruins,_Avantipore_in_1868.jpg",
        ),
        "king-harsha": (
            "/static/img/rajatarangini/king-harsha.jpg",
            "Coin of King Harshadeva of Kashmir (1089–1101 CE) showing a mounted horseman with Sharada script inscription and a seated goddess",
            "Coinage of King Harshadeva of Kashmir (1089–1101 CE), inscribed ‘Sri Harsadeva’ in Sharada script.",
            "Classical Numismatic Group (CNG Coins) · CC BY-SA 3.0 · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Harshadeva_of_Kashmir_1089-1101_CE.jpg",
        ),
        "meghavahana": (
            "/static/img/rajatarangini/meghavahana.jpg",
            "Fourth-century moulded terracotta relief tile from Harwan, Kashmir, depicting a mounted archer",
            "Fourth-century terracotta relief tile from Harwan, Kashmir (Cleveland Museum of Art)—from the early Kashmir era recalled in Book III.",
            "Cleveland Museum of Art · Public Domain (CC0) · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:India,_Kashmir,_Harwan,_4th_century_-_Archer_on_Horse_-_1959.133_-_Cleveland_Museum_of_Art.jpg",
        ),
        "queen-sugandha": (
            "/static/img/rajatarangini/queen-sugandha.jpg",
            "1868 archival photograph of the carved stone ruins of the Sugandhesa Temple at Pattan in Kashmir",
            "Ruins of the Sugandhesa Temple at Pattan (1868 archival photograph), founded by Queen Sugandha.",
            "Archival 1868 photograph · Public Domain · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Sugandhesa_Temple.jpg",
        ),
        "kalhana-river-of-kings": (
            "/static/img/rajatarangini/kalhana-river-of-kings.jpg",
            "Folio of a seventeenth-century Sharada-script manuscript of Kalhana's Rajatarangini scribed by Rajanaka Ratnakantha around 1648–49",
            "Sharada-script folio of Kalhana’s Rajatarangini scribed by Rajanaka Ratnakantha (c. 1648–49), preserved in Jammu.",
            "Rajanaka Ratnakantha (c. 1648–49) · Public Domain · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Folio_of_a_manuscript_of_the_Rajatarangini_by_Kalhana,_scribed_by_R%C4%81j%C4%81naka_Ratnaka%E1%B9%87%E1%B9%ADha,_ca.1648%E2%80%9349.jpg",
        ),
        "pravarasena-ii": (
            "/static/img/rajatarangini/pravarasena-ii.jpg",
            "1868 archival photograph by John Burke of the ancient stone temple at Pandrethan near Srinagar, site of Puranadhisthana",
            "The ancient temple at Pandrethan (1868 archival photograph by John Burke)—standing on the site of Puranadhisthana, the old capital before Pravarasena II built Pravarapura.",
            "John Burke / British Library (1868) · Public Domain (CC0) · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Ruins_of_a_10th_century_Hindu_temple_at_Pandrethan_near_Srinagar_Kashmir,_1868_photo.jpg",
        ),
        "gopaditya": (
            "/static/img/rajatarangini/gopaditya.jpg",
            "1868 archival photograph by John Burke of the Jyeshteshvara (Shankaracharya) stone temple atop Gopadri Hill overlooking Srinagar",
            "The Jyeshteshvara (Shankaracharya) temple on Gopadri Hill near Srinagar (1868 archival photograph by John Burke), linked by Kalhana to King Gopaditya.",
            "John Burke / British Library (1868) · Public Domain (CC0) · Wikimedia Commons",
            "https://commons.wikimedia.org/wiki/File:Shankaracharya_temple.jpg",
        ),
    }
    raja_fields = {tale["slug"]: tale for tale in app_module.RAJATARANGINI_STORIES}
    stories_page = guest.get("/stories")
    stories_html = stories_page.get_data(as_text=True)
    check("/stories returns 200 for the Rajatarangini shelf",
          stories_page.status_code == 200, stories_page.status_code)
    check("the twelve Rajatarangini chronicles are present",
          set(raja_fields) == set(raja_expected), sorted(raja_fields))
    for slug, expected in raja_expected.items():
        tale = raja_fields.get(slug, {})
        image, alt, caption, credit, credit_url = expected
        escaped_alt = alt.replace("'", "&#39;")
        escaped_caption = caption.replace("'", "&#39;")
        for field, value in (
            ("image", image), ("image_alt", alt), ("image_caption", caption),
            ("image_credit", credit), ("image_credit_url", credit_url),
        ):
            check(f"{slug} declares {field}", tale.get(field) == value, tale.get(field))
        image_path = (Path(__file__).resolve().parent / "static" / "img"
                      / "rajatarangini" / Path(image).name)
        check(f"{slug} image file exists on disk", image_path.is_file(), str(image_path))
        if image_path.is_file():
            check(f"{slug} image is larger than 10 KB",
                  image_path.stat().st_size > 10 * 1024, image_path.stat().st_size)
            with PILImage.open(image_path) as opened:
                opened.verify()
            with PILImage.open(image_path) as opened:
                width, height = opened.size
                image_format = opened.format
            check(f"{slug} image is a valid JPEG with dimensions",
                  image_format == "JPEG" and width > 0 and height > 0 and width <= 1200,
                  (image_format, width, height))
        asset = guest.get(image)
        check(f"{slug} static image URL answers 200", asset.status_code == 200, asset.status_code)
        check(f"{slug} static image URL is served as JPEG",
              "image/jpeg" in (asset.headers.get("Content-Type") or ""),
              asset.headers.get("Content-Type"))
        page = guest.get(f"/stories/rajatarangini/{slug}")
        html = page.get_data(as_text=True)
        check(f"/stories/rajatarangini/{slug} returns 200", page.status_code == 200, page.status_code)
        check(f"{slug} detail renders the archival plate",
              '<figure class="archive-plate">' in html)
        check(f"{slug} detail renders the image with non-empty alt",
              f'<img src="{image}" alt="{escaped_alt}" width="{tale["image_width"]}" height="{tale["image_height"]}" loading="lazy" decoding="async" />' in html)
        check(f"{slug} detail renders the caption",
              f'<span class="archive-plate-caption-text">{escaped_caption}</span>' in html)
        check(f"{slug} detail renders the Wikimedia credit link",
              f'<a class="archive-plate-credit" href="{credit_url}"'
              ' target="_blank" rel="noopener noreferrer">'
              f'{credit}</a>' in html)
        tools_pos = html.find("data-reader-tools")
        meta_pos = html.find('class="archive-story-meta"')
        aside_start = html.find('<aside class="archive-reading-index has-archive-plate"')
        title_pos = html.find('class="archive-index-title"')
        figure_pos = html.find('<figure class="archive-plate">')
        aside_end = html.find("</aside>", aside_start)
        prose_pos = html.find('id="story-prose"')
        check(f"{slug} detail places the plate inside the left sidebar below the index title",
              -1 < meta_pos < tools_pos < aside_start < title_pos < figure_pos < aside_end < prose_pos,
              (meta_pos, tools_pos, aside_start, title_pos, figure_pos, aside_end, prose_pos))
        check(f"{slug} detail renders the zoom trigger button",
              'type="button" class="archive-plate-zoom" data-plate-zoom aria-label="Inspect archival image larger"'
              in html)
        check(f"{slug} detail renders the zoom dialog with Close",
              f'<dialog class="archive-plate-dialog" data-plate-dialog aria-label="{tale["title"]} archival image">'
              in html
              and 'class="archive-plate-dialog-close" data-plate-close>Close</button>' in html)
        check(f"{slug} detail zoom controls have no inline onclick",
              not re.search(r'<button[^>]*data-plate-(?:zoom|close)[^>]*onclick', html))
        check(f"/stories shelf renders the {slug} thumbnail with non-empty alt",
              f'<img src="{image}" alt="{escaped_alt}" width="{tale["image_width"]}" height="{tale["image_height"]}" loading="lazy" decoding="async" />' in stories_html)
        check(f"/stories shelf renders the {slug} caption and Wikimedia credit link",
              escaped_caption in stories_html and credit_url in stories_html
              and credit in stories_html)
    check("the Rajatarangini shelf renders every thumbnail figure",
          stories_html.count('class="story-card-thumb"') == len(app_module.RAJATARANGINI_STORIES),
          stories_html.count('class="story-card-thumb"'))
    check("the Rajatarangini shelf shows the dynasty quick-reference block",
          'class="chronicle-dynasties"' in stories_html
          and "Dynasties in Kalhana’s Chronicle" in stories_html
          and stories_html.count('class="chronicle-dynasty-row"') == 4
          and all(era in stories_html for era in (
              "Early Kashmir · Gonanda era and Books I–III",
              "Karkota Dynasty · 8th century",
              "Utpala Dynasty · 9th–10th century",
              "Utpala-successor and Lohara Dynasty · 10th–11th century",
          )))
    dynasty_start = stories_html.find('class="chronicle-dynasties"')
    dynasty_end = stories_html.find('class="story-editorial-grid"', dynasty_start)
    dynasty_links = re.findall(
        r'href="(/stories/rajatarangini/[a-z0-9-]+)"',
        stories_html[dynasty_start:dynasty_end],
    )
    check("the dynasty block links every adapted chapter",
          set(dynasty_links) == {
              f"/stories/rajatarangini/{tale['slug']}" for tale in app_module.RAJATARANGINI_STORIES
          }, dynasty_links)
    check("the dynasty block names Queen Sugandha and the chronicler anchor",
          "Queen Sugandha</a>" in stories_html[dynasty_start:dynasty_end]
          and "Kalhana &amp; the River of Kings</a>" in stories_html[dynasty_start:dynasty_end]
          and "Chronicler’s anchor:" in stories_html)
    for href in sorted(set(dynasty_links)):
        check(f"dynasty link {href} returns 200", guest.get(href).status_code == 200)
    check("the dynasty block links Gopaditya and Pravarasena II as chapters",
          "/stories/rajatarangini/gopaditya" in stories_html[dynasty_start:dynasty_end]
          and "/stories/rajatarangini/pravarasena-ii" in stories_html[dynasty_start:dynasty_end]
          and "not yet adapted" not in stories_html)
    check("shelf thumbnails use 16 / 10 cover framing",
          "background: var(--surface-soft); aspect-ratio: 16 / 10;" in css_text
          and "aspect-ratio: 16 / 10; object-fit: cover;" in css_text)
    check("the sidebar plate uses a full-width natural-ratio image",
          ".archive-plate { margin: 18px 0 0; border: 1px solid var(--line); border-radius: 12px;" in css_text
          and ".archive-plate-zoom img { display: block; width: 100%; height: auto; }" in css_text)
    check("mobile moves the sidebar plate below the prose",
          "@media (max-width: 1023px)" in css_text
          and ".archive-reading-layout.has-archive-plate > .story-prose { order: 4; }" in css_text
          and ".archive-reading-layout.has-archive-plate .archive-reading-index > .archive-plate { order: 5;" in css_text)
    check("the lightbox dialog caps the full image",
          ".archive-plate-dialog-img { display: block; width: auto; height: auto; max-width: 90vw; max-height: 80vh; object-fit: contain;"
          in css_text)
    check("print keeps the archival plate on white with break-inside avoid",
          "break-inside: avoid; page-break-inside: avoid;" in css_text
          and ".archive-plate { max-width: none !important;" in css_text
          and ".archive-reading-index.has-archive-plate { display: block !important;" in css_text
          and ".archive-plate-hint { display: none !important; }" in css_text
          and ".archive-plate-dialog { display: none !important; }" in css_text)
    plate_js_path = (Path(__file__).resolve().parent / "static" / "js" / "archive-plate.js")
    check("archive-plate.js exists", plate_js_path.is_file(), str(plate_js_path))
    plate_js = plate_js_path.read_text(encoding="utf-8") if plate_js_path.is_file() else ""
    check("archive-plate.js wires the zoom trigger, close button, Escape and backdrop",
          "data-plate-zoom" in plate_js and "data-plate-close" in plate_js
          and "showModal" in plate_js and "Escape" in plate_js
          and "event.target === dialog" in plate_js and "trigger.focus" in plate_js)
    check("archive-plate.js has no inline onclick handler", "onclick" not in plate_js)
    base_html = guest.get("/").get_data(as_text=True)
    check("base layout loads archive-plate.js", "/static/js/archive-plate.js" in base_html)
    shelves_js = (Path(__file__).resolve().parent / "static" / "js" / "story-shelves.js").read_text(encoding="utf-8")
    check("the stories tab script keeps the hash aliases",
          '"memories-of-home": "interviews"' in shelves_js
          and '"rajatarangini": "rajatarangini-collection"' in shelves_js
          and '"recorded": "recorded-archive"' in shelves_js)
    interview_css = (Path(__file__).resolve().parent / "static/css/globals.css").read_text(encoding="utf-8")
    check("the interview sidebar card is a sticky bordered surface with dark-mode contrast",
          ".interview-sidebar-card" in interview_css
          and "position: sticky" in interview_css
          and "top: 104px" in interview_css
          and "border: 1px solid var(--line)" in interview_css
          and "border-radius: 18px" in interview_css
          and "padding: 20px" in interview_css
          and ':root[data-theme="dark"] .interview-sidebar-card' in interview_css)
    check("the interview layout balances at 260px and stacks cleanly below 960px",
          "grid-template-columns: 260px minmax(0, 680px)" in interview_css
          and "@media (max-width: 959px)" in interview_css
          and ".interview-sidebar-card { position: static; width: 100%; max-width: none; }" in interview_css)

    print("\n22. Interviewer attribution")
    check("every live interview credits Saideep Sharma as interviewer",
          all(memory.get("interviewer") == "Saideep Sharma"
              for memory in app_module.INTERVIEW_MEMORIES),
          [memory.get("interviewer") for memory in app_module.INTERVIEW_MEMORIES])
    stories_html = guest.get("/stories").get_data(as_text=True)
    check("/stories interview cards render the subtle interviewer line",
          stories_html.count('class="story-card-interviewer"')
          == len(app_module.INTERVIEW_MEMORIES)
          and stories_html.count("Interviewed by Saideep Sharma")
          == len(app_module.INTERVIEW_MEMORIES),
          (stories_html.count('class="story-card-interviewer"'),
           len(app_module.INTERVIEW_MEMORIES)))
    home_html = guest.get("/").get_data(as_text=True)
    check("home voice cards render the interviewer line",
          home_html.count('class="voice-card-interviewer"') == 3
          and home_html.count("Interviewed by Saideep Sharma") >= 3,
          home_html.count('class="voice-card-interviewer"'))
    for memory in app_module.INTERVIEW_MEMORIES:
        detail = guest.get(f"/memories/{memory['slug']}")
        detail_html = detail.get_data(as_text=True)
        check(f"{memory['slug']} detail shows the interviewer in the metadata header",
              detail.status_code == 200
              and '<span class="interview-meta-credit">Interviewed by Saideep Sharma</span>'
              in detail_html,
              detail.status_code)
        match = re.search(r'<script type="application/ld\+json">(.*?)</script>', detail_html, re.S)
        ld = json.loads(match.group(1)) if match else {}
        check(f"{memory['slug']} detail keeps the interviewer in JSON-LD",
              ld.get("contributor", {}).get("name") == "Saideep Sharma", ld.get("contributor"))

    for label, extra in (("missing", {}), ("blank", {"interviewer": ""})):
        temp_memory = dict(app_module.INTERVIEW_MEMORIES[0])
        temp_memory["slug"] = f"interviewer-{label}-check"
        temp_memory.pop("interviewer", None)
        temp_memory.update(extra)
        app_module.INTERVIEW_MEMORIES.append(temp_memory)
        try:
            blank_page = guest.get(f"/memories/{temp_memory['slug']}")
            blank_html = blank_page.get_data(as_text=True)
            check(f"an interview with a {label} interviewer still renders cleanly",
                  blank_page.status_code == 200
                  and "Interviewed by" not in blank_html
                  and "interview-meta-credit" not in blank_html
                  and "<dt>INTERVIEWED BY</dt>" not in blank_html,
                  blank_page.status_code)
        finally:
            app_module.INTERVIEW_MEMORIES.remove(temp_memory)

    recorded_by_memory = dict(app_module.INTERVIEW_MEMORIES[0])
    recorded_by_memory["slug"] = "interviewer-recorded-by-check"
    recorded_by_memory.pop("interviewer", None)
    recorded_by_memory["recorded_by"] = "Archive Desk"
    app_module.INTERVIEW_MEMORIES.append(recorded_by_memory)
    try:
        rb_page = guest.get(f"/memories/{recorded_by_memory['slug']}")
        rb_html = rb_page.get_data(as_text=True)
        check("an interview with recorded_by renders that credit in the sidebar card",
              rb_page.status_code == 200
              and "<dt>INTERVIEWED BY</dt>" in rb_html
              and "<dd>Archive Desk</dd>" in rb_html
              and "Interviewed by Archive Desk" in rb_html,
              rb_page.status_code)
    finally:
        app_module.INTERVIEW_MEMORIES.remove(recorded_by_memory)

    search_html = guest.get("/search?q=Saideep+Sharma").get_data(as_text=True)
    check("search finds interviews by interviewer name",
          f'href="/memories/{app_module.INTERVIEW_MEMORIES[0]["slug"]}"' in search_html)

    print("\n23. Soft-hidden test profiles and their activity")

    def sql_write(statement, params=()):
        conn = app_module._connect_community()
        try:
            conn.execute(statement, params)
            conn.commit()
        finally:
            conn.close()

    stamp = app_module._iso_now()
    hidden_vid = "vid-hidden-demo-23"
    visible_one = "vid-visible-one-23"
    visible_two = "vid-visible-two-23"
    for vid, handle, name, hidden in (
        (visible_one, "visible_one_23", "Visible One", 0),
        (visible_two, "visible_two_23", "Visible Two", 0),
        (hidden_vid, "hidden_demo_23", "Hidden Demo", 1),
        ("demo-01", "demo_01_23", "Demo 01", 1),
    ):
        sql_write(
            "insert or ignore into profiles (visitor_id, handle, display_name,"
            " is_public, is_hidden, created_at, updated_at) values (?,?,?,?,?,?,?)",
            (vid, handle, name, 1, hidden, stamp, stamp),
        )

    # Hidden profile activity, plus orphan seeded demo-01 activity (no profile row).
    sql_write(
        "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
        ("visible-post-23", visible_one, "visible post marker vv23", stamp),
    )
    for post_id, actor, body in (
        ("hidden-post-23", hidden_vid, "hidden post marker hh23"),
        ("demo01-post-23", "demo-01", "orphan seeded marker dd23"),
    ):
        sql_write(
            "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
            (post_id, actor, body, stamp),
        )
    for post_id, actor in (
        ("visible-post-23", visible_two),
        ("visible-post-23", hidden_vid),
        ("visible-post-23", "demo-01"),
    ):
        sql_write(
            "insert or ignore into post_likes (post_id, visitor_id, created_at) values (?,?,?)",
            (post_id, actor, stamp),
        )
    for cid, actor, name, body in (
        ("visible-reply-23", visible_two, "Visible Two", "visible reply marker vv23"),
        ("hidden-reply-23", hidden_vid, "Hidden Demo", "hidden reply marker hh23"),
        ("demo01-reply-23", "demo-01", "Demo 01", "orphan reply marker dd23"),
    ):
        sql_write(
            "insert into post_comments (id, post_id, visitor_id, author_name, body, created_at)"
            " values (?,?,?,?,?,?)",
            (cid, "visible-post-23", actor, name, body, stamp),
        )
    for follower, followee in (
        (visible_one, visible_two),
        (hidden_vid, visible_two),
        (hidden_vid, visible_one),
        (visible_one, hidden_vid),
        ("demo-01", visible_two),
    ):
        sql_write(
            "insert or ignore into follows (follower_key, followee_key, created_at) values (?,?,?)",
            (follower, followee, stamp),
        )
    sql_write(
        "insert into notifications (id, recipient_key, actor_key, kind, post_id, excerpt, created_at)"
        " values (?,?,?,?,?,?,?)",
        ("hidden-notification-23", visible_one, hidden_vid, "like", "visible-post-23", "", stamp),
    )

    # A visible story by a visible member, and one credited to the hidden handle.
    sql_write(
        "insert into published_stories (slug, title, category, excerpt, body,"
        " author_name, author_handle, published_at) values (?,?,?,?,?,?,?,?)",
        ("hidden-check-story-23", "Hidden Check Story", "Memory", "A visible story.",
         "A visible story body for hidden profile checks.", "Visible One",
         "visible_one_23", stamp),
    )
    sql_write(
        "insert into published_stories (slug, title, category, excerpt, body,"
        " author_name, author_handle, published_at) values (?,?,?,?,?,?,?,?)",
        ("hidden-author-story-23", "Hidden Author Story", "Memory", "Not public.",
         "This story belongs to a hidden profile.", "Hidden Demo",
         "hidden_demo_23", stamp),
    )
    for cid, actor, name, body in (
        ("story-comment-visible-23", "vid-story-guest-23", "Story Guest", "visible story comment vv23"),
        ("story-comment-hidden-23", hidden_vid, "Hidden Demo", "hidden story comment hh23"),
        ("story-comment-demo01-23", "demo-01", "Demo 01", "orphan story comment dd23"),
    ):
        sql_write(
            "insert into comments (id, slug, author_name, body, visitor_id, created_at)"
            " values (?,?,?,?,?,?)",
            (cid, "hidden-check-story-23", name, body, actor, stamp),
        )
    for actor in ("vid-story-guest-23", hidden_vid):
        sql_write(
            "insert or ignore into reactions (slug, kind, visitor_id, created_at) values (?,?,?,?)",
            ("hidden-check-story-23", "heart", actor, stamp),
        )
        sql_write(
            "insert or ignore into story_views (slug, visitor_id, day) values (?,?,?)",
            ("hidden-check-story-23", actor, stamp[:10]),
        )
    story_key = "community:hidden-check-story-23"
    for actor in (visible_two, hidden_vid):
        sql_write(
            "insert or ignore into story_likes (story_key, profile_visitor_id) values (?,?)",
            (story_key, actor),
        )
    for rid, actor, name, body in (
        ("reflection-visible-23", visible_two, "Visible Two", "visible reflection vv23"),
        ("reflection-hidden-23", hidden_vid, "Hidden Demo", "hidden reflection hh23"),
    ):
        sql_write(
            "insert into story_comments (id, story_key, profile_visitor_id, author_name, body, created_at)"
            " values (?,?,?,?,?,?)",
            (rid, story_key, actor, name, body, stamp),
        )

    check("the hidden flag keeps the profile and activity rows (no deletions)",
          rows("select is_hidden from profiles where handle = 'hidden_demo_23'")[0]["is_hidden"] == 1
          and rows("select count(*) n from community_posts where id = 'hidden-post-23'")[0]["n"] == 1,
          rows("select is_hidden from profiles where handle = 'hidden_demo_23'"))
    check("a hidden profile page returns 404 to visitors",
          guest.get("/u/hidden_demo_23").status_code == 404)
    hidden_client = app_module.app.test_client()
    hidden_client.set_cookie("satisar_csrf", CSRF)
    hidden_client.set_cookie("satisar_vid", app_module._sign_visitor_id(hidden_vid))
    check("a hidden profile page returns 404 even on its own device",
          hidden_client.get("/u/hidden_demo_23").status_code == 404)
    check("the visible member page remains public",
          guest.get("/u/visible_one_23").status_code == 200)

    people_html = guest.get("/people").get_data(as_text=True)
    check("/people excludes hidden profiles and keeps visible members",
          "hidden_demo_23" not in people_html and "Hidden Demo" not in people_html
          and "visible_one_23" in people_html)
    check("/people search never matches a hidden profile",
          "hidden_demo_23" not in guest.get("/people?q=Hidden").get_data(as_text=True))

    feed_html = guest.get("/community").get_data(as_text=True)
    check("/community excludes hidden and orphan seeded posts",
          "hidden post marker hh23" not in feed_html
          and "orphan seeded marker dd23" not in feed_html
          and "visible post marker vv23" in feed_html)
    check("/community excludes hidden and orphan seeded replies",
          "hidden reply marker hh23" not in feed_html
          and "orphan reply marker dd23" not in feed_html
          and "visible reply marker vv23" in feed_html)
    check("a hidden post URL returns 404",
          guest.get("/community/hidden-post-23").status_code == 404)
    check("an orphan demo-01 post URL returns 404",
          guest.get("/community/demo01-post-23").status_code == 404)
    visible_thread = guest.get("/community/visible-post-23").get_data(as_text=True)
    check("a visible post thread hides seeded replies", "visible reply marker vv23" in visible_thread
          and "hidden reply marker hh23" not in visible_thread
          and "orphan reply marker dd23" not in visible_thread)
    check("/search excludes hidden and orphan seeded posts",
          "orphan seeded marker dd23" not in guest.get("/search?q=orphan+seeded").get_data(as_text=True)
          and "hidden post marker hh23" not in guest.get("/search?q=hidden+post+marker").get_data(as_text=True))
    check("/search keeps visible posts",
          "visible post marker vv23" in guest.get("/search?q=visible+post+marker").get_data(as_text=True))

    conn = app_module._connect_community()
    try:
        feed = {post["id"]: post for post in app_module._community_feed(conn, None, limit=500)}
        check("the feed query returns only the visible post",
              "visible-post-23" in feed and "hidden-post-23" not in feed
              and "demo01-post-23" not in feed, sorted(feed))
        visible_post = feed.get("visible-post-23", {})
        check("public post like and reply counts exclude hidden/orphan activity",
              visible_post.get("likes") == 1 and visible_post.get("comment_count") == 1
              and [c["body"] for c in visible_post.get("comments", [])]
              == ["visible reply marker vv23"], visible_post)
        people = app_module._public_people(conn, limit=500)
        handles = {person["handle"] for person in people}
        check("the member directory query excludes hidden profiles",
              "hidden_demo_23" not in handles
              and {"visible_one_23", "visible_two_23"} <= handles)
        people_by_handle = {person["handle"]: person for person in people}
        check("public follower/following counts exclude hidden accounts",
              people_by_handle["visible_two_23"]["followers"] == 1
              and people_by_handle["visible_one_23"]["followers"] == 0
              and people_by_handle["visible_one_23"]["following_count"] == 1,
              {h: people_by_handle[h] for h in ("visible_one_23", "visible_two_23")})
        check("the follower/following helper counts exclude hidden accounts",
              app_module._follow_counts(conn, visible_one) == (0, 1)
              and app_module._follow_counts(conn, visible_two) == (1, 0),
              (app_module._follow_counts(conn, visible_one),
               app_module._follow_counts(conn, visible_two)))
        check("follower lists omit hidden followers",
              [p["handle"] for p in app_module._follow_list(conn, visible_two, "followers")]
              == ["visible_one_23"])
        check("following lists omit hidden accounts",
              [p["handle"] for p in app_module._follow_list(conn, visible_one, "following")]
              == ["visible_two_23"])
        check("story reaction/view/comment counts exclude hidden actors",
              app_module._stats_for(["hidden-check-story-23"])["hidden-check-story-23"]
              == {"reactions": 1, "by_kind": {"heart": 1}, "views": 1,
                  "comments": 1, "shares": 0},
              app_module._stats_for(["hidden-check-story-23"]))
        engagement = app_module._story_engagement(
            conn, "community", "hidden-check-story-23", None
        )
        check("story likes and reflections exclude hidden actors",
              engagement["like_count"] == 1 and engagement["comment_count"] == 1
              and [c["body"] for c in engagement["comments"]] == ["visible reflection vv23"],
              engagement)
        check("stories credited to a hidden handle leave public lists",
              all(story["slug"] != "hidden-author-story-23"
                  for story in app_module._published_stories(limit=500)))
    finally:
        conn.close()

    story_page = guest.get("/stories/hidden-check-story-23")
    story_html = story_page.get_data(as_text=True)
    check("a visible story still renders", story_page.status_code == 200, story_page.status_code)
    check("story reflections hide hidden/orphan actors",
          "visible reflection vv23" in story_html
          and "hidden reflection hh23" not in story_html
          and "hidden story comment hh23" not in story_html
          and "orphan story comment dd23" not in story_html)
    check("a story credited to a hidden handle returns 404",
          guest.get("/stories/hidden-author-story-23").status_code == 404)
    comments_json = guest.get("/api/stories/hidden-check-story-23/comments").get_json()
    comment_bodies = [c["body"] for c in comments_json.get("comments", [])]
    check("the story comments API hides hidden/orphan comments",
          "visible story comment vv23" in comment_bodies
          and "hidden story comment hh23" not in comment_bodies
          and "orphan story comment dd23" not in comment_bodies, comment_bodies)
    bell = app_module.app.test_client()
    bell.set_cookie("satisar_csrf", CSRF)
    bell.set_cookie("satisar_vid", app_module._sign_visitor_id(visible_one))
    bell_items = bell.get("/api/notifications").get_json().get("items", [])
    check("notifications omit hidden actors",
          "hidden_demo_23" not in json.dumps(bell_items), bell_items)

    impact = app_module._impact_counts()
    expected_impact = {
        "members": rows("select count(*) n from profiles where is_hidden = 0")[0]["n"],
        "posts": rows(f"select count(*) n from community_posts where {app_module._actor_is_public('visitor_id')}")[0]["n"],
        "comments": rows(f"select count(*) n from comments where {app_module._actor_not_hidden('visitor_id')}")[0]["n"],
        "follows": rows(
            f"select count(*) n from follows where {app_module._actor_is_public('follower_key')}"
            f" and {app_module._actor_is_public('followee_key')}"
        )[0]["n"],
    }
    check("public impact totals exclude hidden/orphan activity",
          all(impact[key] == value for key, value in expected_impact.items()),
          (impact, expected_impact))

    saved_flags = rows("select visitor_id, is_hidden from profiles")
    try:
        sql_write("update profiles set is_hidden = 1")
        empty_page = guest.get("/community")
        empty_html = empty_page.get_data(as_text=True)
        check("/community renders a clean empty state when no public posts exist",
              empty_page.status_code == 200 and "No posts yet" in empty_html
              and "empty-archive" in empty_html
              and "visible post marker vv23" not in empty_html
              and "hidden post marker hh23" not in empty_html,
              empty_page.status_code)
    finally:
        for profile in saved_flags:
            sql_write("update profiles set is_hidden = ? where visitor_id = ?",
                      (profile["is_hidden"], profile["visitor_id"]))
    check("restoring the flags brings the visible post back",
          "visible post marker vv23" in guest.get("/community").get_data(as_text=True))

    print("\n24. Live-data /culture hub")

    culture_page = guest.get("/culture")
    culture_html = culture_page.get_data(as_text=True)
    check("/culture renders cleanly", culture_page.status_code == 200, culture_page.status_code)
    old_phrases = (
        "Later entries can connect ingredients",
        "Document small repeated practices",
        "This space is designed",
        "Gather Kashmiri words",
        "Recipes and food memories belong",
    )
    check("/culture drops the old placeholder copy",
          all(phrase not in culture_html for phrase in old_phrases),
          [phrase for phrase in old_phrases if phrase in culture_html])
    themes_by_id = {theme["id"]: theme for theme in app_module._culture_themes_with_content()}
    upcoming_count = themes_by_id["festivals"]["count"]
    check("/culture shows the live observance, glossary, song and archive counts",
          f"{upcoming_count} observances in the next year" in culture_html
          and f"{app_module._glossary_groups()[1]} glossary terms" in culture_html
          and f"{len(app_module.SONGS)} songs and chants" in culture_html
          and f"{themes_by_id['traditions']['count']} stories, memories and tales" in culture_html
          and f"{themes_by_id['food']['count']} food memories and kitchen words" in culture_html,
          {key: theme["count"] for key, theme in themes_by_id.items()})
    check("/culture features real clickable entries for every theme",
          all(len(themes_by_id[key]["featured"]) == 3
              for key in ("festivals", "traditions", "language", "food", "songs"))
          and '/stories/archive/kangri-winters' in culture_html
          and '/memories/songs-at-the-neighbourhood-wedding' in culture_html
          and '/stories/archive/coppersmith-zaina-kadal' in culture_html
          and '/glossary#w-kangri' in culture_html
          and '/glossary#w-harissa' in culture_html
          and '/glossary#w-vakh' in culture_html
          and '/stories/archive/harissa-samovar' in culture_html
          and '/stories/archive/dum-aloo-wedding' in culture_html
          and '/memories/rituals-around-a-kashmiri-home' in culture_html
          and '/songs/harmukh-bartal' in culture_html
          and '/songs/hukus-bukus' in culture_html
          and '/songs/traditional-wanvun-three-moments' in culture_html,
          {key: [item["href"] for item in theme["featured"]]
           for key, theme in themes_by_id.items()})
    check("/culture calendar features link to the next upcoming observances",
          all(item["href"].startswith("/calendar?date=") for item in themes_by_id["festivals"]["featured"])
          and any(item["href"] in culture_html for item in themes_by_id["festivals"]["featured"]))
    check("/culture Food & seasons shows the contribution callout",
          "Help build this section" in culture_html
          and 'href="/contribute"' in culture_html
          and "no recipe shelf yet" in culture_html)
    bad_links = []
    for theme in themes_by_id.values():
        for item in theme["featured"]:
            response = guest.get(item["href"].split("#", 1)[0])
            if response.status_code != 200:
                bad_links.append((item["href"], response.status_code))
    check("every /culture featured link opens a live page", not bad_links, bad_links)

    print("\n25. Inline profile photo save")

    avatar_page = member.get("/profile")
    avatar_html = avatar_page.get_data(as_text=True)
    check("profile photo controls offer an inline Save photo button",
          avatar_page.status_code == 200
          and 'data-avatar-save' in avatar_html
          and '>Save photo<' in avatar_html,
          avatar_page.status_code)
    avatar_js = (Path(__file__).resolve().parent / "static/js/profile-avatar.js").read_text(encoding="utf-8")
    check("profile photo script uses its own endpoint and status messages",
          "/api/profile/photo" in avatar_js
          and "Saving…" in avatar_js
          and "Photo saved" in avatar_js
          and "nav-avatar" in avatar_js
          and "choose “Save photo”" in avatar_js
          and "choose “Save profile”" not in avatar_js)

    from PIL import Image
    original_images_enabled = app_module._images_enabled
    original_upload = app_module._storage_upload
    original_delete = app_module._storage_delete
    original_supabase_url = os.environ.get("SUPABASE_URL")
    captured = {}
    deleted = []
    try:
        os.environ["SUPABASE_URL"] = "https://example.supabase.co"
        app_module._images_enabled = lambda: True
        app_module._storage_upload = lambda path, payload: (
            captured.update(path=path, payload=payload) or True
        )
        app_module._storage_delete = lambda path: deleted.append(path) or None
        inline_source = Image.new("RGB", (800, 600), (10, 100, 90))
        inline_exif = Image.Exif()
        inline_exif[0x0112] = 6
        inline_buffer = BytesIO()
        inline_source.save(inline_buffer, format="JPEG", exif=inline_exif)
        inline_saved = member.post(
            "/api/profile/photo",
            data={"csrf_token": CSRF,
                  "avatar_image": (BytesIO(inline_buffer.getvalue()), "inline.jpg")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        inline_json = inline_saved.get_json() or {}
        inline_path = captured.get("path", "")
        check("inline photo endpoint saves and returns the new avatar",
              inline_saved.status_code == 200 and inline_json.get("ok") is True
              and inline_path.startswith("profiles/")
              and inline_json.get("avatar_path") == inline_path
              and inline_json.get("avatar_url", "").startswith(
                  "https://example.supabase.co/"),
              (inline_saved.status_code, inline_json))
        inline_stored = Image.open(BytesIO(captured.get("payload", b"")))
        check("inline photo is resized, WebP and stripped of EXIF",
              max(inline_stored.size) == app_module.PROFILE_AVATAR_EDGE
              and inline_stored.format == "WEBP"
              and len(inline_stored.getexif()) == 0,
              (inline_stored.size, inline_stored.format))
        inline_row = rows(
            "select avatar_path, bio from profiles where handle = ?", ("wave_one",)
        )[0]
        check("inline photo updates only the avatar column",
              inline_row["avatar_path"] == inline_path
              and inline_row["bio"] == "TESTBIO-XY",
              inline_row)
        inline_bad = member.post(
            "/api/profile/photo",
            data={"csrf_token": CSRF,
                  "avatar_image": (BytesIO(b"not an image"), "bad.txt")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        inline_bad_json = inline_bad.get_json() or {}
        check("inline photo failure returns a clear error and keeps the photo",
              inline_bad.status_code == 400
              and inline_bad_json.get("ok") is False
              and bool(inline_bad_json.get("error"))
              and rows("select avatar_path from profiles where handle = ?",
                       ("wave_one",))[0]["avatar_path"] == inline_path,
              (inline_bad.status_code, inline_bad_json))
        inline_removed = member.post(
            "/api/profile/photo",
            data={"csrf_token": CSRF, "remove": "1"},
            headers={"X-CSRF-Token": CSRF},
        )
        inline_removed_json = inline_removed.get_json() or {}
        check("inline remove clears the avatar and deletes the old object",
              inline_removed.status_code == 200
              and inline_removed_json.get("ok") is True
              and inline_removed_json.get("avatar_path") is None
              and inline_removed_json.get("avatar_url") == ""
              and inline_path in deleted
              and rows("select avatar_path from profiles where handle = ?",
                       ("wave_one",))[0]["avatar_path"] is None,
              (inline_removed.status_code, inline_removed_json, deleted))
        check("inline remove returns the initial and colour for the avatar bubble",
              inline_removed_json.get("initial") == "W"
              and bool(inline_removed_json.get("avatar_color")),
              inline_removed_json)
        avatar_guest = app_module.app.test_client()
        avatar_guest.set_cookie("satisar_csrf", CSRF)
        avatar_guest_post = avatar_guest.post(
            "/api/profile/photo",
            data={"csrf_token": CSRF, "remove": "1"},
            headers={"X-CSRF-Token": CSRF},
        )
        check("inline photo endpoint refuses a guest",
              avatar_guest_post.status_code == 403
              and (avatar_guest_post.get_json() or {}).get("ok") is False,
              avatar_guest_post.status_code)
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._storage_upload = original_upload
        app_module._storage_delete = original_delete
        if original_supabase_url is None:
            os.environ.pop("SUPABASE_URL", None)
        else:
            os.environ["SUPABASE_URL"] = original_supabase_url

    print("\n26. Demo accounts stay hidden on the homepage")

    stamp = app_module._iso_now()
    for vid, handle, name, hidden in (
        ("real-sdhar-26", "s_dhar", "S Dhar", 0),
        ("real-sehajd-26", "sehaj_d", "Sehaj D", 0),
        ("real-manju-26", "manju_c", "Manju Chandra", 0),
        ("demo-26", "meera_kaul", "Meera Kaul", 0),
        ("demo-27", "demo_01", "Demo 01", 0),
        ("demo-28", "naseem_wali", "Naseem Wali", 0),
        ("demo-29", "bharti_zutshi", "Bharti Zutshi", 0),
    ):
        sql_write(
            "insert or ignore into profiles (visitor_id, handle, display_name,"
            " is_public, is_hidden, created_at, updated_at) values (?,?,?,?,?,?,?)",
            (vid, handle, name, 1, hidden, stamp, stamp),
        )
    sql_write(app_module.DEMO_PROFILE_HIDE_SQL, app_module.DEMO_PROFILE_HIDE_PARAMS)
    hidden_demo = rows(
        "select handle, is_hidden from profiles where visitor_id in"
        " ('demo-26','demo-27','demo-28','demo-29') order by visitor_id"
    )
    check("the demo backfill hides seeded demo profiles",
          len(hidden_demo) == 4 and all(row["is_hidden"] == 1 for row in hidden_demo),
          hidden_demo)
    real_people = rows(
        "select handle, is_hidden from profiles where visitor_id in"
        " ('real-sdhar-26','real-sehajd-26','real-manju-26') order by visitor_id"
    )
    check("the demo backfill leaves real accounts public",
          len(real_people) == 3 and all(row["is_hidden"] == 0 for row in real_people),
          real_people)

    sql_write(
        "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
        ("demo-home-post-26", "demo-26", "demo home marker 26", stamp),
    )
    sql_write(
        "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
        ("real-home-post-26", "real-manju-26", "manju home marker 26", stamp),
    )
    for cid, actor, name, body in (
        ("demo-home-comment-26", "demo-27", "Demo 01", "demo comment marker 26"),
        ("real-home-comment-26", "real-sehajd-26", "Sehaj D", "real comment marker 26"),
    ):
        sql_write(
            "insert into post_comments (id, post_id, visitor_id, author_name, body, created_at)"
            " values (?,?,?,?,?,?)",
            (cid, "real-home-post-26", actor, name, body, stamp),
        )

    home_page = guest.get("/")
    home_html = home_page.get_data(as_text=True)
    check("the homepage renders cleanly with demo accounts hidden",
          home_page.status_code == 200, home_page.status_code)
    check("the homepage drops hidden demo names and posts",
          all(name not in home_html for name in
              ("Meera Kaul", "Demo 01", "Naseem Wali", "Bharti Zutshi", "demo home marker 26")))
    conn = app_module._connect_community()
    try:
        people = app_module._public_people(conn, limit=500)
        handles = {person["handle"] for person in people}
        check("People to follow excludes hidden demo accounts and keeps real members",
              "manju_c" in handles and "s_dhar" in handles and "sehaj_d" in handles
              and not ({"meera_kaul", "demo_01", "naseem_wali", "bharti_zutshi"} & handles),
              sorted(handles))
        feed = {post["id"]: post for post in app_module._community_feed(conn, None, limit=500)}
        check("the community feed excludes hidden demo posts and comments",
              "real-home-post-26" in feed and "demo-home-post-26" not in feed
              and [c["body"] for c in feed["real-home-post-26"]["comments"]]
              == ["real comment marker 26"],
              feed.get("real-home-post-26"))
    finally:
        conn.close()
    match = re.search(r"The community table · (\d+) members · (\d+) posts", home_html)
    expected_members = rows(
        "select count(*) n from profiles where is_public = 1 and is_hidden = 0"
    )[0]["n"]
    expected_posts = rows(
        f"select count(*) n from community_posts where {app_module._actor_is_public('visitor_id')}"
    )[0]["n"]
    check("the homepage member and post counters exclude hidden accounts",
          match is not None
          and int(match.group(1)) == expected_members
          and int(match.group(2)) == expected_posts,
          (match.groups() if match else None, expected_members, expected_posts))

    print("\n27. Song / Bhajan contributions")

    contribute_html = guest.get("/contribute").get_data(as_text=True)
    check("the contribute form offers Song / Bhajan as a type",
          'name="contributionType"' in contribute_html
          and 'value="song"' in contribute_html
          and "Song / Bhajan" in contribute_html)
    check("the contribute form has the song fields",
          all(token in contribute_html for token in (
              'data-song-fields', 'name="occasion"', 'name="lyrics"',
              'name="meaningNotes"', 'name="contributorAttribution"',
          )))
    contribute_js = (Path(__file__).resolve().parent / "static" / "js" / "contribute.js").read_text(encoding="utf-8")
    check("contribute.js saves and sends the song fields",
          all(token in contribute_js for token in (
              "'contributionType'", "'occasion'", "'lyrics'", "'meaningNotes'",
              "'contributorAttribution'", "syncContributionType",
          )))
    css_text = (Path(__file__).resolve().parent / "static" / "css" / "globals.css").read_text(encoding="utf-8")
    check("the song fields have a responsive layout",
          ".song-fields { display: grid;" in css_text
          and ".song-fields[hidden] { display: none; }" in css_text
          and ".song-fields { padding: 14px; }" in css_text)

    song_title = "Wedding Wanvun 27"
    song_lyrics = "Maej sharikay kar daya\nदेवी देवता नमस्कार"
    song_response = member.post(
        "/api/contributions",
        json={
            "contributorName": "Wave One",
            "email": "wave@example.com",
            "contributionType": "song",
            "storyTitle": song_title,
            "category": "",
            "occasion": "wedding",
            "lyrics": song_lyrics,
            "meaningNotes": "A wedding verse sung while the bride leaves home.",
            "contributorAttribution": "Sung by my grandmother",
            "submissionConsent": True,
            "publicationPermission": False,
        },
        headers={"X-CSRF-Token": CSRF},
    )
    check("a Song / Bhajan contribution saves", song_response.status_code == 201,
          song_response.get_data(as_text=True)[:200])
    song_rows = rows(
        "select * from story_contributions where story_title = ?",
        (song_title,), db="contributions",
    )
    check("the song row keeps its type and fields",
          len(song_rows) == 1
          and song_rows[0]["contribution_type"] == "song"
          and song_rows[0]["category"] == "Song / Bhajan"
          and song_rows[0]["occasion"] == "wedding"
          and song_rows[0]["lyrics"] == song_lyrics
          and song_rows[0]["meaning_notes"] == "A wedding verse sung while the bride leaves home."
          and song_rows[0]["contributor_attribution"] == "Sung by my grandmother"
          and song_lyrics in song_rows[0]["story_text"],
          song_rows)
    if song_rows:
        review_html = keeper.get("/review").get_data(as_text=True)
        check("the review desk shows the song details",
              all(token in review_html for token in (
                  song_title, "wedding", "Sung by my grandmother",
                  "A wedding verse sung while the bride leaves home.",
                  "Song / Bhajan",
              )))
        keeper.post(f"/review/{song_rows[0]['id']}/delete", data={"csrf_token": CSRF})

    missing_lyrics = member.post(
        "/api/contributions",
        json={
            "contributorName": "Wave One",
            "contributionType": "song",
            "storyTitle": "Song without words 27",
            "submissionConsent": True,
        },
        headers={"X-CSRF-Token": CSRF},
    )
    check("a song without lyrics is rejected", missing_lyrics.status_code == 400,
          missing_lyrics.status_code)

    memory_title = "Memory still saves 27"
    memory_text = "A plain memory long enough to pass the existing contribution minimum."
    memory_response = member.post(
        "/api/contributions",
        json={
            "contributorName": "Wave One",
            "storyTitle": memory_title,
            "category": app_module.CONTRIBUTION_CATEGORIES[0],
            "storyText": memory_text,
            "submissionConsent": True,
        },
        headers={"X-CSRF-Token": CSRF},
    )
    check("a memory contribution still saves without a type",
          memory_response.status_code == 201,
          memory_response.get_data(as_text=True)[:200])
    memory_rows = rows(
        "select * from story_contributions where story_title = ?",
        (memory_title,), db="contributions",
    )
    check("the memory row keeps the default type and text",
          len(memory_rows) == 1
          and memory_rows[0]["contribution_type"] == "memory"
          and memory_rows[0]["story_text"] == memory_text
          and memory_rows[0]["lyrics"] is None,
          memory_rows)
    if memory_rows:
        keeper.post(f"/review/{memory_rows[0]['id']}/delete", data={"csrf_token": CSRF})

    print("\n28. Technical SEO, social previews and crawling")

    home_html = guest.get("/").get_data(as_text=True)
    verification = '<meta name="google-site-verification" content="ozRsDIfG8SkMD_1r-Hr6OU-jPN4ah8yxepFQVmHLRM4" />'
    check("the Google Search Console verification tag stays on the homepage",
          home_html.count(verification) == 1)
    check("the homepage keeps its WebSite JSON-LD",
          'application/ld+json' in home_html and '"@type": "WebSite"' in home_html)

    seo_pages = ("/", "/stories", "/songs", "/calendar", "/culture", "/glossary", "/contribute")
    for path in seo_pages:
        page = guest.get(path)
        body = page.get_data(as_text=True)
        title = re.search(r"<title>(.*?)</title>", body, re.S)
        description = re.search(r'<meta name="description" content="([^"]*)"', body)
        canonical = re.search(r'<link rel="canonical" href="([^"]*)"', body)
        check(f"{path} has one title and one meta description",
              page.status_code == 200 and bool(title and title.group(1).strip())
              and bool(description and description.group(1).strip())
              and body.count("<title>") == 1
              and body.count('<meta name="description"') == 1,
              page.status_code)
        check(f"{path} has one canonical and one Open Graph set",
              body.count('<link rel="canonical"') == 1
              and body.count('property="og:title"') == 1
              and body.count('property="og:description"') == 1
              and body.count('property="og:type"') == 1
              and body.count('property="og:url"') == 1
              and body.count('property="og:image"') == 1
              and body.count('name="twitter:card"') == 1)
        expected_canonical = f"http://localhost{path if path != '/' else '/'}"
        check(f"{path} canonical points at the public page",
              bool(canonical) and canonical.group(1) == expected_canonical,
              (canonical.group(1) if canonical else None, expected_canonical))
        check(f"{path} uses the dark 1200x630 archive share image",
              f'property="og:image" content="http://localhost/static/img/og-card.png"' in body
              and 'name="twitter:card" content="summary_large_image"' in body)

    from PIL import Image as SEOImage
    og_path = Path(__file__).resolve().parent / "static" / "img" / "og-card.png"
    with SEOImage.open(og_path) as og_image:
        check("the share image is 1200x630", og_image.size == (1200, 630), og_image.size)

    first_song = next(song for song in app_module.SONGS if song.get("status") == "published")
    song_html = guest.get(f"/songs/{first_song['slug']}").get_data(as_text=True)
    song_canonical = f"http://localhost/songs/{first_song['slug']}"
    song_description = re.search(r'<meta name="description" content="([^"]*)"', song_html)
    check("a song page has lyrics-led title and description metadata",
          "Kashmiri lyrics & meaning" in song_html
          and bool(song_description and 10 < len(song_description.group(1)) <= 155)
          and "Romanized lyrics" in song_description.group(1),
          song_description.group(1) if song_description else None)
    check("a song page has a canonical, og:url and per-song og:image",
          f'<link rel="canonical" href="{song_canonical}"' in song_html
          and f'property="og:url" content="{song_canonical}"' in song_html
          and f'property="og:image" content="http://localhost/og/song/{first_song["slug"]}.png"' in song_html)
    check("a song page carries MusicComposition JSON-LD",
          '"@type": "MusicComposition"' in song_html
          and first_song["title"] in song_html
          and '"lyrics"' in song_html and '"CreativeWork"' in song_html)

    visible_story = "hidden-check-story-23"
    story_html = guest.get(f"/stories/{visible_story}").get_data(as_text=True)
    story_canonical = f"http://localhost/stories/{visible_story}"
    check("a story page has canonical and dynamic Open Graph metadata",
          f'<link rel="canonical" href="{story_canonical}"' in story_html
          and f'property="og:url" content="{story_canonical}"' in story_html
          and f'property="og:image" content="http://localhost/og/story/{visible_story}.png"' in story_html
          and '<meta name="description"' in story_html)
    check("a story page carries Article JSON-LD with a description",
          '"@type": "Article"' in story_html and '"description"' in story_html)

    archive_story = first_plain_archive()
    archive_html = guest.get(f"/stories/archive/{archive_story['id']}").get_data(as_text=True)
    check("an archive story has its own canonical and per-entry share card",
          f'<link rel="canonical" href="http://localhost/stories/archive/{archive_story["id"]}"' in archive_html
          and f'property="og:image" content="http://localhost/og/archive/{archive_story["id"]}.png"' in archive_html
          and '"@type": "Article"' in archive_html)
    chronicle = app_module.RAJATARANGINI_STORIES[0]
    chronicle_html = guest.get(f"/stories/rajatarangini/{chronicle['slug']}").get_data(as_text=True)
    expected_chronicle_image = (
        f"http://localhost{chronicle['image']}"
        if chronicle.get("image") else f"http://localhost/og/chronicle/{chronicle['slug']}.png"
    )
    check("a chronicle story has its own canonical and archival share image",
          f'<link rel="canonical" href="http://localhost/stories/rajatarangini/{chronicle["slug"]}"' in chronicle_html
          and f'property="og:image" content="{expected_chronicle_image}"' in chronicle_html
          and '"articleSection": "Rajatarangini"' in chronicle_html)
    interview = app_module.INTERVIEW_MEMORIES[0]
    interview_html = guest.get(f"/memories/{interview['slug']}").get_data(as_text=True)
    check("an interview has its own canonical, share card and interviewer JSON-LD",
          f'<link rel="canonical" href="http://localhost/memories/{interview["slug"]}"' in interview_html
          and f'property="og:image" content="http://localhost/og/interview/{interview["slug"]}.png"' in interview_html
          and '"@type": "Article"' in interview_html
          and interview.get("interviewer", "") in interview_html)

    robots = guest.get("/robots.txt")
    robots_text = robots.get_data(as_text=True)
    check("/robots.txt returns 200 and points to the configured sitemap",
          robots.status_code == 200
          and "Sitemap: http://localhost/sitemap.xml" in robots_text)
    saved_base, saved_site = os.environ.get("BASE_URL"), os.environ.get("SITE_URL")
    os.environ["BASE_URL"] = ""
    os.environ["SITE_URL"] = ""
    try:
        default_robots_text = guest.get("/robots.txt").get_data(as_text=True)
    finally:
        if saved_base is None:
            os.environ.pop("BASE_URL", None)
        else:
            os.environ["BASE_URL"] = saved_base
        if saved_site is None:
            os.environ.pop("SITE_URL", None)
        else:
            os.environ["SITE_URL"] = saved_site
    check("/robots.txt falls back to the production sitemap by default",
          "Sitemap: https://satisar-archives.onrender.com/sitemap.xml" in default_robots_text)
    check("/robots.txt blocks private and account routes",
          all(f"Disallow: {path}" in robots_text for path in
              ("/review", "/admin", "/profile", "/auth", "/api/")))

    draft_song = {"slug": "seo-draft-song-28", "title": "Draft Song", "status": "draft"}
    draft_interview = {
        "slug": "seo-draft-interview-28", "title": "Draft Interview", "status": "draft",
        "byline": "Test", "interviewer": "Test", "themes": [], "paragraphs": [],
    }
    app_module.SONGS.append(draft_song)
    app_module.INTERVIEW_MEMORIES.append(draft_interview)
    try:
        sitemap = guest.get("/sitemap.xml")
        sitemap_text = sitemap.get_data(as_text=True)
        import xml.etree.ElementTree as ET
        root = ET.fromstring(sitemap_text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [node.text or "" for node in root.findall("sm:url/sm:loc", ns)]
        check("/sitemap.xml returns 200 with valid XML",
              sitemap.status_code == 200 and len(locs) > 20,
              (sitemap.status_code, len(locs)))
        check("sitemap lists main public pages",
              all(f"http://localhost{path}" in locs for path in
                  ("/", "/stories", "/songs", "/calendar", "/culture", "/glossary", "/contribute")))
        check("sitemap lists every live content type",
              f"http://localhost/songs/{first_song['slug']}" in locs
              and f"http://localhost/stories/{visible_story}" in locs
              and f"http://localhost/stories/archive/{archive_story['id']}" in locs
              and f"http://localhost/stories/rajatarangini/{chronicle['slug']}" in locs
              and f"http://localhost/memories/{interview['slug']}" in locs)
        check("sitemap excludes drafts, hidden stories and private routes",
              "http://localhost/songs/seo-draft-song-28" not in locs
              and "http://localhost/memories/seo-draft-interview-28" not in locs
              and "http://localhost/stories/hidden-author-story-23" not in locs
              and not any(any(part in loc for part in
                              ("/review", "/admin", "/profile", "/u/", "/api/"))
                          for loc in locs))
    finally:
        app_module.SONGS.remove(draft_song)
        app_module.INTERVIEW_MEMORIES.remove(draft_interview)

    duplicate_pairs = {
        "heemal-nagrai": "himal-nagrai",
        "satisar-lake": "satisar",
        "akanandun": "akanandun",
        "amarnath-cave": "amarnath-cave",
    }
    check("the four duplicate archive pairs are mapped to their folktale canonical",
          app_module.ARCHIVE_FOLKTALE_REDIRECTS == duplicate_pairs,
          app_module.ARCHIVE_FOLKTALE_REDIRECTS)
    stories_html = guest.get("/stories").get_data(as_text=True)
    for archive_id, folktale_slug in duplicate_pairs.items():
        duplicate = guest.get(f"/stories/archive/{archive_id}")
        check(f"/stories/archive/{archive_id} returns 301",
              duplicate.status_code == 301, duplicate.status_code)
        check(f"/stories/archive/{archive_id} redirects to /folktales/{folktale_slug}",
              duplicate.headers.get("Location", "").endswith(
                  f"/folktales/{folktale_slug}"), duplicate.headers.get("Location"))
        canonical = guest.get(f"/folktales/{folktale_slug}")
        check(f"/folktales/{folktale_slug} is the live canonical page",
              canonical.status_code == 200, canonical.status_code)
        check(f"/stories does not link to /stories/archive/{archive_id}",
              f'/stories/archive/{archive_id}"' not in stories_html)
        check(f"/stories links directly to /folktales/{folktale_slug}",
              f'href="/folktales/{folktale_slug}"' in stories_html)

    seo_sitemap = guest.get("/sitemap.xml")
    seo_sitemap_text = seo_sitemap.get_data(as_text=True)
    try:
        import xml.etree.ElementTree as ET
        seo_root = ET.fromstring(seo_sitemap_text)
        seo_locs = [node.text or "" for node in seo_root.iter(
            "{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        sitemap_clean = seo_sitemap.status_code == 200
    except Exception:
        seo_locs, sitemap_clean = [], False
    check("/sitemap.xml is clean XML for the duplicate URL audit",
          sitemap_clean and bool(seo_locs), seo_sitemap.status_code)
    for archive_id, folktale_slug in duplicate_pairs.items():
        check(f"/sitemap.xml excludes duplicate /stories/archive/{archive_id}",
              f"http://localhost/stories/archive/{archive_id}" not in seo_locs)
        check(f"/sitemap.xml lists canonical /folktales/{folktale_slug}",
              f"http://localhost/folktales/{folktale_slug}" in seo_locs)

    search_html = guest.get("/search").get_data(as_text=True)
    check("/search carries noindex, follow",
          '<meta name="robots" content="noindex, follow" />' in search_html)
    people_html = guest.get("/people").get_data(as_text=True)
    suggest_html = guest.get("/suggest").get_data(as_text=True)
    people_desc = re.search(r'<meta name="description" content="([^"]*)"', people_html)
    suggest_desc = re.search(r'<meta name="description" content="([^"]*)"', suggest_html)
    people_desc_text = people_desc.group(1).strip() if people_desc else ""
    suggest_desc_text = suggest_desc.group(1).strip() if suggest_desc else ""
    check("/people has its own natural meta description",
          10 < len(people_desc_text) <= 155, people_desc_text)
    check("/suggest has its own natural meta description",
          10 < len(suggest_desc_text) <= 155, suggest_desc_text)
    check("/people and /suggest have unique meta descriptions",
          people_desc_text != suggest_desc_text)
    for cookie_free_path in ("/robots.txt", "/sitemap.xml"):
        fresh_client = app_module.app.test_client()
        response = fresh_client.get(cookie_free_path)
        check(f"{cookie_free_path} returns 200 without setting cookies",
              response.status_code == 200
              and not response.headers.getlist("Set-Cookie"),
              (response.status_code, response.headers.getlist("Set-Cookie")))

    # Related archive links: canonical URLs only, and festival descriptions
    # carry real context instead of the old boilerplate.
    festival_links = {
        "herath-shivratri": [
            "/songs/shiv-chamar-stotram", "/folktales/amarnath-cave", "/culture",
        ],
        "zyeth-atham-kheer-bhawani-mela": [
            "/songs/tulamulli-nagas-lagay-paer-paeri", "/places/kheer-bhawani",
        ],
        "navreh-kashmiri-new-year": ["/folktales/satisar", "/culture"],
    }
    for slug, expected_hrefs in festival_links.items():
        response = guest.get(f"/festivals/{slug}")
        html = response.get_data(as_text=True)
        check(f"/festivals/{slug} answers 200", response.status_code == 200)
        check(f"/festivals/{slug} has a related-in-the-archive block",
              "Related in the archive" in html)
        check(f"/festivals/{slug} links its related archive entries",
              all(f'href="{href}"' in html for href in expected_hrefs),
              expected_hrefs)
        desc = re.search(r'<meta name="description" content="([^"]*)"', html)
        desc_text = desc.group(1) if desc else ""
        check(f"/festivals/{slug} uses real context in its description",
              bool(desc_text)
              and len(desc_text) <= 160
              and "in the Satisar Archives calendar" not in desc_text,
              desc_text)

    archive_return_links = {
        "harmukh-ganga": ["/songs/harmukh-bartal"],
        "habba-khatoon": ["/songs/vwolo-myaani-poshe-madano"],
        "lalleshwari-pot": ["/songs/hukus-bukus"],
        "dum-aloo-wedding": [
            "/songs/traditional-wanvun-three-moments", "/culture",
        ],
        "vitasta-spring": ["/places/verinag"],
    }
    for archive_id, expected_hrefs in archive_return_links.items():
        html = guest.get(f"/stories/archive/{archive_id}").get_data(as_text=True)
        check(f"/stories/archive/{archive_id} has its return links",
              all(f'href="{href}"' in html for href in expected_hrefs),
              expected_hrefs)
    for archive_id in ("harissa-samovar", "kangri-winters"):
        html = guest.get(f"/stories/archive/{archive_id}").get_data(as_text=True)
        check(f"/stories/archive/{archive_id} links to /culture",
              'href="/culture"' in html)
    wedding_html = guest.get(
        "/memories/songs-at-the-neighbourhood-wedding").get_data(as_text=True)
    check("the wedding memory links to the wanvun song",
          'href="/songs/traditional-wanvun-three-moments"' in wedding_html)

    places_html_all = guest.get("/places").get_data(as_text=True)
    for anchor_id in ("martand", "sharda-peeth", "verinag", "kheer-bhawani"):
        check(f"/places carries the #{anchor_id} anchor",
              f'id="{anchor_id}"' in places_html_all)
    check("/places Martand entry links back to its folktale",
          'href="/folktales/martand-sun-temple"' in places_html_all)
    check("/places Sharada Peeth entry links back to its folktale",
          'href="/folktales/sharada-spring"' in places_html_all)
    check("/places Verinag entry links back to its story",
          'href="/stories/archive/vitasta-spring"' in places_html_all)
    for folktale_slug, href in (("martand-sun-temple", "/places/martand"),
                                ("sharada-spring", "/places/sharda-peeth")):
        html = guest.get(f"/folktales/{folktale_slug}").get_data(as_text=True)
        check(f"/folktales/{folktale_slug} links to {href}",
              f'href="{href}"' in html, href)

    impact_html = guest.get("/impact").get_data(as_text=True)
    community_html = guest.get("/community").get_data(as_text=True)
    check("/impact has the clearer title",
          "Archive Impact & Public Numbers — Satisar Archives" in impact_html)
    check("/community has the clearer title",
          "Community Notes & Memories · Satisar Archives" in community_html)

    print("\nContinue reading related cards")
    reading_guest = app_module.app.test_client()

    def continue_block(html):
        match = re.search(r'<section class="continue-reading".*?</section>', html, re.S)
        return match.group(0) if match else ""

    folktale = app_module.FOLKTALES[0]
    folktale_page = reading_guest.get(f"/folktales/{folktale['slug']}")
    folktale_html = folktale_page.get_data(as_text=True)
    folktale_block = continue_block(folktale_html)
    folktale_links = re.findall(r'href="([^"]+)"', folktale_block)
    folktale_slugs = {tale["slug"] for tale in app_module.FOLKTALES}
    check("/folktales detail shows Continue reading with two other folktales",
          folktale_page.status_code == 200
          and "continue reading" in folktale_block.lower()
          and len(folktale_links) == 2
          and len(set(folktale_links)) == 2
          and all(link.startswith("/folktales/")
                  and link.split("/")[-1] in folktale_slugs
                  and link != f"/folktales/{folktale['slug']}"
                  for link in folktale_links),
          folktale_links)

    chronicle = app_module.RAJATARANGINI_STORIES[0]
    rajatarangini_html = reading_guest.get(
        f"/stories/rajatarangini/{chronicle['slug']}"
    ).get_data(as_text=True)
    rajatarangini_block = continue_block(rajatarangini_html)
    rajatarangini_links = re.findall(r'href="([^"]+)"', rajatarangini_block)
    expected_rajatarangini = [
        f"/stories/rajatarangini/{item['slug']}"
        for item in app_module.RAJATARANGINI_STORIES[1:3]
    ]
    check("/stories/rajatarangini detail shows the other two chronicles in order",
          "continue reading" in rajatarangini_block.lower()
          and len(rajatarangini_links) == 2
          and rajatarangini_links == expected_rajatarangini
          and f"/stories/rajatarangini/{chronicle['slug']}" not in rajatarangini_links,
          rajatarangini_links)

    interview = app_module.INTERVIEW_MEMORIES[0]
    interview_html = reading_guest.get(
        f"/memories/{interview['slug']}"
    ).get_data(as_text=True)
    interview_block = continue_block(interview_html)
    interview_links = re.findall(r'href="([^"]+)"', interview_block)
    interview_urls = {f"/memories/{item['slug']}" for item in app_module.INTERVIEW_MEMORIES}
    expected_interviews = [
        f"/memories/{app_module.INTERVIEW_MEMORIES[index]['slug']}"
        for index in (1, 2)
    ]
    check("/memories interview detail shows the next two interviews in Continue reading",
          "continue reading" in interview_block.lower()
          and len(interview_links) == 2
          and len(set(interview_links)) == 2
          and all(link in interview_urls
                  and link != f"/memories/{interview['slug']}"
                  for link in interview_links)
          and interview_links == expected_interviews,
          interview_links)

    for rate_key in [k for k in list(app_module._rate_log)
                     if str(k).startswith("contribution:")]:
        app_module._rate_log.pop(rate_key, None)
    created_memory_ids = []
    approved_memory_ids = []
    memory_specs = [
        ("Continue reading current memory", "Food & festivals", "approved"),
        ("Continue reading same category one", "Food & festivals", "approved"),
        ("Continue reading same category two", "Food & festivals", "approved"),
        ("Pending memory hidden from continue reading", "Food & festivals", "submitted"),
        ("Archived memory hidden from continue reading", "Food & festivals", "archived"),
    ]
    try:
        for title, category, status in memory_specs:
            response = member.post(
                "/api/contributions",
                json={
                    "contributorName": "Wave One",
                    "storyTitle": title,
                    "category": category,
                    "storyText": "A public memory used to check the Continue reading cards.",
                    "submissionConsent": True,
                    "publicationPermission": True,
                },
                headers={"X-CSRF-Token": CSRF},
            )
            saved = rows(
                "select * from story_contributions where story_title = ?",
                (title,), db="contributions",
            )
            if response.status_code == 201 and saved:
                item_id = saved[0]["id"]
                created_memory_ids.append(item_id)
                if status == "approved":
                    keeper.post(
                        f"/review/{item_id}/status",
                        data={"csrf_token": CSRF, "status": "approved"},
                    )
                    approved_memory_ids.append(item_id)
                elif status == "archived":
                    keeper.post(
                        f"/review/{item_id}/status",
                        data={"csrf_token": CSRF, "status": "archived"},
                    )
        check("Continue reading test memories were created and approved",
              len(created_memory_ids) == 5 and len(approved_memory_ids) == 3,
              (len(created_memory_ids), len(approved_memory_ids)))
        if len(created_memory_ids) == 5 and len(approved_memory_ids) == 3:
            current_id = approved_memory_ids[0]
            memory_page = reading_guest.get(f"/memories/{current_id}")
            memory_html = memory_page.get_data(as_text=True)
            memory_block = continue_block(memory_html)
            memory_links = re.findall(r'href="([^"]+)"', memory_block)
            valid_links = []
            for link in memory_links:
                match = re.fullmatch(r"/memories/([a-z0-9-]+)", link)
                if match and rows(
                    "select 1 from story_contributions"
                    " where id = ? and status = 'approved' and publication_permission = 1",
                    (match.group(1),), db="contributions",
                ):
                    valid_links.append(link)
            pending_id, archived_id = created_memory_ids[3], created_memory_ids[4]
            check("/memories detail shows Continue reading with up to two approved memories",
                  memory_page.status_code == 200
                  and "continue reading" in memory_block.lower()
                  and len(memory_links) == 2
                  and len(set(memory_links)) == 2
                  and valid_links == memory_links
                  and f"/memories/{current_id}" not in memory_links,
                  memory_links)
            check("Continue reading prioritizes same-category approved memories",
                  set(memory_links) == {
                      f"/memories/{approved_memory_ids[1]}",
                      f"/memories/{approved_memory_ids[2]}",
                  },
                  memory_links)
            check("Continue reading never surfaces pending or archived memories",
                  f"/memories/{pending_id}" not in memory_block
                  and f"/memories/{archived_id}" not in memory_block
                  and "Pending memory hidden from continue reading" not in memory_block
                  and "Archived memory hidden from continue reading" not in memory_block
                  and f"/memories/{pending_id}" not in memory_html
                  and f"/memories/{archived_id}" not in memory_html)
            check("Continue reading cards use the shared archival markup",
                  memory_html.count('class="continue-reading-card"') == 2
                  and "continue-reading-excerpt" in memory_html
                  and 'Read <span class="continue-reading-arrow"' in memory_block)
    finally:
        for item_id in created_memory_ids:
            keeper.post(f"/review/{item_id}/delete", data={"csrf_token": CSRF})
        for rate_key in [k for k in list(app_module._rate_log)
                         if str(k).startswith("contribution:")]:
            app_module._rate_log.pop(rate_key, None)

    continue_css = (Path(__file__).resolve().parent / "static/css/globals.css").read_text(encoding="utf-8")
    check("Continue reading uses a two-column grid that stacks below 720px",
          ".continue-reading-grid" in continue_css
          and "grid-template-columns: repeat(2, minmax(0, 1fr))" in continue_css
          and "grid-template-columns: 1fr" in continue_css
          and "@media (max-width: 720px)" in continue_css
          and "-webkit-line-clamp: 2" in continue_css)

    print("\nPanchang health endpoint")
    panchang_guest = app_module.app.test_client()
    panchang_response = panchang_guest.get("/api/health/panchang")
    panchang_data = panchang_response.get_json(silent=True) or {}
    check("/api/health/panchang is public, 200 and no-store",
          panchang_response.status_code == 200
          and panchang_response.headers.get("Cache-Control") == "no-store"
          and panchang_data.get("status") == "ok"
          and panchang_data.get("db") == "ok",
          (panchang_response.status_code, panchang_response.headers.get("Cache-Control"),
           panchang_data))
    check("/api/health/panchang returns today's Srinagar panchang fields",
          panchang_data.get("date_ist") == app_module._ist_now().date().isoformat()
          and bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(panchang_data.get("date_ist", ""))))
          and all(isinstance(panchang_data.get(key), str) and panchang_data.get(key).strip()
                  for key in ("tithi", "paksha", "lunar_month")),
          panchang_data)
    original_engine_day = app_module._engine_day
    def _broken_engine_day(_day):
        raise RuntimeError("postgresql://secret-user:secret-pass@example.invalid/db")
    try:
        app_module._engine_day = _broken_engine_day
        failed_panchang = panchang_guest.get("/api/health/panchang")
    finally:
        app_module._engine_day = original_engine_day
    failed_panchang_data = failed_panchang.get_json(silent=True) or {}
    failed_panchang_text = failed_panchang.get_data(as_text=True)
    check("/api/health/panchang returns a safe 503 when panchang fails",
          failed_panchang.status_code == 503
          and failed_panchang_data.get("status") == "error"
          and failed_panchang_data.get("error") == "panchang_unavailable"
          and failed_panchang.headers.get("Cache-Control") == "no-store"
          and "secret" not in failed_panchang_text
          and "Traceback" not in failed_panchang_text,
          failed_panchang_data)
    original_db_liveness = app_module._health_db_liveness
    try:
        app_module._health_db_liveness = lambda: False
        failed_db = panchang_guest.get("/api/health/panchang")
    finally:
        app_module._health_db_liveness = original_db_liveness
    failed_db_data = failed_db.get_json(silent=True) or {}
    check("/api/health/panchang returns a safe 503 when the database check fails",
          failed_db.status_code == 503
          and failed_db_data.get("status") == "error"
          and failed_db_data.get("error") == "db_unavailable"
          and failed_db.headers.get("Cache-Control") == "no-store",
          failed_db_data)

    print("\nBuild Log page and portable export")
    devlog_page = guest.get("/devlog")
    devlog_html = devlog_page.get_data(as_text=True)
    check("/devlog returns 200", devlog_page.status_code == 200, devlog_page.status_code)
    check("/devlog sends X-Robots-Tag noindex, nofollow",
          devlog_page.headers.get("X-Robots-Tag") == "noindex, nofollow",
          devlog_page.headers.get("X-Robots-Tag"))
    check("/devlog holds all 83 verified milestones", len(app_module.DEVLOG_ENTRIES) == 83,
          len(app_module.DEVLOG_ENTRIES))
    required_devlog_keys = {
        "id", "date", "title", "category", "tier", "trigger", "fix",
        "plain_trigger", "plain_fix", "commits",
    }
    valid_devlog_categories = {"Infrastructure", "Frontend", "Backend", "Archive", "Architecture"}
    valid_devlog_tiers = {"standard", "moderate", "major"}
    devlog_ids = [entry.get("id", "") for entry in app_module.DEVLOG_ENTRIES]
    devlog_dates = [entry.get("date", "") for entry in app_module.DEVLOG_ENTRIES]
    check("/devlog entries have the exact schema, unique slugs and valid categories",
          len(set(devlog_ids)) == 83
          and all(re.fullmatch(r"[a-z0-9-]+", entry_id) for entry_id in devlog_ids)
          and all(set(entry) == required_devlog_keys for entry in app_module.DEVLOG_ENTRIES)
          and all(entry["category"] in valid_devlog_categories
                  for entry in app_module.DEVLOG_ENTRIES)
          and all(isinstance(entry["commits"], list)
                  for entry in app_module.DEVLOG_ENTRIES)
          and devlog_dates == sorted(devlog_dates, reverse=True)
          and devlog_dates[0] == "2026-12-28"
          and devlog_dates[-1] == "2026-09-24")
    check("/devlog entries all carry a valid weight tier",
          all(entry.get("tier") in valid_devlog_tiers
              for entry in app_module.DEVLOG_ENTRIES))
    devlog_tier_counts = {
        tier: sum(1 for entry in app_module.DEVLOG_ENTRIES if entry.get("tier") == tier)
        for tier in ("major", "moderate", "standard")
    }
    check("/devlog weight tiers are all represented with major kept selective",
          all(devlog_tier_counts[tier] > 0 for tier in valid_devlog_tiers)
          and devlog_tier_counts["major"] / len(app_module.DEVLOG_ENTRIES) < 0.25,
          devlog_tier_counts)
    check("/devlog has the Build Log header and entry count",
          "Build Log" in devlog_html
          and "Challenges and decisions behind Satisar Archives" in devlog_html
          and f"<strong>{len(app_module.DEVLOG_ENTRIES)}</strong> entries" in devlog_html)
    devlog_text = html_lib.unescape(devlog_html)
    missing_entries = []
    for entry in app_module.DEVLOG_ENTRIES:
        needed = [
            f'id="{entry["id"]}"',
            f'href="#{entry["id"]}"',
            entry["title"],
            entry["category"],
            entry["date"],
            entry["trigger"],
            entry["fix"],
            entry["plain_trigger"],
            entry["plain_fix"],
        ]
        if not all(piece in devlog_text for piece in needed):
            missing_entries.append(entry["id"])
    check("/devlog renders every entry with technical and plain-English copy",
          not missing_entries, missing_entries)
    check("/devlog renders every commit chip",
          all(commit in devlog_html
              for entry in app_module.DEVLOG_ENTRIES
              for commit in entry.get("commits", [])))
    dec19_commits = {
        "1eb3d3b", "7d7a534", "6092573", "bd8594f", "744b52f", "1e2c999",
        "6b34297", "7c931db", "e847ace", "aa38fd6", "1151ab3", "18628d4",
    }
    logged_commits = {
        commit for entry in app_module.DEVLOG_ENTRIES for commit in entry.get("commits", [])
    }
    check("/devlog records every Dec 19 ship commit through HEAD",
          dec19_commits <= logged_commits, sorted(dec19_commits - logged_commits))
    check("/devlog records the Dec 20 mobile navigation redesign commits",
          {"c465fa7", "db36fd6"} <= logged_commits
          and any(entry["id"] == "2026-12-20-mobile-navigation-redesign"
                  for entry in app_module.DEVLOG_ENTRIES))
    check("/devlog includes the Dec 22 accessibility and launch-hardening entries",
          {"2026-12-22-mobile-accessibility-contrast-layout",
           "2026-12-22-launch-hygiene-security-reliability"} <= set(devlog_ids))
    check("/devlog has the live search input and match counter",
          'type="search"' in devlog_html
          and "data-devlog-search" in devlog_html
          and f"Showing {len(app_module.DEVLOG_ENTRIES)} of {len(app_module.DEVLOG_ENTRIES)} entries" in devlog_html
          and "data-devlog-count" in devlog_html)
    devlog_js = (Path(__file__).resolve().parent / "static/js/site.js").read_text(encoding="utf-8")
    check("/devlog has an Expand all and Collapse all toggle with CSP-safe wiring",
          'data-devlog-expand-all' in devlog_html
          and ">Expand all<" in devlog_html
          and 'data-devlog-expand-all' in devlog_js
          and "Collapse all" in devlog_js
          and "syncExpandAll" in devlog_js)
    check("/devlog keeps the GitLab migration anchor for #hash auto-expand",
          "2026-12-18-github-to-gitlab-migration" in devlog_ids
          and 'id="2026-12-18-github-to-gitlab-migration"' in devlog_html
          and "expandFromHash" in devlog_js)
    search_values = [html_lib.unescape(value) for value in re.findall(r'data-search="([^"]*)"', devlog_html)]
    expected_searches = [
        " ".join([entry["date"], entry["title"], entry["category"],
                  " ".join(entry.get("commits", [])), entry["trigger"], entry["fix"],
                  entry["plain_trigger"], entry["plain_fix"]]).lower()
        for entry in app_module.DEVLOG_ENTRIES
    ]
    check("/devlog has a lowercase data-search attribute for every entry",
          search_values == expected_searches)
    check("/devlog has the category filter pills",
          all(f'data-devlog-filter="{category}"' in devlog_html
              for category in ("all", "Infrastructure", "Frontend", "Backend", "Archive", "Architecture")))
    rendered_tiers = re.findall(r'data-tier="(standard|moderate|major)"', devlog_html)
    check("/devlog renders a data-tier attribute for every entry",
          rendered_tiers == [entry["tier"] for entry in app_module.DEVLOG_ENTRIES],
          devlog_tier_counts)
    check("/devlog renders the weight filter controls with tier counts",
          "devlog-weight-row" in devlog_html
          and "All impact" in devlog_html
          and all(f'data-devlog-tier-filter="{tier}"' in devlog_html
                  for tier in ("all", "major", "moderate", "standard"))
          and all(f'<span class="devlog-tier-count">{devlog_tier_counts[tier]}</span>' in devlog_html
                  for tier in ("major", "moderate", "standard"))
          and f'<span class="devlog-tier-count">{len(app_module.DEVLOG_ENTRIES)}</span>' in devlog_html)
    expected_tier_pills = [
        "MAJOR" if entry["tier"] == "major" else "MODERATE"
        for entry in app_module.DEVLOG_ENTRIES
        if entry["tier"] in ("major", "moderate")
    ]
    rendered_tier_pills = re.findall(
        r'<span class="devlog-tier-pill" data-tier-pill>(MAJOR|MODERATE)</span>', devlog_html)
    check("/devlog shows compact major and moderate pills without standard pills",
          rendered_tier_pills == expected_tier_pills
          and len(rendered_tier_pills) == devlog_tier_counts["major"] + devlog_tier_counts["moderate"])
    check("/devlog script combines the weight tier with category and search filters",
          "data-devlog-tier-filter" in devlog_js
          and "activeTier" in devlog_js
          and "tierMatch" in devlog_js)
    devlog_css = (Path(__file__).resolve().parent / "static/css/globals.css").read_text(encoding="utf-8")
    check("/devlog styles define restrained tier accents, hover tint and pills in both themes",
          '.devlog-entry[data-tier="moderate"]' in devlog_css
          and '.devlog-entry[data-tier="major"]' in devlog_css
          and '[data-theme="dark"] .devlog-entry[data-tier="moderate"]' in devlog_css
          and '[data-theme="dark"] .devlog-entry[data-tier="major"]' in devlog_css
          and "border-left: 3px solid var(--devlog-tier-accent)" in devlog_css
          and "border-left-color: var(--devlog-tier-accent)" in devlog_css
          and ".devlog-tier-pill" in devlog_css
          and ".devlog-tier-dot.is-major" in devlog_css
          and ".devlog-tier-dot.is-moderate" in devlog_css
          and ".devlog-tier-dot.is-standard" in devlog_css
          and ".devlog-weight-row" in devlog_css)
    toggle_expanded = re.findall(r'data-devlog-toggle[^>]*aria-expanded="(true|false)"', devlog_html)
    check("/devlog collapses every entry except the latest with button controls",
          len(toggle_expanded) == len(app_module.DEVLOG_ENTRIES)
          and toggle_expanded[0] == "true"
          and all(value == "false" for value in toggle_expanded[1:])
          and "<details" not in devlog_html)
    body_hidden = re.findall(r'<div class="devlog-entry-body" id="devlog-body-[^"]+" data-devlog-body( hidden)?>', devlog_html)
    check("/devlog hides every card body except the latest",
          len(body_hidden) == len(app_module.DEVLOG_ENTRIES)
          and body_hidden[0] == ""
          and all(value == " hidden" for value in body_hidden[1:]))
    check("/devlog includes the Plain English flip markup",
          "data-devlog-flip" in devlog_html
          and "Plain English ↻" in devlog_html
          and "devlog-face--plain" in devlog_html
          and "What happened" in devlog_html
          and "What changed" in devlog_html)
    script_tags = re.findall(r"<script\b[^>]*>", devlog_html, flags=re.I)
    check("/devlog loads only CSP-safe external scripts",
          all("src=" in tag for tag in script_tags), script_tags)
    check("/devlog has no inline event handlers",
          not re.search(r"\son[a-z]+\s*=", devlog_html, flags=re.I))
    check("the footer does not link to Build Log",
          'href="/devlog"' not in devlog_html and ">Build Log</a>" not in devlog_html)
    stories_after_devlog = guest.get("/stories").get_data(as_text=True)
    check("/stories keeps its archive tabs and no details element after the devlog change",
          'data-story-tab="interviews"' in stories_after_devlog
          and "<details" not in stories_after_devlog
          and 'href="/memories"' in stories_after_devlog)
    check("/sitemap.xml does not list the unlisted /devlog",
          "/devlog</loc>" not in guest.get("/sitemap.xml").get_data(as_text=True))
    standalone_path = Path(__file__).resolve().parent / "docs" / "devlog-standalone.html"
    standalone_text = html_lib.unescape(standalone_path.read_text(encoding="utf-8")) if standalone_path.exists() else ""
    check("the standalone devlog export exists and contains every entry and Plain English markup",
          standalone_path.exists()
          and all(entry["id"] in standalone_text
                  and entry["plain_trigger"] in standalone_text
                  and entry["plain_fix"] in standalone_text
                  for entry in app_module.DEVLOG_ENTRIES)
          and "data-devlog-search" in standalone_text
          and "data-devlog-toggle" in standalone_text
          and "data-devlog-expand-all" in standalone_text
          and "data-devlog-flip" in standalone_text
          and "devlog-face--plain" in standalone_text)
    check("the standalone devlog export has the Expand all and Collapse all toggle",
          ">Expand all<" in standalone_text
          and "Collapse all" in standalone_text
          and "syncExpandAll" in standalone_text)
    check("the standalone devlog export keeps the GitLab migration anchor",
          'id="2026-12-18-github-to-gitlab-migration"' in standalone_text
          and "expandFromHash" in standalone_text)
    check("the standalone devlog export collapses all but the latest entry",
          len(re.findall(r'data-devlog-toggle[^>]*aria-expanded="(?:true|false)"', standalone_text))
          == len(app_module.DEVLOG_ENTRIES)
          and standalone_text.count('aria-expanded="true"') == 1
          and standalone_text.count('aria-expanded="false"') >= len(app_module.DEVLOG_ENTRIES) - 3)
    standalone_article_tiers = re.findall(
        r'<article class="devlog-entry"[^>]*data-tier="(standard|moderate|major)"',
        standalone_text)
    check("the standalone devlog export stays in sync with entry tier data",
          standalone_article_tiers == [entry["tier"] for entry in app_module.DEVLOG_ENTRIES])
    standalone_tier_pills = re.findall(
        r'<span class="devlog-tier-pill" data-tier-pill>(MAJOR|MODERATE)</span>', standalone_text)
    check("the standalone devlog export mirrors the weight filter and tier pills",
          "devlog-weight-row" in standalone_text
          and "All impact" in standalone_text
          and all(f'data-devlog-tier-filter="{tier}"' in standalone_text
                  for tier in ("all", "major", "moderate", "standard"))
          and all(f'<span class="devlog-tier-count">{devlog_tier_counts[tier]}</span>' in standalone_text
                  for tier in ("major", "moderate", "standard"))
          and standalone_tier_pills == expected_tier_pills
          and '.devlog-entry[data-tier="moderate"]' in standalone_text
          and '.devlog-entry[data-tier="major"]' in standalone_text
          and '[data-theme="dark"] .devlog-entry[data-tier="major"]' in standalone_text
          and ".devlog-tier-pill" in standalone_text
          and ".devlog-tier-dot.is-major" in standalone_text
          and ".devlog-tier-dot.is-moderate" in standalone_text
          and ".devlog-tier-dot.is-standard" in standalone_text
          and "activeTier" in standalone_text
          and "tierMatch" in standalone_text)
    devlog_toolbar_match = re.search(
        r'<div class="devlog-tools">\s*<label class="devlog-search-label" for="devlog-search">Search the build log</label>\s*'
        r'<div class="devlog-toolbar-row">\s*<div class="devlog-search-wrap">\s*'
        r'<input id="devlog-search"[^>]*data-devlog-search.*?</div>\s*'
        r'<p class="devlog-count"[^>]*data-devlog-count.*?</p>\s*'
        r'<button[^>]*data-devlog-expand-all.*?</button>\s*</div>\s*</div>',
        devlog_html, re.S)
    standalone_toolbar_match = re.search(
        r'<div class="tools">\s*<label class="search-label" for="devlog-search">Search the build log</label>\s*'
        r'<div class="toolbar-row">\s*<div class="search-wrap">\s*'
        r'<input id="devlog-search"[^>]*data-devlog-search.*?</div>\s*'
        r'<p class="count"[^>]*data-devlog-count.*?</p>\s*'
        r'<button[^>]*data-devlog-expand-all.*?</button>\s*</div>\s*</div>',
        standalone_text, re.S)
    devlog_toolbar_css = css_rule(devlog_css, ".devlog-toolbar-row")
    devlog_count_css = css_rule(devlog_css, ".devlog-count")
    devlog_expand_css = css_rule(devlog_css, ".devlog-expand-all")
    standalone_toolbar_css = css_rule(standalone_text, ".toolbar-row")
    standalone_count_css = css_rule(standalone_text, ".count")
    standalone_expand_css = css_rule(standalone_text, ".expand-all")
    check("/devlog toolbar counter is vertically centered with the search input and Expand all",
          devlog_toolbar_match is not None
          and "align-items: center" in devlog_toolbar_css
          and "display: inline-flex" in devlog_count_css
          and "align-items: center" in devlog_count_css
          and "line-height: 1" in devlog_count_css
          and "margin: 0;" in devlog_count_css
          and "display: inline-flex" in devlog_expand_css
          and "align-items: center" in devlog_expand_css)
    check("the standalone devlog export mirrors the centered toolbar counter markup and CSS",
          standalone_toolbar_match is not None
          and "align-items: center" in standalone_toolbar_css
          and "display: inline-flex" in standalone_count_css
          and "align-items: center" in standalone_count_css
          and "line-height: 1" in standalone_count_css
          and "margin: 0;" in standalone_count_css
          and "display: inline-flex" in standalone_expand_css
          and "align-items: center" in standalone_expand_css)

    print("\nProfile quick-card popover, memory cards and handle backfill")
    signed_in_html = member.get("/").get_data(as_text=True)
    check("the signed-in navbar avatar is a popover button with ARIA wiring",
          '<button type="button" class="nav-avatar" data-profile-toggle' in signed_in_html
          and 'aria-expanded="false"' in signed_in_html
          and 'aria-haspopup="true"' in signed_in_html
          and 'aria-controls="profile-quick-card"' in signed_in_html
          and 'class="nav-avatar" href="/profile"' not in signed_in_html)
    check("the profile quick-card shows avatar, name, @handle and profile links",
          'id="profile-quick-card"' in signed_in_html
          and 'data-profile-menu hidden' in signed_in_html
          and "Wave One" in signed_in_html
          and "@wave_one" in signed_in_html
          and 'href="/profile"' in signed_in_html
          and "Open full profile" in signed_in_html
          and 'href="/u/wave_one"' in signed_in_html
          and "View public page" in signed_in_html)
    site_js = (Path(__file__).resolve().parent / "static/js/site.js").read_text(encoding="utf-8")
    check("profile quick-card script wires toggle and closes sibling menus",
          "data-profile-toggle" in site_js
          and "data-profile-menu" in site_js
          and "data-profile-wrap" in site_js
          and "Escape" in site_js)
    globals_css = (Path(__file__).resolve().parent / "static/css/globals.css").read_text(encoding="utf-8")
    memories_template = (Path(__file__).resolve().parent / "templates" / "memories.html").read_text(encoding="utf-8")
    check("memories template renders one chronological banner list with no split sections",
          "memories-list" in memories_template
          and memories_template.count("data-memory-item") == 1
          and "memory-banner-card" in memories_template
          and "memory-banner-body" in memories_template
          and "memories-photo-grid" not in memories_template
          and "memories-photo-section" not in memories_template
          and "memories-rows-section" not in memories_template
          and "memory-row" not in memories_template)
    banner_frame_match = re.search(r"\.memory-banner-card \.memory-photo-frame \{([^}]*)\}", globals_css)
    banner_frame_css = banner_frame_match.group(1) if banner_frame_match else ""
    banner_img_match = re.search(r"\.memory-banner-card \.memory-photo-frame img \{([^}]*)\}", globals_css)
    banner_img_css = banner_img_match.group(1) if banner_img_match else ""
    check("memory banner card photos are constrained to 16:9 and 200px",
          ".memory-banner-card .memory-photo-frame" in globals_css
          and "max-height: 200px" in banner_img_css
          and "aspect-ratio: 16 / 9" in banner_img_css
          and "object-fit: cover" in banner_img_css
          and "height: auto" in banner_img_css
          and "border-radius" in banner_img_css)
    check("memory banner card photo frames leave room for captions",
          "overflow: hidden" not in banner_frame_css
          and "max-height" not in banner_frame_css
          and "overflow: visible" in banner_frame_css)
    check("memory banner cards share one full-width horizontal layout with a 260-300px photo column",
          ".memory-banner-card.has-photo" in globals_css
          and "grid-template-columns: minmax(0, 1fr) 280px" in globals_css
          and 'grid-template-areas: "body media"' in globals_css
          and ".memory-photo-card" not in globals_css
          and ".memories-photo-grid" not in globals_css
          and ".memory-row" not in globals_css)
    check("memory banner cards stack the photo above text below 768px",
          "@media (max-width: 767px)" in globals_css
          and ".memory-banner-card .memory-photo-frame { max-width: none; }" in globals_css)
    check("broken memory photos hide only the frame and degrade the banner to text",
          "frame.hidden = true" in site_js
          and "classList.add('is-broken')" in site_js
          and "card.classList.remove('has-photo')" in site_js
          and ".memory-photo-frame.is-broken { display: none !important; }" in globals_css)
    check("memory category filtering stays in page with replaceState and scroll preservation",
          "history.replaceState" in site_js
          and "filtersBar.scrollLeft = scrollLeft" in site_js
          and "empty.hidden = visibleCount > 0" in site_js
          and "data-memory-category" in site_js)
    check("memory detail drop-cap styling is removed",
          ".memory-opening::first-letter" not in globals_css)
    check("memory detail places the sticky rail in the left desktop column",
          "grid-template-columns: 280px minmax(0, 1fr)" in globals_css
          and 'grid-template-areas: "rail main"' in globals_css
          and "grid-area: rail" in globals_css
          and "top: 104px" in globals_css)
    check("memory detail stacks photo, essay and contributor card below 960px",
          "@media (max-width: 959px)" in globals_css
          and ".memory-feature-rail { display: contents; }" in globals_css
          and ".memory-feature-plate { order: 1; }" in globals_css
          and ".memory-feature-main { order: 2; }" in globals_css
          and ".memory-contributor-card { order: 3; }" in globals_css)

    sehaj_vid = "vid-sehaj-backfill-26"
    sql_write(
        "insert or ignore into profiles (visitor_id, handle, display_name,"
        " is_public, is_hidden, created_at, updated_at) values (?,?,?,?,?,?,?)",
        (sehaj_vid, "sehaj_d", "Sehaj Dhar", 1, 0, stamp, stamp),
    )
    conn = app_module._connect_contributions()
    try:
        conn.execute(
            """insert or ignore into story_contributions
               (id, status, contributor_name, story_title, category, story_text,
                submission_consent, publication_consent, publication_permission,
                include_name, include_handle, contributor_handle, attribution_ok)
               values (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "sehaj-backfill-26", "approved", "Sehaj Dhar",
                "The Seven Exoduses of Kashmiri Pandits", "Places",
                "A legacy approved memory row missing its handle credit.",
                1, 1, 1, 1, 0, None, 0,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    first_backfill = app_module._backfill_sehaj_memory_handle()
    second_backfill = app_module._backfill_sehaj_memory_handle()
    sehaj_row = rows(
        "select include_handle, contributor_handle, attribution_ok from story_contributions"
        " where id = ?", ("sehaj-backfill-26",), db="contributions",
    )[0]
    check("the Sehaj Dhar memory backfill is scoped and idempotent",
          first_backfill == 1 and second_backfill == 0
          and sehaj_row["include_handle"] == 1
          and sehaj_row["contributor_handle"] == "sehaj_d"
          and sehaj_row["attribution_ok"] == 1,
          (first_backfill, second_backfill, sehaj_row))
    sehaj_detail = memories_guest.get("/memories/sehaj-backfill-26")
    sehaj_html = sehaj_detail.get_data(as_text=True)
    check("the backfilled memory shows the linked @sehaj_d profile card",
          sehaj_detail.status_code == 200
          and 'href="/u/sehaj_d"' in sehaj_html
          and "@sehaj_d" in sehaj_html
          and "memory-contributor-linked" in sehaj_html
          and "memory-contributor-avatar" in sehaj_html,
          sehaj_detail.status_code)
    keeper.post("/review/sehaj-backfill-26/delete", data={"csrf_token": CSRF})

    print("\nKeeper notifications for new submissions")
    for rate_key in [k for k in list(app_module._rate_log)
                     if str(k).startswith("contribution:")]:
        app_module._rate_log.pop(rate_key, None)
    previous_keeper_email = os.environ.get("KEEPER_NOTIFY_EMAIL")
    previous_keeper_handle = os.environ.get("KEEPER_NOTIFY_HANDLE")
    os.environ["KEEPER_NOTIFY_EMAIL"] = "keeper@example.com"
    os.environ.pop("KEEPER_NOTIFY_HANDLE", None)
    keeper_category = app_module.CONTRIBUTION_CATEGORIES[1]
    keeper_title = "A keeper alert for the new memory"
    try:
        submitted = member.post(
            "/api/contributions",
            json={
                "contributorName": "Wave One",
                "storyTitle": keeper_title,
                "category": keeper_category,
                "storyText": (
                    "A family memory about winter mornings in Srinagar, long enough "
                    "to pass the minimum length for a contribution."
                ),
                "submissionConsent": True,
            },
            headers={"X-CSRF-Token": CSRF},
        )
        check("a submission with keeper alerts still saves",
              submitted.status_code == 201,
              submitted.get_data(as_text=True)[:200])
        expected_line = f'New submission for review: "{keeper_title}" ({keeper_category})'
        keeper_vid = rows(
            "select visitor_id from profiles where lower(handle) = ?",
            ("sehaj_d",),
        )[0]["visitor_id"]
        bell_rows = rows("select * from notifications where kind = 'review'")
        matched_bell = [row for row in bell_rows if row["excerpt"] == expected_line]
        check("the keeper receives an in-app review notification",
              len(matched_bell) == 1
              and matched_bell[0]["recipient_key"] == keeper_vid
              and all(row["recipient_key"] == keeper_vid for row in bell_rows),
              bell_rows)
        keeper_bell = app_module.app.test_client()
        keeper_bell.set_cookie("satisar_vid", app_module._sign_visitor_id(keeper_vid))
        keeper_payload = keeper_bell.get("/api/notifications").get_json()
        check("the keeper bell links directly to /review",
              any(item.get("kind") == "review"
                  and item.get("url") == "/review"
                  and item.get("line") == expected_line
                  for item in keeper_payload.get("items", [])),
              keeper_payload)
        check("a regular member receives no keeper review notification",
              not rows(
                  "select 1 from notifications where recipient_key = ? and kind = 'review'",
                  ("vid-wave-0001",),
              )
              and not any(item.get("kind") == "review"
                          for item in member.get("/api/notifications").get_json().get("items", [])))
        deadline = time.time() + 3
        alerts = []
        while time.time() < deadline:
            alerts = [
                sent for sent in SENT
                if sent[0] == "keeper@example.com"
                and sent[1] == f"[Satisar Archives] New submission for review: {keeper_title}"
            ]
            if alerts:
                break
            time.sleep(0.02)
        check("the keeper email alert carries title, category, contributor and /review link",
              len(alerts) == 1
              and keeper_title in alerts[0][2]
              and keeper_category in alerts[0][2]
              and "Contributor: Wave One" in alerts[0][2]
              and "Photo attached: No" in alerts[0][2]
              and "Document attached: No" in alerts[0][2]
              and "http://localhost/review" in alerts[0][2],
              alerts)
        check("the keeper review email is not sent to the contributor",
              not any(sent[0] == "wave@example.com"
                      and "New submission for review" in sent[1]
                      for sent in SENT))

        boom = []
        original_send = app_module._send_email

        def _boom_email(to_email, subject, body_text, kind="general"):
            boom.append((to_email, subject))
            raise RuntimeError("email relay is down")

        app_module._send_email = _boom_email
        try:
            failing_title = "Submission survives a failing keeper email"
            failed_mail = member.post(
                "/api/contributions",
                json={
                    "contributorName": "Wave One",
                    "storyTitle": failing_title,
                    "category": keeper_category,
                    "storyText": (
                        "A saved memory must stay saved even when the keeper "
                        "alert email sender raises an exception."
                    ),
                    "submissionConsent": True,
                },
                headers={"X-CSRF-Token": CSRF},
            )
            check("a submission still succeeds when the keeper email sender raises",
                  failed_mail.status_code == 201,
                  failed_mail.get_data(as_text=True)[:200])
            saved = rows(
                "select * from story_contributions where story_title = ?",
                (failing_title,), db="contributions",
            )
            check("the pending submission is saved despite the email failure",
                  len(saved) == 1 and saved[0]["status"] == "submitted", saved)
            deadline = time.time() + 2
            while time.time() < deadline and not boom:
                time.sleep(0.02)
            check("the keeper email was tried in the background", bool(boom), boom)
        finally:
            app_module._send_email = original_send
    finally:
        if previous_keeper_email is None:
            os.environ.pop("KEEPER_NOTIFY_EMAIL", None)
        else:
            os.environ["KEEPER_NOTIFY_EMAIL"] = previous_keeper_email
        if previous_keeper_handle is None:
            os.environ.pop("KEEPER_NOTIFY_HANDLE", None)
        else:
            os.environ["KEEPER_NOTIFY_HANDLE"] = previous_keeper_handle
        for rate_key in [k for k in list(app_module._rate_log)
                         if str(k).startswith("contribution:")]:
            app_module._rate_log.pop(rate_key, None)

    print("\nFestival search copy and FAQPage JSON-LD")
    festival_keywords = {
        "gaad-batt": ("Gaad Batt", "Gad Batta", "Ghar Devta"),
        "herath-shivratri": ("Herath", "Maha Shivratri", "Watuk"),
        "navreh-kashmiri-new-year": ("Navreh", "Kashmiri New Year", "Thaal"),
        "zyeth-atham-kheer-bhawani-mela": ("Zyeshtha Ashtami", "Kheer Bhawani"),
        "pann-pooja-vinayak-tsoram": ("Pann", "Roth Puja", "Bib Garab Maj"),
        "kaw-punim": ("Kaw Punim", "Kava Punim", "Taher"),
        "khetsimavas": ("Khichri Amavasya", "Khechmaavas", "Yaksha"),
        "hur-ashtami": ("Hur Ashtami", "Hur Aetham", "Herath"),
        "zang-trai": ("Zang Trai", "Kashmiri New Year"),
        "haar-atham": ("Haar Aetham", "Ashadha Shukla Ashtami", "Har"),
        "shravan-punim-raksha-bandhan": ("Shravan Punim", "Raksha Bandhan", "Shravana Purnima"),
        "zarmae-satam-janmashtami": ("Zarmae Satam", "Janmashtami", "nishita"),
        "kambari-mavas": ("Kambari Mavas", "ancestors", "Ashwin Krishna Amavasya"),
        "diwali": ("Diwali", "Pradosh", "Kartika"),
        "monjehar-taher": ("Monjehar Taher", "Matrikas", "Poh"),
        "tiky-tsoram-gauri-tsoram": ("Tiky Tsoram", "Gauri Tsoram", "Gauri"),
        "doon-mavas-duni-amavasi": ("Doon Mavas", "Duni Amavasi", "walnuts"),
    }
    festival_index = app_module._festival_index()
    check("all 17 computed observances have tuned SEO copy",
          len(festival_index) == 17
          and set(app_module.FESTIVAL_SEO_COPY) == set(festival_index),
          (len(festival_index),
           sorted(set(festival_index) - set(app_module.FESTIVAL_SEO_COPY))))
    festival_titles = {}
    festival_descriptions = {}
    for slug, keywords in festival_keywords.items():
        check(f"{slug} is a computed observance with tuned copy",
              slug in festival_index and slug in app_module.FESTIVAL_SEO_COPY,
              (slug in festival_index, slug in app_module.FESTIVAL_SEO_COPY))
        page = guest.get(f"/festivals/{slug}")
        page_html = page.get_data(as_text=True)
        check(f"/festivals/{slug} returns 200", page.status_code == 200, page.status_code)
        title_match = re.search(r"<title>(.*?)</title>", page_html, re.S)
        description_match = re.search(r'<meta name="description" content="([^"]*)"', page_html)
        title_text = html_lib.unescape(title_match.group(1).strip()) if title_match else ""
        description_text = html_lib.unescape(description_match.group(1)) if description_match else ""
        festival_titles[slug] = title_text
        festival_descriptions[slug] = description_text
        check(f"{slug} SEO title is 65 characters or fewer",
              0 < len(title_text) <= 65, len(title_text))
        check(f"{slug} meta description is 155 characters or fewer",
              0 < len(description_text) <= 155, len(description_text))
        for keyword in keywords:
            check(f"{slug} SEO copy names {keyword}",
                  keyword in title_text or keyword in description_text)
        blocks = [
            json.loads(raw) for raw in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S
            )
        ]
        faq = next((block for block in blocks if block.get("@type") == "FAQPage"), None)
        check(f"{slug} emits FAQPage JSON-LD",
              bool(faq and len(faq.get("mainEntity") or []) >= 2), bool(faq))
    check("all 17 observances have unique SEO titles",
          len(festival_titles) == 17
          and len(set(festival_titles.values())) == 17,
          len(festival_titles))
    check("all 17 observances have unique SEO descriptions",
          len(festival_descriptions) == 17
          and len(set(festival_descriptions.values())) == 17,
          len(festival_descriptions))
    import datetime as _dt
    for slug in festival_keywords:
        page_html = guest.get(f"/festivals/{slug}").get_data(as_text=True)
        title_match = re.search(r"<title>(.*?)</title>", page_html, re.S)
        description_match = re.search(r'<meta name="description" content="([^"]*)"', page_html)
        title_text = html_lib.unescape(title_match.group(1).strip()) if title_match else ""
        description_text = html_lib.unescape(description_match.group(1)) if description_match else ""
        upcoming_date = app_module._next_festival_date(festival_index[slug]["dates"]) or ""
        upcoming_year = upcoming_date[:4]
        check(f"{slug} SEO copy names the computed upcoming year",
              bool(upcoming_year) and upcoming_year in title_text
              and upcoming_year in description_text,
              (upcoming_year, title_text, description_text))
        check(f"{slug} shows the next upcoming date and its year",
              '<p class="festival-next">' in page_html
              and f'<time datetime="{upcoming_date}">' in page_html,
              upcoming_date)
        current_year = _dt.date.today().year
        expected_dates = sorted(
            row["date"] for row in app_module._public_observance_rows()
            if row["slug"] == slug
            and row["date"][:4] in {str(current_year), str(current_year + 1)}
        )
        summary_years = sorted({value[:4] for value in expected_dates})
        expected_label = (" & ".join(summary_years) + " Dates") if summary_years else ""
        summary_start = page_html.find('id="festival-date-summary-title"')
        summary_end = page_html.find("Dates recorded", summary_start)
        summary_html = page_html[summary_start:summary_end] if summary_start >= 0 else ""
        check(f"{slug} shows a computed multi-year date summary",
              bool(expected_label)
              and f'id="festival-date-summary-title">{html_lib.escape(expected_label)}<' in page_html
              and all(f'<time datetime="{value}">' in summary_html
                      for value in expected_dates),
              (expected_label, expected_dates))
    for slug in ("meghavahana", "queen-sugandha", "kalhana-river-of-kings",
                 "pravarasena-ii", "gopaditya"):
        tale = next(item for item in app_module.RAJATARANGINI_STORIES
                    if item["slug"] == slug)
        detail_html = guest.get(f"/stories/rajatarangini/{slug}").get_data(as_text=True)
        blocks = [
            json.loads(raw) for raw in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', detail_html, re.S
            )
        ]
        article = next((block for block in blocks if block.get("@type") == "Article"), {})
        expected_image = f"http://localhost{tale['image']}"
        image_node = article.get("image")
        check(f"{slug} Article JSON-LD uses its own archival image and size",
              isinstance(image_node, dict)
              and image_node.get("url") == expected_image
              and image_node.get("width") == tale.get("image_width")
              and image_node.get("height") == tale.get("image_height"),
              image_node)
        og_match = re.search(r'<meta property="og:image" content="([^"]+)"', detail_html)
        twitter_match = re.search(r'<meta name="twitter:image" content="([^"]+)"', detail_html)
        check(f"{slug} og:image and twitter:image use the archival JPEG",
              bool(og_match and twitter_match)
              and og_match.group(1) == expected_image
              and twitter_match.group(1) == expected_image,
              (og_match.group(1) if og_match else None,
               twitter_match.group(1) if twitter_match else None))
    for tale in app_module.RAJATARANGINI_STORIES:
        detail_html = guest.get(f"/stories/rajatarangini/{tale['slug']}").get_data(as_text=True)
        blocks = [
            json.loads(raw) for raw in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', detail_html, re.S
            )
        ]
        faq = next((block for block in blocks if block.get("@type") == "FAQPage"), None)
        check(f"{tale['slug']} chronicle emits FAQPage JSON-LD",
              bool(faq and 2 <= len(faq.get("mainEntity") or []) <= 4
                   and all(q.get("acceptedAnswer", {}).get("text")
                           for q in faq["mainEntity"])))
        strip_start = detail_html.find('class="archive-quick-facts"')
        strip_html = (
            detail_html[strip_start:detail_html.find("</dl>", strip_start)]
            if strip_start >= 0 else ""
        )
        check(f"{tale['slug']} renders the Quick Facts strip",
              strip_start >= 0
              and "<dt>Era / Dynasty</dt>" in strip_html
              and "<dt>Period</dt>" in strip_html
              and "<dt>Chronicle Source</dt>" in strip_html
              and html_lib.escape(tale["dynasty"]) in strip_html
              and html_lib.escape(tale["period"]) in strip_html
              and html_lib.escape(tale["source"]) in strip_html,
              strip_html[:120])
        faq_text = " ".join(
            q.get("acceptedAnswer", {}).get("text", "")
            for q in ((faq or {}).get("mainEntity") or [])
        )
        check(f"{tale['slug']} FAQPage repeats the visible Quick Facts answers",
              tale["dynasty"] in faq_text
              and tale["period"] in faq_text
              and tale["source"] in faq_text,
              faq_text)

    print("\nSearch coverage for the expanded archive")
    search_expectations = {
        "Lohara": "/stories/rajatarangini/queen-didda",
        "Suyya": "/stories/rajatarangini/suyya",
        "Kalhana": "/stories/rajatarangini/kalhana-river-of-kings",
        "Sugandha": "/stories/rajatarangini/queen-sugandha",
        "Mahjoor": "/songs/sahibo-sath-chum-mei-cheni",
        "Rasul Mir": "/songs/rind-poshmaal",
        "Lal Ded": "/songs/hukus-bukus",
        "Gad Batta": "/festivals/gaad-batt",
        "Tulamulla": "/folktales/ragyna-devi-tulamulla",
        "Shabrang": "/folktales/shabrang-prince-of-thieves",
    }
    for term, expected_href in search_expectations.items():
        found = guest.get("/search", query_string={"q": term})
        found_html = found.get_data(as_text=True)
        check(f"search '{term}' returns 200 with its relevant hit",
              found.status_code == 200
              and f'href="{expected_href}"' in found_html
              and "Nothing under that stone" not in found_html,
              found.status_code)

    print("\nInternal cross-links")
    rajata_links = app_module.RAJATARANGINI_RELATED_LINKS
    for slug, links in rajata_links.items():
        page_html = guest.get(f"/stories/rajatarangini/{slug}").get_data(as_text=True)
        for link in links:
            target = guest.get(link["href"])
            check(f"{slug} related link {link['href']} returns 200",
                  target.status_code == 200, target.status_code)
            check(f"{slug} renders the related link to {link['href']}",
                  f'href="{link["href"]}"' in page_html)
    check("suyya and avantivarman link to each other",
          any(link["href"] == "/stories/rajatarangini/avantivarman"
              for link in rajata_links.get("suyya", []))
          and any(link["href"] == "/stories/rajatarangini/suyya"
                  for link in rajata_links.get("avantivarman", [])))
    check("lalitaditya-muktapida links to the Martand place",
          any(link["href"] == "/places/martand"
              for link in rajata_links.get("lalitaditya-muktapida", [])))
    def related_hrefs(slug):
        return {link["href"] for link in rajata_links.get(slug, [])}
    check("dynasty links connect Didda, Sugandha and Harsha both ways",
          "/stories/rajatarangini/queen-sugandha" in related_hrefs("queen-didda")
          and "/stories/rajatarangini/queen-didda" in related_hrefs("queen-sugandha")
          and "/stories/rajatarangini/king-harsha" in related_hrefs("queen-sugandha")
          and "/stories/rajatarangini/queen-sugandha" in related_hrefs("king-harsha"))
    check("Meghavahana and Mihirakula link to each other",
          "/stories/rajatarangini/mihirakula" in related_hrefs("meghavahana")
          and "/stories/rajatarangini/meghavahana" in related_hrefs("mihirakula"))
    check("Kalhana and the River of Kings is linked from related chapters",
          any("/stories/rajatarangini/kalhana-river-of-kings" in related_hrefs(slug)
              for slug in rajata_links if slug != "kalhana-river-of-kings"))
    check("Avantivarman and Suyya link to the Avantipora place",
          "/places/avantiswamin" in related_hrefs("avantivarman")
          and "/places/avantiswamin" in related_hrefs("suyya"))
    check("Pravarasena II and Gopaditya link to each other",
          "/stories/rajatarangini/gopaditya" in related_hrefs("pravarasena-ii")
          and "/stories/rajatarangini/pravarasena-ii" in related_hrefs("gopaditya"))
    check("Gopaditya links to the Shankaracharya place",
          "/places/shankaracharya" in related_hrefs("gopaditya"))
    check("Pravarasena II links to the Hari Parbat and Pandrethan places",
          "/places/hari-parbat" in related_hrefs("pravarasena-ii")
          and "/places/pandrethan" in related_hrefs("pravarasena-ii"))
    tulamulli_song = next(
        song for song in app_module.SONGS
        if song["slug"] == "tulamulli-nagas-lagay-paer-paeri"
    )
    check("Tulamulli song links to the Ragyna Devi folktale",
          any(link.get("href") == "/folktales/ragyna-devi-tulamulla"
              for link in tulamulli_song.get("related_links") or []))
    for slug, links in app_module.FOLKTALE_RELATED_LINKS.items():
        page_html = guest.get(f"/folktales/{slug}").get_data(as_text=True)
        for link in links:
            target = guest.get(link["href"])
            check(f"{slug} related link {link['href']} returns 200",
                  target.status_code == 200, target.status_code)
            check(f"{slug} renders the related link to {link['href']}",
                  f'href="{link["href"]}"' in page_html)
    check("Ragyna Devi folktale links to the Tulamulli song",
          '/songs/tulamulli-nagas-lagay-paer-paeri'
          in {link["href"] for link in app_module.FOLKTALE_RELATED_LINKS.get("ragyna-devi-tulamulla", [])})
    song_links = {
        song["slug"]: [link.get("href") for link in song.get("related_links") or []]
        for song in app_module.SONGS
    }
    for new_slug in ("sahibo-sath-chum-mei-cheni", "rind-poshmaal", "lal-ded-three-vakhs"):
        backers = [slug for slug, hrefs in song_links.items()
                   if slug != new_slug and f"/songs/{new_slug}" in hrefs]
        check(f"{new_slug} is linked back from a related song",
              bool(backers), backers)

    print("\nFeeds and crawler map")
    import xml.etree.ElementTree as ET
    feed_response = guest.get("/feed.xml")
    feed_body = feed_response.get_data(as_text=True)
    rss_response = guest.get("/rss.xml")
    rss_body = rss_response.get_data(as_text=True)
    llms_body = guest.get("/llms.txt").get_data(as_text=True)
    feed_links = re.findall(r'<guid isPermaLink="true">([^<]+)</guid>', feed_body)
    check("/feed.xml serves valid RSS with unique item links",
          feed_response.status_code == 200
          and "application/rss+xml" in feed_response.content_type
          and ET.fromstring(feed_body).tag == "rss"
          and len(feed_links) == len(set(feed_links)),
          feed_response.status_code)
    check("/rss.xml serves the same public RSS feed",
          rss_response.status_code == 200
          and "application/rss+xml" in rss_response.content_type
          and ET.fromstring(rss_body).tag == "rss"
          and rss_body.count("<item>") == feed_body.count("<item>"),
          rss_response.status_code)
    curated_links = (
        [f"/folktales/{tale['slug']}" for tale in app_module.FOLKTALES]
        + [f"/songs/{song['slug']}" for song in app_module.SONGS]
        + [f"/stories/rajatarangini/{story['slug']}"
           for story in app_module.RAJATARANGINI_STORIES]
        + [f"/festivals/{entry['slug']}"
           for entry in app_module._festival_index().values()]
    )
    check("the RSS feed lists every public folktale, song, chronicle and festival",
          all(link in feed_body for link in curated_links),
          [link for link in curated_links if link not in feed_body])
    check("llms.txt lists every public folktale, song, chronicle and festival",
          all(link in llms_body for link in curated_links),
          [link for link in curated_links if link not in llms_body])
    check("llms.txt points at the /rss.xml alias", "/rss.xml" in llms_body)

    print("\nStructured data across the sitemap")
    sitemap_html = guest.get("/sitemap.xml").get_data(as_text=True)
    sitemap_locs = re.findall(r"<loc>([^<]+)</loc>", sitemap_html)
    check("the sitemap lists at least 87 URLs for the JSON-LD check",
          len(sitemap_locs) >= 87, len(sitemap_locs))
    for loc in sitemap_locs:
        path = urllib.parse.urlsplit(loc).path or "/"
        response = guest.get(path)
        page_html = response.get_data(as_text=True)
        raw_blocks = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S
        )
        valid_jsonld = bool(raw_blocks)
        for raw in raw_blocks:
            try:
                json.loads(raw)
            except (TypeError, ValueError):
                valid_jsonld = False
        check(f"{path} returns 200 with valid JSON-LD",
              response.status_code == 200 and valid_jsonld,
              (response.status_code, bool(raw_blocks)))
    structured_pages = ("/calendar", "/memories", "/culture", "/community",
                        "/contribute", "/impact", "/suggest", "/tour")
    for path in structured_pages:
        page_html = guest.get(path).get_data(as_text=True)
        blocks = []
        valid_jsonld = True
        for raw in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S
        ):
            try:
                blocks.append(json.loads(raw))
            except (TypeError, ValueError):
                valid_jsonld = False
        types = {block.get("@type") for block in blocks if isinstance(block, dict)}
        page_nodes = [
            block for block in blocks
            if isinstance(block, dict)
            and block.get("@type") in ("WebPage", "CollectionPage")
        ]
        expected_type = ("CollectionPage" if path in ("/calendar", "/memories")
                         else "WebPage")
        og_title = re.search(r'<meta property="og:title" content="([^"]+)"', page_html)
        og_description = re.search(r'<meta property="og:description" content="([^"]+)"', page_html)
        og_image = re.search(r'<meta property="og:image" content="([^"]+)"', page_html)
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page_html)
        check(f"{path} emits {expected_type} with BreadcrumbList and website link",
              valid_jsonld and expected_type in types and "BreadcrumbList" in types
              and any(node.get("name") and node.get("description")
                      and str(node.get("url") or "").endswith(path)
                      and (node.get("isPartOf") or {}).get("@id") == "http://localhost/#website"
                      for node in page_nodes))
        check(f"{path} has valid og:title, og:description, og:image and canonical",
              bool(og_title and og_title.group(1).strip()
                   and og_description and og_description.group(1).strip()
                   and og_image and og_image.group(1).startswith("http://localhost/")
                   and canonical and canonical.group(1) == f"http://localhost{path}"),
              (bool(og_title), bool(og_description), bool(og_image), bool(canonical)))

    print("\nFolktale collection integrity")
    folktale_path = Path(__file__).resolve().parent / "data" / "folktales.json"
    folktale_entries = json.loads(folktale_path.read_text(encoding="utf-8"))
    check("the folktale shelf holds fourteen published folktales",
          len(folktale_entries) == 14
          and all(entry.get("status") == "published" for entry in folktale_entries),
          len(folktale_entries))
    check("folktale sortOrder runs from 1 to 14",
          [int(entry["sortOrder"]) for entry in folktale_entries] == list(range(1, 15)),
          [entry.get("sortOrder") for entry in folktale_entries])
    check("folktale slugs are unique",
          len({entry["slug"] for entry in folktale_entries}) == len(folktale_entries))
    place_slugs = {entry.get("placeSlug") for entry in folktale_entries if entry.get("placeSlug")}
    check("every folktale placeSlug resolves to a place link",
          place_slugs <= set(app_module.PLACE_LINKS), sorted(place_slugs))
    new_folktales = ("ragyna-devi-tulamulla", "sunken-city-of-wular",
                     "shabrang-prince-of-thieves")
    check("the three new folktale summaries stay within 155 characters",
          all(len(entry["summary"]) <= 155 for entry in folktale_entries
              if entry["slug"] in new_folktales))
    check("the Wular and Ragyna folktales carry no external source URLs",
          all(entry["sourceUrl"] == "" and entry["readingUrl"] == ""
              for entry in folktale_entries
              if entry["slug"] in ("ragyna-devi-tulamulla", "sunken-city-of-wular")))
    for slug in new_folktales:
        page = guest.get(f"/folktales/{slug}")
        check(f"/folktales/{slug} returns 200 with its paragraphs",
              page.status_code == 200
              and page.get_data(as_text=True).count("<p>") >= 6,
              page.status_code)
    folktales_by_slug = {entry["slug"]: entry for entry in folktale_entries}
    latest_folktales = ("bombur-and-lolar", "how-the-wicked-sons-were-duped")
    check("the two latest folktales carry summaries within 155 characters",
          all(slug in folktales_by_slug
              and len(folktales_by_slug[slug]["summary"]) <= 155
              for slug in latest_folktales))
    check("the Knowles wisdom tale reuses the verified Knowles source links",
          folktales_by_slug["how-the-wicked-sons-were-duped"]["sourceUrl"]
          == "https://en.wikisource.org/wiki/Folk-tales_of_Kashmir"
          and folktales_by_slug["how-the-wicked-sons-were-duped"]["readingUrl"]
          == "https://ikashmir.net/classics/docs/folktalesofkashmir-knowles.pdf")
    for slug in latest_folktales:
        page = guest.get(f"/folktales/{slug}")
        check(f"/folktales/{slug} returns 200 with its paragraphs",
              page.status_code == 200
              and page.get_data(as_text=True).count("<p>") >= 6,
              page.status_code)
    newest_folktales = ("gulala-shah", "ivory-city-fairy-princess")
    check("the two newest folktales use the verified Knowles 1888 source links",
          all(slug in folktales_by_slug
              and folktales_by_slug[slug].get("sourceUrl")
              == "https://en.wikisource.org/wiki/Folk-tales_of_Kashmir"
              and folktales_by_slug[slug].get("readingUrl")
              == "https://ikashmir.net/classics/docs/folktalesofkashmir-knowles.pdf"
              for slug in newest_folktales))
    check("the two newest folktales use sortOrder 13 and 14",
          [folktales_by_slug.get(slug, {}).get("sortOrder")
           for slug in newest_folktales] == ["13", "14"],
          [folktales_by_slug.get(slug, {}).get("sortOrder")
           for slug in newest_folktales])
    check("the two newest folktales carry summaries within 155 characters",
          all(slug in folktales_by_slug
              and 0 < len(folktales_by_slug[slug]["summary"]) <= 155
              and folktales_by_slug[slug].get("placeSlug") is None
              and folktales_by_slug[slug].get("status") == "published"
              for slug in newest_folktales))
    for slug in newest_folktales:
        page = guest.get(f"/folktales/{slug}")
        page_html = page.get_data(as_text=True)
        blocks = []
        valid_jsonld = True
        for raw in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S
        ):
            try:
                blocks.append(json.loads(raw))
            except (TypeError, ValueError):
                valid_jsonld = False
        types = {block.get("@type") for block in blocks if isinstance(block, dict)}
        check(f"/folktales/{slug} returns 200 with valid JSON-LD",
              page.status_code == 200 and valid_jsonld and bool(blocks)
              and "BreadcrumbList" in types
              and page_html.count("<p>") >= 6,
              (page.status_code, sorted(types)))

    print("\nPlaces structured data, reciprocal links and sitemap lastmod")
    places_page = guest.get("/places")
    places_html = places_page.get_data(as_text=True)
    check("/places returns 200", places_page.status_code == 200, places_page.status_code)
    place_blocks = [
        json.loads(raw) for raw in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', places_html, re.S
        )
    ]
    place_collection = next(
        (block for block in place_blocks if block.get("@type") == "CollectionPage"),
        None,
    )
    place_item_list = (place_collection or {}).get("mainEntity") or {}
    place_elements = place_item_list.get("itemListElement") or []
    check("/places JSON-LD ItemList lists all 15 Sacred Geography sites",
          place_item_list.get("@type") == "ItemList"
          and place_item_list.get("numberOfItems") == 15
          and len(place_elements) == 15,
          (place_item_list.get("@type"), place_item_list.get("numberOfItems"),
           len(place_elements)))
    place_seed_ids = {entry["id"] for entry in app_module.TRINITY_PLACE_SEED}
    place_items = {
        (element.get("item") or {}).get("url", "").rsplit("/", 1)[-1]: element
        for element in place_elements
    }
    check("/places ItemList entries are typed Place nodes with /places/<slug> URLs",
          set(place_items) == place_seed_ids
          and all(
              isinstance(element.get("item"), dict)
              and element["item"].get("@type") in ("Place", "LandmarksOrHistoricalBuildings")
              and element["item"].get("name")
              and element["item"].get("description")
              and element["item"].get("url", "").startswith("http")
              and element["item"].get("url", "").endswith(f"/places/{place_id}")
              and element.get("url", "").endswith(f"/places/{place_id}")
              for place_id, element in place_items.items()
          ),
          sorted(place_items))
    expected_place_links = {
        "martand": [
            "/stories/rajatarangini/lalitaditya-muktapida",
            "/folktales/martand-sun-temple",
        ],
        "shankaracharya": ["/stories/rajatarangini/gopaditya"],
        "avantiswamin": [
            "/stories/rajatarangini/avantivarman",
            "/stories/rajatarangini/suyya",
        ],
        "kheer-bhawani": [
            "/folktales/ragyna-devi-tulamulla",
            "/songs/tulamulli-nagas-lagay-paer-paeri",
            "/festivals/zyeth-atham-kheer-bhawani-mela",
        ],
        "hari-parbat": [
            "/folktales/sharika-hari-parbat",
            "/stories/rajatarangini/pravarasena-ii",
        ],
        "pandrethan": ["/stories/rajatarangini/pravarasena-ii"],
        "amarnath-cave": ["/folktales/amarnath-cave"],
        "sharda-peeth": ["/folktales/sharada-spring"],
    }
    for place_id, hrefs in expected_place_links.items():
        linked = {
            item["href"] for item in app_module.PLACE_ARCHIVE_LINKS.get(place_id, [])
        }
        check(f"{place_id} place card links its expected archive entries",
              all(href in linked for href in hrefs),
              sorted(linked))
        marker = f'id="{place_id}"'
        start = places_html.find(marker)
        end = places_html.find("</article>", start) if start >= 0 else -1
        card_html = places_html[start:end] if start >= 0 and end > start else ""
        check(f"{place_id} card shows Mentioned in the Archive links",
              "Mentioned in the Archive" in card_html
              and all(f'href="{href}"' in card_html for href in hrefs),
              place_id)
    all_place_hrefs = sorted({
        item["href"]
        for items in app_module.PLACE_ARCHIVE_LINKS.values()
        for item in items
    })
    for href in all_place_hrefs:
        place_link = guest.get(href)
        check(f"place archive link {href} returns 200",
              place_link.status_code == 200, place_link.status_code)
    lastmod_sitemap = guest.get("/sitemap.xml")
    lastmod_root = ET.fromstring(lastmod_sitemap.get_data(as_text=True))
    lastmod_ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    lastmod_rows = [
        (
            node.findtext("sm:loc", default="", namespaces=lastmod_ns),
            node.findtext("sm:lastmod", default="", namespaces=lastmod_ns),
        )
        for node in lastmod_root.findall("sm:url", lastmod_ns)
    ]
    check("/sitemap.xml gives every URL a lastmod",
          bool(lastmod_rows) and all(stamp for _, stamp in lastmod_rows),
          [loc for loc, stamp in lastmod_rows if not stamp][:5])
    valid_lastmods = True
    for _, stamp in lastmod_rows:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", stamp):
            valid_lastmods = False
            break
        try:
            _dt.date.fromisoformat(stamp)
        except ValueError:
            valid_lastmods = False
            break
    check("/sitemap.xml lastmod values are valid ISO dates", valid_lastmods,
          [stamp for _, stamp in lastmod_rows if not stamp][:5])
    check("/sitemap.xml lastmod dates are never in the future",
          all(stamp <= app_module.SITEMAP_LASTMOD for _, stamp in lastmod_rows),
          [stamp for _, stamp in lastmod_rows
           if stamp > app_module.SITEMAP_LASTMOD][:5])
    check("/sitemap.xml /places lastmod uses the archive update date",
          any(loc.endswith("/places") and stamp == "2026-12-27"
              for loc, stamp in lastmod_rows),
          [stamp for loc, stamp in lastmod_rows if loc.endswith("/places")])

    print("\nDedicated /places/<slug> detail pages")
    detail_titles, detail_descriptions = {}, {}
    sitemap_for_places = guest.get("/sitemap.xml").get_data(as_text=True)
    llms_for_places = guest.get("/llms.txt").get_data(as_text=True)
    places_index_html = guest.get("/places").get_data(as_text=True)
    for entry in app_module.TRINITY_PLACE_SEED:
        slug = entry["id"]
        path = f"/places/{slug}"
        response = guest.get(path)
        page_html = response.get_data(as_text=True)
        check(f"{path} returns 200", response.status_code == 200, response.status_code)
        check(f"{path} has a single <h1>", page_html.count("<h1") == 1,
              page_html.count("<h1"))
        title_match = re.search(r"<title>([^<]+)</title>", page_html)
        desc_match = re.search(r'<meta name="description" content="([^"]*)"', page_html)
        title_text = html_lib.unescape(title_match.group(1).strip()) if title_match else ""
        desc_text = html_lib.unescape(desc_match.group(1).strip()) if desc_match else ""
        detail_titles[slug] = title_text
        detail_descriptions[slug] = desc_text
        check(f"{path} has a dedicated title within 65 characters",
              0 < len(title_text) <= 65, (len(title_text), title_text))
        check(f"{path} has a dedicated description within 155 characters",
              0 < len(desc_text) <= 155, (len(desc_text), desc_text))
        blocks = []
        valid_jsonld = True
        for raw in re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', page_html, re.S
        ):
            try:
                blocks.append(json.loads(raw))
            except (TypeError, ValueError):
                valid_jsonld = False
        place_nodes = [
            block for block in blocks
            if isinstance(block, dict)
            and block.get("@type") in ("Place", "LandmarksOrHistoricalBuildings")
        ]
        crumbs = [
            block for block in blocks
            if isinstance(block, dict) and block.get("@type") == "BreadcrumbList"
        ]
        expected_type = (
            "LandmarksOrHistoricalBuildings" if entry["category"] == "Ruin" else "Place"
        )
        check(f"{path} emits valid Place schema and BreadcrumbList JSON-LD",
              valid_jsonld
              and any(node.get("@type") == expected_type
                      and node.get("name") == entry["name"]
                      and str(node.get("url", "")).endswith(path)
                      for node in place_nodes)
              and bool(crumbs)
              and [crumb.get("name") for crumb in (crumbs[0].get("itemListElement") or [])]
                  == ["Home", "Places", entry["name"]],
              sorted({block.get("@type") for block in blocks if isinstance(block, dict)}))
        og_title = re.search(r'<meta property="og:title" content="([^"]+)"', page_html)
        og_desc = re.search(r'<meta property="og:description" content="([^"]+)"', page_html)
        og_img = re.search(r'<meta property="og:image" content="([^"]+)"', page_html)
        canonical = re.search(r'<link rel="canonical" href="([^"]+)"', page_html)
        check(f"{path} has og:* tags and canonical URL",
              bool(og_title and og_title.group(1).strip()
                   and og_desc and og_desc.group(1).strip()
                   and og_img and og_img.group(1).startswith("http://localhost/")
                   and canonical and canonical.group(1) == f"http://localhost{path}"),
              (bool(og_title), bool(og_desc), bool(og_img), bool(canonical)))
        check(f"{path} is listed in /sitemap.xml and /llms.txt",
              f"<loc>http://localhost{path}</loc>" in sitemap_for_places
              and f"http://localhost{path})" in llms_for_places)
        check(f"/places card links to {path}",
              f'href="{path}"' in places_index_html)
        check(f"/places keeps the #{slug} anchor",
              f'id="{slug}"' in places_index_html)
    check("all 15 place detail titles are unique",
          len(set(detail_titles.values())) == 15, len(set(detail_titles.values())))
    check("all 15 place detail descriptions are unique",
          len(set(detail_descriptions.values())) == 15,
          len(set(detail_descriptions.values())))
    missing_place = guest.get("/places/not-a-place")
    check("unknown /places/<slug> returns 404",
          missing_place.status_code == 404, missing_place.status_code)
    place_search_html = guest.get(
        "/search", query_string={"q": "Martand"}
    ).get_data(as_text=True)
    check("search links a place straight to /places/<slug>",
          'href="/places/martand"' in place_search_html
          and 'href="/places#martand"' not in place_search_html)

    print("\n31. Security hardening: ownership, notes, limits, PDF cap")
    app_module._rate_log.clear()

    def sec_sql(statement, params=()):
        sec_conn = app_module._connect_community()
        try:
            sec_conn.execute(statement, params)
            sec_conn.commit()
        finally:
            sec_conn.close()

    sec_owner = make_member(
        "sec_owner@example.com", "sec_owner", "Sec Owner", "vid-sec-owner-01"
    )
    sec_attacker = make_member(
        "sec_attacker@example.com", "sec_attacker", "Sec Attacker", "vid-sec-attacker-02"
    )
    sec_stamp = app_module._iso_now()
    sec_post_id = "sec-post-01"
    sec_comment_id = "sec-comment-01"
    sec_sql(
        "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
        (sec_post_id, "vid-sec-owner-01", "Security cascade target", sec_stamp),
    )
    sec_sql(
        "insert into post_likes (post_id, visitor_id, created_at) values (?,?,?)",
        (sec_post_id, "vid-sec-attacker-02", sec_stamp),
    )
    sec_sql(
        "insert into post_comments"
        " (id, post_id, visitor_id, author_name, body, created_at)"
        " values (?,?,?,?,?,?)",
        (sec_comment_id, sec_post_id, "vid-sec-attacker-02", "Sec Attacker",
         "Security cascade reply", sec_stamp),
    )
    sec_sql(
        "insert into post_comment_likes (comment_id, visitor_id, created_at)"
        " values (?,?,?)",
        (sec_comment_id, "vid-sec-attacker-02", sec_stamp),
    )
    forged_delete = sec_attacker.post(
        f"/community/{sec_post_id}/delete",
        data={"csrf_token": CSRF}, headers={"X-CSRF-Token": CSRF},
    )
    check("a non-owner community post delete is refused with 403",
          forged_delete.status_code == 403, forged_delete.status_code)
    check("a refused post delete touches no likes, replies or comment likes",
          bool(rows("select 1 from community_posts where id = ?", (sec_post_id,)))
          and rows("select count(*) n from post_likes where post_id = ?",
                   (sec_post_id,))[0]["n"] == 1
          and rows("select count(*) n from post_comments where post_id = ?",
                   (sec_post_id,))[0]["n"] == 1
          and rows("select count(*) n from post_comment_likes where comment_id = ?",
                   (sec_comment_id,))[0]["n"] == 1)
    missing_delete = sec_attacker.post(
        "/community/no-such-post-sec/delete",
        data={"csrf_token": CSRF}, headers={"X-CSRF-Token": CSRF},
    )
    check("deleting a missing community post is refused with 404",
          missing_delete.status_code == 404, missing_delete.status_code)
    owner_delete = sec_owner.post(
        f"/community/{sec_post_id}/delete",
        data={"csrf_token": CSRF}, headers={"X-CSRF-Token": CSRF},
    )
    check("the owner's post delete removes its cascade",
          owner_delete.status_code in (302, 303)
          and not rows("select 1 from community_posts where id = ?", (sec_post_id,))
          and not rows("select 1 from post_likes where post_id = ?", (sec_post_id,))
          and not rows("select 1 from post_comments where post_id = ?", (sec_post_id,))
          and not rows("select 1 from post_comment_likes where comment_id = ?",
                       (sec_comment_id,)),
          owner_delete.status_code)

    app_module._rate_log.clear()
    sec_sender = make_member(
        "sec_sender@example.com", "sec_sender", "Sec Sender", "vid-sec-sender-03"
    )
    sec_public = make_member(
        "sec_public@example.com", "sec_public", "Sec Public", "vid-sec-public-04"
    )
    make_member(
        "sec_private@example.com", "sec_private", "Sec Private", "vid-sec-private-05"
    )
    make_member(
        "sec_hidden@example.com", "sec_hidden", "Sec Hidden", "vid-sec-hidden-06"
    )
    sec_sql("update profiles set is_public = 0 where handle = ?", ("sec_private",))
    sec_sql("update profiles set is_hidden = 1 where handle = ?", ("sec_hidden",))
    private_note = sec_sender.post(
        "/api/profiles/sec_private/note",
        data={"csrf_token": CSRF, "body": "A note for a private profile"},
        headers={"X-CSRF-Token": CSRF},
    )
    hidden_note = sec_sender.post(
        "/api/profiles/sec_hidden/note",
        data={"csrf_token": CSRF, "body": "A note for a hidden profile"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("private profiles refuse unsolicited notes",
          private_note.status_code == 403
          and not rows("select 1 from notifications where kind = 'note'"
                       " and excerpt = ?", ("A note for a private profile",)),
          private_note.status_code)
    check("hidden profiles refuse unsolicited notes as missing",
          hidden_note.status_code == 404
          and not rows("select 1 from notifications where kind = 'note'"
                       " and excerpt = ?", ("A note for a hidden profile",)),
          hidden_note.status_code)
    public_note = sec_sender.post(
        "/api/profiles/sec_public/note",
        data={"csrf_token": CSRF, "body": "A note for a public profile"},
        headers={"X-CSRF-Token": CSRF},
    )
    note_rows = rows(
        "select * from notifications where kind = 'note' and excerpt = ?",
        ("A note for a public profile",),
    )
    check("a public profile can receive a private note",
          public_note.status_code == 200 and len(note_rows) == 1
          and note_rows[0]["recipient_key"] == "vid-sec-public-04"
          and note_rows[0]["actor_key"] == "vid-sec-sender-03",
          (public_note.status_code, note_rows))
    note_id = note_rows[0]["id"] if note_rows else "missing-note"
    recipient_items = sec_public.get("/api/notifications").get_json().get("items", [])
    sender_items = sec_sender.get("/api/notifications").get_json().get("items", [])
    check("a note notification is visible only to its recipient",
          any(item.get("id") == note_id and item.get("kind") == "note"
              and item.get("excerpt") == "A note for a public profile"
              for item in recipient_items)
          and not any(item.get("id") == note_id for item in sender_items),
          (recipient_items, sender_items))
    sec_sender.post(
        "/api/notifications/read",
        data={"csrf_token": CSRF}, headers={"X-CSRF-Token": CSRF},
    )
    still_unread = rows(
        "select read_at from notifications where id = ?", (note_id,)
    )[0]["read_at"]
    sec_public.post(
        "/api/notifications/read",
        data={"csrf_token": CSRF}, headers={"X-CSRF-Token": CSRF},
    )
    now_read = rows(
        "select read_at from notifications where id = ?", (note_id,)
    )[0]["read_at"]
    check("only the recipient can mark a note notification read",
          still_unread is None and now_read is not None,
          (still_unread, now_read))

    app_module._rate_log.clear()
    login_client = app_module.app.test_client()
    login_client.set_cookie("satisar_csrf", CSRF)
    login_failures = [
        login_client.post(
            "/admin/login",
            data={"csrf_token": CSRF, "key": "not-the-keeper-key", "next": "/review"},
        ).status_code
        for _ in range(10)
    ]
    login_blocked = login_client.post(
        "/admin/login",
        data={"csrf_token": CSRF, "key": app_module._admin_key(), "next": "/review"},
    )
    check("admin login is limited to 10 attempts per 15 minutes",
          login_failures == [401] * 10 and login_blocked.status_code == 429
          and "Too many sign-in attempts" in login_blocked.get_data(as_text=True),
          (login_failures, login_blocked.status_code))

    app_module._rate_log.clear()
    sec_digest = make_member(
        "sec_digest@example.com", "sec_digest", "Sec Digest", "vid-sec-digest-07"
    )
    sec_date = app_module._ist_now().date() + app_module.timedelta(days=1)
    sec_sql(
        "insert into personal_dates"
        " (id, visitor_id, title, month, day, remind, days_before, is_public)"
        " values (?,?,?,?,?,?,?,?)",
        ("sec-date-01", "vid-sec-digest-07", "Security digest date",
         sec_date.month, sec_date.day, 1, 1, 0),
    )
    digest_statuses = [
        sec_digest.post(
            "/api/profile/digest-test", json={}, headers={"X-CSRF-Token": CSRF}
        ).status_code
        for _ in range(3)
    ]
    digest_blocked = sec_digest.post(
        "/api/profile/digest-test", json={}, headers={"X-CSRF-Token": CSRF}
    )
    check("digest preview is limited to 3 per member per hour",
          digest_statuses == [200, 200, 200] and digest_blocked.status_code == 429,
          (digest_statuses, digest_blocked.status_code))

    app_module._rate_log.clear()
    room_creator = make_member(
        "sec_rooms@example.com", "sec_rooms", "Sec Rooms", "vid-sec-rooms-08"
    )
    room_create_statuses = [
        room_creator.post(
            "/rooms",
            data={"csrf_token": CSRF, "name": f"Security Room {index}",
                  "description": "Limit test room."},
        ).status_code
        for index in range(10)
    ]
    room_create_blocked = room_creator.post(
        "/rooms",
        data={"csrf_token": CSRF, "name": "Security Room Blocked"},
    )
    own_rooms = rows(
        "select count(*) n from family_rooms where owner_key = ?",
        ("vid-sec-rooms-08",),
    )[0]["n"]
    check("family room creation is limited to 10 per 15 minutes",
          room_create_statuses == [302] * 10
          and room_create_blocked.status_code == 429 and own_rooms == 10,
          (room_create_statuses, room_create_blocked.status_code, own_rooms))
    invite_code = rows(
        "select invite_code from family_rooms where owner_key = ? limit 1",
        ("vid-sec-rooms-08",),
    )[0]["invite_code"]
    app_module._rate_log.clear()
    room_joiner = make_member(
        "sec_joiner@example.com", "sec_joiner", "Sec Joiner", "vid-sec-joiner-09"
    )
    join_attempts = [
        room_joiner.post(
            "/rooms/join",
            data={"csrf_token": CSRF, "code": f"ZZZZ{index}Z"},
        ).status_code
        for index in range(10)
    ]
    join_blocked = room_joiner.post(
        "/rooms/join",
        data={"csrf_token": CSRF, "code": invite_code},
    )
    joined = rows(
        "select 1 from family_room_members m join family_rooms r on r.id = m.room_id"
        " where r.invite_code = ? and m.visitor_id = ?",
        (invite_code, "vid-sec-joiner-09"),
    )
    check("family room invite attempts are limited to 10 per 15 minutes",
          join_attempts == [302] * 10 and join_blocked.status_code == 429
          and not joined,
          (join_attempts, join_blocked.status_code, joined))

    app_module._rate_log.clear()
    original_images_enabled = app_module._images_enabled
    original_process = app_module._process_upload_image
    original_upload = app_module._storage_upload
    original_delete = app_module._storage_delete
    try:
        app_module._images_enabled = lambda: True
        app_module._process_upload_image = lambda raw, edge: b"webp"
        app_module._storage_upload = lambda path, payload: True
        app_module._storage_delete = lambda path: None
        avatar_statuses = [
            member.post(
                "/api/profile/photo",
                data={"csrf_token": CSRF,
                      "avatar_image": (BytesIO(b"fake-image"), f"pic{index}.jpg")},
                headers={"X-CSRF-Token": CSRF},
                content_type="multipart/form-data",
            ).status_code
            for index in range(app_module.IMAGE_UPLOAD_LIMIT)
        ]
        avatar_blocked = member.post(
            "/api/profile/photo",
            data={"csrf_token": CSRF,
                  "avatar_image": (BytesIO(b"fake-image"), "overflow.jpg")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        profile_avatar_blocked = member.post(
            "/profile",
            data={"csrf_token": CSRF, "display_name": "Wave One",
                  "handle": "wave_one",
                  "avatar_image": (BytesIO(b"fake-image"), "overflow.jpg")},
            headers={"X-CSRF-Token": CSRF},
            content_type="multipart/form-data",
        )
        check("profile photo uploads share a 12-per-hour limit on both endpoints",
              avatar_statuses == [200] * app_module.IMAGE_UPLOAD_LIMIT
              and avatar_blocked.status_code == 429
              and profile_avatar_blocked.status_code == 429,
              (avatar_statuses, avatar_blocked.status_code,
               profile_avatar_blocked.status_code))
    finally:
        app_module._images_enabled = original_images_enabled
        app_module._process_upload_image = original_process
        app_module._storage_upload = original_upload
        app_module._storage_delete = original_delete

    app_module._rate_log.clear()
    from pypdf import PdfWriter
    over_writer = PdfWriter()
    for _ in range(app_module.PDF_PAGE_LIMIT + 1):
        over_writer.add_blank_page(width=200, height=200)
    over_buffer = BytesIO()
    over_writer.write(over_buffer)
    over_pdf = member.post(
        "/api/extract-story-doc",
        data={"csrf_token": CSRF,
              "document": (BytesIO(over_buffer.getvalue()), "too-many-pages.pdf")},
        headers={"X-CSRF-Token": CSRF},
        content_type="multipart/form-data",
    )
    over_json = over_pdf.get_json() or {}
    check("a PDF over the 50-page cap gets a clean 400 error",
          over_pdf.status_code == 400
          and str(app_module.PDF_PAGE_LIMIT) in over_json.get("error", "")
          and "split" in over_json.get("error", "").lower(),
          (over_pdf.status_code, over_json))
    small_writer = PdfWriter()
    small_writer.add_blank_page(width=200, height=200)
    small_buffer = BytesIO()
    small_writer.write(small_buffer)
    small_pdf = member.post(
        "/api/extract-story-doc",
        data={"csrf_token": CSRF,
              "document": (BytesIO(small_buffer.getvalue()), "small.pdf")},
        headers={"X-CSRF-Token": CSRF},
        content_type="multipart/form-data",
    )
    small_json = small_pdf.get_json() or {}
    check("a small PDF still extracts under the page cap",
          small_pdf.status_code == 200 and small_json.get("ok") is True
          and small_json.get("page_count") == 1,
          (small_pdf.status_code, small_json))

    print("\n32. Two-tier moderation: mute, permanent flag, admin guards")
    app_module._rate_log.clear()

    def mod_sql(statement, params=()):
        mod_conn = app_module._connect_community()
        try:
            mod_conn.execute(statement, params)
            mod_conn.commit()
        finally:
            mod_conn.close()

    mod_sql(
        "insert or ignore into published_stories"
        " (slug, title, category, excerpt, body, is_starter)"
        " values (?,?,?,?,?,0)",
        ("mod-story", "Moderation test story", "Test", "A moderation test story.",
         "A short published story used for moderation checks."),
    )
    mod_target = make_member(
        "mod_target@example.com", "mod_target", "Mod Target", "vid-mod-target-01"
    )
    mod_muted = make_member(
        "mod_muted@example.com", "mod_muted", "Mod Muted", "vid-mod-muted-01"
    )
    mod_flagged = make_member(
        "mod_flagged@example.com", "mod_flagged", "Mod Flagged", "vid-mod-flagged-01"
    )
    MOD_TARGET_ID = "vid-mod-target-01"
    MOD_MUTED_ID = "vid-mod-muted-01"
    MOD_FLAGGED_ID = "vid-mod-flagged-01"

    mod_target.post(
        "/community/post",
        data={"csrf_token": CSRF, "body": "Moderation target post for replies"},
    )
    target_post_id = rows(
        "select id from community_posts where visitor_id = ? order by created_at desc limit 1",
        (MOD_TARGET_ID,),
    )[0]["id"]
    mod_target.post(
        f"/community/{target_post_id}/comment",
        data={"csrf_token": CSRF, "body": "Moderation target reply for likes"},
    )
    target_comment_id = rows(
        "select id from post_comments where post_id = ? and visitor_id = ?"
        " order by created_at desc limit 1",
        (target_post_id, MOD_TARGET_ID),
    )[0]["id"]

    mod_muted.post(
        "/rooms",
        data={"csrf_token": CSRF, "name": "Moderation test room",
              "description": "Membership exists before the mute is applied."},
    )
    muted_room = rows(
        "select id, invite_code from family_rooms where owner_key = ?"
        " order by created_at desc limit 1",
        (MOD_MUTED_ID,),
    )[0]
    muted_room_id = muted_room["id"]
    mod_muted.post(
        f"/rooms/{muted_room_id}/stories",
        data={"csrf_token": CSRF, "title": "A room memory",
              "body": "This room memory is long enough to be sent to the archive desk.",
              "publication_permission": "1"},
    )
    muted_story_id = rows(
        "select id from family_room_stories where room_id = ? order by created_at desc limit 1",
        (muted_room_id,),
    )[0]["id"]

    mod_anon = app_module.app.test_client()
    mod_anon.set_cookie("satisar_csrf", CSRF)
    anon_mute = mod_anon.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute",
        data={"csrf_token": CSRF, "duration": "24h"},
    )
    check("moderation admin routes require keeper authentication (_gate_admin)",
          anon_mute.status_code == 401, anon_mute.status_code)

    missing_csrf = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute", data={"duration": "24h"}
    )
    wrong_csrf = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute",
        data={"csrf_token": "not-the-real-token", "duration": "24h"},
    )
    check("moderation admin routes require a valid CSRF token",
          missing_csrf.status_code == 400 and wrong_csrf.status_code == 400,
          (missing_csrf.status_code, wrong_csrf.status_code))

    invalid_duration = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute",
        data={"csrf_token": CSRF, "duration": "30d"},
    )
    before_mute = rows(
        "select muted_until, is_flagged from profiles where visitor_id = ?",
        (MOD_MUTED_ID,),
    )[0]
    check("moderation rejects an unknown mute duration without changing the account",
          invalid_duration.status_code == 400
          and before_mute["muted_until"] is None and before_mute["is_flagged"] == 0,
          (invalid_duration.status_code, before_mute))

    check("the mute duration options are 24h, 72h and 7d",
          set(app_module.MODERATION_MUTE_DURATIONS) == {"24h", "72h", "7d"},
          list(app_module.MODERATION_MUTE_DURATIONS))

    mute_resp = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute",
        data={"csrf_token": CSRF, "duration": "24h", "reason": "First offense test"},
    )
    muted_row = rows("select * from profiles where visitor_id = ?", (MOD_MUTED_ID,))[0]
    check("keeper mutes a member for 24h with a reason",
          mute_resp.status_code in (302, 303) and muted_row["muted_until"] is not None
          and muted_row["is_flagged"] == 0
          and muted_row["moderation_reason"] == "First offense test",
          (mute_resp.status_code, dict(muted_row)))
    check("_member_moderation_state reports MUTED",
          app_module._member_moderation_state(muted_row) == "MUTED",
          app_module._member_moderation_state(muted_row))

    muted_review_html = keeper.get("/review").get_data(as_text=True)
    check("the review desk shows a MUTED until badge and its reason",
          "MUTED until" in muted_review_html
          and "chip-muted" in muted_review_html
          and "First offense test" in muted_review_html)

    muted_post = mod_muted.post(
        "/community/post",
        data={"csrf_token": CSRF, "body": "Muted member must not post this"},
    )
    muted_post_body = muted_post.get_data(as_text=True)
    check("a muted member gets 403 when posting",
          muted_post.status_code == 403 and "temporarily muted" in muted_post_body,
          (muted_post.status_code, muted_post_body[:160]))
    check("the muted message includes an IST expiry time",
          "temporarily muted until" in muted_post_body and "IST" in muted_post_body)

    def check_moderation_blocked(response, needle, label, expect_json=False):
        if expect_json:
            data = response.get_json(silent=True) or {}
            ok = response.status_code == 403 and needle in (data.get("error") or "")
            detail = (response.status_code, data)
        else:
            body = response.get_data(as_text=True)
            ok = response.status_code == 403 and needle in body
            detail = (response.status_code, body[:160])
        check(label, ok, detail)

    muted_reply = mod_muted.post(
        f"/community/{target_post_id}/comment",
        data={"csrf_token": CSRF, "body": "Muted member must not reply"},
    )
    check_moderation_blocked(
        muted_reply, "temporarily muted", "a muted member gets 403 when replying"
    )
    muted_post_like = mod_muted.post(
        f"/community/{target_post_id}/like",
        json={},
        headers={"X-CSRF-Token": CSRF, "X-Requested-With": "fetch"},
    )
    check_moderation_blocked(
        muted_post_like, "temporarily muted", "a muted member gets 403 when liking a post",
        expect_json=True,
    )
    muted_comment_like = mod_muted.post(
        f"/community/comment/{target_comment_id}/like",
        json={},
        headers={"X-CSRF-Token": CSRF, "X-Requested-With": "fetch"},
    )
    check_moderation_blocked(
        muted_comment_like, "temporarily muted", "a muted member gets 403 when liking a reply",
        expect_json=True,
    )
    folktale_slug = app_module.FOLKTALES[0]["slug"]
    muted_reflection = mod_muted.post(
        f"/api/story-comments/folktale/{folktale_slug}",
        json={"body": "Muted member must not reflect"},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        muted_reflection, "temporarily muted",
        "a muted member gets 403 when commenting on a story", expect_json=True,
    )
    muted_story_like = mod_muted.post(
        f"/api/story-likes/folktale/{folktale_slug}",
        json={"liked": True},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        muted_story_like, "temporarily muted", "a muted member gets 403 when liking a story",
        expect_json=True,
    )
    muted_legacy_comment = mod_muted.post(
        "/api/stories/mod-story/comments",
        json={"authorName": "Mod Muted", "body": "Muted legacy comment"},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        muted_legacy_comment, "temporarily muted",
        "a signed-in muted member gets 403 on the legacy story comment route",
        expect_json=True,
    )
    muted_note = mod_muted.post(
        "/api/profiles/mod_target/note",
        data={"body": "Muted member must not send a note"},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        muted_note, "temporarily muted", "a muted member gets 403 when sending a private note",
        expect_json=True,
    )
    muted_room_create = mod_muted.post(
        "/rooms", data={"csrf_token": CSRF, "name": "Muted blocked room"}
    )
    check_moderation_blocked(
        muted_room_create, "temporarily muted", "a muted member gets 403 when creating a room"
    )
    muted_room_join = mod_muted.post(
        "/rooms/join", data={"csrf_token": CSRF, "code": muted_room["invite_code"]}
    )
    check_moderation_blocked(
        muted_room_join, "temporarily muted", "a muted member gets 403 when joining a room"
    )
    muted_room_story = mod_muted.post(
        f"/rooms/{muted_room_id}/stories",
        data={"csrf_token": CSRF, "title": "Muted room story",
              "body": "A muted member must not add this memory to the room."},
    )
    check_moderation_blocked(
        muted_room_story, "temporarily muted", "a muted member gets 403 when adding a room story"
    )
    muted_room_publish = mod_muted.post(
        f"/rooms/{muted_room_id}/stories/{muted_story_id}/publish",
        data={"csrf_token": CSRF},
    )
    check_moderation_blocked(
        muted_room_publish, "temporarily muted",
        "a muted member gets 403 when sending a room story to the archive desk"
    )
    check("a muted member can still read the archive",
          mod_muted.get("/").status_code == 200)
    check("blocked muted writes left no community post behind",
          rows("select count(*) n from community_posts where body = ?",
               ("Muted member must not post this",))[0]["n"] == 0)

    clear_resp = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/clear-mute", data={"csrf_token": CSRF}
    )
    cleared_row = rows("select * from profiles where visitor_id = ?", (MOD_MUTED_ID,))[0]
    check("keeper can clear an active mute early",
          clear_resp.status_code in (302, 303)
          and cleared_row["muted_until"] is None
          and app_module._member_moderation_state(cleared_row) == "ACTIVE",
          (clear_resp.status_code, app_module._member_moderation_state(cleared_row)))

    app_module._rate_log.clear()
    restored_post = mod_muted.post(
        "/community/post",
        data={"csrf_token": CSRF, "body": "Post after the early mute clear"},
    )
    check("clearing a mute early restores member access",
          restored_post.status_code in (302, 303)
          and rows("select count(*) n from community_posts where body = ?",
                   ("Post after the early mute clear",))[0]["n"] == 1,
          restored_post.status_code)

    remute_resp = keeper.post(
        f"/review/profiles/{MOD_MUTED_ID}/mute",
        data={"csrf_token": CSRF, "duration": "72h", "reason": "Second check"},
    )
    remute_row = rows("select * from profiles where visitor_id = ?", (MOD_MUTED_ID,))[0]
    remute_until = app_module._member_muted_until(remute_row)
    check("keeper can mute for 72h",
          remute_resp.status_code in (302, 303) and remute_until is not None
          and remute_until > app_module._utcnow() + app_module.timedelta(hours=71),
          (remute_resp.status_code, str(remute_until)))

    past_stamp = (
        app_module._utcnow() - app_module.timedelta(minutes=1)
    ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    mod_sql(
        "update profiles set muted_until = ? where visitor_id = ?",
        (past_stamp, MOD_MUTED_ID),
    )
    expired_row = rows("select * from profiles where visitor_id = ?", (MOD_MUTED_ID,))[0]
    check("_member_moderation_state returns ACTIVE once muted_until is in the past",
          app_module._member_moderation_state(expired_row) == "ACTIVE",
          app_module._member_moderation_state(expired_row))

    app_module._rate_log.clear()
    after_post = mod_muted.post(
        "/community/post",
        data={"csrf_token": CSRF, "body": "Post after the mute expired"},
    )
    check("an expired mute automatically allows posting again",
          after_post.status_code in (302, 303)
          and rows("select count(*) n from community_posts where body = ?",
                   ("Post after the mute expired",))[0]["n"] == 1,
          after_post.status_code)
    after_note = mod_muted.post(
        "/api/profiles/mod_target/note",
        data={"body": "A note after the mute expired"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("an expired mute automatically allows private notes again",
          after_note.status_code == 200 and (after_note.get_json(silent=True) or {}).get("ok"),
          (after_note.status_code, after_note.get_json(silent=True)))
    after_reflection = mod_muted.post(
        f"/api/story-comments/folktale/{folktale_slug}",
        json={"body": "A reflection after the mute expired"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("an expired mute automatically allows story reflections again",
          after_reflection.status_code == 201,
          (after_reflection.status_code, after_reflection.get_json(silent=True)))
    after_room_story = mod_muted.post(
        f"/rooms/{muted_room_id}/stories",
        data={"csrf_token": CSRF, "title": "Room memory after expiry",
              "body": "This room memory was added after the mute expired."},
    )
    check("an expired mute automatically allows room stories again",
          after_room_story.status_code in (302, 303)
          and rows("select count(*) n from family_room_stories where room_id = ?",
                   (muted_room_id,))[0]["n"] == 2,
          after_room_story.status_code)

    no_confirm = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/flag",
        data={"csrf_token": CSRF, "reason": "No confirmation sent"},
    )
    no_confirm_row = rows("select * from profiles where visitor_id = ?", (MOD_FLAGGED_ID,))[0]
    check("permanent flag requires explicit confirmation",
          no_confirm.status_code == 400 and no_confirm_row["is_flagged"] == 0,
          (no_confirm.status_code, no_confirm_row["is_flagged"]))

    flag_resp = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/flag",
        data={"csrf_token": CSRF, "confirm_flag": "1",
              "reason": "Spam and harassment"},
    )
    flagged_row = rows("select * from profiles where visitor_id = ?", (MOD_FLAGGED_ID,))[0]
    check("keeper permanently flags a member with timestamp and reason",
          flag_resp.status_code in (302, 303) and flagged_row["is_flagged"] == 1
          and flagged_row["flagged_at"] is not None
          and flagged_row["muted_until"] is None
          and flagged_row["moderation_reason"] == "Spam and harassment",
          (flag_resp.status_code, dict(flagged_row)))
    check("_member_moderation_state reports FLAGGED",
          app_module._member_moderation_state(flagged_row) == "FLAGGED",
          app_module._member_moderation_state(flagged_row))

    flagged_review_html = keeper.get("/review").get_data(as_text=True)
    check("the review desk shows a FLAGGED badge and no unflag control",
          "FLAGGED" in flagged_review_html
          and "chip-flagged" in flagged_review_html
          and "unflag" not in flagged_review_html.lower())

    flagged_post = mod_flagged.post(
        "/community/post",
        data={"csrf_token": CSRF, "body": "Flagged member must not post"},
    )
    check_moderation_blocked(
        flagged_post, "permanently flagged", "a flagged member gets 403 when posting"
    )
    flagged_reply = mod_flagged.post(
        f"/community/{target_post_id}/comment",
        data={"csrf_token": CSRF, "body": "Flagged member must not reply"},
    )
    check_moderation_blocked(
        flagged_reply, "permanently flagged", "a flagged member gets 403 when replying"
    )
    flagged_like = mod_flagged.post(
        f"/community/{target_post_id}/like",
        json={},
        headers={"X-CSRF-Token": CSRF, "X-Requested-With": "fetch"},
    )
    check_moderation_blocked(
        flagged_like, "permanently flagged", "a flagged member gets 403 when liking a post",
        expect_json=True,
    )
    flagged_reflection = mod_flagged.post(
        f"/api/story-comments/folktale/{folktale_slug}",
        json={"body": "Flagged member must not reflect"},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        flagged_reflection, "permanently flagged",
        "a flagged member gets 403 when commenting on a story", expect_json=True,
    )
    flagged_note = mod_flagged.post(
        "/api/profiles/mod_target/note",
        data={"body": "Flagged member must not send a note"},
        headers={"X-CSRF-Token": CSRF},
    )
    check_moderation_blocked(
        flagged_note, "permanently flagged", "a flagged member gets 403 when sending a private note",
        expect_json=True,
    )
    flagged_room = mod_flagged.post(
        "/rooms", data={"csrf_token": CSRF, "name": "Flagged blocked room"}
    )
    check_moderation_blocked(
        flagged_room, "permanently flagged", "a flagged member gets 403 when creating a room"
    )

    mute_flagged = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/mute",
        data={"csrf_token": CSRF, "duration": "24h"},
    )
    clear_flagged = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/clear-mute", data={"csrf_token": CSRF}
    )
    clear_action_flagged = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/mute",
        data={"csrf_token": CSRF, "action": "clear"},
    )
    flagged_after_attempts = rows(
        "select * from profiles where visitor_id = ?", (MOD_FLAGGED_ID,)
    )[0]
    check("a flagged account rejects mute and clear attempts",
          mute_flagged.status_code == 409 and clear_flagged.status_code == 409
          and clear_action_flagged.status_code == 409
          and flagged_after_attempts["is_flagged"] == 1
          and flagged_after_attempts["muted_until"] is None,
          (mute_flagged.status_code, clear_flagged.status_code,
           clear_action_flagged.status_code, flagged_after_attempts["is_flagged"]))

    unflag_attempt = keeper.post(
        f"/review/profiles/{MOD_FLAGGED_ID}/unflag", data={"csrf_token": CSRF}
    )
    check("there is no unflag endpoint for a flagged account",
          unflag_attempt.status_code == 404
          and rows("select is_flagged from profiles where visitor_id = ?",
                   (MOD_FLAGGED_ID,))[0]["is_flagged"] == 1,
          unflag_attempt.status_code)

    future_stamp = (
        app_module._utcnow() + app_module.timedelta(hours=24)
    ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    mod_sql(
        "update profiles set muted_until = ? where visitor_id = ?",
        (future_stamp, MOD_FLAGGED_ID),
    )
    precedence_row = rows("select * from profiles where visitor_id = ?", (MOD_FLAGGED_ID,))[0]
    check("a permanent flag takes precedence over a mute timestamp",
          app_module._member_moderation_state(precedence_row) == "FLAGGED"
          and "permanently flagged" in app_module._member_moderation_message(precedence_row),
          app_module._member_moderation_state(precedence_row))

    flagged_delete = mod_flagged.post(
        "/profile/delete", data={"csrf_token": CSRF}
    )
    check("a flagged member can still delete their own account",
          flagged_delete.status_code in (302, 303)
          and rows("select count(*) n from profiles where visitor_id = ?",
                   (MOD_FLAGGED_ID,))[0]["n"] == 0,
          flagged_delete.status_code)

    print(f"\nAll {len(CHECKS)} regression checks passed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(f"\nFAILED: {error}")
        raise SystemExit(1)
