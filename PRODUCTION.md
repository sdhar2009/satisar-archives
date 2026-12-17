# Satisar Archives — production notes

This is the short, practical guide to running the Flask app (``) as
the real public website. It assumes you want something small, reliable and
understandable — not an enterprise platform.

---

## 1. The architecture in one picture

```
        visitor's browser
               │  HTTPS
               ▼
      ┌──────────────────┐
      │ reverse proxy    │   TLS certificate, adds X-Forwarded-For
      │ (host / Caddy)   │
      └────────┬─────────┘
               │ http, loopback
               ▼
      ┌──────────────────────────────┐        ┌─────────────────────────┐
      │ Flask app (one process)      │        │ digest runner (cron or  │
      │ waitress, 4 threads          │◄──────►│ a second small process) │
      │ `python serve.py`            │        │ `tools/run_digest.py`   │
      └──────────────┬───────────────┘        └─────────────────────────┘
                     │
                     ▼
      ┌──────────────────────────────┐
      │ persistent disk (volume)     │
      │ community.db  contributions.db│
      │ admin_key.txt app_secret.txt │
      └──────────────────────────────┘
```

Everything else is the code tree itself: templates, static assets, JSON content.

### Current Render service: use Supabase for durable data

The Python service currently runs on Render's Free plan, which cannot keep local
database files across restarts or deploys. For that service, set `DATABASE_URL`
to the Supabase Session Pooler connection string. The app stores its account,
community, moderation, and session tables in the private `appdata` schema. The
`DATABASE_URL`, `APP_SECRET_KEY`, and `ADMIN_KEY` values belong in Render's
private Environment settings; the app refuses to start on Render if any are
missing. The new schema starts empty, so existing test profiles will need to be
created again.

The `appdata` schema has no access for the public Supabase API roles. The Flask
server connects using the private database connection string. Never place that
string or its password in browser code or commit it to Git.

**Why one process and SQLite is the right size here.** The archive is a
read-mostly site with a handful of writers per day. One Flask process with a few
threads serves that comfortably, SQLite in WAL mode gives concurrent readers and
a single writer with no server to run or pay for, and there is exactly one file
to back up. A client/server database would add a service, a network hop, a
migration and a bill without changing what any visitor sees.

## 2. Why Vercel is the wrong home for this app

Vercel is a serverless platform: each request may run in a fresh, short-lived
instance with a read-only, ephemeral filesystem. That breaks three things this
app depends on.

1. **SQLite needs a real disk that survives.** On serverless the database file is
   gone at the next deploy, and two concurrent instances would each have their
   own copy and silently diverge.
2. **The digest is a scheduled job with state.** It must fire once per day and
   record that it did; serverless invocations have no shared, durable place to
   do that.
3. **Long-lived sessions.** Admin sessions, device bindings and sign-in state all
   live in the database. Losing the file logs everyone out and can lose
   submissions.

A gravity-index search for persistent single-process Flask hosting returned no
suitable serverless candidate for exactly these reasons. Vercel remains a good
home for the *static* Next.js site — which is why the Next.js app should be kept
as-is, not deleted.

**Recommended hosting:** any always-on Linux host with a persistent volume and
cron — a small VPS (e.g. Hetzner, DigitalOcean, Scaleway), or a container host
that supports volumes plus a scheduled command (e.g. Fly.io with a volume, or
Railway/Render with a disk and a cron job). Requirements are only:

* one always-on process (`python serve.py`)
* HTTPS in front of it (the platform's proxy, or Caddy/nginx — Caddy gets a
  free certificate automatically)
* a persistent disk mounted at `SATISAR_DATA_DIR`
* a daily cron entry for the digest
* environment variables from `.env.example`

## 3. First deploy, step by step

> **There is a ready-made bundle for this.**
> [`deploy/`](deploy/README.md) holds a tested `setup.sh`, the systemd units,
> a Caddy reverse-proxy config, the environment template, a backup script and a
> cron alternative — with the exact commands. Use it rather than typing the
> commands below by hand; the notes here explain *why* the pieces look the way
> they do.

```bash
# 1. On the host: Python 3.11+ and the app code
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt

# 2. A persistent place for the data (adjust the path to your host)
sudo mkdir -p /var/lib/satisar && sudo chown "$USER" /var/lib/satisar

# 3. Environment
export SATISAR_DATA_DIR=/var/lib/satisar
export BASE_URL=https://your-domain.example
export HOST=0.0.0.0
export PORT=5000
export TRUST_PROXY=1          # only when a trusted proxy sets X-Forwarded-For
export SMTP_HOST=smtp.gmail.com
export SMTP_PORT=587
export SMTP_USER=satisararchives@gmail.com
export SMTP_FROM='Satisar Archives <satisararchives@gmail.com>'
export SMTP_PASSWORD='...'    # Gmail App Password (see §5)

# 4. Smoke test before putting it behind the proxy
python serve.py

# 5. In another shell
curl -s http://127.0.0.1:5000/healthz
```

Then point the reverse proxy at `127.0.0.1:5000`, confirm the site over HTTPS,
and check `/review` still asks for the keeper key.

### systemd

The unit is [`deploy/satisar.service`](deploy/satisar.service): it runs
`serve.py` under waitress as the `satisar` user, reads `/etc/satisar/env`,
restarts on failure, binds loopback only, and carries a standard sandbox
(`NoNewPrivileges`, `PrivateTmp`, `ProtectSystem=full`, `StateDirectory=satisar`
with `StateDirectoryMode=0700`). Secrets stay in `/etc/satisar/env`, owned by
`root` and mode `0600` — systemd reads it as root before dropping privileges.

### The digest — pick exactly one

**A. systemd timer** (what the bundle installs): the pair
`deploy/satisar-digest.service` + `deploy/satisar-digest.timer`, firing at
03:30 UTC = 09:00 IST with `Persistent=true` to catch up after downtime.

```cron
# B. cron instead, if you prefer it to systemd timers
30 3 * * *  satisar  cd /srv/satisar && .venv/bin/python tools/run_digest.py
```

```bash
# C. or, on a host where a second process is awkward: START_DIGEST_SCHEDULER=1
#    in the web process.
```

Never enable more than one option — although the per-day claim in SQLite means
an accidental duplicate is harmless either way.

## 4. Backups (the whole of it)

The only irreplaceable files are the two databases and `admin_key.txt`.

Use the tested script — it snapshots both databases with SQLite's own backup
API (consistent even while the site is serving), verifies each copy with
`integrity_check`, prunes old copies and exits non-zero on failure:

```bash
# snapshot both databases now; honours SATISAR_DATA_DIR, BACKUP_DIR, BACKUP_KEEP
bash deploy/satisar-backup.sh
```

The bundle's `deploy/satisar-backup.service` + `deploy/satisar-backup.timer`
run that script daily at 04:15 UTC.

The equivalent one-liner, if you prefer:

```bash
sqlite3 "$SATISAR_DATA_DIR/community.db" ".backup '/backup/community-$(date +%F).db'"
```

Either way, copy the result somewhere off the host (object storage, a second
machine, or a versioned bucket). Test a restore once: copy the file back into
`SATISAR_DATA_DIR`, restart, and confirm `/healthz` says `"status":"ok"`.

Also copy the code tree (`git clone`) and record your environment variables in a
password manager. Restoring the site is then: code + two databases + env vars.

## 5. Email

* Provider: **Gmail SMTP using an App Password**, or a transactional provider
  (Resend, Postmark, SendGrid) over SMTP — the app speaks plain SMTP, so either
  works without a code change.
* Identity: `satisararchives@gmail.com` is the public sender
  (`SMTP_FROM='Satisar Archives <satisararchives@gmail.com>'`).
* Keep the Yahoo address as the private keeper/admin identity — it is not wired
  into any code path and never appears in a sent message.
* Gmail limits are roughly 500 messages/day on a normal account, which is far
  above this archive's scale. If you ever outgrow it, switch SMTP host only.
* **Sign-in does not work without SMTP.** Codes are stored only as a keyed hash
  and are never printed, logged or shown on the review desk — by design. So set
  the SMTP variables before telling anyone to sign in.
* No mail server configured? The site still works, and outgoing reminders are
  journalled to the review desk outbox instead of being sent.

## 6. Environment variables

See `.env.example` for the annotated list. The ones that matter on day one:
`BASE_URL`, `SATISAR_DATA_DIR`, `HOST`, `PORT`, `TRUST_PROXY`, and the `SMTP_*`
group. Everything else has a sensible default.

## 7. Health, logs and monitoring

* `GET /healthz` → `200 {"status":"ok",...}` when the process is up and both
  databases answer; `503 {"status":"degraded"}` otherwise. Point any uptime
  checker (or the platform's health check) at it.
* All logs go to stdout: request lines from waitress plus the app's own INFO
  messages. Email addresses appear only masked (`se***@example.com`), and
  sign-in codes never appear at all.
* Restart safety: every connection opens and closes per request, so a restart
  loses nothing; SQLite replays its WAL on open.

## 8. Things that are deliberately not built yet

* No pagination UI — the archive is small, and queries are capped
  (`ARCHIVE_MAX_ROWS`, 300) so nothing can run away.
* No object storage for audio. Interview recordings stay offline; see
  `PRIVACY.md` for the workflow and what to do when you do store them.
* No multi-worker process manager. If you ever need one, keep
  `WEB_CONCURRENCY` threads in a single process, or move the databases to a
  client/server database first — multiple *processes* on one SQLite file are
  fine for reads but serialise writes.
