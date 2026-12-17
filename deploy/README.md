# Deploying Satisar Archives to a small Linux VPS

Everything in this folder is meant to be run **on the server**, by you. Nothing
here has been deployed, committed or pushed from the development machine.

Target: one small VPS (1 vCPU / 1–2 GB RAM is plenty) running Ubuntu 22.04/24.04
or Debian 12, with a public IPv4 address. Total cost is typically €4–6/month.

```
browser ──https──▶ Caddy :443 ──http──▶ Flask (waitress) on 127.0.0.1:5000
                                              │
                                              ▼
                          /var/lib/satisar  (community.db, contributions.db,
                                             admin_key.txt, app_secret.txt)
```

Caddy owns HTTPS and the public port; the Flask app only listens on loopback, so
it cannot be reached from the internet except through Caddy.

---

## 1. What you need to provide

| # | Item | Notes |
| --- | --- | --- |
| 1 | **A domain or subdomain**, e.g. `satisararchives.org` | You need access to its DNS settings. |
| 2 | **DNS A record** for that name pointing at the VPS IPv4 (and AAAA if the VPS has IPv6) | Caddy cannot issue a certificate until this resolves. |
| 3 | **VPS SSH access** as a user who can `sudo` | |
| 4 | **The VPS hostname/IP** and whether the project will live at `/srv/satisar` | The units assume `/srv/satisar`. |
| 5 | **Access to the Git repository** | Public repo: nothing needed. Private: a deploy key or token for `git clone` on the server. |
| 6 | **A Gmail App Password** for `satisararchives@gmail.com` | Google Account → Security → 2-Step Verification (must be on) → App passwords. This is *required* for sign-in and reminder email. Never the account password. |
| 7 | **The keeper key** | Generated automatically on the server at `/var/lib/satisar/admin_key.txt`. Read it over SSH to log in at `/review`; do not paste it into chat, email or a browser you do not control. |
| 8 | *(Optional)* Off-host backup destination | An S3-compatible bucket, or just periodically `scp` the backup directory somewhere safe. |

You do **not** need: a database server, a paid TLS certificate, a Vercel account,
or any Supabase credentials. Leave `SUPABASE_URL` unset — the app uses its own
SQLite databases.

---

## 2. What each file is for

| File | Goes to | Purpose |
| --- | --- | --- |
| `setup.sh` | run in place | Idempotent setup: user, directories, permissions, venv, units, Caddyfile. `DRY_RUN=1` previews. |
| `satisar.service` | `/etc/systemd/system/` | Runs the site (waitress, loopback only, restarts on failure, sandboxed). |
| `satisar-digest.service` | `/etc/systemd/system/` | One-shot daily digest run. |
| `satisar-digest.timer` | `/etc/systemd/system/` | Fires the digest at 03:30 UTC = 09:00 IST. |
| `satisar-backup.service` / `.timer` | `/etc/systemd/system/` | One-shot daily backup at 04:15 UTC. |
| `satisar-backup.sh` | run in place | Online SQLite backup with integrity check and retention. |
| `satisar.env.example` | `/etc/satisar/env` | Every setting and secret, root-owned `0600`. |
| `Caddyfile` | `/etc/caddy/Caddyfile` | HTTPS, certificate renewal, compression, proxy to the app. |
| `cron.d-satisar` | `/etc/cron.d/satisar` | Cron alternative if you prefer cron to systemd timers. |

---

## 3. Exact steps

### 3.1 Get the code onto the server

```bash
sudo apt update && sudo apt install -y python3 python3-venv git sqlite3 curl
sudo mkdir -p /srv/satisar
sudo git clone <your-repo-url> /srv/satisar          # public repo
# -> the code must end up at /srv/satisar
ls /srv/satisar/app.py
```

If the checkout lands somewhere else, either move it so the path is
`/srv/satisar`, or edit the paths in `satisar.service`,
`satisar-digest.service`, `satisar-backup.service` and `setup.sh`.

### 3.2 Install Caddy

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
  | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
  | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
sudo apt update && sudo apt install -y caddy
```

### 3.3 Run the setup script

```bash
cd /srv/satisar
sudo DRY_RUN=1 bash deploy/setup.sh   # preview: changes nothing
sudo bash deploy/setup.sh             # do it
```

(Run scripts through `bash` explicitly: a checkout made on Windows can lose the
executable bit, and this way that never matters.)

It creates the `satisar` service user, `/var/lib/satisar` (0700), the venv, the
five systemd units, and `/etc/satisar/env` from the template. It never
overwrites an existing `env` file.

### 3.4 Fill in the environment (the only place secrets live)

```bash
sudo nano /etc/satisar/env
```

Set at minimum — everything else has a working default:

```ini
BASE_URL=https://satisararchives.org          # your real https address
SATISAR_DATA_DIR=/var/lib/satisar
HOST=127.0.0.1
PORT=5000
TRUST_PROXY=1

SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=satisararchives@gmail.com
SMTP_PASSWORD=<the Google App Password>
SMTP_FROM="Satisar Archives <satisararchives@gmail.com>"
SMTP_SECURE=tls
```

```bash
sudo chown root:root /etc/satisar/env
sudo chmod 600 /etc/satisar/env
```

`BASE_URL` must be the `https://` address: the app uses it to decide that
cookies are `Secure` and that HSTS should be sent.

### 3.5 Point Caddy at your domain

```bash
sudo nano /etc/caddy/Caddyfile     # replace satisar.example.org (2 places)
sudo caddy validate --config /etc/caddy/Caddyfile
```

Confirm DNS resolves to this machine before reloading, or certificate issuance
fails:

```bash
dig +short satisararchives.org
```

### 3.6 Go live

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now satisar satisar-digest.timer satisar-backup.timer
sudo systemctl reload caddy

systemctl --no-pager --full status satisar | head -20
sudo journalctl -u satisar -n 30 --no-pager
```

`setup.sh` accepts `START=1` to do the `enable --now` step for you.

### 3.7 Verify (do all of these)

```bash
# 1. Health from the server (no TLS involved)
curl -s http://127.0.0.1:5000/healthz
#    expect: {"checks":{...,"community_db":"ok","contributions_db":"ok"}, "status":"ok"}

# 2. Health through HTTPS, i.e. the real path visitors take
curl -s https://satisararchives.org/healthz

# 3. Certificate + redirect
curl -sI https://satisararchives.org/ | head -5
curl -sI http://satisararchives.org/ | head -3        # expect a 308 to https

# 4. Security headers and Secure cookies
curl -sI https://satisararchives.org/ | grep -i "strict-transport\|content-security\|x-content-type\|x-frame"
curl -sI https://satisararchives.org/ | grep -i "set-cookie"   # expect "; Secure"

# 5. The app is NOT reachable directly (this should hang or be refused)
curl -s --max-time 3 http://<VPS-PUBLIC-IP>:5000/ || echo "correctly unreachable"

# 6. Backups work, then look at what was kept
sudo systemctl start satisar-backup.service
sudo journalctl -u satisar-backup.service -n 20 --no-pager
sudo ls -l /var/backups/satisar

# 7. Digest runs (safe to force once; the per-day claim prevents duplicates)
sudo systemctl start satisar-digest.service
sudo journalctl -u satisar-digest.service -n 20 --no-pager

# 8. Firewalls, if enabled
sudo ufw allow OpenSSH && sudo ufw allow 80 && sudo ufw allow 443 && sudo ufw enable
```

Then in a browser: open the site, switch to dark mode, browse the folktales,
filter them, open a story, open the calendar, create a profile, **request a
sign-in code and confirm the email arrives**, submit a test memory at
`/contribute`, and publish it from `/review` (keeper key:
`sudo cat /var/lib/satisar/admin_key.txt`).

### 3.8 Read the keeper key

```bash
sudo cat /var/lib/satisar/admin_key.txt     # then open https://<domain>/review
```

Keep it in your password manager. It is generated on first start and never
leaves the server except into your browser's POST login.

---

## 4. Day-two operations

```bash
# Update the site to the latest code
cd /srv/satisar && sudo git pull
sudo /srv/satisar/.venv/bin/pip install -r requirements.txt
sudo systemctl restart satisar

# Logs
sudo journalctl -u satisar -f
sudo journalctl -u caddy -f

# Backups
sudo systemctl list-timers --all | grep satisar
sudo systemctl start satisar-backup.service

# Restore (stop the site first)
sudo systemctl stop satisar
sudo cp /var/backups/satisar/community-<stamp>.db /var/lib/satisar/community.db
sudo chown satisar:satisar /var/lib/satisar/community.db
sudo systemctl start satisar
curl -s http://127.0.0.1:5000/healthz

# Change a setting
sudo nano /etc/satisar/env && sudo systemctl restart satisar

# Rotate the SMTP app password
#   revoke it in your Google account, create a new one, update /etc/satisar/env,
#   restart the service.
```

**Put a copy of `/var/backups/satisar` somewhere off this machine.** A backup
that only lives on the VPS is not a backup.

---

## 5. Troubleshooting

| Symptom | Check |
| --- | --- |
| `satisar.service` won't start | `sudo journalctl -u satisar -n 50 --no-pager`. Usually `/etc/satisar/env` is missing, unreadable, or `HOST`/`PORT` are wrong. |
| Site times out, app is fine locally | `curl -s http://127.0.0.1:5000/healthz` on the server. If that works, it is Caddy or the firewall. |
| Caddy certificate error | Does the domain resolve to this VPS? `dig +short your.domain`. Ports 80 and 443 must be open. |
| `502` from Caddy | The app is not listening on the port in `/etc/satisar/env` (`PORT`). |
| "Your session expired…" on every form | Cookies are not surviving. `BASE_URL` must match the exact scheme+host you are browsing (`https://…`), and you must not be behind a second proxy. |
| Sign-in email never arrives | `SMTP_*` in `/etc/satisar/env`; check `sudo journalctl -u satisar | grep satisar-mail`. Gmail needs an App Password, not the account password. |
| Digest skipped a day | `sudo journalctl -u satisar-digest`. The job is claimed once per IST day; `Persistent=true` catches up after downtime. |
| Permission errors on the databases | `/var/lib/satisar` must be `0700` and owned by `satisar`. |
| Out of disk | Backups are pruned to `BACKUP_KEEP` (14) per database. |

---

## 6. Verification status of this bundle

Checked locally on the development machine:

* `bash -n` clean on `setup.sh` and `satisar-backup.sh`; both are also invoked
  through `bash` everywhere (units, cron, runbook) so a missing executable bit
  cannot break a deploy.
* `setup.sh` run with `DRY_RUN=1`: produced the full plan, changed nothing.
* `satisar-backup.sh` run against the real databases: copied both with
  `integrity_check = ok`, pruned to `BACKUP_KEEP`, produced openable backups with
  the real schema, and left the live databases untouched.
* All five systemd units parse cleanly (sections, key=value lines, no tabs), the
  timers are pinned to UTC with `Persistent=true`, and `StateDirectory=satisar`.
* `Caddyfile` braces balance and it proxies to `127.0.0.1:5000`.
* No secret value is present anywhere in `deploy/`.
* App behaviour behind the proxy was tested with the template's values
  (`BASE_URL=https://…`, `TRUST_PROXY=1`): Secure cookies, HSTS, strict CSP,
  first-hop `X-Forwarded-For` used for rate limiting, spoofed headers ignored
  when `TRUST_PROXY` is unset, and `/healthz` reporting the public base URL.
  13/13 checks passed.

**Not verifiable from here** (do these on the server, they are step 3.7 above):
`systemd-analyze verify` on the units, `caddy validate`, real certificate
issuance, `ufw`, and everything that needs the domain — DNS, TLS and actual
email delivery.
