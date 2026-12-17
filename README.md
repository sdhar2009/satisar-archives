# Satisar Archives

Satisar Archives is a community archive of Kashmiri stories, songs, interviews, and calendar traditions.

Live site: https://satisar-archives.onrender.com

## What’s here

- Kashmiri folktales and recorded archive stories
- Devotional songs with translations
- Interviews and memories shared by elders
- A Kashmiri tithi calendar
- Community contributions for stories and memories

## Stack

The site uses Python and Flask, served with Waitress. Supabase/PostgreSQL provides hosted data services; SQLite supports local development. The live site is hosted on Render.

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

## Tests

Run the regression and focused test scripts from this directory:

```sh
python test_regressions.py
python tests/test_controls.py
python tests/test_profile_otp.py
python tests/test_postgres_adapter.py
python tests/audit_buttons.py
```
