"""Send the weekly memory prompt to newsletter subscribers.

    python tools/run_prompt.py                 # send this week's prompt
    python tools/run_prompt.py --dry-run       # show who would receive what
    python tools/run_prompt.py --index 2       # send a specific prompt
    python tools/run_prompt.py --loop          # stay alive, fire every Monday 08:00 IST

The keeper can also press the button on /review. Nothing repeats on its own:
each run sends once, and the outbox keeps a copy of every message.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as satisar  # noqa: E402 - the path has to be set up first

PROMPT_WEEKDAY = 0      # Monday
PROMPT_HOUR_UTC = 2     # 02:00 UTC = 07:30 IST
PROMPT_MINUTE_UTC = 30


def main():
    parser = argparse.ArgumentParser(description="Satisar Archives weekly prompt")
    parser.add_argument("--dry-run", action="store_true", help="list recipients, send nothing")
    parser.add_argument("--index", type=int, default=None, help="which prompt to send")
    parser.add_argument("--loop", action="store_true", help="stay alive and send weekly")
    args = parser.parse_args()

    if args.loop:
        satisar.app.logger.info("Prompt scheduler started - Mondays at %02d:%02d UTC.",
                                PROMPT_HOUR_UTC, PROMPT_MINUTE_UTC)
        while True:
            now = satisar._utcnow()
            if now.weekday() == PROMPT_WEEKDAY and now.hour == PROMPT_HOUR_UTC and now.minute == PROMPT_MINUTE_UTC:
                try:
                    index, prompt, recipients, sent = satisar._send_prompt_emails(args.index)
                    satisar.app.logger.info("Weekly prompt %s: %s of %s sent", index, sent, len(recipients))
                except Exception:
                    satisar.app.logger.exception("Weekly prompt failed")
                time.sleep(90)
            else:
                time.sleep(30)

    index, prompt, recipients, sent = satisar._send_prompt_emails(args.index, dry_run=args.dry_run)
    if args.dry_run:
        print(f"Prompt {index + 1}: {prompt}")
        print(f"{len(recipients)} subscriber(s): {', '.join(recipients) if recipients else 'none yet'}")
        return
    print(f"Prompt {index + 1} sent to {sent} of {len(recipients)} subscriber(s).")
    print(f"Question: {prompt}")


if __name__ == "__main__":
    main()
