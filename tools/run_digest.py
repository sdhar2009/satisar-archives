"""Run the Satisar Archives daily digest as its own process.

    python tools/run_digest.py            # run once and exit - ideal for cron
    python tools/run_digest.py --loop     # stay alive, fire daily at 09:00 IST
    python tools/run_digest.py --force    # one-off: send even with nothing due

Run this alongside the web process (not instead of it). Each IST day is claimed
in the SQLite database, so starting it twice - or next to an in-process
scheduler - can never email a member twice.
"""

import argparse
import sys
from pathlib import Path

# Make `import app` work no matter which directory the script is run from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as satisar  # noqa: E402 - the path has to be set up first


def main():
    parser = argparse.ArgumentParser(description="Satisar Archives daily digest runner")
    parser.add_argument("--loop", action="store_true",
                        help="stay running and fire once a day at 09:00 IST")
    parser.add_argument("--force", action="store_true",
                        help="send now even if no member has anything due")
    args = parser.parse_args()

    if args.loop:
        satisar.app.logger.info(
            "Digest scheduler started - it fires at %02d:%02d UTC (09:00 IST).",
            satisar.DIGEST_HOUR_UTC, satisar.DIGEST_MINUTE_UTC,
        )
        satisar._digest_scheduler()  # runs until the process is stopped
        return

    ist_day = satisar._ist_now().date().isoformat()
    if args.force:
        sent, skipped = satisar.send_digests(force=True)
        print(f"Digest (forced) for {ist_day}: {sent} sent, {skipped} skipped")
        return

    if satisar._run_daily_digest(ist_day):
        print(f"Digest for {ist_day} finished.")
    else:
        print(f"Digest for {ist_day} was already handled - nothing to do.")


if __name__ == "__main__":
    main()
