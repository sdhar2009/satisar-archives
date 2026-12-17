# Satisar Archives — Keeper's Guide

Everything on this page is for you alone. Members never see these addresses.

## Admin-only URLs

| URL | What it does |
| --- | --- |
| `/review` | The review desk: submissions, publish/archive/delete, moderation, member privacy overview, email outbox, digest control. Not linked from any navigation. |
| `/admin/login` | Where the keeper pastes the key. It is a POST form, so the key never appears in the URL, browser history, or access log. A random server-side session token is issued to that browser (12-hour default). |
| `/admin/logout` | Ends the admin session on this browser. |
| `/admin/digest/send` | Force-runs the daily email digest immediately (normally it fires at 9:00am IST). Redirects back to `/review?digest=N#digest`. |
| `/healthz` | Machine-readable health check (not admin-only): `200 {"status":"ok"}` when both databases answer, `503` otherwise. Point an uptime checker at it. |

### The keeper key

- Stored at **`data/admin_key.txt`** — created automatically at server startup. Read it with any text editor.
- Anyone holding this key can open the review desk from any browser, so treat the file like a password.
- `git add` will not pick it up: `data/` is gitignored.
- Lost it? Delete the file and restart the server — a fresh key is generated on the next request.
- The key is only ever sent over a POST to `/admin/login`. The browser keeps a random session token, never the key itself; `/review?key=…` no longer authenticates anything.

The gate covers both `/review*` and `/admin*`. Without the key, those addresses return a "keeper's key" page (HTTP 401) — there is no link to it anywhere on the public site.

## Publishing a submission (the private → public step)

The review desk keeps two things apart, and only you can join them:

1. **Private source material** — the contributor's name and email, the raw text they sent, your internal notes and any recording reference. It stays in `contributions.db` and is never published.
2. **Public entry** — the text readers see, the credit line, place and time period. Only these fields are copied to `/stories`.

So the workflow is: open the **Public entry** panel on a submission, copy the source into **Public text**, edit it there (keep uncertain words uncertain — see `PRIVACY.md`), decide the credit, tick *“the contributor agreed to be credited by name”* only if they did, save, then **Approve & publish**. Unticked, a story is published as *“From the archive desk”*.

Editing the public entry of a story that is already live updates `/stories` immediately. Archiving, un-approving or deleting withdraws it. That is the whole takedown procedure.

## Running the server

Local development: double-click **`run.bat`** (or run `app.py` with the bundled portable Python). The site answers at **http://127.0.0.1:5000**.

Production: `pip install -r requirements.txt`, set the environment (see `.env.example`), and start **`python serve.py`** (waitress). `PRODUCTION.md` has the full walkthrough, the systemd unit and the digest cron line. Never expose `app.py`'s development server to the internet.

## Email: sign-in codes and the 9am digest

Out of the box the archive runs in **desk mode**: no mail server is contacted. Digest emails are printed in the server log and journalled to the **Email outbox** on the review desk. **Sign-in codes are treated differently for safety:** they are stored only as a keyed hash and are never printed or displayed anywhere — not in logs, not on the desk, not in the outbox. Set SMTP to deliver them to members.

To deliver real email, set these environment variables before starting the server (any Gmail/Mailgun/SendGrid SMTP works; for Gmail use an App Password):

| Variable | Meaning |
| --- | --- |
| `SMTP_HOST` | e.g. `smtp.gmail.com` — **setting this switches email on** |
| `SMTP_PORT` | usually `587` (TLS) or `465` (SSL) |
| `SMTP_USER` | your SMTP login |
| `SMTP_PASSWORD` | your SMTP password / app password |
| `SMTP_FROM` | From address shown to members, e.g. `Satisar Archives <you@gmail.com>` |
| `SMTP_SECURE` | `tls` (default), `ssl`, or `none` |

Other environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `BASE_URL` | `http://127.0.0.1:5000` (local only) | Used inside emails, share links and Open Graph tags; set your public domain when you host the site. In production without it, links fall back to localhost and the server logs a warning. |
| `FLASK_DEBUG` | off | Do **not** set this in production. `FLASK_DEBUG=1` enables auto-reload and the Werkzeug debugger for local development only. |
| `APP_SECRET_KEY` | generated → `data/app_secret.txt` | Keyed secret used to hash sign-in codes. Set a fixed value to keep hashes valid across machines. |
| `SATISAR_DATA_DIR` | `data` | Where the databases, keeper key and generated secrets live. Point it at a persistent disk in production. |
| `START_DIGEST_SCHEDULER` | off | Set to `1` to run the 9am digest inside the web process. Only needed if you would rather not run `tools/run_digest.py` separately. |
| `SMTP_TIMEOUT_SECONDS` | `20` | How long to wait on the mail server before giving up. |
| `CONTRIBUTION_RATE_LIMIT` / `CONTRIBUTION_RATE_WINDOW_MIN` | `5` / `60` | Memories one visitor may submit per window. An identical resubmission inside 15 minutes is treated as the same memory. |
| `SUBSCRIBE_RATE_LIMIT` | `10` | Newsletter sign-ups per visitor per hour. |
| `MAX_CONTENT_LENGTH` | `33554432` | Largest request body accepted (32 MiB, above the 25 MB document limit); bigger ones get a friendly 413 page. |
| `ARCHIVE_DOC_WEBHOOK_URL` / `ARCHIVE_DOC_WEBHOOK_SECRET` | unset | Google Apps Script endpoint that receives an uploaded .pdf/.docx/.txt unchanged and stores it in the archive desk's Drive. Both are required for the optional document upload; without them the form returns a clear error instead of dropping the file. |
| `SQLITE_TIMEOUT_SECONDS` | `15` | How long a writer waits for the database lock before erroring. |
| `ARCHIVE_MAX_ROWS` | `300` | Hard ceiling on how many published stories one page will load. |
| `SIGNIN_MAX_ATTEMPTS` | `5` | Wrong guesses allowed for a single code before it locks. |
| `SIGNIN_REQUEST_LIMIT` / `SIGNIN_REQUEST_WINDOW_MIN` | `3` / `15` | Codes one email may request per window. |
| `SIGNIN_VERIFY_EMAIL_LIMIT` / `SIGNIN_VERIFY_IP_LIMIT` | `10` / `30` | Verify attempts allowed per email / per IP per window. |
| `SIGNIN_VERIFY_WINDOW_MIN` | `15` | Window (minutes) for the verify limits. |
| `ADMIN_SESSION_HOURS` | `12` | Admin session lifetime before re-entry of the key. |
| `TRUST_PROXY` | off | Set to `1` behind a trusted reverse proxy so `X-Forwarded-For` drives IP rate limiting. |
| `SEED_STARTERS` | unset | Starter/archive-desk sample content stays out of the database. Only set `SEED_STARTERS=1` deliberately (used by `tools/seed_community.py`); approved member contributions always publish regardless. |

## The daily digest

- Fires daily at **9:00am IST** (03:30 UTC).
- Each IST day is claimed once in the `digest_runs` table (an atomic `insert … on conflict do nothing`). A restart, a second worker or a stray cron entry therefore can never email members twice — whichever process wins the claim is the only one that sends.
- Run it as its own process: `python tools/run_digest.py` from cron, or `--loop` to keep it running. Alternatively set `START_DIGEST_SCHEDULER=1` to keep it in the web process. Pick one.
- The old `data/last_digest.txt` stamp is still read once so upgrading never re-sends, but new runs are recorded in the database. The file is no longer written.
- Sent only to members who have an email saved **and** have ticked "Email me a daily digest" on their profile.
- Each email lists birthdays and personal dates due within each member's chosen "remind me" window, plus anything within 14 days.
- Members can preview their own digest with the "Preview my email digest" button on their profile page.
- Force a run any time via `/admin/digest/send`, or watch the digest panel on `/review` (last run, sent-today flag, opted-in count, next check).

## Data locations (all gitignored)

| File | Contents |
| --- | --- |
| `data/community.db` | Profiles, personal dates, reactions, comments, views, shares, subscribers, follows, device bindings, sign-in codes, email outbox |
| `data/contributions.db` | Story contributions awaiting review |
| `data/admin_key.txt` | Keeper key (admin access) |
| `data/app_secret.txt` | Generated secret used to hash sign-in codes (never share it) |
| `data/last_digest.txt` | Legacy digest stamp, read once on upgrade and no longer written |

`tools/community_schema.sql` runs automatically on every start — new tables and indexes appear without manual migration. The digest's own run log lives in the `digest_runs` table inside `community.db`. `data/folktales.json` holds the seven archive folktales and is not touched by the database.

**Backups:** the two `.db` files are the only irreplaceable data. See `PRODUCTION.md → Backups` for a safe copy command that works while the site is running.

## Quick safety notes

- Member emails are only visible on the review desk to the keeper; public profiles show an email only when that member switched "email public" on.
- Sign-in codes expire after 10 minutes, work once, are stored only as a keyed hash, and are rate-limited per email and per IP (limit values are configurable — see the table above).
- A device binds to a profile only after a correct code; "Sign out on this device" unbinds it without touching the profile itself.
