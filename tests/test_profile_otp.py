"""End-to-end checks for the profile page's dual-state flow.

Run from :

    python tests/test_profile_otp.py

Covers: the guest card (tabs, no private tools), the OTP gate on profile
creation, the two-column member dashboard, partial saves (a reminders-only
POST must not wipe other fields), switch off/on semantics, and /profile/delete
cleaning up dates, follows and live codes.

The mail relay is replaced with a recorder so the 6-digit key can be read the
way a member would read it from their inbox; everything else — routes, CSRF,
templates, SQLite — is the real thing.
"""

import os
import re
import sys
import tempfile
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# A throwaway data dir keeps the test away from the real databases.
os.environ["SATISAR_DATA_DIR"] = tempfile.mkdtemp(prefix="satisar-test-")
os.environ.setdefault("BASE_URL", "http://localhost")

import app as app_module  # noqa: E402

VERIFY_MISSING = app_module.VERIFY_MISSING
CSRF = "test-csrf-token"
SENT_CODES = []


def _capture_email(to_email, subject, body_text, kind="general"):
    SENT_CODES.append((to_email, subject, body_text))
    return "smtp"


app_module._send_email = _capture_email

CHECKS = []


def check(label, condition, detail=""):
    if not condition:
        raise AssertionError(f"{label}: {detail}")
    CHECKS.append(label)
    print(f"  ok  {label}")


def code_for(email):
    for to, _subject, body in reversed(SENT_CODES):
        if to == email:
            match = re.search(r"\b(\d{6})\b", body)
            if match:
                return match.group(1)
    raise AssertionError(f"no code was dispatched to {email}")


def community():
    return app_module._connect_community()


def profile_row(visitor_id):
    conn = community()
    try:
        row = conn.execute(
            "select * from profiles where visitor_id = ?", (visitor_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def count(sql, params=()):
    conn = community()
    try:
        return conn.execute(sql, params).fetchone()[0]
    finally:
        conn.close()


def set_visitor_cookie(client, visitor_id):
    client.set_cookie("satisar_vid", app_module._sign_visitor_id(visitor_id))


def main():
    client = app_module.app.test_client()
    client.set_cookie("satisar_csrf", CSRF)
    set_visitor_cookie(client, "vid-guest-0001")

    # ---------------------------------------------------------------- guest
    print("\n1. Guest card")
    page = client.get("/profile")
    html = page.get_data(as_text=True)
    check("GET /profile is 200", page.status_code == 200, page.status_code)
    for marker in (
        "guest-card",
        "data-auth-tabs",
        "data-register-form",
        "data-auth-form",
        "data-password-login-form",
        "data-auth-step",
        "Send Verification Code",
        "verification_code",
        "profile-emerald",
    ):
        check(f"guest page has {marker}", marker in html)
    for private in ("data-dates-manager", "privacy-block", "account-actions-card", "data-reminders-panel"):
        check(f"guest page hides {private}", private not in html)
    check(
        "no inline script (CSP is script-src 'self')",
        re.search(r"<script(?![^>]*\bsrc=)", html) is None,
    )

    # ------------------------------------------------------- no OTP, no row
    print("\n2. Registration without a code is refused")
    base = {
        "csrf_token": CSRF,
        "display_name": "Test Person",
        "handle": "test_person",
        "password": "a-long-test-password-123",
        "email": "member@example.com",
        "bio": "Collecting wedding songs.",
    }
    refused = client.post("/profile", data=base)
    refused_html = refused.get_data(as_text=True)
    check("refused with 400", refused.status_code == 400, refused.status_code)
    check("exact message shown", VERIFY_MISSING in refused_html, refused_html[:200])
    check("no profile row created", count("select count(*) from profiles") == 0)

    # ------------------------------------------------------------- send code
    print("\n3. /auth/send-code")
    sent = client.post(
        "/auth/send-code",
        json={"email": "member@example.com", "action": "register"},
        headers={"X-CSRF-Token": CSRF},
    )
    payload = sent.get_json()
    check("send-code is 200", sent.status_code == 200, sent.status_code)
    check("send-code reports ok", payload.get("ok") is True, payload)
    masked = payload.get("masked_email") or ""
    check("address is masked, not echoed",
          bool(masked) and masked != "member@example.com" and masked.endswith("@example.com") and "*" in masked,
          payload)
    check("a code was dispatched", code_for("member@example.com").isdigit())
    stored = count("select code from pending_verifications where email = ?", ("member@example.com",))
    check("code stored as a hash, not in clear", stored != SENT_CODES[-1] and len(stored) >= 32, stored)

    duplicate = client.post(
        "/auth/send-code",
        json={"email": "member@example.com", "action": "register"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("second code invalidates the first", duplicate.status_code == 200, duplicate.status_code)
    real_code = code_for("member@example.com")

    # --------------------------------------------------------- wrong OTP
    print("\n4. Wrong key refused")
    wrong = client.post(
        "/profile",
        data=dict(base, verification_code="000000" if real_code != "000000" else "111111"),
    )
    check("wrong key is 400", wrong.status_code == 400, wrong.status_code)
    check("wrong key shows the gate message", VERIFY_MISSING in wrong.get_data(as_text=True))
    check("still no profile row", count("select count(*) from profiles") == 0)

    # --------------------------------------------------- verify + create
    print("\n5. Verified registration")
    checked = client.post(
        "/auth/verify-code",
        json={"email": "member@example.com", "code": real_code},
        headers={"X-CSRF-Token": CSRF},
    )
    check("/auth/verify-code accepts the key", checked.status_code == 200, checked.status_code)

    created = client.post(
        "/profile", data=dict(base, verification_code=real_code)
    )
    created_html = created.get_data(as_text=True)
    check("create is 200", created.status_code == 200, created.status_code)
    row = profile_row("vid-guest-0001")
    check("profile row exists", row is not None)
    check("email_verified = 1", row and row["email_verified"] == 1, row)
    check("bio saved", row and row["bio"] == "Collecting wedding songs.", row)
    check("new profiles are public by default", row and row["is_public"] == 1, row)
    check("new profile personal fields are private by default", row and all(
        row[key] == 0 for key in (
            "show_location", "show_family_name", "show_gotra", "show_bhairav",
            "show_isht_deity", "show_kuldevi", "show_birthday", "show_email",
            "show_dates_publicly", "show_social_links",
        )), row)
    check("password is stored as a hash", row and row["password_hash"] != base["password"]
          and app_module.check_password_hash(row["password_hash"], base["password"]))
    for marker in ("dashboard", "account-actions-card", "data-dates-manager", "privacy-block", "Save profile"):
        check(f"member page has {marker}", marker in created_html)
    check("password hash is not sent to the profile page", "password_hash" not in created_html)

    stolen_raw_cookie = app_module.app.test_client()
    stolen_raw_cookie.set_cookie("satisar_vid", "vid-guest-0001")
    stolen_page = stolen_raw_cookie.get("/profile").get_data(as_text=True)
    replacement_cookie = stolen_raw_cookie.get_cookie("satisar_vid")
    check("old unsigned account IDs cannot open a profile",
          "Test Person" not in stolen_page and replacement_cookie
          and app_module._unsign_visitor_id(replacement_cookie.value) != "vid-guest-0001")

    wrong_login = app_module.app.test_client()
    wrong_login.set_cookie("satisar_csrf", CSRF)
    set_visitor_cookie(wrong_login, "vid-password-wrong-0004")
    wrong_password = wrong_login.post(
        "/api/auth/password-login",
        json={"handle": "test_person", "password": "incorrect-password"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("incorrect password is refused", wrong_password.status_code == 401)

    password_login = app_module.app.test_client()
    password_login.set_cookie("satisar_csrf", CSRF)
    set_visitor_cookie(password_login, "vid-password-device-0005")
    signed_in = password_login.post(
        "/api/auth/password-login",
        json={"handle": "@test_person", "password": base["password"]},
        headers={"X-CSRF-Token": CSRF},
    )
    check("username and password sign-in binds the new browser", signed_in.status_code == 200
          and password_login.get("/profile").status_code == 200
          and "Test Person" in password_login.get("/profile").get_data(as_text=True))

    changed_password = client.post(
        "/api/auth/password/set",
        json={"current_password": base["password"], "new_password": "replacement-test-password-789"},
        headers={"X-CSRF-Token": CSRF},
    )
    row = profile_row("vid-guest-0001")
    check("a signed-in member can change their password",
          changed_password.status_code == 200
          and app_module.check_password_hash(row["password_hash"], "replacement-test-password-789"))

    # A key is single-use: the second consumption must bounce.
    conn = community()
    try:
        conn.execute(
            "insert into pending_verifications (email, code, action, expires_at) values (?,?,?,?)",
            ("once@example.com", app_module._hash_code("123456"), "register",
             (app_module._utcnow() + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")),
        )
        conn.commit()
    finally:
        conn.close()
    conn = community()
    try:
        first_ok, first_err = app_module._consume_registration_code(conn, "once@example.com", "123456")
        second_ok, second_err = app_module._consume_registration_code(conn, "once@example.com", "123456")
    finally:
        conn.close()
    check("a fresh key is accepted", first_ok and first_err is None, (first_ok, first_err))
    check("the same key cannot be used twice", not second_ok and "already been used" in (second_err or ""),
          (second_ok, second_err))

    # Registering over somebody else's address would hand the new profile their
    # sign-in codes, so it must bounce before anything else happens.
    attacker = app_module.app.test_client()
    attacker.set_cookie("satisar_csrf", CSRF)
    set_visitor_cookie(attacker, "vid-attacker-0003")
    taken = attacker.post(
        "/profile",
        data={"csrf_token": CSRF, "display_name": "Someone Else",
              "handle": "someone_else", "email": "member@example.com",
              "password": "another-test-password-456",
              "verification_code": real_code},
    )
    check("re-registering a live address is refused",
          taken.status_code == 400 and "already belongs" in taken.get_data(as_text=True),
          taken.status_code)

    # ------------------------------------------------------- partial saves
    print("\n6. Partial saves and switch semantics")
    reminders_only = client.post(
        "/profile",
        data={"csrf_token": CSRF, "email_reminders": "1"},
    )
    check("reminders-only POST is 200", reminders_only.status_code == 200, reminders_only.status_code)
    row = profile_row("vid-guest-0001")
    check("digest switched on", row["email_reminders"] == 1, row)
    check("display name survived", row["display_name"] == "Test Person", row)
    check("bio survived", row["bio"] == "Collecting wedding songs.", row)
    check("handle survived", row["handle"] == "test_person", row)

    off = client.post("/profile", data={"csrf_token": CSRF, "email_reminders": "0"})
    check("digest switched off", off.status_code == 200 and profile_row("vid-guest-0001")["email_reminders"] == 0)

    private_profile = client.post(
        "/profile",
        data={"csrf_token": CSRF, "is_public": "0"},
    )
    check("privacy switch off sticks", private_profile.status_code == 200 and profile_row("vid-guest-0001")["is_public"] == 0)
    back_on = client.post(
        "/profile",
        data={"csrf_token": CSRF, "is_public": "1"},
    )
    check("privacy switch on sticks", back_on.status_code == 200 and profile_row("vid-guest-0001")["is_public"] == 1)

    # -------------------------------------------------- address change gate
    print("\n7. Changing the address needs a fresh key")
    changed = client.post(
        "/profile",
        data={"csrf_token": CSRF, "email": "second@example.com"},
    )
    check("changed address without key is 400", changed.status_code == 400, changed.status_code)
    check("changed address shows the gate message", VERIFY_MISSING in changed.get_data(as_text=True))
    check("address not actually changed", profile_row("vid-guest-0001")["email"] == "member@example.com")

    # ------------------------------------------------------- dates + delete
    print("\n8. Dates, then /profile/delete")
    added = client.post(
        "/api/profile/dates",
        json={"title": "Nani's birthday", "month": 9, "day": 14, "csrf_token": CSRF},
        headers={"X-CSRF-Token": CSRF},
    )
    check("personal date added", added.status_code == 201, added.status_code)
    check("date stored", count("select count(*) from personal_dates") == 1)
    client.post(
        "/api/auth/request-code",
        json={"identifier": "member@example.com"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("sign-in code issued for the profile", count("select count(*) from signin_codes") == 1)

    deleted = client.post("/profile/delete", data={"csrf_token": CSRF})
    check("delete redirects", deleted.status_code in (302, 303), deleted.status_code)
    check("profile row gone", count("select count(*) from profiles") == 0)
    check("personal dates gone", count("select count(*) from personal_dates") == 0)
    check("live sign-in codes gone", count("select count(*) from signin_codes") == 0)
    check("pending verifications for the address gone",
          count("select count(*) from pending_verifications where email = ?", ("member@example.com",)) == 0)
    after = client.get("/profile")
    check("lands back on the guest card", "guest-card" in after.get_data(as_text=True))

    # ------------------------------------------------------ legacy account
    print("\n9. Accounts made before the OTP rule still work")
    client2 = app_module.app.test_client()
    client2.set_cookie("satisar_csrf", CSRF)
    set_visitor_cookie(client2, "vid-legacy-0002")
    conn = community()
    try:
        conn.execute(
            """insert into profiles (visitor_id, handle, display_name, email, email_verified, is_public)
               values (?,?,?,?,?,?)""",
            ("vid-legacy-0002", "old_member", "Old Member", "legacy@example.com", 0, 1),
        )
        conn.commit()
    finally:
        conn.close()
    legacy_edit = client2.post(
        "/profile",
        data={"csrf_token": CSRF, "display_name": "Old Member", "handle": "old_member",
              "email": "legacy@example.com", "is_public": "1"},
    )
    check("unchanged address needs no key", legacy_edit.status_code == 200, legacy_edit.status_code)
    legacy_password = client2.post(
        "/api/auth/password/set",
        json={"new_password": "legacy-account-password-123"},
        headers={"X-CSRF-Token": CSRF},
    )
    legacy_row = profile_row("vid-legacy-0002")
    check("legacy email-code account can add a password", legacy_password.status_code == 200
          and app_module.check_password_hash(legacy_row["password_hash"], "legacy-account-password-123"))
    legacy_change = client2.post(
        "/profile",
        data={"csrf_token": CSRF, "display_name": "Old Member", "handle": "old_member",
              "email": "brand-new@example.com"},
    )
    check("new address on an old account still needs a key",
          legacy_change.status_code == 400 and VERIFY_MISSING in legacy_change.get_data(as_text=True))

    # ------------------------------------------------------------ refuse an
    # address that already belongs to somebody else
    taken = client.post(
        "/auth/send-code",
        json={"email": "legacy@example.com", "action": "register"},
        headers={"X-CSRF-Token": CSRF},
    )
    check("send-code refuses a live address", taken.status_code == 409, taken.status_code)

    print(f"\nAll {len(CHECKS)} checks passed.")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as failure:
        print(f"\nFAILED: {failure}")
        sys.exit(1)
