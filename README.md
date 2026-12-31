<p align="center">
  <img src="static/img/search-thumb-square.png" alt="Satisar Archives emblem" width="140" height="140" />
</p>

<h1 align="center">Satisar Archives</h1>

<p align="center">
  A living archive of Kashmiri memory: folktales, songs, oral-history interviews, sacred places, a glossary and the traditional lunar calendar, kept for the next generation.
</p>

<p align="center">
  <a href="https://satisar-archives.onrender.com/"><strong>Visit the live archive →</strong></a>
</p>

---

## What the archive holds

Every number below was counted from the data files and routes in this repository.

| Collection or measure | Verified count |
| --- | --- |
| Folktales | 14 |
| Songs & chants | 13 (82 stanzas, 56 word notes) |
| Elder interviews | 5 |
| Archive stories | 15 (11 standalone, 4 redirect to folktales) |
| Rajatarangini chronicle chapters | 12 |
| Festivals & calendar observances | 17 |
| Sacred places | 15 (+ 15 dedicated `/places/<slug>` pages) |
| Glossary terms | 35 in 6 groups |
| Sitemap URLs | 102 |
| Public GET routes | 45 (non-static GET rules, private/auth/API excluded) |
| Automated checks | 2541 regression checks + 23 public-surface tests = 2564 |

Community stories, approved member memories, member profiles and family rooms add to these curated collections from the live database.

## Features and engineering highlights

- **Flask + Supabase** — Python and Flask served with Waitress, Supabase PostgreSQL for hosted data and Supabase Storage for photographs, SQLite for local development.
- **Structured data** — JSON-LD with `WebSite`, `Organization`, `Article`, `CreativeWork`, `MusicComposition` and `BreadcrumbList` nodes on every public page type.
- **Dynamic Open Graph cards** — a per-entry share image generated on the fly for folktales, songs, interviews, stories, archive entries and chronicles, with absolute `https://` URLs and a canonical URL on every page.
- **RSS feed and crawler map** — `/feed.xml` (RSS 2.0, also served at `/rss.xml`) lists the latest public stories and memories plus every public folktale, song, chronicle and observance; `/llms.txt` gives AI search crawlers a clean Markdown map of every collection and entry.
- **One-click citations** — a "Cite entry" control on every detail page copies `"<Title>." Satisar Archives. <url>` with inline feedback and a clipboard fallback.
- **Security headers** — `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `X-Frame-Options`, a Content-Security-Policy with `frame-ancestors`, Permissions-Policy and `noindex` on private and error routes.
- **Automated test suite** — a full regression script and isolated public-surface unit tests cover routes, SEO metadata, JSON-LD, feeds, sitemap, contributor flows and input handling.
- **Accessible by default** — semantic landmarks, skip link, focus-visible states, `<time datetime>` on visible dates, light and dark themes.

## Core public routes

- `/` — home
- `/stories` — folktales, Rajatarangini chronicles, archive stories and community stories
- `/songs` — Kashmiri songs, bhajans and chants with lyrics and meanings
- `/memories` — interviews with elders and approved Member Memories
- `/festivals` and `/calendar` — named observances, the Kashmiri tithi calendar and ICS feeds
- `/places` — directory of shrines, springs, temples and neighbourhoods
- `/places/<slug>` — dedicated page for each of the 15 Sacred Geography sites
- `/culture` and `/glossary` — customs, language and word meanings
- `/community` — community notes, members and public profiles
- `/contribute` and `/suggest` — share a memory or suggest a correction
- `/about`, `/impact`, `/tour`, `/devlog` — sources, public numbers, a site tour and the build log
- `/feed.xml`, `/rss.xml`, `/llms.txt`, `/sitemap.xml`, `/robots.txt` — machine-readable surfaces

## Run locally

1. Use Python 3.11 or newer and install the dependencies:

   ```sh
   python -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```

   On Windows, activate `.venv\Scripts\activate` and run `pip install -r requirements.txt`.

2. Copy `.env.example` to `.env`. The app runs with no settings at all: it uses local SQLite files under `data/`. Fill in only the values you need:

   | Variable | Purpose |
   | --- | --- |
   | `BASE_URL` | Canonical public URL of the site (for example `http://127.0.0.1:5000` locally) |
   | `SECRET_KEY` | Flask session signing secret |
   | `DATABASE_URL` | Supabase PostgreSQL connection string |
   | `SUPABASE_URL` | Supabase project URL for Storage images |
   | `SUPABASE_ANON_KEY` | Supabase anonymous key |
   | `SUPABASE_SERVICE_ROLE_KEY` | Supabase service key, server side only |
   | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | Optional outbound email |

3. Start the development app with `python app.py`, or use `run.sh` / `run.bat`.

4. Open http://127.0.0.1:5000.

## Tests

Run the suites from the repository root:

```sh
python test_regressions.py
python -m unittest tests.test_public_surfaces
python tests/test_controls.py
python tests/test_profile_otp.py
python tests/test_postgres_adapter.py
python tests/audit_buttons.py
```

On Windows, set `PYTHONUTF8=1` before running the suites.

## Regenerate the standalone build log

`docs/devlog-standalone.html` is generated from `data/devlog.json`:

```sh
python scripts/export_devlog.py
```

## Deploy notes

`PRODUCTION.md`, `PRIVACY.md` and the files under `deploy/` describe hosting, environment settings, backups and scheduled jobs. See [`docs/WORKFLOW.md`](docs/WORKFLOW.md) for the workflow, roles, states and operational settings brief.
