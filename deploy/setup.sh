#!/usr/bin/env bash
#
# Satisar Archives — one-time setup for a small Linux VPS.
#
# Preview what it will do (safe, changes nothing):
#     sudo DRY_RUN=1 bash deploy/setup.sh
#
# Then run it for real:
#     sudo bash deploy/setup.sh
#
# It creates the service user, the persistent data/backup directories and their
# permissions, the virtualenv, and installs the systemd units. It is idempotent
# and it will NEVER overwrite /etc/satisar/env once that file exists, because
# that is where your secrets live.
#
# It deliberately does not start the site. When everything is configured, you
# decide when it goes live:
#     sudo systemctl enable --now satisar satisar-digest.timer satisar-backup.timer
# (or re-run this script with START=1 to do it in one go).
#
set -euo pipefail

APP_DIR="${APP_DIR:-/srv/satisar}"
DATA_DIR="${DATA_DIR:-/var/lib/satisar}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/satisar}"
ETC_DIR="${ETC_DIR:-/etc/satisar}"
SERVICE_USER="${SERVICE_USER:-satisar}"
SERVICE_GROUP="${SERVICE_GROUP:-$SERVICE_USER}"
DRY_RUN="${DRY_RUN:-}"
START="${START:-}"

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_APP="$(cd "$HERE/.." && pwd)"          # .../python-app
VENV="$SRC_APP/.venv"
UNITS=(satisar.service satisar-digest.service satisar-digest.timer
       satisar-backup.service satisar-backup.timer)

say() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
die() { printf '\nerror: %s\n' "$*" >&2; exit 1; }

run() {
  if [ -n "$DRY_RUN" ]; then
    printf '   [dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

# --- Preconditions -----------------------------------------------------------
say "Satisar Archives setup  (APP_DIR=$SRC_APP)"

if [ -z "$DRY_RUN" ]; then
  [ "$(id -u)" -eq 0 ] || die "run this with sudo (or set DRY_RUN=1 to preview)"
fi

[ -f "$SRC_APP/app.py" ] && [ -f "$SRC_APP/serve.py" ] \
  || die "app.py/serve.py not found in $SRC_APP - run this from the repository checkout"

if [ -z "$DRY_RUN" ] && ! command -v systemctl >/dev/null 2>&1; then
  die "systemd not found. On a non-systemd host use deploy/cron.d-satisar instead."
fi

if [ "$SRC_APP" != "$APP_DIR/python-app" ]; then
  say "Note: the code lives in $SRC_APP"
  note "The systemd units expect it at $APP_DIR/python-app."
  note "Either move/clone the repository there, or edit the paths in the unit files:"
  note "    sudo git clone <your-repo-url> $APP_DIR   &&  sudo mv $APP_DIR/<repo>/python-app $APP_DIR/python-app"
fi

# --- Service user -----------------------------------------------------------
say "Service user"
if id "$SERVICE_USER" >/dev/null 2>&1; then
  note "user $SERVICE_USER already exists"
else
  run useradd --system --create-home --home-dir "$APP_DIR" \
      --shell /usr/sbin/nologin "$SERVICE_USER"
  note "created system user $SERVICE_USER (no login shell)"
fi

# --- Directories and permissions --------------------------------------------
say "Directories and permissions"
run install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 0700 "$DATA_DIR"
note "$DATA_DIR  0700  satisar  - databases, keeper key, generated secrets"
run install -d -o "$SERVICE_USER" -g "$SERVICE_GROUP" -m 0700 "$BACKUP_DIR"
note "$BACKUP_DIR  0700  satisar  - database copies"
run install -d -o root -g root -m 0755 "$ETC_DIR"
note "$ETC_DIR  0755  root  - configuration, not the data"
run chmod 755 "$HERE/satisar-backup.sh"

# --- Environment file (secrets; never overwritten) ---------------------------
say "Environment file"
if [ -f "$ETC_DIR/env" ]; then
  note "$ETC_DIR/env already exists - left untouched"
  run chmod 600 "$ETC_DIR/env"
  ENV_IS_PLACEHOLDER=0
else
  run install -o root -g root -m 0600 "$HERE/satisar.env.example" "$ETC_DIR/env"
  note "created $ETC_DIR/env from the template (0600, root)"
  ENV_IS_PLACEHOLDER=1
fi

# --- Virtualenv and dependencies --------------------------------------------
say "Python virtualenv"
if [ -x "$VENV/bin/python" ]; then
  note "virtualenv already present at $VENV"
else
  run python3 -m venv "$VENV"
  note "created $VENV"
fi
run "$VENV/bin/pip" install --quiet --upgrade pip
run "$VENV/bin/pip" install --quiet -r "$SRC_APP/requirements.txt"
run chown -R "$SERVICE_USER:$SERVICE_GROUP" "$SRC_APP"
note "installed pinned dependencies from requirements.txt"

# --- systemd units ----------------------------------------------------------
say "systemd units"
for unit in "${UNITS[@]}"; do
  [ -f "$HERE/$unit" ] || die "missing unit file: $HERE/$unit"
  run install -o root -g root -m 0644 "$HERE/$unit" "/etc/systemd/system/$unit"
  note "/etc/systemd/system/$unit"
done
run systemctl daemon-reload

# --- Caddy ------------------------------------------------------------------
say "Caddy (reverse proxy + HTTPS)"
if [ -f /etc/caddy/Caddyfile ] && ! grep -q "Satisar Archives — Caddy" /etc/caddy/Caddyfile 2>/dev/null; then
  run install -o root -g root -m 0644 "$HERE/Caddyfile" /etc/caddy/Caddyfile.satisar
  note "/etc/caddy/Caddyfile already existed; ours is at /etc/caddy/Caddyfile.satisar"
  note "merge it by hand, then: sudo caddy validate --config /etc/caddy/Caddyfile"
else
  run install -d -o root -g root -m 0755 /etc/caddy
  run install -o root -g root -m 0644 "$HERE/Caddyfile" /etc/caddy/Caddyfile
  note "installed /etc/caddy/Caddyfile (replace the domain, see the file header)"
  if [ -z "$DRY_RUN" ] && command -v caddy >/dev/null 2>&1; then
    run caddy validate --config /etc/caddy/Caddyfile
  elif [ -z "$DRY_RUN" ]; then
    note "caddy binary not found yet - install it, then run: sudo caddy validate --config /etc/caddy/Caddyfile"
  fi
fi

# --- Go live ----------------------------------------------------------------
say "Go live"
if [ -n "$START" ]; then
  if [ "$ENV_IS_PLACEHOLDER" = "1" ] || grep -q "satisar.example.org" "$ETC_DIR/env" 2>/dev/null; then
    die "refusing to start: set a real BASE_URL (and SMTP settings) in $ETC_DIR/env first"
  fi
  run systemctl enable --now satisar satisar-digest.timer satisar-backup.timer
  run systemctl --no-pager --full status satisar | head -n 12
else
  note "Nothing was started. When $ETC_DIR/env is filled in and DNS points here:"
  note "    sudo systemctl enable --now satisar satisar-digest.timer satisar-backup.timer"
  note "    curl -s https://your-domain.example/healthz"
fi

say "Checklist before going live"
note "1. Edit $ETC_DIR/env: real BASE_URL, SMTP_USER and SMTP_PASSWORD."
note "2. Replace satisar.example.org in /etc/caddy/Caddyfile with your domain."
note "3. Point the domain's DNS A/AAAA record at this VPS."
note "4. Install Caddy if it is missing (https://caddyserver.com/docs/install)."
note "5. Reload Caddy: sudo systemctl reload caddy"
note "6. Open the site and confirm /healthz returns {\"status\":\"ok\"}."
