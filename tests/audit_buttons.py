"""Every control on the site, checked against the code that should answer it.

Run from :

    python tests/audit_buttons.py

For each page, rendered as a guest, as a member and as the keeper, this
collects every <form>, every button (type=submit or a data-* hook), every
inline handler and every internal link, then checks:

  * every form action resolves to a real rule that accepts its method;
  * every form that carries a submit button actually has an action;
  * every button hook (data-*) is referenced by a script loaded on that page,
    or by the stylesheet (CSS-only toggles are reported separately);
  * no inline event handler exists (the CSP would silently ignore it);
  * every internal link answers below 500.

Nothing is submitted: POST routes are checked against the URL map rather than
being fired, because some of them send mail or mutate real content.
"""

import html
import os
import re
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["SATISAR_DATA_DIR"] = tempfile.mkdtemp(prefix="satisar-audit-")
os.environ.setdefault("BASE_URL", "http://localhost")

import app as app_module  # noqa: E402

CSRF = "audit-csrf-token"
ROOT = Path(__file__).resolve().parents[1]

SENT = []


def _capture_email(to_email, subject, body_text, kind="general"):
    SENT.append((to_email, subject, body_text))
    return "smtp"


app_module._send_email = _capture_email


def code_for(email):
    for to, _s, body in reversed(SENT):
        if to == email:
            match = re.search(r"\b(\d{6})\b", body)
            if match:
                return match.group(1)
    raise AssertionError(f"no code sent to {email}")


# --------------------------------------------------------------- page parser
class PageScan(HTMLParser):
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input",
            "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.forms = []          # {action,method,has_submit,index}
        self.buttons = []        # {attrs,text,parent_form,kind}
        self.links = set()
        self.hooks = []          # (attr, tag, text)
        self.inline_handlers = []
        self._form_stack = []
        self._open = {}          # tag -> (attrs, text buffer, form index, depth)
        self._depth = 0
        self._buffer = []
        self._button = None
        self.scripts = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self._depth += 1
        for key in attrs:
            if key.startswith("on"):
                self.inline_handlers.append((tag, key, attrs.get(key, "")))
        if tag == "form":
            form = {
                "action": (attrs.get("action") or "").strip(),
                "method": (attrs.get("method") or "get").strip().lower(),
                "has_submit": False,
                "line": self.getpos()[0],
            }
            self.forms.append(form)
            self._form_stack.append(form)
        if tag in ("button", "input", "a", "select", "textarea"):
            for key in attrs:
                if key.startswith("data-"):
                    self.hooks.append((key, tag, attrs.get(key, "")))
        if tag == "button" or (tag == "input" and attrs.get("type") in ("submit", "button")):
            kind = attrs.get("type") or ("submit" if tag == "button" else "text")
            if tag == "input":
                kind = attrs.get("type") or "text"
            button = {
                "tag": tag,
                "type": kind,
                "attrs": attrs,
                "form": self._form_stack[-1] if self._form_stack else None,
                "line": self.getpos()[0],
                "text": "",
            }
            if kind == "submit" and self._form_stack:
                self._form_stack[-1]["has_submit"] = True
            self.buttons.append(button)
            self._button = button
            self._buffer = []
        if tag == "a" and attrs.get("href"):
            self.links.add(attrs["href"])
        if tag == "script" and attrs.get("src"):
            self.scripts.add(attrs["src"].split("?")[0])
        if tag not in self.VOID:
            self._open[tag] = self._open.get(tag, 0) + 1

    def handle_endtag(self, tag):
        if tag == "button" and self._button is not None:
            self._button["text"] = " ".join("".join(self._buffer).split())
            self._button = None
        if tag == "form" and self._form_stack:
            self._form_stack.pop()
        if self._open.get(tag):
            self._open[tag] -= 1

    def handle_data(self, data):
        if self._button is not None:
            self._buffer.append(data)


# -------------------------------------------------------- what answers what
def url_map():
    return list(app_module.app.url_map.iter_rules())


def action_exists(action, method):
    """Does `action` resolve to a rule, and does that rule take `method`?"""
    if not action:
        return False
    path = action.split("?")[0].split("#")[0]
    if not path.startswith("/"):
        return True  # off-site or relative; not ours to check
    adapter = app_module.app.url_map.bind("localhost")
    try:
        _endpoint, args = adapter.match(path, method=method.upper())
    except Exception as error:  # noqa: BLE001
        return f"{type(error).__name__}: {error}"
    return True


def js_text():
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "static/js").glob("*.js")))


def css_text():
    return (ROOT / "static/css/globals.css").read_text(encoding="utf-8")


JS = js_text()
CSS = css_text()

# Attributes that describe state or decoration rather than promising behaviour.
DECORATIVE = {"data-emoji"}


def hook_owner(hook):
    """Return the script files that mention this hook."""
    owners = []
    for path in sorted((ROOT / "static/js").glob("*.js")):
        if hook in path.read_text(encoding="utf-8"):
            owners.append(path.name)
    return owners


def _camel(hook):
    """data-favorite-url -> favoriteUrl, which is how dataset reads it."""
    parts = hook.split("-")
    return parts[1] + "".join(p.capitalize() for p in parts[2:])


def hook_is_wired(hook, scripts):
    """A hook counts as wired if a script loaded on this page mentions it,
    either as the attribute name or as the dataset property it maps to."""
    names = (hook, _camel(hook))
    for path in sorted((ROOT / "static/js").glob("*.js")):
        if f"/static/js/{path.name}" not in scripts:
            continue
        text = path.read_text(encoding="utf-8")
        if any(name in text for name in names):
            return path.name
    return None


# ------------------------------------------------------------------ fixtures
def make_member():
    client = app_module.app.test_client()
    client.set_cookie("satisar_csrf", CSRF)
    client.set_cookie("satisar_vid", app_module._sign_visitor_id("vid-audit-0001"))
    email = "audit@example.com"
    client.post("/auth/send-code", json={"email": email, "action": "register"},
                headers={"X-CSRF-Token": CSRF})
    code = code_for(email)
    client.post("/auth/verify-code", json={"email": email, "code": code},
                headers={"X-CSRF-Token": CSRF})
    created = client.post("/profile", data={
        "csrf_token": CSRF,
        "display_name": "Audit Person",
        "handle": "audit_person",
        "password": "a-long-audit-password-123",
        "email": email,
        "bio": "For the button audit.",
        "is_public": "1",
        "verification_code": code,
    })
    assert created.status_code == 200, created.status_code
    return client


def make_keeper():
    client = app_module.app.test_client()
    client.set_cookie("satisar_csrf", CSRF)
    key = app_module._admin_key()
    response = client.post("/admin/login",
                           data={"csrf_token": CSRF, "key": key, "next": "/review"})
    assert response.status_code in (302, 303), response.status_code
    return client


def seed_content(member):
    """Give the audit a room, a room memory, a community post and a submission."""
    from flask import session as _session  # noqa: F401
    ids = {}
    member.post("/rooms", data={"csrf_token": CSRF, "name": "The Audit Family",
                                "description": "One table."})
    conn = app_module._connect_community()
    try:
        row = conn.execute("select id from family_rooms order by created_at desc limit 1").fetchone()
        ids["room"] = row["id"] if row else None
    finally:
        conn.close()
    if ids["room"]:
        member.post(f"/rooms/{ids['room']}/stories", data={
            "csrf_token": CSRF, "title": "A memory", "body": "Written down for the audit.",
            "attribution": "Audit Person", "publication_permission": "1"})
    member.post("/community/post", data={"csrf_token": CSRF, "body": "Audit post from the archive."})
    conn = app_module._connect_community()
    try:
        row = conn.execute("select id from community_posts order by created_at desc limit 1").fetchone()
        ids["post"] = row["id"] if row else None
    finally:
        conn.close()
    member.post("/api/contributions", json={
        "contributorName": "Audit Person", "email": "audit@example.com",
        "storyTitle": "An audited memory", "category": "Family & home",
        "storyText": "Enough words to pass the shortest length rule for a memory submission.",
        "submissionConsent": True, "publicationPermission": True,
        "location": "Srinagar", "timePeriod": "1990s", "website": "",
    }, headers={"X-CSRF-Token": CSRF})
    return ids


# --------------------------------------------------------------------- pages
def seed_paths(ids, handle):
    paths = [
        "/", "/about", "/calendar", "/community", "/contribute", "/culture",
        "/festivals", "/songs", "/glossary", "/people",
        "/places", "/profile", "/rooms", "/search", "/stories", "/suggest",
        "/tour", "/review",
        f"/folktales/{app_module.FOLKTALES[0]['slug']}",
        f"/u/{handle}", f"/u/{handle}/followers", f"/u/{handle}/following",
    ]
    if ids.get("room"):
        paths.append(f"/rooms/{ids['room']}")
    if ids.get("post"):
        paths.append(f"/community/{ids['post']}")
    return paths


SKIP_LINK = re.compile(
    r"^/(admin/logout|profile/delete|api/|static/|download/|offline|sw\.js|"
    r"sitemap\.xml|robots\.txt|calendar\.ics)")

def _clean(href):
    if not href or href.startswith(("mailto:", "tel:", "#", "javascript:",
                                     "http://", "https://")):
        return None
    path = href.split("?")[0].split("#")[0]
    if not path.startswith("/") or SKIP_LINK.match(path):
        return None
    return path


def publish_seed(keeper):
    """Approve the audit's own contribution so story detail pages get crawled.

    Without a published story those pages were never rendered by this audit,
    which is exactly how the dead Share menu and reaction pills stayed hidden.
    """
    conn = app_module._connect_contributions()
    try:
        row = conn.execute(
            "select id from story_contributions order by created_at desc limit 1"
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    keeper.post(f"/review/{row['id']}/fields", data={
        "csrf_token": CSRF,
        "public_text": "A published memory for the control audit.",
        "internal_notes": "audit",
        "credited_as": "Audit Person",
        "raw_source_ref": "audit",
        "attribution_ok": "1",
    })
    keeper.post(f"/review/{row['id']}/status",
                data={"csrf_token": CSRF, "status": "approved"})
    return row["id"]


def functional_checks(member, guest):
    """Exercise the controls whose state lives in the database."""
    problems = []
    slug = app_module.FOLKTALES[0]["slug"]
    saved = member.post(f"/api/story-favorites/folktale/{slug}", json={"saved": True},
                        headers={"X-CSRF-Token": CSRF})
    if saved.status_code != 200:
        problems.append(f"saving a folktale -> {saved.status_code} {saved.get_data(as_text=True)[:120]}")
    page = member.get(f"/folktales/{slug}").get_data(as_text=True)
    if 'data-saved="true"' not in page:
        problems.append("a saved tale is not marked data-saved=true on its story page")
    if "is-saved" not in page:
        problems.append("a saved tale's save button is not marked is-saved on its story page")
    removed = member.post(f"/api/story-favorites/folktale/{slug}", json={"saved": False},
                          headers={"X-CSRF-Token": CSRF})
    if removed.status_code != 200 or removed.get_json().get("saved") is not False:
        problems.append(f"unsaving a folktale -> {removed.status_code}")
    guest.set_cookie("satisar_csrf", CSRF)
    refused = guest.post(f"/api/story-favorites/folktale/{slug}", json={"saved": True},
                         headers={"X-CSRF-Token": CSRF})
    if refused.status_code != 403:
        problems.append(f"a guest saving a tale should be 403, got {refused.status_code}")
    signs = member.post("/api/auth/signout", json={}, headers={"X-CSRF-Token": CSRF})
    if signs.status_code != 200:
        problems.append(f"sign out -> {signs.status_code}")
    return problems


def main():
    failures = []
    warnings = []
    member = make_member()
    keeper = make_keeper()
    ids = seed_content(member)
    publish_seed(keeper)
    paths = seed_paths(ids, "audit_person")

    # The keeper sees the deepest forms (review desk); the member sees the
    # signed-in dashboard; the guest sees everything public. Each audience
    # crawls outward from the seed pages so detail pages are covered too.
    audiences = [("guest", app_module.app.test_client()), ("member", member), ("keeper", keeper)]
    seen_actions = {}
    forms_checked = 0
    buttons_checked = 0
    links = set()
    pages_visited = 0
    all_visited = set()

    for audience, client in audiences:
        client.set_cookie("satisar_csrf", CSRF)
        queue = list(paths)
        visited = set()
        while queue and len(visited) < 140:
            path = queue.pop(0)
            if path in visited:
                continue
            visited.add(path)
            all_visited.add(path)
            pages_visited += 1
            try:
                response = client.get(path)
            except Exception as error:  # noqa: BLE001
                failures.append(f"{audience} GET {path} raised {type(error).__name__}: {error}")
                continue
            if response.status_code >= 500:
                failures.append(f"{audience} GET {path} -> {response.status_code}")
                continue
            scan = PageScan()
            scan.feed(response.get_data(as_text=True))
            for href in scan.links:
                cleaned = _clean(href)
                if cleaned and cleaned not in visited:
                    queue.append(cleaned)

            for form in scan.forms:
                forms_checked += 1
                action = form["action"]
                if not form["has_submit"]:
                    continue
                if not action:
                    if form["method"] == "post":
                        failures.append(
                            f"{audience} {path}:{form['line']} POST form with no action")
                    continue
                ok = action_exists(action, form["method"])
                seen_actions.setdefault(action, (path, form["method"]))
                if ok is not True:
                    failures.append(
                        f"{audience} {path}:{form['line']} form {form['method'].upper()} "
                        f"{action} is dead ({ok})")

            for button in scan.buttons:
                buttons_checked += 1
                hooks = [k for k in button["attrs"] if k.startswith("data-")]
                is_submit = button["type"] == "submit"
                for hook in hooks:
                    if hook in DECORATIVE:
                        continue
                    if hook_is_wired(hook, scan.scripts):
                        continue
                    styled = (f"[{hook}=" in CSS or f"[{hook}]" in CSS
                              or f"[{hook} " in CSS)
                    if is_submit:
                        # The form still submits; the attribute is just unused.
                        warnings.append(
                            f"{audience} {path}:{button['line']} {hook} on a submit "
                            f"button is never read")
                        continue
                    if styled:
                        warnings.append(
                            f"{audience} {path}:{button['line']} {hook} is styled only "
                            f"(no script on the page touches it)")
                        continue
                    failures.append(
                        f"{audience} {path}:{button['line']} <{button['tag']}> "
                        f"'{button['text'][:40]}' has {hook}, which no script and no "
                        f"style ever uses")

            for tag, key, value in scan.inline_handlers:
                failures.append(f"{audience} {path} inline {key}= on <{tag}> — CSP blocks it")

            links |= scan.links

    # ---------------------------------------------------------------- links
    link_failures = []
    for href in sorted(links):
        cleaned = _clean(href)
        if not cleaned:
            continue
        try:
            status = member.get(cleaned).status_code
        except Exception as error:  # noqa: BLE001
            link_failures.append(f"{href} raised {type(error).__name__}: {error}")
            continue
        if status >= 500:
            link_failures.append(f"{href} -> {status}")
        elif status == 404:
            link_failures.append(f"{href} -> 404")

    failures += link_failures
    failures += functional_checks(member, app_module.app.test_client())

    # Coverage guard: the pages that hid the last round of dead controls must
    # actually be rendered, or a future dead button would pass unnoticed.
    detail = [p for p in all_visited
              if re.match(r"^/stories/[^/]+$", p)
              and not p.startswith(("/stories/archive", "/stories/rajatarangini"))]
    if not detail:
        failures.append(
            "no community story detail page was crawled — the audit's own "
            "published story never reached the crawl")
    else:
        print(f"\nstory detail pages crawled: {len(detail)} (e.g. {sorted(detail)[0]})")

    print(f"\npages crawled:   {pages_visited}")
    print(f"\nforms checked:   {forms_checked}")
    print(f"buttons checked: {buttons_checked}")
    print(f"unique internal links: {len(links)}")
    print(f"distinct form actions: {len(seen_actions)}")
    if warnings:
        print(f"\n{len(warnings)} CSS-only notices:")
        for line in sorted(set(warnings)):
            print("  note  " + line)
    if failures:
        print(f"\n{len(failures)} FAILURES")
        for line in sorted(set(failures)):
            print("  FAIL  " + line)
        return 1
    print("\nAll controls are wired.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
