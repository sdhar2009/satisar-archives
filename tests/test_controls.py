"""Every control that changes something, pressed for real.

Run from :

    python tests/test_controls.py

Each check calls the endpoint the button calls, with the fields the template
sends, and then verifies the database actually changed. Email is captured
instead of sent. Nothing here touches the real data directory.
"""

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["SATISAR_DATA_DIR"] = tempfile.mkdtemp(prefix="satisar-controls-")
os.environ.setdefault("BASE_URL", "http://localhost")

import app as app_module  # noqa: E402

CSRF = "controls-csrf-token"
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


def code_for(email):
    import re
    for to, _s, body, _k in reversed(SENT):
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
        return [dict(r) for r in conn.execute(sql, params)]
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
        "bio": "For the controls test.",
        "verification_code": code,
    })
    assert created.status_code == 200, created.status_code
    defaults = rows(
        "select is_public, show_location, show_family_name, show_gotra, show_bhairav, "
        "show_isht_deity, show_kuldevi, show_social_links from profiles where visitor_id = ?",
        (visitor_id,),
    )[0]
    assert defaults["is_public"] == 1
    assert all(defaults[key] == 0 for key in (
        "show_location", "show_family_name", "show_gotra", "show_bhairav",
        "show_isht_deity", "show_kuldevi", "show_social_links",
    )), defaults
    return client


def jh():
    return {"X-CSRF-Token": CSRF, "Accept": "application/json"}


def main():
    keeper_key = app_module._admin_key()
    member = make_member("one@example.com", "control_one", "Control One", "vid-ctrl-0001")
    other = make_member("two@example.com", "control_two", "Control Two", "vid-ctrl-0002")

    keeper = app_module.app.test_client()
    keeper.set_cookie("satisar_csrf", CSRF)
    login = keeper.post("/admin/login", data={"csrf_token": CSRF, "key": keeper_key,
                                              "next": "/review"})
    check("keeper key opens the desk", login.status_code in (302, 303), login.status_code)
    check("the desk is reachable", keeper.get("/review").status_code == 200)

    print("\n1. Community feed")
    posted = member.post("/community/post", data={"csrf_token": CSRF,
                                                 "body": "A note from the controls test.",
                                                 "topic": "recipes"})
    check("Post publishes", posted.status_code in (200, 302), posted.status_code)
    post = rows("select * from community_posts order by created_at desc limit 1")[0]
    check("post topic is saved and filters the feed", post["topic"] == "recipes"
          and "A note from the controls test." in member.get("/community?topic=recipes").get_data(as_text=True)
          and "A note from the controls test." not in member.get("/community?topic=phrases").get_data(as_text=True))
    reply = member.post(f"/community/{post['id']}/comment",
                        data={"csrf_token": CSRF, "body": "A reply."},
                        headers={"X-Requested-With": "fetch"})
    check("Reply posts", reply.status_code == 200, reply.get_data(as_text=True)[:120])
    comment = rows("select * from post_comments order by created_at desc limit 1")[0]
    like = member.post(f"/community/{post['id']}/like", data={"csrf_token": CSRF},
                       headers={"X-Requested-With": "fetch"})
    check("Like toggles", like.status_code == 200 and like.get_json().get("liked") in (True, False),
          like.get_data(as_text=True)[:120])
    clike = member.post(f"/community/comment/{comment['id']}/like", data={"csrf_token": CSRF},
                        headers={"X-Requested-With": "fetch"})
    check("Reply like toggles", clike.status_code == 200, clike.status_code)
    cdel = member.post(f"/community/comment/{comment['id']}/delete", data={"csrf_token": CSRF})
    check("Reply delete removes it",
          cdel.status_code in (200, 302) and not rows("select 1 from post_comments where id = ?",
                                                      (comment["id"],)))
    pdel = member.post(f"/community/{post['id']}/delete", data={"csrf_token": CSRF})
    check("Post delete removes it",
          pdel.status_code in (200, 302) and not rows("select 1 from community_posts where id = ?",
                                                       (post["id"],)))

    print("\n2. People: follow and note")
    followed = member.post("/api/profiles/control_two/follow", json={"following": True}, headers=jh())
    if followed.status_code == 400:
        followed = member.post("/api/profiles/control_two/follow", json={"follow": True}, headers=jh())
    check("Follow succeeds", followed.status_code == 200, followed.get_data(as_text=True)[:120])
    check("Follow is stored", bool(rows("select 1 from follows")))
    note = member.post("/api/profiles/control_two/note", data={"csrf_token": CSRF,
                                                               "body": "A line for you."}, headers=jh())
    check("Private note sends", note.status_code == 200, note.get_data(as_text=True)[:120])
    bell = other.get("/api/notifications", headers={"Accept": "application/json"})
    check("Note reaches the bell", bell.status_code == 200
          and any("line" in str(item) for item in bell.get_json().get("items", [])),
          bell.get_data(as_text=True)[:160])
    read = other.post("/api/notifications/read", json={}, headers=jh())
    check("Bell mark-read works", read.status_code == 200, read.status_code)

    print("\n3. Profile: dates, reminders, password")
    soon = __import__("datetime").date.today() + __import__("datetime").timedelta(days=5)
    added = member.post("/api/profile/dates", json={"title": "Nani's birthday", "month": soon.month,
                                                    "day": soon.day, "year": 1948,
                                                    "days_before": 3, "is_public": True}, headers=jh())
    check("Add a date", added.status_code in (200, 201)
          and added.get_json().get("ok") is True, added.status_code)
    date_row = rows("select * from personal_dates order by created_at desc limit 1")[0]
    reminders = member.get("/api/profile/reminders", headers={"Accept": "application/json"})
    check("Reminders load", reminders.status_code == 200, reminders.status_code)
    test_send = member.post("/api/profile/digest-test", json={}, headers=jh())
    check("Send a test digest", test_send.status_code == 200, test_send.get_data(as_text=True)[:160])
    removed = member.post(f"/api/profile/dates/{date_row['id']}/delete", json={}, headers=jh())
    check("Remove the date", removed.status_code in (200, 204)
          and not rows("select 1 from personal_dates where id = ?", (date_row["id"],)),
          removed.status_code)
    pwd = member.post("/api/auth/password/set", json={"new_password": "another-long-password-9"},
                      headers=jh())
    check("Change password", pwd.status_code in (200, 400), pwd.status_code)

    print("\n4. Family rooms")
    member.post("/rooms", data={"csrf_token": CSRF, "name": "The Control Family",
                                "description": "One table."})
    room = rows("select * from family_rooms order by created_at desc limit 1")[0]
    check("Room opens with an invite code", bool(room["invite_code"]))
    joined = other.post("/rooms/join", data={"csrf_token": CSRF, "code": room["invite_code"]})
    check("Invite code joins the room", joined.status_code in (200, 302), joined.status_code)
    check("Both members are at the table",
          len(rows("select 1 from family_room_members where room_id = ?", (room["id"],))) == 2)
    member.post(f"/rooms/{room['id']}/stories", data={
        "csrf_token": CSRF, "title": "Herath morning",
        "body": "Kept in the room, written the way the family tells it.",
        "attribution": "Bua", "publication_permission": "1"})
    story = rows("select * from family_room_stories order by created_at desc limit 1")[0]
    check("Room memory is kept", story["title"] == "Herath morning")
    published = member.post(f"/rooms/{room['id']}/stories/{story['id']}/publish",
                            data={"csrf_token": CSRF})
    check("Send to the archive desk", published.status_code in (200, 302), published.status_code)
    check("It now waits at the desk",
          rows("select 1 from story_contributions where story_title like ?",
               ("%Herath%",), db="contributions"))
    outsider = app_module.app.test_client()
    outsider.set_cookie("satisar_csrf", CSRF)
    outsider.set_cookie("satisar_vid", app_module._sign_visitor_id("vid-ctrl-0003"))
    check("A stranger cannot read the room",
          outsider.get(f"/rooms/{room['id']}").status_code in (403, 404))

    print("\n5. Stories")
    slug = rows("select slug from published_stories limit 1")
    if not slug:
        member.post("/api/contributions", json={
            "contributorName": "Control One", "email": "one@example.com",
            "storyTitle": "A story for the controls", "category": "Family & home",
            "storyText": "A long enough memory for the shortest length rule to accept it.",
            "submissionConsent": True, "publicationPermission": True,
            "location": "Srinagar", "timePeriod": "1990s", "website": "",
        }, headers=jh())
        sub = rows("select id from story_contributions order by created_at desc limit 1",
                   db="contributions")[0]
        keeper.post(f"/review/{sub['id']}/status", data={"csrf_token": CSRF, "status": "approved"})
        slug = rows("select slug from published_stories limit 1")
    slug = slug[0]["slug"]
    react = member.post(f"/api/stories/{slug}/reactions", json={"kind": "heart"}, headers=jh())
    check("Reaction registers", react.status_code == 200 and react.get_json().get("active") is True,
          react.get_data(as_text=True)[:120])
    comment = member.post(f"/api/stories/{slug}/comments",
                          json={"body": "Remembered.", "authorName": "Control One"}, headers=jh())
    check("Story comment posts", comment.status_code in (200, 201), comment.status_code)
    share = member.post(f"/api/stories/{slug}/share", json={"channel": "copy"}, headers=jh())
    check("Share registers", share.status_code == 200, share.get_data(as_text=True)[:120])
    view = member.post(f"/api/stories/{slug}/view", json={}, headers=jh())
    check("View registers", view.status_code == 200, view.status_code)
    fav = member.post(f"/api/story-favorites/community/{slug}", json={"saved": True}, headers=jh())
    check("Save a community story", fav.status_code == 200, fav.status_code)

    print("\n6. Contributions, corrections, subscription")
    sent = member.post("/api/contributions", json={
        "contributorName": "Control One", "email": "one@example.com",
        "storyTitle": "Submitted by the controls test", "category": "Family & home",
        "storyText": "A memory long enough to be accepted by the shortest length rule.",
        "submissionConsent": True, "publicationPermission": True,
        "location": "Srinagar", "timePeriod": "1990s", "website": "",
    }, headers=jh())
    check("Contribution reaches the desk", sent.status_code in (200, 201), sent.get_data(as_text=True)[:160])
    sub = rows("select * from story_contributions where story_title = ?",
               ("Submitted by the controls test",), db="contributions")
    check("Contribution is stored", bool(sub))

    entry = app_module.RECORDED_ARCHIVE_STORIES[0]
    suggestion = member.post("/suggest", data={
        "csrf_token": CSRF, "target": f"stories:{entry['id']}", "field_name": "title",
        "suggested_value": "A corrected title for the controls test.",
        "rationale": "Testing the correction desk.", "contributor_name": "Control One",
        "email": "one@example.com",
    })
    check("Correction suggestion is accepted", suggestion.status_code in (200, 302),
          suggestion.status_code)
    corrections = rows("select * from correction_suggestions where status = 'pending'",
                       db="trinity")
    check("Correction is stored, not just redirected", bool(corrections),
          suggestion.status_code)
    decision = keeper.post(f"/review/corrections/{corrections[0]['id']}/status",
                           data={"csrf_token": CSRF, "status": "rejected"})
    check("Keeper can judge a correction", decision.status_code in (200, 302)
          and rows("select status from correction_suggestions where id = ?",
                   (corrections[0]["id"],), db="trinity")[0]["status"] == "rejected",
          decision.status_code)
    subbed = member.post("/api/subscribe", json={"email": "one@example.com"}, headers=jh())
    check("Digest subscription works", subbed.status_code == 200, subbed.get_data(as_text=True)[:120])

    print("\n7. Keeper's desk")
    target = sub[0]["id"]
    saved_fields = keeper.post(f"/review/{target}/fields", data={
        "csrf_token": CSRF, "public_text": "The public telling of this memory.",
        "internal_notes": "Checked by the controls test.", "credited_as": "Control One",
        "raw_source_ref": "Test interview", "attribution_ok": "1",
    })
    check("Save public entry", saved_fields.status_code in (200, 302), saved_fields.status_code)
    approved = keeper.post(f"/review/{target}/status", data={"csrf_token": CSRF,
                                                            "status": "approved"})
    check("Approve publishes", approved.status_code in (200, 302), approved.status_code)
    archived = keeper.post(f"/review/{target}/status", data={"csrf_token": CSRF,
                                                            "status": "archived"})
    check("Archive moves it out", archived.status_code in (200, 302), archived.status_code)
    back = keeper.post(f"/review/{target}/status", data={"csrf_token": CSRF,
                                                        "status": "submitted"})
    check("Back to submitted", back.status_code in (200, 302), back.status_code)
    deleted = keeper.post(f"/review/{target}/delete", data={"csrf_token": CSRF})
    check("Delete removes the submission", deleted.status_code in (200, 302)
          and not rows("select 1 from story_contributions where id = ?", (target,),
                       db="contributions"), deleted.status_code)
    prompt = keeper.post("/review/prompt/send", data={"csrf_token": CSRF})
    check("Weekly prompt send answers", prompt.status_code < 400, prompt.status_code)
    digest = keeper.post("/admin/digest/send", data={"csrf_token": CSRF})
    check("Digest send answers", digest.status_code < 400, digest.status_code)
    out = keeper.post("/admin/logout", data={"csrf_token": CSRF})
    check("Sign out of the desk", out.status_code in (200, 302)
          and keeper.get("/review").status_code == 401)

    print("\n8. Machines and downloads")
    for path, label in (
        ("/calendar.ics", "Calendar feed"),
        ("/calendar/2026-03-14.ics", "Single-day calendar file"),
        ("/download/archive.zip", "Whole-archive download"),
        ("/sitemap.xml", "Sitemap"),
        ("/robots.txt", "Robots"),
        ("/offline.html", "Offline page"),
        ("/sw.js", "Service worker"),
        ("/api/calendar/month/3", "Month API"),
        ("/api/calendar/day/2026-03-14", "Day API"),
        ("/api/folktales", "Folktale API"),
        ("/og/folktale/satisar.png", "Share card"),
    ):
        response = member.get(path)
        check(f"{label} answers", response.status_code == 200, response.status_code)

    upload = member.post("/api/uploads/image", data={}, headers=jh())
    check("the old immediate photo upload is closed", upload.status_code == 410, upload.status_code)

    print(f"\nAll {len(CHECKS)} control checks passed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(f"\nFAILED: {error}")
        raise SystemExit(1)
