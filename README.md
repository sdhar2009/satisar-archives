# Satisar Archives

Satisar Archives is a community archive of Kashmiri stories, songs, interviews, places, and calendar traditions. It preserves family memories, oral-history interviews, folktales, Rajatarangini chronicles, devotional songs, and a Kashmiri tithi calendar, with consent and keeper review behind every public contribution.

Live site: https://satisar-archives.onrender.com

## What it preserves

- Kashmiri folktales, recorded archive stories, and Rajatarangini chronicle tales
- Devotional songs and folk songs with translations and print layouts
- Interviews and first-hand memories, including Member Memories with optional photos
- A Kashmiri tithi calendar, observances, and ICS subscription feeds
- Places, culture notes, glossary, community notes, and family rooms
- A public build log at `/devlog` that records engineering problems and fixes

## Stack

The site uses Python and Flask, served with Waitress. Supabase PostgreSQL provides hosted data and Supabase Storage holds photographs. SQLite supports local development. Render hosts the live site and deploys from GitLab.

## Core routes

- `/` home
- `/stories` folktales, interviews, Rajatarangini, and recorded archive stories
- `/memories` Member Memories (approved reader submissions, with full detail pages)
- `/songs` Kashmiri songs archive
- `/calendar` tithi calendar, observances, and festival pages
- `/community` community feed, people, and member profiles
- `/contribute` share a story, memory, or photo
- `/devlog` engineering build log
- `/review` keeper review desk (private)

## Run locally

1. Use Python 3.11 or newer and install the dependencies:

   ```sh
   python -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   On Windows, activate `.venv\Scripts\activate` and run `pip install -r requirements.txt`.
2. Copy `.env.example` to `.env` and fill in only the services you plan to use.
3. Start the development app with `python app.py` or use `run.sh` / `run.bat`.
4. Open http://127.0.0.1:5000.

## Regenerate the standalone build log

`docs/devlog-standalone.html` is generated from `data/devlog.json`:

```sh
python scripts/export_devlog.py
```

## Test suites

Run all five suites from the repository root:

```sh
python test_regressions.py
python tests/test_controls.py
python tests/test_profile_otp.py
python tests/test_postgres_adapter.py
python tests/audit_buttons.py
```

On Windows, set `PYTHONUTF8=1` before running the suites.
