import math

def _load_multiyear_calendar():
    import json, os
    fpath = os.path.join(app.root_path, "calendar_multiyear.json")
    if os.path.exists(fpath):
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return []

import calendar_tithi
import observances
import panchang
"""Satisar Archives — a Flask port of the Next.js site, with a living community layer.

Run:
    pip install flask
    python app.py            # http://127.0.0.1:5000

Two storage modes:
- Set DATABASE_URL to use the private appdata schema in Supabase Postgres.
- Otherwise everything lives in local SQLite under data/:
    contributions.db  — story submissions + review workflow
    community.db      — published community stories, reactions, comments,
                        views, shares, subscribers (see tools/seed_community.py)
"""

import base64
import gzip
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from flask import (Flask, abort, g, has_request_context, jsonify, make_response,
                   redirect, render_template, request, url_for)
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash
from rajatarangini_stories import STORIES as RAJATARANGINI_STORIES
from interview_memories import MEMORIES as INTERVIEW_MEMORIES
from seed_data import satisar_stories as TRINITY_STORY_SEED
from seed_data import satisar_places as TRINITY_PLACE_SEED
from seed_data import satisar_calendar as TRINITY_CALENDAR_SEED

BASE_DIR = Path(__file__).resolve().parent

# Tracked content (the folktale and calendar JSON) always ships with the code.
CONTENT_DIR = BASE_DIR / "data"

# Runtime state — the SQLite databases, the keeper key and generated secrets —
# lives in DATA_DIR. Point SATISAR_DATA_DIR at a mounted disk or volume in
# production so the databases survive restarts and redeploys; by default (and
# locally) it stays next to the code in data.
DATA_DIR = Path(
    (os.environ.get("SATISAR_DATA_DIR") or "").strip() or CONTENT_DIR
).expanduser()


def _ensure_data_dir():
    """Create the runtime data directory if it is missing (never fatal)."""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass


_ensure_data_dir()


def load_json(name):
    with open(CONTENT_DIR / name, encoding="utf-8") as fh:
        return json.load(fh)


FOLKTALES = sorted(
    load_json("folktales.json"),
    key=lambda tale: int(tale.get("sortOrder") or 0),
)
DEVLOG_ENTRIES = load_json("devlog.json")
SONGS = sorted(load_json("songs.json"), key=lambda song: song.get("sortOrder", 0))
RECORDED_ARCHIVE_STORIES = [
    {
        **story,
        "full_slug": next(
            (tale["slug"] for tale in FOLKTALES if tale["title"] == story["title"]),
            None,
        ),
    }
    for story in load_json("recorded_archive_stories.json")
]
CALENDAR_2026 = load_json("calendar2026.json")
ARCHIVE_FOLKTALE_REDIRECTS = {
    story["id"]: story["full_slug"]
    for story in RECORDED_ARCHIVE_STORIES
    if story.get("full_slug")
}
LIVENESS_PATH = "/livez"
HEALTH_PING_PATH = "/health"
COOKIELESS_PATHS = ("/robots.txt", "/sitemap.xml", "/feed.xml", "/rss.xml", "/llms.txt",
                    "/.well-known/security.txt", "/api/health/panchang",
                    LIVENESS_PATH, HEALTH_PING_PATH)


def _is_cookieless_path(path):
    """Machine surfaces and the static place detail pages set no cookies."""
    return path in COOKIELESS_PATHS or str(path or "").startswith("/places/")


def _archive_story_href(story_id):
    folktale_slug = ARCHIVE_FOLKTALE_REDIRECTS.get(story_id)
    if folktale_slug:
        return f"/folktales/{folktale_slug}"
    return f"/stories/archive/{story_id}"

TALE_SYMBOLS = ["◉", "⌁", "✺"]
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
LUNAR_MONTHS = [
    "Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
    "Ashwin", "Ashwina", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna",
]
PROMPTS = [
    "Which sound or smell brings one place from your childhood back to you?",
    "What was a small ritual your family repeated without ever writing it down?",
    "Who taught you a song, word, recipe, or way of doing something?",
    "What did a festival day feel like before the guests arrived?",
    "Is there a path, spring, room, or courtyard you can still picture clearly?",
    "What is a story your family tells differently each time?",
]
CONTRIBUTION_CATEGORIES = [
    "Family & home",
    "Traditions",
    "Food & festivals",
    "Language",
    "Places",
    "Change & migration",
    "History & heritage",
    "Song / Bhajan",
    "Other",
]
CONTRIBUTION_TYPES = [
    ("memory", "Memory"),
    ("recipe", "Recipe"),
    ("story", "Story"),
    ("song", "Song / Bhajan"),
]
# Public filters on /memories. Every existing category belongs to one group, so
# older approved entries keep appearing under a sensible pill.
MEMORY_FILTERS = [
    ("all", "All", None),
    ("memories", "Memories", ("Family & home", "Language", "Change & migration",
                               "History & heritage", "Other")),
    ("places", "Temples & Places", ("Places",)),
    ("rituals", "Rituals & Pujas", ("Traditions",)),
    ("recipes", "Recipes", ("Food & festivals",)),
    ("songs", "Songs", ("Song / Bhajan",)),
]
CONTRIBUTION_TYPE_LABELS = dict(CONTRIBUTION_TYPES)
CONTRIBUTION_TEXT_MIN = 30
CONTRIBUTION_TEXT_MAX = 50_000
HOME_PATHS = [
    {"symbol": "✺", "label": "Story archive", "text": "Read complete folktales, sacred traditions, and place histories.", "href": "/stories#folktales", "action": "Browse stories"},
    {"symbol": "⌂", "label": "Places", "text": "Explore temples, springs, and landscapes connected to memory.", "href": "/places", "action": "Explore places"},
]
# A place entry may name an archive piece that belongs beside it. Only the
# places whose own account points at a published song or tale carry a row.
PLACE_ARCHIVE_LINKS = {
    "hari-parbat": [
        {"kind": "Folktale", "label": "Sharika and the stone at Hari Parbat", "href": "/folktales/sharika-hari-parbat"},
        {"kind": "Song", "label": "Maej Sharikay Kar Daya", "href": "/songs/maej-sharikay-kar-daya"},
        {"kind": "Chronicle", "label": "King Pravarasena II: The Ruler Who Founded Srinagar", "href": "/stories/rajatarangini/pravarasena-ii"},
        {"kind": "Story", "label": "Sharika and the demon of Hari Parbat", "href": "/stories/archive/sharika-jatru"},
    ],
    "kheer-bhawani": [
        {"kind": "Folktale", "label": "Ragyna Devi and the Spring of Tulmulla", "href": "/folktales/ragyna-devi-tulamulla"},
        {"kind": "Song", "label": "Tulamulli Nagas Lagay Paer Paeri", "href": "/songs/tulamulli-nagas-lagay-paer-paeri"},
        {"kind": "Festival", "label": "Zyeth Aetham / Kheer Bhawani Mela", "href": "/festivals/zyeth-atham-kheer-bhawani-mela"},
    ],
    "martand": [
        {"kind": "Chronicle", "label": "Lalitaditya Muktapida: The Emperor Who Built Martand", "href": "/stories/rajatarangini/lalitaditya-muktapida"},
        {"kind": "Folktale", "label": "Martand: the Sun temple on the plateau", "href": "/folktales/martand-sun-temple"},
    ],
    "shankaracharya": [
        {"kind": "Chronicle", "label": "King Gopaditya: The Keeper of Gopadri Hill", "href": "/stories/rajatarangini/gopaditya"},
    ],
    "avantiswamin": [
        {"kind": "Chronicle", "label": "King Avantivarman: The Ruler Who Chose Peace Over Conquest", "href": "/stories/rajatarangini/avantivarman"},
        {"kind": "Chronicle", "label": "Suyya: The Foundling Who Tamed the Vitasta", "href": "/stories/rajatarangini/suyya"},
    ],
    "pandrethan": [
        {"kind": "Chronicle", "label": "King Pravarasena II: The Ruler Who Founded Srinagar", "href": "/stories/rajatarangini/pravarasena-ii"},
        {"kind": "Story", "label": "Lalleshwari and the sudden emptiness", "href": "/stories/archive/lalleshwari-pot"},
    ],
    "amarnath-cave": [
        {"kind": "Folktale", "label": "Amarnath: the secret in the cave", "href": "/folktales/amarnath-cave"},
        {"kind": "Song", "label": "Shiv Chamar Stotram", "href": "/songs/shiv-chamar-stotram"},
    ],
    "gangabal": [
        {"kind": "Story", "label": "The ice-tears of Harmukh", "href": "/stories/archive/harmukh-ganga"},
    ],
    "jwala-mukhi": [
        {"kind": "Song", "label": "Tulamulli Nagas Lagay Paer Paeri", "href": "/songs/tulamulli-nagas-lagay-paer-paeri"},
    ],
    "sharda-peeth": [
        {"kind": "Folktale", "label": "Sharada and the bowl from the spring", "href": "/folktales/sharada-spring"},
    ],
    "verinag": [
        {"kind": "Story", "label": "The river that walked out of a spring", "href": "/stories/archive/vitasta-spring"},
    ],
}
# Contextual links from an observance to the stories, songs and places that
# belong beside it. Canonical URLs only.
FESTIVAL_RELATED_LINKS = {
    "herath-shivratri": [
        {"kind": "Song", "label": "Shiv Chamar Stotram", "href": "/songs/shiv-chamar-stotram"},
        {"kind": "Folktale", "label": "Amarnath: the secret in the cave", "href": "/folktales/amarnath-cave"},
        {"kind": "Culture", "label": "Kashmiri culture & customs", "href": "/culture"},
    ],
    "zyeth-atham-kheer-bhawani-mela": [
        {"kind": "Song", "label": "Tulamulli Nagas Lagay Paer Paeri", "href": "/songs/tulamulli-nagas-lagay-paer-paeri"},
        {"kind": "Place", "label": "Kheer Bhawani Spring", "href": "/places/kheer-bhawani"},
    ],
    "navreh-kashmiri-new-year": [
        {"kind": "Folktale", "label": "Satisar: the lake before Kashmir", "href": "/folktales/satisar"},
        {"kind": "Culture", "label": "Kashmiri culture & customs", "href": "/culture"},
    ],
}
# Return links from Rajatarangini chronicles to the chapters and places they
# belong beside. Canonical URLs only.
RAJATARANGINI_RELATED_LINKS = {
    "suyya": [
        {"kind": "Chronicle", "label": "King Avantivarman: The Ruler Who Chose Peace Over Conquest", "href": "/stories/rajatarangini/avantivarman"},
        {"kind": "Place", "label": "Avantipora Ruins", "href": "/places/avantiswamin"},
        {"kind": "Chronicle", "label": "Kalhana and the River of Kings", "href": "/stories/rajatarangini/kalhana-river-of-kings"},
    ],
    "avantivarman": [
        {"kind": "Chronicle", "label": "Suyya: The Foundling Who Tamed the Vitasta", "href": "/stories/rajatarangini/suyya"},
        {"kind": "Place", "label": "Avantipora Ruins", "href": "/places/avantiswamin"},
    ],
    "lalitaditya-muktapida": [
        {"kind": "Place", "label": "Martand Sun Temple", "href": "/places/martand"},
    ],
    "queen-didda": [
        {"kind": "Chronicle", "label": "Queen Sugandha: The Utpala Queen Caught Between Armies", "href": "/stories/rajatarangini/queen-sugandha"},
    ],
    "queen-sugandha": [
        {"kind": "Chronicle", "label": "Queen Didda: The Queen Who Refused to Surrender Power", "href": "/stories/rajatarangini/queen-didda"},
        {"kind": "Chronicle", "label": "King Harsha: The Scholar-King Who Undid His Own Reign", "href": "/stories/rajatarangini/king-harsha"},
    ],
    "king-harsha": [
        {"kind": "Chronicle", "label": "Queen Sugandha: The Utpala Queen Caught Between Armies", "href": "/stories/rajatarangini/queen-sugandha"},
        {"kind": "Chronicle", "label": "Kalhana and the River of Kings", "href": "/stories/rajatarangini/kalhana-river-of-kings"},
    ],
    "meghavahana": [
        {"kind": "Chronicle", "label": "Mihirakula: The King Who Enjoyed an Elephant’s Suffering", "href": "/stories/rajatarangini/mihirakula"},
    ],
    "mihirakula": [
        {"kind": "Chronicle", "label": "King Meghavahana: The King Who Forbade Slaughter", "href": "/stories/rajatarangini/meghavahana"},
    ],
    "kalhana-river-of-kings": [
        {"kind": "Chronicle", "label": "King Harsha: The Scholar-King Who Undid His Own Reign", "href": "/stories/rajatarangini/king-harsha"},
        {"kind": "Chronicle", "label": "Suyya: The Foundling Who Tamed the Vitasta", "href": "/stories/rajatarangini/suyya"},
    ],
    "pravarasena-ii": [
        {"kind": "Chronicle", "label": "King Gopaditya: The Keeper of Gopadri Hill", "href": "/stories/rajatarangini/gopaditya"},
        {"kind": "Place", "label": "Hari Parbat", "href": "/places/hari-parbat"},
        {"kind": "Place", "label": "Pandrethan Temple", "href": "/places/pandrethan"},
    ],
    "gopaditya": [
        {"kind": "Chronicle", "label": "King Pravarasena II: The Ruler Who Founded Srinagar", "href": "/stories/rajatarangini/pravarasena-ii"},
        {"kind": "Place", "label": "Shankaracharya Temple", "href": "/places/shankaracharya"},
    ],
}
# Search-facing copy for observances whose common spellings and year-led
# queries deserve exact wording. The 2026 date and tithi repeat the computed
# panchang for that year (26 December 2026, Pausha Krishna Paksha Tritiya).
FESTIVAL_SEO_COPY = {
    "gaad-batt": {
        "title": "Gaad Batt {year}: Gad Batta Date, Tithi & Ghar Devta Rite",
        "description": "Gaad Batt {date}: {tithi}. Gad Batta is the Kashmiri fish-rice offering to the Ghar Devta, house guardian.",
        "intro": "Gaad Batt {year} — also written Gad Batta or Gaad Bhatta — falls on {long_date}, on {tithi}. In this Poh Gattpachh rite, fish and rice are cooked and set first for the Ghar Devta, the guardian of the house, before the household eats.",
    },
    # The date, tithi and year placeholders below are filled at render time from
    # the computed observances.rows() data, so no copy carries a stale date.
    "herath-shivratri": {
        "title": "Herath {year}: Maha Shivratri, Watuk Puja Date & Tithi",
        "description": "Herath {date}: {tithi}. Kashmiri Maha Shivratri is kept at home with Watuk (Vatuk) Puja and walnuts in water.",
        "intro": "Herath {year} — Kashmiri Maha Shivratri — falls on {long_date}, on {tithi}. In Kashmir it is kept at home as a family vigil, with the Watuk (Vatuk) Puja in the evening; some households keep the Chaturdashi night.",
    },
    "navreh-kashmiri-new-year": {
        "title": "Navreh {year}: Kashmiri New Year Date, Tithi & Thaal",
        "description": "Navreh {date}: Kashmiri New Year on {tithi}. Families open the day by looking at the Thaal of rice, coin and panchang.",
        "intro": "Navreh {year}, the Kashmiri New Year, falls on {long_date}, on {tithi}. The day opens with the Thaal — rice, a silver coin, a mirror and the new panchang — uncovered on waking.",
    },
    "zyeth-atham-kheer-bhawani-mela": {
        "title": "Zyeshtha Ashtami {year}: Kheer Bhawani Mela Date & Tithi",
        "description": "Zyeshtha Ashtami {date}: {tithi}. Kheer Bhawani Mela at Tulmulla falls in nija Jyeshtha, never Adhik Jyeshtha.",
        "intro": "Zyeshtha Ashtami {year} falls on {long_date}, on {tithi}. The Kheer Bhawani Mela at Tulmulla is kept in the nija Jyeshtha, never in an Adhik Jyeshtha.",
    },
    "pann-pooja-vinayak-tsoram": {
        "title": "Pann {year}: Roth Puja Date, Tithi & Bib Garab Maj",
        "description": "Pann {date}: {tithi}. Roth Puja offers roth to Ganesha and Bib Garab Maj; households share the roth with neighbours.",
        "intro": "Pann {year} — also called Roth Puja or Vinayak Tsoram — falls on {long_date}, on {tithi}. Roths are offered to Ganesha and Bib Garab Maj, and shared with neighbours.",
    },
    "kaw-punim": {
        "title": "Kaw Punim {year}: Kava Punim Date, Tithi & Taher Ritual",
        "description": "Kaw Punim {date}: {tithi}. Also called Kava Punim, this Magha Purnima offers taher (yellow rice) to the crows.",
        "intro": "Kaw Punim {year} — also written Kava Punim — falls on {long_date}, on {tithi}. Taher, yellow rice, is offered to the crows on this Magha Purnima.",
    },
    "khetsimavas": {
        "title": "Khichri Amavasya {year}: Khechmaavas Date & Yaksha Puja",
        "description": "Khichri Amavasya {date}: {tithi}, also written Khechmaavas. Khichri is offered to the Yaksha on Pausha Krishna Amavasya.",
        "intro": "Khichri Amavasya {year} — also written Khechmaavas or Khetsimavas — falls on {long_date}, on {tithi}. Khichri is offered to the Yaksha on this Pausha Krishna Amavasya.",
    },
    "hur-ashtami": {
        "title": "Hur Ashtami {year}: Hur Aetham Date, Tithi & Herath Cleaning",
        "description": "Hur Ashtami {date}: {tithi}. Hur Aetham opens the Herath cleaning in Phalguna Krishna Paksha.",
        "intro": "Hur Ashtami {year} — also written Hur Aetham — falls on {long_date}, on {tithi}. It is the Phalguna Krishna Ashtami, the day the Herath cleaning begins.",
    },
    "zang-trai": {
        "title": "Zang Trai {year}: Date, Tithi & Kashmiri New Year Rite",
        "description": "Zang Trai {date}: {tithi}. Kept as the household's first ritual of the Kashmiri new year.",
        "intro": "Zang Trai {year} falls on {long_date}, on {tithi}. The third of the bright half of Chaitra is kept with the household's first ritual of the new year.",
    },
    "haar-atham": {
        "title": "Haar Aetham {year}: Ashadha Shukla Ashtami Date & Tithi",
        "description": "Haar Aetham {date}: {tithi}. Kept on Ashadha Shukla Ashtami, in the Kashmiri month of Har.",
        "intro": "Haar Aetham {year} falls on {long_date}, on {tithi}. It is kept on Ashadha Shukla Ashtami, in the Kashmiri month of Har.",
    },
    "shravan-punim-raksha-bandhan": {
        "title": "Shravan Punim {year}: Raksha Bandhan Date & Tithi",
        "description": "Shravan Punim {date}: {tithi}. Raksha Bandhan on Shravana Purnima; a kshaya Purnima is kept on the day it begins.",
        "intro": "Shravan Punim {year} — Raksha Bandhan — falls on {long_date}, on {tithi}. Shravana Purnima is kept in the Kashmiri month of Shravun; a kshaya Purnima is kept on the day it begins.",
    },
    "zarmae-satam-janmashtami": {
        "title": "Zarmae Satam {year}: Kashmiri Janmashtami Date & Tithi",
        "description": "Zarmae Satam {date}: {tithi}. Kashmiri Janmashtami at nishita; the fast is broken after midnight.",
        "intro": "Zarmae Satam {year} falls on {long_date}, on {tithi}. It is the Kashmiri Janmashtami, kept at nishita (the night rule); the fast is broken after midnight.",
    },
    "kambari-mavas": {
        "title": "Kambari Mavas {year}: Date, Tithi & Ancestor Rite",
        "description": "Kambari Mavas {date}: {tithi}. Kept for the ancestors on the Ashwin Krishna Amavasya.",
        "intro": "Kambari Mavas {year} falls on {long_date}, on {tithi}. The Ashwin Krishna Amavasya is kept for the ancestors.",
    },
    "diwali": {
        "title": "Diwali {year}: Kashmiri Diwali Date, Tithi & Pradosh",
        "description": "Diwali {date}: {tithi}. Kashmiri Diwali is fixed at pradosh, when the Kartika Amavasya holds from dusk.",
        "intro": "Diwali {year} — Kashmiri Diwali or Prakash Diwas — falls on {long_date}, on {tithi}. The date is fixed at pradosh (dusk, sunset to about 2h24m after), so the day can print Chaturdashi in the sunrise column.",
    },
    "monjehar-taher": {
        "title": "Monjehar Taher {year}: Poh Date, Tithi & Matrika Puja",
        "description": "Monjehar Taher {date}: {tithi}. First day of Poh, when the Matrikas are worshipped; some keep Shukla Pratipada.",
        "intro": "Monjehar Taher {year} falls on {long_date}, on {tithi}. It is the first day of Poh — Pausha Krishna Pratipada — when the Matrikas are worshipped; some households keep the Shukla Pratipada instead.",
    },
    "tiky-tsoram-gauri-tsoram": {
        "title": "Tiky Tsoram {year}: Gauri Tsoram Date, Tithi & Puja",
        "description": "Tiky Tsoram {date}: {tithi}. Also called Gauri Tsoram, this Magha Shukla Chaturthi is kept for Gauri.",
        "intro": "Tiky Tsoram {year} — also called Gauri Tsoram — falls on {long_date}, on {tithi}. The Magha Shukla Chaturthi is kept for Gauri.",
    },
    "doon-mavas-duni-amavasi": {
        "title": "Doon Mavas {year}: Duni Amavasi Date, Tithi & Walnuts",
        "description": "Doon Mavas {date}: {tithi}. Also called Duni Amavasi, kept with walnuts; Herath's Duni Amavasi is this day.",
        "intro": "Doon Mavas {year} — also called Duni Amavasi — falls on {long_date}, on {tithi}. The Phalguna Krishna Amavasya is kept with walnuts in old households, and is Herath's Duni Amavasi.",
    },
}
# Return links from recorded archive stories to their songs, places and culture.
ARCHIVE_RELATED_LINKS = {
    "harmukh-ganga": [
        {"kind": "Song", "label": "Harmukh Bartal", "href": "/songs/harmukh-bartal"},
    ],
    "habba-khatoon": [
        {"kind": "Song", "label": "Vwolo Myaani Poshe Madano", "href": "/songs/vwolo-myaani-poshe-madano"},
    ],
    "lalleshwari-pot": [
        {"kind": "Song", "label": "Hukus Bukus", "href": "/songs/hukus-bukus"},
    ],
    "dum-aloo-wedding": [
        {"kind": "Song", "label": "Traditional Wanvun: Three Moments of a Wedding", "href": "/songs/traditional-wanvun-three-moments"},
        {"kind": "Culture", "label": "Kashmiri food & customs", "href": "/culture"},
    ],
    "harissa-samovar": [
        {"kind": "Culture", "label": "Kashmiri food & customs", "href": "/culture"},
    ],
    "kangri-winters": [
        {"kind": "Culture", "label": "Kashmiri home & traditions", "href": "/culture"},
    ],
    "vitasta-spring": [
        {"kind": "Place", "label": "Verinag Spring", "href": "/places/verinag"},
    ],
}
# Return links from interview memories to related archive entries.
INTERVIEW_RELATED_LINKS = {
    "songs-at-the-neighbourhood-wedding": [
        {"kind": "Song", "label": "Traditional Wanvun: Three Moments of a Wedding", "href": "/songs/traditional-wanvun-three-moments"},
    ],
}
# Return links from folktales to their songs, chronicles and places.
FOLKTALE_RELATED_LINKS = {
    "ragyna-devi-tulamulla": [
        {"kind": "Song", "label": "Tulamulli Nagas Lagay Paer Paeri", "href": "/songs/tulamulli-nagas-lagay-paer-paeri"},
    ],
}
PLACE_LINKS = {
    "martand": {"label": "Martand Sun Temple", "href": "/places/martand"},
    "hari-parbat": {"label": "Hari Parbat", "href": "/places/hari-parbat"},
    "sharda-peeth": {"label": "Sharada Peeth", "href": "/places/sharda-peeth"},
    "amarnath-cave": {"label": "Amarnath Cave", "href": "/places/amarnath-cave"},
    "kheer-bhawani": {"label": "Kheer Bhawani Spring", "href": "/places/kheer-bhawani"},
}
CULTURE_THEMES = [
    {"id": "festivals", "number": "01", "icon": "☾", "title": "Festivals & observances", "text": "The calendar dates Kashmiri observances by lunar month, paksha and tithi. Each entry gives the day, its lunar detail and a short note on how it is kept.", "link": "/calendar", "action": "Explore the calendar"},
    {"id": "traditions", "number": "02", "icon": "✳", "title": "Home & traditions", "text": "Archive stories, folktales and interview memories record household customs: kangri winters, wedding preparations, and the objects a home keeps.", "link": "/stories#topics", "action": "Browse story themes"},
    {"id": "language", "number": "03", "icon": "Aa", "title": "Language & sayings", "text": "The glossary gives Kashmiri words with their meaning and the story, song or memory that uses them. Each entry links back to its source.", "link": "/glossary", "action": "Open the glossary"},
    {"id": "food", "number": "04", "icon": "◌", "title": "Food & seasons", "text": "Interview memories and archive stories name the dishes, kitchens and seasons of Kashmir, from harissa on a winter morning to dum aloo at a wedding. The archive has no separate recipe shelf yet.", "link": "/contribute", "action": "Add a food memory"},
    {"id": "songs", "number": "05", "icon": "♪", "title": "Songs & chants", "text": "The songbook holds folk songs, wedding wanvun and devotional chants. Each song prints its Romanized words and a line-by-line English meaning, with the moment it was sung.", "link": "/songs", "action": "Open the songbook"},
]
PRINCIPLES = [
    ("People first", "A family story belongs to the person who shares it. Permission and the preferred name or attribution come before publication."),
    ("Sources stay visible", "Published legends, sacred narratives, and recorded interviews are described as different kinds of material."),
    ("Versions can differ", "A story, custom, or word may change across families and places. The archive leaves room for those differences."),
    ("Places have more than one story", "Kashmir’s landscapes hold many histories and faith traditions. Their connections are presented with care."),
]
STORY_TOPICS = [
    {"icon": "⌂", "href": "/stories", "title": "Family & home", "note": "Everyday life and belonging"},
    {"icon": "✳", "href": "/culture", "title": "Traditions", "note": "Practices, remembered in context"},
    {"icon": "◌", "href": "/calendar", "title": "Food & festivals", "note": "Seasonal and shared memories"},
    {"icon": "Aa", "href": "/culture", "title": "Language", "note": "Words, sayings and meanings"},
    {"icon": "⌖", "href": "/places", "title": "Places", "note": "Villages, neighbourhoods and journeys"},
    {"icon": "↗", "href": "/contribute", "title": "Change & migration", "note": "Lives shaped by movement"},
    {"icon": "", "icon_svg": "heritage", "href": "/stories", "title": "History & heritage", "note": "Family legacies and histories of place"},
]
CONTRIBUTION_STEPS = [
    "Choose a memory you would like to preserve.",
    "Ask the storyteller what they are comfortable sharing.",
    "Write down names, places, and pronunciations as they say them.",
    "Confirm whether the story may be published and how they want to be credited.",
    "Keep any recording or image linked to its source and permission.",
]

def _map_url_for(name):
    return "https://www.google.com/maps/search/?api=1&query=" + urllib.parse.quote_plus(name + " Kashmir")


# Engagement reactions: slug -> display label (icons live in templates/icons.html).
REACTION_KINDS = {
    "heart": "Love this story",
    "lamp": "Light a memory lamp",
    "bloom": "Offer a flower",
}
REACTION_EMOJI = {"heart": "❤", "lamp": "🪔", "bloom": "✿"}
SHARE_CHANNELS = {"copy", "whatsapp", "x", "email"}

COMMUNITY_SCHEMA_PATH = BASE_DIR / "tools" / "community_schema.sql"
COMMUNITY_SCHEMA = COMMUNITY_SCHEMA_PATH.read_text(encoding="utf-8")
DATABASE_URL = (os.environ.get("DATABASE_URL") or "").strip()
POSTGRES_SCHEMA_NAME = "appdata"
# UTC ISO-8601 timestamp used as the default for text timestamp columns on
# Postgres. SQLite spells this strftime(...); Postgres has no strftime.
PG_TIMESTAMP_DEFAULT = (
    "to_char(clock_timestamp() at time zone 'UTC', "
    "'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')"
)
_POSTGRES_SCHEMA_READY = False
_POSTGRES_SCHEMA_LOCK = threading.Lock()

# Seeded demo members are kept in the database but hidden from every public
# surface. The handles are the ten demo profiles from tools/seed_demo_community.py;
# real accounts such as s_dhar, sehaj_d and manju_c never match these rules.
DEMO_PROFILE_HANDLES = (
    "sehaj_dhar", "meera_kaul", "naseem_wali", "rahul_raina", "anjali_sapru",
    "tanvi_bhat", "bharti_zutshi", "sameer_teng", "roopa_kachru", "vikas_pandit",
)
DEMO_PROFILE_HIDE_SQL = (
    "update profiles set is_hidden = 1 where "
    "lower(substr(visitor_id, 1, 5)) in ('demo-', 'demo_') "
    "or lower(substr(handle, 1, 5)) in ('demo-', 'demo_') "
    "or lower(handle) in ("
    + ", ".join("'%s'" % handle for handle in DEMO_PROFILE_HANDLES)
    + ") "
    "or lower(substr(display_name, 1, 5)) in ('demo-', 'demo_') "
    "or lower(display_name) like ?"
)
DEMO_PROFILE_HIDE_PARAMS = ("demo %",)

app = Flask(__name__)


def _env_flag(name, default=False):
    """Read a boolean environment variable (1/true/yes/on)."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# Debug mode is OFF unless FLASK_DEBUG is set — never enable it in production.
IS_RENDER = (os.environ.get("RENDER") or "").strip().lower() == "true"
FLASK_DEBUG_REQUESTED = _env_flag("FLASK_DEBUG", False)
# Render serves the public site over HTTPS; debug mode is refused there.
FLASK_DEBUG = FLASK_DEBUG_REQUESTED and not IS_RENDER
PRODUCTION_BASE_URL = "https://satisar-archives.onrender.com"
PRODUCTION_SITEMAP_URL = f"{PRODUCTION_BASE_URL}/sitemap.xml"
_base_url_warned = False
_base_url_scheme_warned = False


def _url_hostname(value):
    """Lower-case hostname from a URL or bare host, or '' on bad input."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlsplit(raw if "://" in raw else "//" + raw)
    except ValueError:
        return ""
    return (parsed.hostname or "").strip().lower()


def _trusted_hosts():
    """Hostnames the app answers to in production (BASE_URL + Render hosts)."""
    hosts = []
    for name in ("BASE_URL", "SITE_URL"):
        host = _url_hostname(os.environ.get(name))
        if host:
            hosts.append(host)
    if IS_RENDER:
        for name in ("RENDER_EXTERNAL_HOSTNAME", "RENDER_EXTERNAL_URL"):
            host = _url_hostname(os.environ.get(name))
            if host:
                hosts.append(host)
        production_host = _url_hostname(PRODUCTION_BASE_URL)
        if production_host:
            hosts.append(production_host)
    unique = []
    for host in hosts:
        if host and host not in unique:
            unique.append(host)
    return unique


def _base_url():
    """Public base URL for share links, Open Graph tags and emails.

    Set BASE_URL in the environment for a custom domain. Without it we use the
    canonical Render URL so public links, Open Graph tags and emails never
    point at localhost or 127.0.0.1.
    """
    global _base_url_warned, _base_url_scheme_warned
    configured = (os.environ.get("BASE_URL") or os.environ.get("SITE_URL") or "").strip().rstrip("/")
    if configured:
        if (not FLASK_DEBUG and not IS_RENDER
                and not configured.startswith("https://")
                and not _base_url_scheme_warned):
            _base_url_scheme_warned = True
            app.logger.warning(
                "BASE_URL is set to %s without HTTPS; set BASE_URL to its https:// address.",
                configured,
            )
        return configured
    if IS_RENDER:
        # Render knows its public host. Never take a canonical host from the
        # request (or an X-Forwarded-Host header) on Render.
        render_url = (os.environ.get("RENDER_EXTERNAL_URL") or "").strip().rstrip("/")
        if render_url:
            scheme, sep, rest = render_url.partition("://")
            return render_url if sep and scheme == "https" else "https://" + (rest if sep else render_url)
        render_host = _url_hostname(os.environ.get("RENDER_EXTERNAL_HOSTNAME") or "")
        if render_host:
            return f"https://{render_host}"
        return PRODUCTION_BASE_URL
    if has_request_context():
        try:
            root = (request.url_root or "").strip().rstrip("/")
        except Exception:
            root = ""
        if root:
            host = (urllib.parse.urlsplit(root).hostname or "").lower()
            allowed_hosts = set(_trusted_hosts())
            if (host and host not in ("localhost", "127.0.0.1", "::1")
                    and root.startswith("https://")
                    and (not allowed_hosts or host in allowed_hosts)):
                return root
    if not FLASK_DEBUG and not _base_url_warned:
        _base_url_warned = True
        app.logger.warning(
            "BASE_URL is not set - generated links fall back to %s. "
            "Set BASE_URL only if the canonical host changes.",
            PRODUCTION_BASE_URL,
        )
    return PRODUCTION_BASE_URL


def _public_host():
    """Hostname of the public base URL, for share-card footers and export notes."""
    base = _base_url().strip()
    try:
        host = urllib.parse.urlsplit(base).netloc
    except Exception:
        host = ""
    return host or base


# ------------------------------------------------------------ structured data

SITE_NAME = "Satisar Archives"
HOME_META_DESCRIPTION = (
    "A living archive of Kashmiri memory: folktales, sacred places, interviews with elders, "
    "songs and the traditional calendar, kept for the next generation."
)
ABOUT_META_DESCRIPTION = (
    "About Satisar Archives: who runs this independent Kashmiri archive, and how its oral "
    "histories, songs, chronicles, calendar and sources are reviewed."
)
ORGANIZATION_DESCRIPTION = (
    "An independent digital archive preserving Kashmiri oral stories, recorded interviews, "
    "folk songs, historical chronicles and traditional calendar systems in clean, readable web text."
)


def _jsonld_organization(base_url=None, include_context=True):
    base = (base_url or _base_url()).rstrip("/")
    node = {
        "@type": "Organization",
        "@id": f"{base}/#organization",
        "name": SITE_NAME,
        "url": base,
        "description": ORGANIZATION_DESCRIPTION,
        "founder": {"@type": "Person", "name": "Sehaj Dhar"},
    }
    if include_context:
        return {"@context": "https://schema.org", **node}
    return node


def _jsonld_website(base_url, description):
    base = base_url.rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": f"{base}/#website",
        "name": SITE_NAME,
        "alternateName": ["Satisar-Archives"],
        "url": f"{base}/",
        "description": description,
        "publisher": {"@id": f"{base}/#organization"},
        "potentialAction": {
            "@type": "SearchAction",
            "target": f"{base}/search?q={{search_term_string}}",
            "query-input": "required name=search_term_string",
        },
    }


def _jsonld_about_page(base_url, description):
    base = base_url.rstrip("/")
    organization = _jsonld_organization(base, include_context=False)
    return {
        "@context": "https://schema.org",
        "@type": "AboutPage",
        "@id": f"{base}/about#webpage",
        "name": "About & Sources — Satisar Archives",
        "url": f"{base}/about",
        "description": description,
        "about": organization,
        "publisher": organization,
    }


def _jsonld_creator(name):
    cleaned = str(name or "").strip()
    if not cleaned or cleaned == SITE_NAME:
        return {"@type": "Organization", "name": SITE_NAME}
    return {"@type": "Person", "name": cleaned}


def _jsonld_publisher(base_url=None):
    base = (base_url or _base_url()).rstrip("/")
    return {
        "@type": "Organization",
        "@id": f"{base}/#organization",
        "name": SITE_NAME,
        "url": base,
    }


def _article_jsonld(
    *,
    headline,
    description,
    url,
    schema_type="Article",
    author=None,
    contributor=None,
    image=None,
    published=None,
    modified=None,
    extra=None,
):
    base = _base_url().rstrip("/")
    node = {
        "@context": "https://schema.org",
        "@type": schema_type,
        "headline": str(headline or "").strip(),
        "description": str(description or "").strip(),
        "url": url,
        "author": _jsonld_creator(author),
        "publisher": _jsonld_publisher(),
        "mainEntityOfPage": url,
        "isPartOf": {"@id": f"{base}/#website"},
    }
    if contributor:
        node["contributor"] = _jsonld_creator(contributor)
    if image:
        node["image"] = image
    published_text = str(published or "").strip()
    modified_text = str(modified or "").strip()
    if published_text:
        node["datePublished"] = published_text
    if modified_text:
        node["dateModified"] = modified_text
    if extra:
        node.update(extra)
    return node


def _archive_story_jsonld(story, collection):
    base = _base_url().rstrip("/")
    if collection == "rajatarangini":
        slug_or_id = story.get("slug") or ""
        path = f"/stories/rajatarangini/{slug_or_id}"
        image_name = "chronicle"
        section = "Rajatarangini"
    else:
        slug_or_id = story.get("id") or ""
        path = f"/stories/archive/{slug_or_id}"
        image_name = "archive"
        section = "Folktales"
    local_image = _static_og_image_info(story.get("image")) if collection == "rajatarangini" else None
    if local_image:
        image = {
            "@type": "ImageObject",
            "url": local_image[0],
            "width": local_image[1],
            "height": local_image[2],
        }
    else:
        image = f"{base}/og/{image_name}/{slug_or_id}.png"
    return _article_jsonld(
        headline=story.get("title") or "",
        description=(
            story.get("snippet")
            or story.get("summary")
            or story.get("subtitle")
            or story.get("title")
            or ""
        ),
        url=f"{base}{path}",
        author=story.get("contributor") or story.get("author"),
        image=image,
        published=story.get("published_at") or story.get("date"),
        modified=story.get("updated_at"),
        extra={"articleSection": section},
    )


def _breadcrumb_jsonld(*crumbs):
    """BreadcrumbList for a detail page. Each crumb is (name, path)."""
    base = _base_url().rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "name": name,
                "item": f"{base}{path}",
            }
            for position, (name, path) in enumerate(crumbs, start=1)
        ],
    }


def _collection_jsonld(name, description, path, items):
    """CollectionPage with an ItemList. Items are (name, path) pairs."""
    base = _base_url().rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": f"{base}{path}#collection",
        "name": name,
        "description": description,
        "url": f"{base}{path}",
        "isPartOf": {"@id": f"{base}/#website"},
        "mainEntity": {
            "@type": "ItemList",
            "numberOfItems": len(items),
            "itemListElement": [
                {
                    "@type": "ListItem",
                    "position": position,
                    "name": label,
                    "url": f"{base}{href}",
                }
                for position, (label, href) in enumerate(items, start=1)
            ],
        },
    }


def _places_jsonld(cards):
    """CollectionPage whose ItemList describes every Sacred Geography site."""
    base = _base_url().rstrip("/")
    elements = []
    for position, card in enumerate(cards, start=1):
        place_id = card.get("id") or ""
        if not place_id:
            continue
        url = f"{base}/places/{place_id}"
        place_type = (
            "LandmarksOrHistoricalBuildings"
            if card.get("category") == "Ruin"
            else "Place"
        )
        elements.append({
            "@type": "ListItem",
            "position": position,
            "name": card.get("name") or place_id,
            "url": url,
            "item": {
                "@type": place_type,
                "@id": url,
                "name": card.get("name") or place_id,
                "description": card.get("description") or "",
                "url": url,
            },
        })
    return {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": f"{base}/places#collection",
        "name": "Places — Satisar Archives",
        "description": "Shrines, springs, temples and neighbourhoods that hold Kashmiri memory.",
        "url": f"{base}/places",
        "isPartOf": {"@id": f"{base}/#website"},
        "mainEntity": {
            "@type": "ItemList",
            "name": "Sacred Geography sites",
            "numberOfItems": len(elements),
            "itemListElement": elements,
        },
    }


def _webpage_jsonld(name, description, path, schema_type="WebPage"):
    """Lightweight WebPage node tied to the Satisar Archives WebSite entity."""
    base = _base_url().rstrip("/")
    return {
        "@context": "https://schema.org",
        "@type": schema_type,
        "@id": f"{base}{path}#webpage",
        "name": name,
        "description": description,
        "url": f"{base}{path}",
        "isPartOf": {"@id": f"{base}/#website"},
    }


def _faq_jsonld(pairs):
    """FAQPage from (question, answer) pairs drawn from the page's own fields."""
    questions = [
        {
            "@type": "Question",
            "name": str(question).strip(),
            "acceptedAnswer": {"@type": "Answer", "text": str(answer).strip()},
        }
        for question, answer in pairs
        if str(question).strip() and str(answer).strip()
    ]
    if len(questions) < 2:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": questions,
    }


def _rajatarangini_faq_jsonld(tale):
    """FAQPage for a chronicle: subtitle, dynasty, period and Kalhana source."""
    title = tale.get("title") or "Chronicle"
    pairs = [(f"What is {title} about?", tale.get("subtitle") or "")]
    if tale.get("dynasty"):
        pairs.append((f"Which era or dynasty does {title} belong to?", tale.get("dynasty")))
    pairs.extend([
        (f"When is {title} set?", tale.get("period") or ""),
        (f"What source does the adaptation of {title} follow?", tale.get("source") or ""),
    ])
    return _faq_jsonld(pairs)


def _cookie_secure():
    """Mark cookies Secure whenever the request or BASE_URL is HTTPS.

    On Render every cookie is always Secure, even if a probe arrives over HTTP.
    """
    if IS_RENDER:
        return True
    try:
        if request.is_secure:
            return True
    except RuntimeError:  # outside a request context
        pass
    return _base_url().startswith("https://")


APP_SECRET_PATH = DATA_DIR / "app_secret.txt"


def _restrict_permissions(path):
    """Best-effort 0600 on generated secret files (a no-op where unsupported)."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _app_secret():
    """Stable server-only secret for keyed hashing. Never logged or rendered."""
    configured = (os.environ.get("APP_SECRET_KEY") or "").strip()
    if configured:
        return configured.encode("utf-8")
    if DATABASE_URL:
        raise RuntimeError("Set APP_SECRET_KEY in the hosting environment when DATABASE_URL is enabled.")
    try:
        existing = APP_SECRET_PATH.read_text(encoding="utf-8").strip()
        if existing:
            return existing.encode("utf-8")
    except OSError:
        pass
    secret = secrets.token_urlsafe(32)
    try:
        _ensure_data_dir()
        APP_SECRET_PATH.write_text(secret + "\n", encoding="utf-8")
        _restrict_permissions(APP_SECRET_PATH)
    except OSError:
        pass
    return secret.encode("utf-8")


def _hash_code(code):
    """Keyed hash of a sign-in code; the plaintext code is never stored."""
    return hmac.new(_app_secret(), code.encode("utf-8"), hashlib.sha256).hexdigest()


def _int_env(name, default):
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


# ------------------------------------------------------------ app configuration
#
# A handful of explicit, boring settings. Nothing here needs a config file: the
# defaults are safe locally and each one can be overridden with an env var.

SQLITE_BUSY_TIMEOUT_SECONDS = _int_env("SQLITE_TIMEOUT_SECONDS", 15)
# 8 MiB: a contributed photograph is shrunk in the browser, but the ceiling
# must still be above one full-size phone photo so the server can refuse it
# with a useful message instead of a bare 413.
# 32 MiB: the contribute form accepts one optional document up to 25 MB, so
# the request ceiling sits above it and below an absurd body.
MAX_CONTENT_LENGTH_BYTES = _int_env("MAX_CONTENT_LENGTH", 33_554_432)


def _configure_logging():
    """One plain stdout handler, added only if nothing else set up logging.

    Idempotent so repeated imports (a reloader, a test run) never double-log.
    Hosting platforms collect stdout, which is all a small app needs.
    """
    root = logging.getLogger()
    if getattr(root, "_satisar_configured", False) or root.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    root._satisar_configured = True  # noqa: SLF001 - marker we own
    app.logger.setLevel(logging.INFO)


def _configure_app():
    """Apply the small set of production settings the app actually relies on."""
    if IS_RENDER:
        required = ("DATABASE_URL", "APP_SECRET_KEY", "ADMIN_KEY")
        missing = [name for name in required if not (os.environ.get(name) or "").strip()]
        if missing:
            raise RuntimeError(
                "Persistent Supabase storage on Render requires these private settings: "
                + ", ".join(missing)
            )
        if FLASK_DEBUG_REQUESTED:
            app.logger.warning(
                "FLASK_DEBUG is refused when RENDER=true; debug mode stays off."
            )
    app.secret_key = _app_secret()
    https = IS_RENDER or _base_url().startswith("https://")
    trusted_hosts = [] if FLASK_DEBUG else _trusted_hosts()
    app.config.update(
        # Reject absurd request bodies (the contribute form is the biggest).
        MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH_BYTES,
        # Static files revalidate instead of being cached blind: Flask still
        # sends ETag/Last-Modified, so repeat visits get a cheap 304 while an
        # edited stylesheet or logo shows up immediately after a deploy.
        SEND_FILE_MAX_AGE_DEFAULT=0,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=https,
        PREFERRED_URL_SCHEME="https" if https else "http",
        JSON_SORT_KEYS=False,
    )
    if trusted_hosts:
        app.config["TRUSTED_HOSTS"] = trusted_hosts


def _configure_logging_and_app():
    _configure_logging()
    _configure_app()


_configure_logging_and_app()

if _env_flag("TRUST_PROXY", False) or IS_RENDER:
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def _client_ip():
    """Best-effort client address for rate limiting (proxy-aware when trusted)."""
    if _env_flag("TRUST_PROXY", False):
        forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if forwarded:
            return forwarded
    return request.remote_addr or "unknown"


_rate_log = defaultdict(deque)
_rate_lock = threading.Lock()


def _rate_limited(key, limit, window_seconds):
    """Layered in-process limiter: records the attempt, reports if over the limit."""
    now = time.time()
    with _rate_lock:
        bucket = _rate_log[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= limit:
            return True
        bucket.append(now)
    return False


# ------------------------------------------------------------------------ CSRF

CSRF_COOKIE = "satisar_csrf"
CSRF_FORM_FIELD = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
CSRF_SAFE_METHODS = ("GET", "HEAD", "OPTIONS", "TRACE")
# Health probes are machine-readable GETs: no cookies, no HTML, no side effects.
HEALTH_PATH = "/healthz"
PANCHANG_HEALTH_PATH = "/api/health/panchang"

# Responses that answer to one person (or carry a CSRF token) are never stored
# by a proxy, a shared browser, or a phone's back-forward cache.
PRIVATE_PAGE_PREFIXES = (
    "/profile",
    "/review",
    "/suggest",
    "/contribute",
    "/admin",
    "/auth",
    "/rooms",
    "/u/",
    "/api/auth",
    "/api/profile",
    "/api/notifications",
)
# Public, read-only JSON that a reader may request repeatedly.
API_CACHEABLE_PREFIXES = ("/api/calendar/", "/api/folktales", "/api/glossary")
# A story or interview page carries live like and reflection counts, and a
# composer whose identity depends on the reader. It must never be replayed from
# a proxy or a phone's back-forward cache after an interaction.
DYNAMIC_DETAIL_PREFIXES = ("/stories/", "/folktales/", "/memories/")


def _csrf_token():
    token = getattr(g, "csrf_token", None)
    if token:
        return token
    token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
    g.csrf_token = token
    return token


@app.template_global()
def csrf_token():
    return _csrf_token()


@app.template_global()
def asset_v(path):
    """Cache-busting stamp for one static file — its own modification time.

    Templates append it as ?v=… so a deploy invalidates the file immediately,
    which is what lets /static/ be cached by the browser at all.
    """
    try:
        return int(os.path.getmtime(os.path.join(app.static_folder, path)))
    except OSError:
        return 0


@app.after_request
def _set_csrf_cookie(response):
    # Assets carry a ?v= stamp from asset_v(), so a stamped file can be kept for
    # a year; an unstamped image is still allowed a day instead of a re-check on
    # every page. This is what makes /static/ cheap without ever serving stale
    # CSS or JavaScript after a deploy.
    if request.path.startswith("/static/") and response.status_code == 200:
        if "v" in request.args:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "public, max-age=86400"
    elif request.path.startswith(API_CACHEABLE_PREFIXES) and request.method == "GET":
        # Read-only feeds: cheap to serve, and a few minutes of staleness is fine.
        response.headers.setdefault("Cache-Control", "public, max-age=300")
    elif request.path.startswith("/places/") and request.method == "GET":
        # Public, static place detail pages: safe for a shared cache, but only
        # successful pages are kept.
        if response.status_code == 200:
            response.headers.setdefault("Cache-Control", "public, max-age=3600")
    elif request.path.startswith(DYNAMIC_DETAIL_PREFIXES):
        response.headers["Cache-Control"] = "private, no-store"
    # Anything that answers to a person — a profile, the keeper's desk, a form
    # carrying a CSRF token, a private family room — must never be kept by a
    # proxy or a shared phone.
    elif request.path.startswith(PRIVATE_PAGE_PREFIXES):
        response.headers["Cache-Control"] = "private, no-store"
    token = getattr(g, "csrf_token", None)
    if token and not _is_cookieless_path(request.path) and request.cookies.get(CSRF_COOKIE) != token:
        response.set_cookie(
            CSRF_COOKIE,
            token,
            max_age=3600 * 12,
            samesite="Lax",
            httponly=True,
            secure=_cookie_secure(),
        )
    return response


COMPRESSIBLE_MIMETYPES = (
    "text/html", "text/css", "text/plain", "text/xml", "text/csv",
    "text/javascript", "application/javascript", "application/json",
    "application/xml", "image/svg+xml",
)


@app.after_request
def _compress_response(response):
    """gzip text responses when the client asks for it.

    The HTML pages are large, so removing transfer time helps on a slow link.
    Small bodies and streamed file responses are left alone.
    """
    if (
        response.direct_passthrough
        or response.status_code < 200
        or response.status_code >= 300
        or response.headers.get("Content-Encoding")
        or request.method == "HEAD"
        or "gzip" not in (request.headers.get("Accept-Encoding") or "").lower()
        or not str(response.mimetype or "").lower().startswith(COMPRESSIBLE_MIMETYPES)
    ):
        return response
    data = response.get_data()
    if len(data) < 1000:
        return response
    body = gzip.compress(data, 6)
    response.set_data(body)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(body))
    response.headers.add("Vary", "Accept-Encoding")
    return response


def _json_payload():
    """The JSON body when it is a dict; malformed or very deep JSON becomes None."""
    try:
        data = request.get_json(silent=True)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _json_dict():
    return _json_payload() or {}


def _csrf_supplied():
    header = request.headers.get(CSRF_HEADER)
    if header:
        return header
    content_type = (request.content_type or "").lower()
    if "application/json" in content_type:
        data = _json_payload()
        return data.get(CSRF_FORM_FIELD) if data else None
    return request.form.get(CSRF_FORM_FIELD)


@app.before_request
def _csrf_protect():
    """Double-submit CSRF check on every state-changing request."""
    if request.method in CSRF_SAFE_METHODS:
        if (not request.path.startswith("/static/")
                and request.path != HEALTH_PATH
                and not _is_cookieless_path(request.path)):
            _csrf_token()
        return None
    expected = request.cookies.get(CSRF_COOKIE)
    supplied = _csrf_supplied()
    if expected and supplied and secrets.compare_digest(str(supplied), expected):
        return None
    message = (
        "Your session expired or the request could not be verified. "
        "Reload the page and try again."
    )
    if request.path.startswith("/api/") or "application/json" in (request.content_type or "").lower():
        return jsonify({"error": message}), 400
    return message, 400


def _wants_json():
    """True for API and health callers so errors come back as JSON, not HTML."""
    if request.path.startswith("/api/") or request.path.startswith(HEALTH_PATH):
        return True
    accept = request.accept_mimetypes
    return bool(accept.accept_json and not accept.accept_html)


def _format_human(value, with_year=False):
    """Cross-platform date label, e.g. "Sunday, 27 September 2026"."""
    label = f"{WEEKDAY_NAMES[value.weekday()]}, {value.day} {MONTH_NAMES[value.month - 1]}"
    return f"{label} {value.year}" if with_year else label


def _seed_date(value):
    """Parse a curated seed date: ISO (2026-02-15) or editorial (Feb 15, 2026)."""
    text = str(value).strip()
    try:
        return date.fromisoformat(text)
    except ValueError:
        return datetime.strptime(text, "%b %d, %Y").date()


def get_tithi_parts(tithi):
    if not tithi:
        return {"paksha": None, "lunarMonth": None}
    parts = tithi.split()
    paksha = next((p for p in parts if p.lower() in ("shukla", "krishna")), None)
    lunar_month = next((p for p in parts if p.lower() in [m.lower() for m in LUNAR_MONTHS]), None)
    return {
        "paksha": paksha.capitalize() if paksha else None,
        "lunarMonth": lunar_month,
    }


def _estimate_lunar_month(day):
    """The Purnimanta lunar month, from the true panchang.

    This used to count twelve lunation names from a Magha epoch, which cannot
    represent an intercalary month: after the Adhik Jyeshtha of 2026 every
    name ran one place ahead and December 2026 was called Pausha while it was
    still Margashirsha. panchang.lunar_month() finds the lunation that holds a
    real sidereal sankranti, so an Adhik month is the lunation that holds none.
    """
    info = panchang.lunar_month(day)
    return info.get("name") or ""


def _tithi_timing(info):
    """The window a tithi is current in, as the panchang prints it."""
    start, end = info.get("tithi_start"), info.get("tithi_end")
    if not start or not end:
        return None
    return (
        f"{start:%d %b %H:%M} – {end:%d %b %H:%M} IST"
        if start.date() != end.date()
        else f"{start:%H:%M} – {end:%H:%M} IST"
    )


def _tithi_end_label(info, day):
    """`until 06:22 IST (9 Dec)` — the exact end, with the date when it moves."""
    end = info.get("tithi_end")
    if not end:
        return None
    clock = end.strftime("%H:%M")
    if end.date() == day:
        return f"until {clock} IST"
    return f"until {clock} IST ({end.day} {end.strftime('%b')})"


def _kshaya_note(info):
    """Explain a tithi that begins after sunrise and ends before the next one."""
    if not info.get("tithi_kshaya"):
        return None
    # The tithi in force a moment after this one ends is the skipped one.
    start, end, index = panchang.tithi_window(panchang.julian_day(info["tithi_end"]) + 0.0005)
    begins = panchang.datetime_from_jd(start, panchang.IST)
    closes = panchang.datetime_from_jd(end, panchang.IST)
    name = panchang.tithi_name(index)
    return (
        f"{name} is kshaya: it runs {begins:%d %b %H:%M} to "
        f"{closes:%d %b %H:%M} IST and never owns a sunrise, so it is kept "
        f"on the day it begins."
    )


def _engine_day(day):
    """One day's fields straight from the panchang, in the archive's shape."""
    info = panchang.panchang(day)
    key = day.isoformat()
    return {
        "date": key,
        "tithi": f"{info['paksha']} Paksha {info['tithi_name']}",
        "paksha": info["paksha"],
        "lunarDay": info["tithi_name"],
        "lunarMonth": info["month"] or "",
        "amantaMonth": info["amanta_month"] or "",
        "isAdhik": bool(info["adhik"]),
        "sunrise": f"{info['sunrise']:%H:%M}",
        "sunset": f"{info['sunset']:%H:%M}",
        "tithiTiming": _tithi_timing(info),
        "tithiStart": f"{info['tithi_start']:%Y-%m-%dT%H:%M}",
        "tithiEnd": f"{info['tithi_end']:%Y-%m-%dT%H:%M}",
        "nakshatra": info["nakshatra"],
        "nakshatraEnd": f"{info['nakshatra_end']:%H:%M} IST",
        "panchak": bool(info["panchak"]),
        "lunarMonthKashmiri": observances.month_label(info["month"]),
        "pakshaKashmiri": observances.KASHMIRI_PAKSHA.get(info["paksha"], ""),
        "tithiEndLabel": _tithi_end_label(info, day),
        "isKshaya": bool(info["tithi_kshaya"]),
        "kshayaTithi": info["kshaya_tithi"],
        "kshayaNote": _kshaya_note(info),
        "isVriddhi": bool(info["tithi_vriddhi"]),
        "saptarshi": observances.saptarshi_samvat(day),
        "observance": observances.labels_for(key) or None,
    }


# "Prathama" in the older files, "Pratipada" in the panchang: one spelling.
_TITHI_ALIASES = {"prathama": "pratipada"}
# Kashmiri names for the two ends of the fortnight, as they appear in stamps.
_TITHI_WORD_ALIASES = {"punim": "purnima", "mavas": "amavasya", "tsoram": "chaturthi"}


def _stamp_fits(label, info):
    """Does a typed observance still describe the day it is stamped on?

    The editorial stamps in data/calendar2026.json were placed against the old
    wrong tithis, so a stamp that names a month or a tithi is checked against
    the computed one: "Hur Ashtami" on a Saptami, or "Kaw Punim" on a
    Chaturdashi, is a leftover and not printed.
    """
    text = (label or "").lower()
    months = [name.lower() for name in LUNAR_MONTHS]
    named_months = [name for name in months if name in text]
    if named_months and (info["month"] or "").lower() not in named_months:
        return False
    words = {name.lower() for name in panchang.TITHI_NAMES}
    found = {word for word in words if word in text}
    for short, full in _TITHI_WORD_ALIASES.items():
        if short in text:
            found.add(full)
    if not found:
        return True
    current = info["tithi_name"].lower()
    begins = {panchang.tithi_name(index).lower() for index in info["tithi_starts_today"]}
    return current in found or bool(begins & found)


_PLACE_ANCHORED_STAMPS = ("tulamulla", "tulmulla", "khrew")


def _place_anchored_stamp(label):
    text = (label or "").lower()
    return any(word in text for word in _PLACE_ANCHORED_STAMPS)


def _with_curated_observance(date_key, data):
    """Give a 2026 computed row the curated festival name it is missing.

    The multi-year file is the source of truth for the lunar fields, but for
    2026 it carries no editorial observance. The curated file still does, so a
    row without a name borrows it; dates, tithis and 2027-2030 rows are left
    exactly as computed.
    """
    if data is None or not str(date_key).startswith("2026-"):
        return data
    if (data.get("observance") or "").strip():
        return data
    curated = CALENDAR_2026.get(date_key) or {}
    label = (curated.get("observance") or "").strip()
    if not label:
        return data
    merged = dict(data)
    merged["observance"] = label
    return merged


def _same_tithi(stored, computed):
    def normalise(word):
        word = (word or "").lower()
        return _TITHI_ALIASES.get(word, word)
    return normalise(stored) == normalise(computed)


def _lunar_fields(data):
    """Overwrite a day's lunar fields with the true Srinagar panchang.

    The curated JSON carried a tithi, a paksha and a lunar month per day, and
    the page preferred them over anything computed — so a hand-generated file
    decided what the archive printed. They came from a mean synodic month read
    at midnight, and they were wrong by a day across December 2026. The engine
    is now the source of truth for everything astronomical: tithi, paksha,
    lunar day, lunar month, the Adhik flag, sunrise, sunset and nakshatra.

    Editorial fields (significance, customs, the day's name) are kept only when
    the tithi they were written for is still the tithi that day falls on; a
    gloss describing the old, wrong tithi would contradict the corrected label.
    """
    if not isinstance(data, dict):
        return data
    try:
        day = date.fromisoformat(str(data.get("date") or ""))
    except (TypeError, ValueError):
        return data

    engine = _engine_day(day)
    filled = dict(data)
    stored_tithi = data.get("tithi") or ""
    stored_day = next(
        (w for w in stored_tithi.split() if w in calendar_tithi.TITHI_NAMES), None
    )
    for field, value in engine.items():
        filled[field] = value
    info = panchang.panchang(day)
    computed = observances.labels_for(day.isoformat())
    stored = (data.get("observance") or "").strip()
    if computed:
        filled["observance"] = computed
    elif stored and not observances.claimed(stored) and (
        _stamp_fits(stored, info) or _place_anchored_stamp(stored)
    ):
        # An editorial name the rules do not model, still true for this day.
        # A shrine festival is tied to its place and may sit a day either side
        # of the computed tithi, so it is kept by name rather than rejected.
        filled["observance"] = stored
    else:
        filled["observance"] = None
    if stored_day and not _same_tithi(stored_day, engine["lunarDay"]):
        filled["name"] = ""
        filled["significance"] = ""
        filled["customs"] = ""
    return filled


@app.context_processor
def inject_globals():
    today = date.today()
    date_key = today.isoformat()
    day = CALENDAR_2026.get(date_key) if str(today.year) == "2026" else None
    return {
        # The header carries these four as text links; Community and People sit
        # beside the bell as icons; everything else is under "More", so no page
        # depends on the footer to be reachable.
        "primary_nav": ["/", "/stories", "/memories", "/calendar", "/contribute"],
        "nav_links": [
            {"href": "/", "label": "Home"},
            {"href": "/stories", "label": "Stories"},
            {"href": "/memories", "label": "Memories"},
            {"href": "/stories#interviews", "label": "Interviews"},
            {"href": "/community", "label": "Community"},
            {"href": "/people", "label": "People"},
            {"href": "/songs", "label": "Songs & Chants"},
            {"href": "/culture", "label": "Culture"},
            {"href": "/places", "label": "Places"},
            {"href": "/calendar", "label": "Calendar"},
            {"href": "/contribute", "label": "Contribute"},
            {"href": "/rooms", "label": "Family rooms"},
            # The /suggest page takes corrections, not story submissions; the
            # label says so, and /contribute stays the way to send a memory.
            {"href": "/suggest", "label": "Suggest a fix"},
            {"href": "/about", "label": "About & Sources"},
        ],
        "daily_day": _lunar_fields(day) if day else day,
        "daily_today_label": _format_human(today),
        "daily_today_iso": date_key,
        "reaction_emoji": REACTION_EMOJI,
        "current_profile": _nav_profile(),
        "base_url": _base_url(),
        "memory_prompts": PROMPTS,
        # Credit used when a contributor has not agreed to be named publicly.
        "anonymous_credit": ANONYMOUS_CREDIT,
        # Shown on the profile page next to the registration code field.
        "verify_ttl_minutes": VERIFY_CODE_TTL_MINUTES,
    }


_NAV_PROFILE_UNSET = object()


def _nav_profile():
    """Minimal profile for the nav avatar; swallows DB errors at import time."""
    if has_request_context():
        cached = getattr(g, "_nav_profile_value", _NAV_PROFILE_UNSET)
        if cached is not _NAV_PROFILE_UNSET:
            return cached
    try:
        conn = _connect_community()
        try:
            profile = _get_profile(conn, _visitor_id())
        finally:
            conn.close()
        value = dict(profile) if profile else None
    except Exception:
        value = None
    if has_request_context():
        g._nav_profile_value = value
    return value


@app.template_global()
def is_active(link_href, current_path):
    return bool(current_path) and (
        current_path == link_href or current_path.startswith(link_href + "/")
    )


@app.template_filter("timeago")
def timeago(iso_value):
    """Relative time for freshly-created community content."""
    parsed = None
    if isinstance(iso_value, datetime):
        parsed = iso_value
    elif isinstance(iso_value, str):
        # Rows store "...:48.474098Z". Slicing for strptime used to cut the Z
        # off, so every timestamp fell through and rendered as raw ISO text.
        text = iso_value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            for fmt in ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ",
                        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    parsed = datetime.strptime(iso_value.strip(), fmt)
                    break
                except ValueError:
                    continue
    if parsed is None:
        return str(iso_value or "")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    seconds = max(0, (datetime.now(timezone.utc) - parsed).total_seconds())
    if seconds < 60:
        return "just now"
    # int(): total_seconds() is a float, and "1.0 min ago" reads like a bug.
    minutes = int(seconds // 60)
    if minutes < 60:
        return f"{minutes} min ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 7:
        return f"{days}d ago"
    weeks = days // 7
    if weeks < 5:
        return f"{weeks} week{'s' if weeks != 1 else ''} ago"
    return parsed.strftime("%d %b %Y")


# ---------------------------------------------------------------- community DB

COMMUNITY_DB_PATH = DATA_DIR / "community.db"
CONTRIBUTIONS_DB_PATH = DATA_DIR / "contributions.db"


def _sqlite_connect(path):
    """One shared SQLite recipe for local development and the editorial cache.

    WAL lets readers and the single writer work at the same time, busy_timeout
    makes a competing writer wait instead of failing instantly, and
    synchronous=normal is the safe-and-fast pairing for WAL (a crash can lose
    the last commit, never the database). At this scale one process with a few
    threads is plenty — no need for a client/server database.
    """
    conn = sqlite3.connect(path, timeout=SQLITE_BUSY_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma journal_mode=wal")
    conn.execute("pragma busy_timeout=10000")
    conn.execute("pragma synchronous=normal")
    return conn


class _PostgresConnection:
    """Small SQLite-shaped adapter for the app's existing parameterized SQL."""

    def __init__(self, connection, on_close=None):
        self._connection = connection
        self._on_close = on_close
        self._closed = False

    @staticmethod
    def _sql(query):
        query = query.replace("?", "%s")
        query = re.sub(
            r"strftime\('%Y-%m-%dT%H:%M:%fZ','now'\)",
            "to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')",
            query,
            flags=re.IGNORECASE,
        )
        ignored = bool(re.match(r"\s*insert\s+or\s+ignore\s+into\b", query, re.IGNORECASE))
        if ignored:
            query = re.sub(r"insert\s+or\s+ignore\s+into", "insert into", query, count=1, flags=re.IGNORECASE)
            query = query.rstrip().rstrip(";") + " on conflict do nothing"

        # Psycopg parses percent signs even inside SQL string literals when a
        # parameter sequence is supplied. Double them here so PostgreSQL sees
        # one literal percent, while leaving the %s parameters added above intact.
        escaped = []
        in_string = False
        index = 0
        while index < len(query):
            char = query[index]
            if char == "'":
                escaped.append(char)
                if in_string and index + 1 < len(query) and query[index + 1] == "'":
                    escaped.append("'")
                    index += 2
                    continue
                in_string = not in_string
            elif char == "%" and in_string:
                escaped.append("%%")
            else:
                escaped.append(char)
            index += 1
        query = "".join(escaped)
        return query

    def execute(self, query, parameters=None):
        # search_path is set once per connection in _pg_raw_acquire. Running a
        # SET before every statement doubled the round trips to a remote
        # database, which was most of the page-load delay.
        return self._connection.execute(self._sql(query), parameters or ())

    def executescript(self, script):
        cursor = None
        for statement in re.split(r";\s*(?:\r?\n|$)", script):
            statement = re.sub(r"(?m)^\s*--.*?$", "", statement).strip()
            if statement:
                cursor = self.execute(statement)
        return cursor

    def commit(self):
        self._connection.commit()

    def rollback(self):
        self._connection.rollback()

    def close(self):
        """End the unit of work. Handing the raw connection back is the caller's
        business — see _pg_raw_release."""
        if self._closed:
            return
        self._closed = True
        raw, self._connection = self._connection, None
        if raw is None:
            return
        if self._on_close is not None:
            self._on_close(raw)
        else:
            raw.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def _postgres_schema_script():
    script = COMMUNITY_SCHEMA.replace(
        "integer primary key autoincrement",
        "integer generated by default as identity primary key",
    )
    script = re.sub(
        r"strftime\('%Y-%m-%dT%H:%M:%fZ','now'\)",
        "to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')",
        script,
        flags=re.IGNORECASE,
    )
    return script + """
    create table if not exists story_contributions (
        id text primary key,
        created_at text not null default (to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.MS\"Z\"')),
        status text not null default 'submitted',
        contributor_name text not null,
        email text,
        story_title text not null,
        category text not null,
        contribution_type text not null default 'memory',
        story_text text not null,
        location text,
        time_period text,
        occasion text,
        lyrics text,
        meaning_notes text,
        contributor_attribution text,
        submission_consent integer not null,
        publication_consent integer not null,
        publication_permission integer not null,
        public_text text,
        internal_notes text,
        credited_as text,
        attribution_ok integer not null default 0,
        raw_source_ref text,
        image_path text,
        image_paths text,
        photo_path text,
        photo_caption text,
        include_name integer not null default 1,
        include_handle integer not null default 0,
        contributor_handle text,
        contributor_visitor_id text
    );
    create index if not exists idx_contributions_created_at on story_contributions(created_at desc);
    """


_POSTGRES_BACKOFF_UNTIL = 0.0


def _postgres_allowed():
    """Skip Postgres for a short window after a failure instead of retrying per request.

    A wrong DATABASE_URL must not turn into one connection attempt per page view:
    Supabase blocks a host after repeated authentication failures, and every
    attempt costs the visitor the full connect timeout.
    """
    return time.time() >= _POSTGRES_BACKOFF_UNTIL


def _postgres_failed(exc):
    global _POSTGRES_BACKOFF_UNTIL
    _POSTGRES_BACKOFF_UNTIL = time.time() + 60
    app.logger.error(
        "Postgres unavailable (%s: %s); serving the archive from the local store "
        "for the next 60s. Check DATABASE_URL — the Session pooler user must be "
        "postgres.<project-ref>, with the current database password.",
        exc.__class__.__name__,
        str(exc).splitlines()[0] if str(exc) else "no detail",
    )


# --- Postgres connection reuse -------------------------------------------------
# Every request used to open a brand-new connection to the pooler: TCP, TLS and a
# password handshake before the first query could run. A connection is expensive
# to build and cheap to keep, so a finished request hands its raw connection back
# and the next request on the same thread picks it up.
_PG_IDLE = threading.local()
PG_POOL_ENABLED = _int_env("PG_POOL", 1) != 0
# One per thread: that is what a request needs, and it keeps the total under
# Supabase's session-pooler client limit however many threads waitress runs.
PG_POOL_MAX_PER_THREAD = max(0, _int_env("PG_POOL_MAX", 1))


def _pg_idle_bucket():
    bucket = getattr(_PG_IDLE, "connections", None)
    if bucket is None:
        bucket = []
        _PG_IDLE.connections = bucket
    return bucket


# A warm connection is used straight away; only one that sat idle long enough
# for the pooler to drop it needs a liveness probe. Probing on every checkout
# added a useless round trip to every request.
_PG_PROBE_IDLE_SECONDS = 30.0


def _pg_new_connection(psycopg, dict_row):
    """Open one connection and set its private search path for the session."""
    raw = psycopg.connect(DATABASE_URL, row_factory=dict_row, connect_timeout=10)
    try:
        raw.execute("set search_path to appdata")
        raw.commit()
    except Exception:
        try:
            raw.close()
        except Exception:
            pass
        raise
    return raw


def _pg_raw_acquire(psycopg, dict_row):
    """A live raw connection: this thread's idle one when it still works."""
    if not PG_POOL_ENABLED:
        return _pg_new_connection(psycopg, dict_row)
    bucket = _pg_idle_bucket()
    now = time.time()
    while bucket:
        item = bucket.pop()
        raw, last_used = item if isinstance(item, tuple) else (item, 0.0)
        try:
            if raw.closed or raw.broken:
                raise RuntimeError("stale connection")
            if now - last_used > _PG_PROBE_IDLE_SECONDS:
                raw.execute("select 1")
                raw.rollback()
            return raw
        except Exception:
            try:
                raw.close()
            except Exception:
                pass
    return _pg_new_connection(psycopg, dict_row)


def _pg_raw_release(raw):
    """Return one finished connection to the pool, or throw it away."""
    if raw is None:
        return
    if not PG_POOL_ENABLED:
        try:
            raw.close()
        except Exception:
            pass
        return
    try:
        if raw.closed or raw.broken:
            return
        # Roll back only an open transaction: an idle connection has nothing to
        # clear, and a needless ROLLBACK is another network round trip.
        status = getattr(getattr(raw, "info", None), "transaction_status", None)
        if status is None:
            raw.close()
            return
        if status != 0:
            raw.rollback()
    except Exception:
        try:
            raw.close()
        except Exception:
            pass
        return
    bucket = _pg_idle_bucket()
    if len(bucket) >= PG_POOL_MAX_PER_THREAD:
        try:
            raw.close()
        except Exception:
            pass
        return
    bucket.append((raw, time.time()))


class _RequestConnection:
    """A per-request view of one shared Postgres connection.

    close() is deliberately a no-op: the navbar, the route and every nested
    helper use the same authenticated socket, and teardown_appcontext releases
    it once. Each checkout otherwise cost a probe plus a rollback round trip.
    """

    __slots__ = ("_conn",)

    def __init__(self, conn):
        object.__setattr__(self, "_conn", conn)

    def __getattr__(self, name):
        return getattr(object.__getattribute__(self, "_conn"), name)

    def close(self):
        return None


def _request_connection():
    """The one Postgres connection this request uses, or None to fall back."""
    conn = g.get("_pg_request_conn")
    if conn is not None:
        return conn
    if g.get("_pg_request_failed"):
        return None
    conn = _supabase_connect_with_retry()
    if conn is None:
        g._pg_request_failed = True
        return None
    g._pg_request_conn = conn
    return conn


@app.teardown_appcontext
def _release_request_connection(exc):
    conn = g.pop("_pg_request_conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass


def _shared_postgres():
    """One connection per request (shared), or a fresh one outside a request."""
    if not DATABASE_URL or not _postgres_allowed():
        return None
    if not has_request_context():
        return _supabase_connect_with_retry()
    conn = _request_connection()
    return _RequestConnection(conn) if conn is not None else None


def _postgres_connect():
    """Open the private Supabase Postgres schema when DATABASE_URL is configured."""
    global _POSTGRES_SCHEMA_READY
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError("Install psycopg[binary] to use DATABASE_URL storage.") from exc

    raw = _pg_raw_acquire(psycopg, dict_row)
    conn = _PostgresConnection(raw, on_close=_pg_raw_release)
    try:
        if not _POSTGRES_SCHEMA_READY:
            with _POSTGRES_SCHEMA_LOCK:
                if not _POSTGRES_SCHEMA_READY:
                    raw.execute("create schema if not exists appdata")
                    raw.execute("revoke all on schema appdata from public, anon, authenticated")
                    conn.executescript(_postgres_schema_script())
                    # The social feed tables, created after the first schema shipped.
                    # Every timestamp column carries a real UTC default: an empty
                    # string would sort and render as no date at all.
                    conn.executescript(
                        "create table if not exists appdata.community_posts ("
                        "id text primary key, visitor_id text not null, body text not null, topic text,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}));"
                        "create index if not exists idx_community_posts_created on appdata.community_posts(created_at desc);"
                        "create index if not exists idx_community_posts_visitor on appdata.community_posts(visitor_id);"
                        "create table if not exists appdata.post_likes ("
                        "post_id text not null, visitor_id text not null,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}),"
                        "primary key (post_id, visitor_id));"
                        "create table if not exists appdata.post_comments ("
                        "id text primary key, post_id text not null, visitor_id text not null default '',"
                        "author_name text not null, body text not null,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}));"
                        "create index if not exists idx_post_comments_post on appdata.post_comments(post_id, created_at);"
                        "create table if not exists appdata.post_comment_likes ("
                        "comment_id text not null, visitor_id text not null,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}),"
                        "primary key (comment_id, visitor_id));"
                        "create index if not exists idx_post_comment_likes_comment on appdata.post_comment_likes(comment_id);"
                        "create table if not exists appdata.notifications ("
                        "id text primary key, recipient_key text not null, actor_key text not null,"
                        "kind text not null, post_id text, excerpt text,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}), read_at text);"
                        "create index if not exists idx_notifications_recipient on appdata.notifications(recipient_key, created_at desc);"
                    )
                    conn.executescript("alter table appdata.community_posts add column if not exists topic text;")
                    # Columns added after the conversation panel shipped: a reply
                    # can point at the comment it answers, and each reply can be
                    # liked on its own.
                    conn.executescript(
                        "alter table appdata.post_comments add column if not exists parent_id text;"
                        "create index if not exists idx_post_comments_parent on appdata.post_comments(parent_id);"
                        "create table if not exists appdata.post_comment_likes ("
                        "comment_id text not null, visitor_id text not null,"
                        f"created_at text not null default ({PG_TIMESTAMP_DEFAULT}),"
                        "primary key (comment_id, visitor_id));"
                        "create index if not exists idx_post_comment_likes_comment on appdata.post_comment_likes(comment_id);"
                    )
                    # Databases created by an earlier release kept the empty-string
                    # default. Writes now pass a timestamp, but repairing the default
                    # keeps any other insert path honest too.
                    conn.executescript(
                        "alter table appdata.community_posts"
                        f" alter column created_at set default ({PG_TIMESTAMP_DEFAULT});"
                        "alter table appdata.post_likes"
                        f" alter column created_at set default ({PG_TIMESTAMP_DEFAULT});"
                        "alter table appdata.post_comments"
                        f" alter column created_at set default ({PG_TIMESTAMP_DEFAULT});"
                        "alter table appdata.notifications"
                        f" alter column created_at set default ({PG_TIMESTAMP_DEFAULT});"
                    )
                    # Rows written while the default was blank carry no date at all;
                    # stamp them once so they sort and render like every other post.
                    conn.executescript(
                        "update appdata.community_posts"
                        f" set created_at = ({PG_TIMESTAMP_DEFAULT}) where created_at = '';"
                        "update appdata.post_likes"
                        f" set created_at = ({PG_TIMESTAMP_DEFAULT}) where created_at = '';"
                        "update appdata.post_comments"
                        f" set created_at = ({PG_TIMESTAMP_DEFAULT}) where created_at = '';"
                        "update appdata.notifications"
                        f" set created_at = ({PG_TIMESTAMP_DEFAULT}) where created_at = '';"
                    )
                    # Columns added after the first schema was created.
                    conn.executescript(
                        "alter table appdata.profiles add column if not exists gotra text;"
                        "alter table appdata.profiles add column if not exists bhairav text;"
                        "alter table appdata.profiles add column if not exists show_gotra integer not null default 0;"
                        "alter table appdata.profiles add column if not exists show_bhairav integer not null default 0;"
                        "alter table appdata.profiles add column if not exists isht_deity text;"
                        "alter table appdata.profiles add column if not exists show_isht_deity integer not null default 0;"
                        "alter table appdata.profiles add column if not exists kuldevi text;"
                        "alter table appdata.profiles add column if not exists show_kuldevi integer not null default 0;"
                        "alter table appdata.profiles add column if not exists social_links text;"
                        "alter table appdata.profiles add column if not exists show_social_links integer not null default 0;"
                        "alter table appdata.profiles add column if not exists avatar_path text;"
                        "alter table appdata.profiles add column if not exists created_at text;"
                        "alter table appdata.profiles add column if not exists is_hidden integer not null default 0;"
                        "alter table appdata.profiles add column if not exists muted_until text;"
                        "alter table appdata.profiles add column if not exists is_flagged integer not null default 0;"
                        "alter table appdata.profiles add column if not exists flagged_at text;"
                        "alter table appdata.profiles add column if not exists moderation_reason text;"
                        "alter table appdata.story_contributions add column if not exists image_path text;"
                        "alter table appdata.story_contributions add column if not exists image_paths text;"
                        "alter table appdata.story_contributions add column if not exists photo_path text;"
                        "alter table appdata.story_contributions add column if not exists photo_caption text;"
                        "alter table appdata.story_contributions add column if not exists include_name integer not null default 1;"
                        "alter table appdata.story_contributions add column if not exists include_handle integer not null default 0;"
                        "alter table appdata.story_contributions add column if not exists contributor_handle text;"
                        "alter table appdata.story_contributions add column if not exists contributor_visitor_id text;"
                        "alter table appdata.story_contributions add column if not exists contribution_type text not null default 'memory';"
                        "alter table appdata.story_contributions add column if not exists occasion text;"
                        "alter table appdata.story_contributions add column if not exists lyrics text;"
                        "alter table appdata.story_contributions add column if not exists meaning_notes text;"
                        "alter table appdata.story_contributions add column if not exists contributor_attribution text;"
                        "alter table appdata.published_stories add column if not exists image_paths text;"
                    )
                    # Existing demo rows were inserted before is_hidden existed.
                    # Hide them once on boot so the homepage and member lists drop
                    # them without touching real accounts.
                    conn.execute(DEMO_PROFILE_HIDE_SQL, DEMO_PROFILE_HIDE_PARAMS)
                    raw.execute(
                        "revoke all on all tables in schema appdata from public, anon, authenticated"
                    )
                    raw.commit()
                    _POSTGRES_SCHEMA_READY = True
        return conn
    except Exception:
        try:
            raw.rollback()
        except Exception:
            pass
        finally:
            try:
                raw.close()
            except Exception:
                pass
        raise


def _supabase_connect_with_retry():
    """Return a live Supabase Postgres connection, retrying once on failure.

    A single failed request or Render cold-start timeout must not stay stuck as
    a permanent "disconnected" state. The reconnect backoff is time-based (60s),
    stale pooled sockets are dropped, and every call tries one fresh connection
    before giving up. Full exception detail goes to the Render logs.
    """
    last_exc = None
    for attempt in (1, 2):
        try:
            return _postgres_connect()
        except Exception as exc:  # unreachable, bad password, pooler refusal
            last_exc = exc
            first_line = str(exc).splitlines()[0] if str(exc) else "no detail"
            app.logger.error(
                "Supabase Postgres connection attempt %d/2 failed (%s: %s)",
                attempt, exc.__class__.__name__, first_line,
            )
            _pg_drop_idle_connections()
    app.logger.error(
        "Supabase Postgres connection failed after retry: %s: %s",
        last_exc.__class__.__name__ if last_exc is not None else "Error",
        last_exc,
        exc_info=(type(last_exc), last_exc, last_exc.__traceback__)
        if last_exc is not None else None,
    )
    if last_exc is not None:
        _postgres_failed(last_exc)
    return None


TRINITY_DB_PATH = DATA_DIR / "trinity.db"
TRINITY_TABLE_COLUMNS = {
    "stories": {"id": "text primary key", "title": "text not null", "contributor": "text not null", "snippet": "text not null", "region": "text not null", "tags": "text not null", "read_time": "integer not null"},
    "places": {"id": "text primary key", "name": "text not null", "kashmiri_name": "text not null", "category": "text not null", "description": "text not null", "coordinates": "text not null"},
    "calendar": {"id": "text primary key", "festival_name": "text not null", "gregorian_date": "text not null", "lunar_tithi": "text not null", "significance": "text not null", "ritual_items": "text not null"},
}


# Bump this whenever seed_data.py is corrected. The seeder upserts the seed into
# the tables once per version, so edits in the dataset reach a database that was
# already populated without hand-deleting trinity.db.
TRINITY_SEED_VERSION = "6"


def init_trinity_db():
    """Create the three editorial archive tables and apply the current seed."""
    conn = _sqlite_connect(TRINITY_DB_PATH)
    try:
        for table, columns in TRINITY_TABLE_COLUMNS.items():
            ddl = ", ".join(f'"{name}" {definition}' for name, definition in columns.items())
            conn.execute(f'create table if not exists "{table}" ({ddl})')
        conn.execute('create table if not exists "seed_meta" (key text primary key, value text not null)')
        _ensure_correction_table(conn)
        applied = conn.execute("select value from seed_meta where key = 'version'").fetchone()
        if applied is not None and applied[0] == TRINITY_SEED_VERSION:
            return
        for table, records in (("stories", TRINITY_STORY_SEED), ("places", TRINITY_PLACE_SEED), ("calendar", TRINITY_CALENDAR_SEED)):
            names = list(TRINITY_TABLE_COLUMNS[table])
            placeholders = ", ".join("?" for _ in names)
            updates = ", ".join(f'"{name}" = excluded."{name}"' for name in names if name != "id")
            sql = (
                f'insert into "{table}" ({", ".join(names)}) values ({placeholders}) '
                f'on conflict("id") do update set {updates}'
            )
            for record in records:
                values = [json.dumps(record[name], ensure_ascii=False) if isinstance(record[name], (list, dict)) else record[name] for name in names]
                conn.execute(sql, values)
            drop_ids = [record["id"] for record in records]
            if drop_ids:
                marks = ", ".join("?" for _ in drop_ids)
                conn.execute(f'delete from "{table}" where "id" not in ({marks})', drop_ids)
        _reapply_approved_corrections(conn)
        conn.execute("insert or replace into seed_meta (key, value) values ('version', ?)", (TRINITY_SEED_VERSION,))
        conn.commit()
    finally:
        conn.close()


def _trinity_records(table):
    init_trinity_db()
    conn = _sqlite_connect(TRINITY_DB_PATH)
    try:
        records = [dict(row) for row in conn.execute(f'select * from "{table}" order by rowid')]
        for record in records:
            for field in ("tags", "ritual_items"):
                if field in record:
                    record[field] = json.loads(record[field])
        return records
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Correction suggestions — readers propose, keepers decide
# ---------------------------------------------------------------------------
# Families often know a name, a date or a place better than the archive does.
# A suggestion is written to its own table and stays invisible to readers until
# a keeper approves it on the review desk. Approval writes the wording into the
# archive table and records it here, so a later re-seed re-applies the approved
# correction instead of silently reverting it.

SUGGESTION_TARGETS = {
    "stories": {
        "label": "Story",
        "name_field": "title",
        "fields": {
            "title": "Title",
            "contributor": "Recorded from",
            "snippet": "Summary",
            "region": "Region",
        },
    },
    "places": {
        "label": "Place",
        "name_field": "name",
        "fields": {
            "name": "Name",
            "kashmiri_name": "Kashmiri name",
            "category": "Category",
            "description": "Description",
            "coordinates": "Coordinates",
        },
    },
    "calendar": {
        "label": "Calendar entry",
        "name_field": "festival_name",
        "fields": {
            "festival_name": "Festival name",
            "gregorian_date": "Gregorian date",
            "lunar_tithi": "Lunar tithi",
            "significance": "Significance",
        },
    },
}
SUGGESTION_MAX_LENGTH = 4000
SUGGESTION_RATE_LIMIT = _int_env("SUGGESTION_RATE_LIMIT", 10)
SUGGESTION_RATE_WINDOW_MIN = _int_env("SUGGESTION_RATE_WINDOW_MIN", 60)


def _ensure_correction_table(conn):
    conn.execute(
        """
        create table if not exists correction_suggestions (
            id text primary key,
            created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            status text not null default 'pending',
            target_table text not null,
            target_id text not null,
            target_label text not null,
            field_name text not null,
            current_value text,
            suggested_value text not null,
            rationale text,
            contributor_name text not null,
            email text,
            reviewed_at text
        )
        """
    )


def _apply_correction(conn, suggestion):
    """Write one approved suggestion into the archive table it refers to."""
    spec = SUGGESTION_TARGETS.get(suggestion["target_table"])
    if spec is None or suggestion["field_name"] not in spec["fields"]:
        return False
    table = suggestion["target_table"]
    field = suggestion["field_name"]
    changed = conn.execute(
        'update "%s" set "%s" = ? where "id" = ?' % (table, field),
        (suggestion["suggested_value"], suggestion["target_id"]),
    ).rowcount
    return bool(changed)


def _reapply_approved_corrections(conn):
    """A re-seed must not quietly undo a correction a keeper approved."""
    approved = []
    if DATABASE_URL and _postgres_allowed():
        try:
            store = _connect_corrections()
            try:
                approved = store.execute(
                    "select * from correction_suggestions where status = 'approved' order by created_at"
                ).fetchall()
            finally:
                store.close()
        except Exception:
            app.logger.warning("could not read approved corrections", exc_info=True)
    if not approved:
        # SQLite mode: the suggestions sit in the same file as the archive, and
        # the seeder already holds that connection open. A second writer here
        # would only race the seeder's uncommitted transaction.
        approved = conn.execute(
            "select * from correction_suggestions where status = 'approved' order by created_at"
        ).fetchall()
    for suggestion in approved:
        _apply_correction(conn, suggestion)


def _suggestion_entries():
    entries = []
    for table, spec in SUGGESTION_TARGETS.items():
        for record in _trinity_records(table):
            entries.append({
                "value": "%s:%s" % (table, record["id"]),
                "table": table,
                "table_label": spec["label"],
                "label": record.get(spec["name_field"]) or record["id"],
            })
    return entries


def _suggestion_split_target(raw):
    """'places:martand' -> ('places', 'martand'); (None, None) when unknown."""
    table, _, target_id = (raw or "").partition(":")
    if table not in SUGGESTION_TARGETS or not target_id:
        return None, None
    for record in _trinity_records(table):
        if record["id"] == target_id:
            return table, target_id
    return None, None


def _suggestion_current(table, target_id):
    for record in _trinity_records(table):
        if record["id"] == target_id:
            return {field: record.get(field) for field in SUGGESTION_TARGETS[table]["fields"]}
    return None


def _connect_corrections(require_postgres=False):
    """Postgres when it is configured and reachable, else the local trinity.db.

    Reader suggestions used to live only in trinity.db, which a Render redeploy
    wipes — every pending correction and every keeper approval went with it. This
    uses the shared per-request Postgres connection, including the sixty-second
    backoff that keeps one bad DATABASE_URL from costing each request a connect
    timeout.

    A write that must reach Supabase passes ``require_postgres=True``: when
    DATABASE_URL is configured but Postgres is unavailable, it raises instead
    of quietly saving into the ephemeral local file and redirecting as if the
    suggestion had been stored.
    """
    if DATABASE_URL:
        if _postgres_allowed():
            conn = _shared_postgres()
            if conn is not None:
                return conn
        if require_postgres:
            raise RuntimeError("Postgres is unavailable for correction storage.")
    conn = _sqlite_connect(TRINITY_DB_PATH)
    _ensure_correction_table(conn)
    return conn


def _store_correction_suggestion(
    identifier, table, target_id, target_label, field_name, current_value,
    suggested_value, rationale, contributor_name, email,
):
    """Commit one reader correction to the durable correction store."""
    conn = None
    try:
        conn = _connect_corrections(require_postgres=True)
        conn.execute(
            """insert into correction_suggestions
               (id, target_table, target_id, target_label, field_name,
                current_value, suggested_value, rationale, contributor_name, email)
               values (?,?,?,?,?,?,?,?,?,?)""",
            (
                identifier, table, target_id, target_label, field_name,
                current_value, suggested_value, rationale, contributor_name, email,
            ),
        )
        conn.commit()
    except Exception:
        if conn is not None:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    finally:
        if conn is not None:
            conn.close()


def _correction_suggestions(limit=60):
    """Pending suggestions first, then the most recently decided ones."""
    conn = _connect_corrections()
    try:
        rows = [dict(row) for row in conn.execute(
            """select * from correction_suggestions
               order by case status when 'pending' then 0 else 1 end, created_at desc
               limit ?""",
            (limit,),
        )]
        pending = conn.execute(
            "select count(*) n from correction_suggestions where status = 'pending'"
        ).fetchone()["n"]
        conn.commit()
    finally:
        conn.close()
    for row in rows:
        spec = SUGGESTION_TARGETS.get(row["target_table"], {})
        row["field_label"] = spec.get("fields", {}).get(row["field_name"], row["field_name"])
        row["kind_label"] = spec.get("label", row["target_table"])
    return rows, pending


def _connect_community():
    conn = _shared_postgres()
    if conn is not None:
        return conn
    if DATABASE_URL and has_request_context() and _is_strict_database_path(request.path):
        raise DatabaseUnavailable()
    conn = _sqlite_connect(COMMUNITY_DB_PATH)
    conn.executescript(COMMUNITY_SCHEMA)
    if not getattr(_connect_community, "_linked", False):
        for ddl in (
            "alter table comments add column visitor_id text not null default ''",
            "alter table published_stories add column author_handle text",
            "alter table published_stories add column image_paths text",
            "alter table published_stories add column original_pdf_available integer not null default 0",
            "alter table profiles add column email_reminders integer not null default 0",
            "alter table profiles add column phone text",
            "alter table profiles add column email_verified integer not null default 0",
            "alter table profiles add column password_hash text",
            "alter table profiles add column gotra text",
            "alter table profiles add column bhairav text",
                        "alter table profiles add column show_gotra integer not null default 0",
            "alter table profiles add column show_bhairav integer not null default 0",
            "alter table profiles add column isht_deity text",
            "alter table profiles add column show_isht_deity integer not null default 0",
            "alter table profiles add column kuldevi text",
            "alter table profiles add column show_kuldevi integer not null default 0",
            "alter table profiles add column social_links text",
            "alter table profiles add column show_social_links integer not null default 0",
            "alter table profiles add column avatar_path text",
            "alter table profiles add column created_at text",
            "alter table profiles add column is_hidden integer not null default 0",
            "alter table profiles add column muted_until text",
            "alter table profiles add column is_flagged integer not null default 0",
            "alter table profiles add column flagged_at text",
            "alter table profiles add column moderation_reason text",
            "alter table community_posts add column topic text",
            "alter table post_comments add column parent_id text",
            "alter table signin_codes add column requested_ip text",
        ):
            try:
                conn.execute(ddl)
            except sqlite3.OperationalError:
                pass  # column already exists
        # Existing demo rows were inserted before is_hidden existed. Hide them
        # once on boot so the homepage and member lists drop them without
        # touching real accounts.
        conn.execute(DEMO_PROFILE_HIDE_SQL, DEMO_PROFILE_HIDE_PARAMS)
        conn.commit()
        _connect_community._linked = True
    return conn


def _connect_contributions():
    conn = _shared_postgres()
    if conn is not None:
        return conn
    if DATABASE_URL and has_request_context() and _is_strict_database_path(request.path):
        raise DatabaseUnavailable()
    conn = _sqlite_connect(CONTRIBUTIONS_DB_PATH)
    conn.execute(
        """
        create table if not exists story_contributions (
            id text primary key,
            created_at text not null default (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
            status text not null default 'submitted',
            contributor_name text not null,
            email text,
            story_title text not null,
            category text not null,
            contribution_type text not null default 'memory',
            story_text text not null,
            location text,
            time_period text,
            occasion text,
            lyrics text,
            meaning_notes text,
            contributor_attribution text,
            submission_consent integer not null,
            publication_consent integer not null,
            publication_permission integer not null,
            public_text text,
            internal_notes text,
            credited_as text,
            attribution_ok integer not null default 0,
            raw_source_ref text,
            image_path text,
            image_paths text,
            photo_path text,
            photo_caption text,
            include_name integer not null default 1,
            include_handle integer not null default 0,
            contributor_handle text,
            contributor_visitor_id text,
            source_doc_name text,
            source_doc_url text,
            original_pdf_available integer not null default 0
        )
        """
    )
    # Columns added after the first release; private source material and the
    # reviewer's own notes stay in this local, admin-only database.
    if not getattr(_connect_contributions, "_linked", False):
        for ddl in (
            "alter table story_contributions add column public_text text",
            "alter table story_contributions add column internal_notes text",
            "alter table story_contributions add column credited_as text",
            "alter table story_contributions add column attribution_ok integer not null default 0",
            "alter table story_contributions add column raw_source_ref text",
            "alter table story_contributions add column image_path text",
            "alter table story_contributions add column image_paths text",
            "alter table story_contributions add column photo_path text",
            "alter table story_contributions add column photo_caption text",
            "alter table story_contributions add column include_name integer not null default 1",
            "alter table story_contributions add column include_handle integer not null default 0",
            "alter table story_contributions add column contributor_handle text",
            "alter table story_contributions add column contributor_visitor_id text",
            "alter table story_contributions add column contribution_type text not null default 'memory'",
            "alter table story_contributions add column occasion text",
            "alter table story_contributions add column lyrics text",
            "alter table story_contributions add column meaning_notes text",
            "alter table story_contributions add column contributor_attribution text",
            "alter table story_contributions add column source_doc_name text",
            "alter table story_contributions add column source_doc_url text",
            "alter table story_contributions add column original_pdf_available integer not null default 0",
        ):
            try:
                conn.execute(ddl)
            except sqlite3.OperationalError:
                pass  # column already exists
        _connect_contributions._linked = True
    return conn


def _slugify(title):
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return slug[:80] or "story"


def _unique_slug(conn, title):
    base = _slugify(title)
    slug, n = base, 2
    while conn.execute("select 1 from published_stories where slug = ?", (slug,)).fetchone():
        slug = f"{base}-{n}"
        n += 1
    return slug


def _excerpt_of(text, limit=190):
    first = re.split(r"\n\s*\n", text.strip())[0].strip()
    flat = re.sub(r"\s+", " ", first)
    if len(flat) <= limit:
        return flat
    cut = flat[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:") + "…"


ANONYMOUS_CREDIT = "From the archive desk"


def _row_get(row, key, default=None):
    """Read a column if this row has it (databases written before the column
    existed simply return the default)."""
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


def _public_text_for(row):
    """Only ever the reviewer-approved public text; the raw source stays private."""
    edited = (_row_get(row, "public_text") or "").strip()
    return edited or row["story_text"]


def _attribution_for(row, resolved_handle=None):
    """The name and handle a published story may show, following the checkboxes.

    Name-only keeps the handle private, handle-only replaces the name with the
    @handle, and both keeps the name plus the handle. If neither can be shown
    the story is published as Anonymous.
    """
    include_name = bool(_row_get(row, "include_name", 1))
    include_handle = bool(_row_get(row, "include_handle", 0))
    handle = resolved_handle if resolved_handle is not None else _row_get(row, "contributor_handle")
    handle = str(handle or "").strip().lstrip("@").lower()
    if not include_handle:
        handle = ""
    name = ""
    if include_name:
        name = ((_row_get(row, "credited_as") or "").strip()
                or (row["contributor_name"] or "").strip())
    if include_name and handle:
        return (name or "Anonymous"), handle
    if include_name:
        return (name or "Anonymous"), None
    if handle:
        return "@" + handle, handle
    return "Anonymous", None


def _public_credit_for(row, resolved_handle=None):
    return _attribution_for(row, resolved_handle)[0]


def _image_paths_for(row):
    """Read the new image list while keeping older single-image rows working."""
    paths = []
    raw = _row_get(row, "image_paths")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            parsed = []
        if isinstance(parsed, list):
            paths.extend(
                value.strip() for value in parsed
                if isinstance(value, str) and value.strip() and IMAGE_PATH_RE.fullmatch(value.strip())
            )
    legacy = _row_get(row, "image_path")
    if isinstance(legacy, str) and legacy.strip() and IMAGE_PATH_RE.fullmatch(legacy.strip()):
        if legacy.strip() not in paths:
            paths.insert(0, legacy.strip())
    return list(dict.fromkeys(paths))[:MAX_CONTRIBUTION_IMAGES]


def _submission_image_paths(row):
    """Every photograph a submission carried, the legacy single path included."""
    paths = list(_image_paths_for(row))
    photo = _row_get(row, "photo_path")
    if isinstance(photo, str) and CONTRIBUTION_PHOTO_PATH_RE.fullmatch(photo.strip()):
        if photo.strip() not in paths:
            paths.append(photo.strip())
    raw = _row_get(row, "image_paths")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            parsed = []
        if isinstance(parsed, list):
            for value in parsed:
                if (
                    isinstance(value, str)
                    and IMAGE_PATH_RE.fullmatch(value.strip())
                    and value.strip() not in paths
                ):
                    paths.append(value.strip())
    return paths


def _public_fields_for(row, resolved_handle=None):
    """The complete set of fields allowed to appear on the public archive.

    Private source material (contributor email, the raw submission text, the
    reviewer's notes and any recording reference) is deliberately absent.
    """
    body = _public_text_for(row)
    author_name, author_handle = _attribution_for(row, resolved_handle)
    return {
        "title": row["story_title"],
        "category": row["category"],
        "excerpt": _excerpt_of(body),
        "body": body,
        "author_name": author_name,
        "author_handle": author_handle,
        "location": row["location"],
        "time_period": row["time_period"],
        "image_path": next(iter(_image_paths_for(row)), None),
        "image_paths": json.dumps(_image_paths_for(row)),
    }


def _publish_submission(contribution_row):
    """Copy an approved submission into the public community archive.

    Only the fields from ``_public_fields_for`` cross over, so raw interview
    material, emails and reviewer notes can never reach /stories by accident.
    """
    conn = _connect_community()
    try:
        resolved_handle = (_row_get(contribution_row, "contributor_handle") or "").strip().lstrip("@").lower()
        if not resolved_handle and _as_bool(_row_get(contribution_row, "include_handle", 0)):
            visitor_id = (_row_get(contribution_row, "contributor_visitor_id") or "").strip()
            match = None
            if visitor_id:
                match = conn.execute(
                    "select handle from profiles where visitor_id = ?"
                    " and is_hidden = 0 limit 1",
                    (visitor_id,),
                ).fetchone()
            if match is None:
                email = (_row_get(contribution_row, "email") or "").strip().lower()
                if email:
                    match = conn.execute(
                        "select handle from profiles where lower(trim(email)) = ?"
                        " and is_hidden = 0 limit 1",
                        (email,),
                    ).fetchone()
            if match and match["handle"]:
                resolved_handle = match["handle"].strip().lstrip("@").lower()
        fields = _public_fields_for(contribution_row, resolved_handle)
        existing = conn.execute(
            "select slug from published_stories where contribution_id = ?",
            (contribution_row["id"],),
        ).fetchone()
        if existing:
            conn.execute(
                """update published_stories set title = ?, category = ?, excerpt = ?,
                   body = ?, author_name = ?, author_handle = ?, location = ?, time_period = ?,
                   image_path = ?, image_paths = ?
                   where contribution_id = ?""",
                (
                    fields["title"], fields["category"], fields["excerpt"],
                    fields["body"], fields["author_name"], fields["author_handle"],
                    fields["location"], fields["time_period"], fields["image_path"],
                    fields["image_paths"], contribution_row["id"],
                ),
            )
            conn.commit()
            return existing["slug"]
        slug = _unique_slug(conn, contribution_row["story_title"])
        conn.execute(
            """insert into published_stories
               (slug, contribution_id, title, category, excerpt, body, author_name, author_handle,
                location, time_period, image_path, image_paths, published_at)
               values (?,?,?,?,?,?,?,?,?,?,?,?, strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
            (
                slug, contribution_row["id"], fields["title"], fields["category"],
                fields["excerpt"], fields["body"], fields["author_name"], fields["author_handle"],
                fields["location"], fields["time_period"], fields["image_path"], fields["image_paths"],
            ),
        )
        conn.commit()
        return slug
    finally:
        conn.close()


def _notify_contributor_published(row, slug):
    """Tell a contributor their memory is live — once, and only if they left an address.

    This closes the loop that otherwise ends at the review desk: someone submits,
    hears nothing, and never comes back. The email carries only the public link,
    never the private source text or the keeper's notes.
    """
    email = (_row_get(row, "email") or "").strip()
    if not email or "@" not in email:
        return
    link = f"{_base_url()}/stories/{slug}"
    subject = "Your memory is live in Satisar Archives"
    body = "\n".join([
        f"Hello {(row['contributor_name'] or 'there').split()[0]},",
        "",
        f"The memory you shared — “{row['story_title']}” — is now published:",
        link,
        "",
        f"It appears as: {_public_credit_for(row)}",
        "",
        "Reactions and replies on that page are other people remembering with you.",
        "If you would rather it came down, reply to this email and the archive desk",
        "will withdraw it — the private source stays private either way.",
        "",
        "With thanks,",
        "Satisar Archives",
    ])
    try:
        _send_email(email, subject, body, kind="publish notice")
    except Exception:
        app.logger.warning(
            "publish notice not sent for %s", row["id"], exc_info=True
        )


ACTIVE_PROFILE_IDS_SQL = "select visitor_id from profiles where is_hidden = 0"
HIDDEN_VISITOR_IDS_SQL = (
    "select visitor_id from profiles where is_hidden = 1 "
    "union select b.visitor_id from device_bindings b "
    "join profiles p on p.visitor_id = b.profile_visitor_id where p.is_hidden = 1"
)


def _actor_is_public(column):
    """SQL predicate: actor owns an active (non-hidden) profile."""
    return f"{column} in ({ACTIVE_PROFILE_IDS_SQL})"


def _actor_not_hidden(column):
    """SQL predicate: actor is not a hidden profile or a hidden profile's device."""
    return f"{column} not in ({HIDDEN_VISITOR_IDS_SQL})"


def _public_profile_fields(conn, visitor_id):
    """Resolve a visitor to their PUBLIC profile fields only."""
    if not visitor_id:
        return None
    row = conn.execute(
        "select * from profiles where visitor_id = ? and is_public = 1 and is_hidden = 0",
        (_profile_owner_id(conn, visitor_id),),
    ).fetchone()
    if row is None:
        return None
    fields = {
        "handle": row["handle"],
        "display_name": row["display_name"],
        "avatar_color": row["avatar_color"],
        "avatar_path": row["avatar_path"],
    }
    if row["show_location"]:
        fields["location"] = row["location"]
    if row["show_family_name"]:
        fields["family_name"] = row["family_name"]
    if row["show_birthday"]:
        fields["birthday"] = row["birthday"]
    if row["show_email"]:
        fields["email"] = row["email"]
    return fields


def _public_profiles_map(conn, visitor_ids):
    """Public profile fields for many visitors in a fixed number of queries.

    A story page used to run two selects per reflection (owner lookup plus the
    profile itself), so a long thread cost hundreds of round trips to a database
    in another region. This resolves every owner with at most three queries.
    """
    ids = {value for value in visitor_ids if value}
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = {
        row["visitor_id"]: row
        for row in conn.execute(
            f"select * from profiles where visitor_id in ({marks})", tuple(ids)
        ).fetchall()
    }
    owners = {value: value for value in rows}
    missing = [value for value in ids if value not in rows]
    if missing:
        missing_marks = ",".join("?" for _ in missing)
        owners.update({
            row["visitor_id"]: row["profile_visitor_id"]
            for row in conn.execute(
                f"select visitor_id, profile_visitor_id from device_bindings "
                f"where visitor_id in ({missing_marks})",
                tuple(missing),
            ).fetchall()
        })
        owner_ids = {owner for owner in owners.values() if owner and owner not in rows}
        if owner_ids:
            owner_marks = ",".join("?" for _ in owner_ids)
            rows.update({
                row["visitor_id"]: row
                for row in conn.execute(
                    f"select * from profiles where visitor_id in ({owner_marks})",
                    tuple(owner_ids),
                ).fetchall()
            })
    found = {}
    for visitor_id, owner in owners.items():
        row = rows.get(owner)
        if row is None or not row["is_public"] or _row_get(row, "is_hidden", 0):
            continue
        fields = {
            "handle": row["handle"],
            "display_name": row["display_name"],
            "avatar_color": row["avatar_color"],
            "avatar_path": row["avatar_path"],
        }
        if row["show_location"]:
            fields["location"] = row["location"]
        if row["show_family_name"]:
            fields["family_name"] = row["family_name"]
        if row["show_birthday"]:
            fields["birthday"] = row["birthday"]
        if row["show_email"]:
            fields["email"] = row["email"]
        found[visitor_id] = fields
    return found


def _enrich_comments(conn, comment_rows):
    """Attach public-profile info (handle, display name, avatar colour) to comments."""
    enriched = []
    for row in comment_rows:
        comment = dict(row)
        comment["profile"] = None
        enriched.append(comment)
    people = _public_profiles_map(
        conn, [comment.get("visitor_id") for comment in enriched]
    )
    for comment in enriched:
        comment["profile"] = people.get(comment.get("visitor_id"))
    return enriched


def _unpublish_contribution(contribution_id):
    conn = _connect_community()
    try:
        conn.execute("delete from published_stories where contribution_id = ?", (contribution_id,))
        conn.commit()
    finally:
        conn.close()


ARCHIVE_MAX_ROWS = _int_env("ARCHIVE_MAX_ROWS", 300)


def _published_stories(limit=None, category=None):
    """Newest published stories first, never unbounded.

    At this scale the whole archive fits in one page, but the limit is a safety
    ceiling so a runaway database can never produce an unbounded response.
    """
    conn = _connect_community()
    try:
        sql = (
            "select * from published_stories where (author_handle is null "
            "or author_handle not in (select handle from profiles where is_hidden = 1))"
        )
        params = []
        if category and category != "All stories":
            sql += " and category = ?"
            params.append(category)
        sql += " order by published_at desc limit ?"
        params.append(int(limit) if limit else ARCHIVE_MAX_ROWS)
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()
    stories = [dict(row) for row in rows]
    for story in stories:
        story["image_paths_list"] = _image_paths_for(story)
    return stories


def _story_is_hidden(conn, row):
    """True when a published story credits a hidden profile handle."""
    handle = str(_row_get(row, "author_handle") or "").strip().lstrip("@").lower()
    if not handle:
        return False
    return conn.execute(
        "select 1 from profiles where handle = ? and is_hidden = 1", (handle,)
    ).fetchone() is not None


def _stats_for(slugs):
    """Reaction / view / comment / share counts keyed by story slug."""
    if not slugs:
        return {}
    stats = {
        slug: {"reactions": 0, "by_kind": defaultdict(int), "views": 0,
               "comments": 0, "shares": 0}
        for slug in slugs
    }
    conn = _connect_community()
    try:
        marks = ",".join("?" for _ in slugs)
        # Four counters in one round trip: the four separate selects this used
        # to run were three extra network waits on every home and stories page.
        query = (
            f"select slug, 'reaction' as part, kind as extra, count(*) n "
            f"from reactions where slug in ({marks}) and {_actor_not_hidden('visitor_id')} group by slug, kind "
            f"union all select slug, 'view', cast(null as text), count(*) "
            f"from story_views where slug in ({marks}) and {_actor_not_hidden('visitor_id')} group by slug "
            f"union all select slug, 'comment', cast(null as text), count(*) "
            f"from comments where slug in ({marks}) and {_actor_not_hidden('visitor_id')} group by slug "
            f"union all select slug, 'share', cast(null as text), count(*) "
            f"from shares where slug in ({marks}) group by slug"
        )
        for row in conn.execute(query, list(slugs) * 4):
            bucket = stats.get(row["slug"])
            if bucket is None:
                continue
            if row["part"] == "reaction":
                bucket["by_kind"][row["extra"]] = row["n"]
                bucket["reactions"] += row["n"]
            else:
                bucket[row["part"] + "s"] = row["n"]
    finally:
        conn.close()
    return stats


def _trending(limit=3):
    """Most-loved recent stories: reactions weigh 3x, views 1x (last 7 days)."""
    week_ago = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7 * 86400))
    conn = _connect_community()
    try:
        rows = conn.execute(
            f"""
            select p.slug, p.title, p.category, p.excerpt, p.author_name,
              (select count(*) from reactions r where r.slug = p.slug and r.created_at >= ?
                and {_actor_not_hidden('r.visitor_id')}) * 3
                + (select count(*) from story_views v where v.slug = p.slug and v.day >= substr(?, 1, 10)
                   and {_actor_not_hidden('v.visitor_id')}) as heat,
              (select count(*) from reactions r where r.slug = p.slug
                and {_actor_not_hidden('r.visitor_id')}) as reactions,
              (select count(*) from comments c where c.slug = p.slug
                and {_actor_not_hidden('c.visitor_id')}) as comments,
              (select count(*) from story_views v where v.slug = p.slug
                and {_actor_not_hidden('v.visitor_id')}) as views
            from published_stories p
            where p.author_handle is null
              or p.author_handle not in (select handle from profiles where is_hidden = 1)
            order by heat desc, reactions desc, p.published_at desc
            limit ?
            """,
            (week_ago, week_ago, int(limit)),
        ).fetchall()
    finally:
        conn.close()
    return [dict(row) for row in rows if row["heat"] or True][:limit]


# ------------------------------------------------------------- visitor cookie

@app.before_request
def _redirect_trailing_slash():
    """GET/HEAD /songs/ -> /songs (301) when the clean path is a real route."""
    if request.method not in ("GET", "HEAD"):
        return None
    path = request.path
    if len(path) <= 1 or not path.endswith("/"):
        return None
    stripped = path.rstrip("/")
    if not stripped:
        return None
    try:
        app.url_map.bind("").match(stripped, "GET")
    except Exception:
        return None
    query = request.query_string.decode("utf-8", "ignore")
    return redirect(stripped + (f"?{query}" if query else ""), code=301)


@app.before_request
def _remember_visitor():
    g.new_visitor = None
    if request.path in (HEALTH_PATH, PANCHANG_HEALTH_PATH, LIVENESS_PATH):
        return
    # Static files need no cookie. Signing one for every css/js/image request
    # was pure waste on an already slow page load.
    if request.path.startswith("/static/"):
        return
    raw_cookie = request.cookies.get("satisar_vid")
    if not _unsign_visitor_id(raw_cookie):
        if raw_cookie and not getattr(_remember_visitor, "_warned", False):
            # This browser sent a cookie we issued, and it no longer verifies.
            # There is only one cause: APP_SECRET_KEY differs from the one that
            # signed it (regenerated per instance, or rotated between deploys).
            # Without this line every such visitor silently becomes a guest and
            # the only symptom is "it logged me out again".
            _remember_visitor._warned = True  # noqa: SLF001 - marker we own
            app.logger.warning(
                "A returning visitor's cookie failed its signature check: "
                "APP_SECRET_KEY is not the value that issued it. Set one fixed "
                "APP_SECRET_KEY in the environment so sign-ins survive restarts."
            )
        g.new_visitor = uuid.uuid4().hex


@app.after_request
def _set_visitor_cookie(response):
    if _is_cookieless_path(request.path):
        return response
    if getattr(g, "new_visitor", None):
        response.set_cookie(
            "satisar_vid",
            _sign_visitor_id(g.new_visitor),
            max_age=3600 * 24 * 365,
            samesite="Lax",
            httponly=True,
            secure=_cookie_secure(),
        )
    return response


# ------------------------------------------------------------- admin key gate

ADMIN_SESSION_COOKIE = "satisar_admin_session"
ADMIN_LEGACY_COOKIE = "satisar_admin"  # legacy raw-key cookie; no longer honored
ADMIN_LOGIN_PATH = "/admin/login"
ADMIN_LOGOUT_PATH = "/admin/logout"
ADMIN_AREA_PREFIXES = ("/review", "/admin")


def _admin_key():
    """The archive keeper's key, checked via env or kept in DATA_DIR/admin_key.txt."""
    env_key = (os.environ.get("ADMIN_KEY") or os.environ.get("KEEPERS_KEY") or "").strip()
    if env_key:
        return env_key
    if DATABASE_URL:
        raise RuntimeError("Set ADMIN_KEY in the hosting environment when DATABASE_URL is enabled.")
    path = DATA_DIR / "admin_key.txt"
    try:
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            return existing
    except OSError:
        pass
    key = secrets.token_urlsafe(24)
    try:
        _ensure_data_dir()
        path.write_text(key + "\n", encoding="utf-8")
        _restrict_permissions(path)
    except OSError:
        app.logger.error(
            "Could not write the keeper key to %s - admin login will not work.", path
        )
    return key


def _admin_session_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _create_admin_session():
    """Issue a random server-side admin session; returns the raw token for the cookie."""
    token = secrets.token_urlsafe(32)
    expires = (_utcnow() + timedelta(hours=ADMIN_SESSION_HOURS)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    conn = _connect_community()
    try:
        conn.execute("delete from admin_sessions where expires_at <= ?", (_iso_now(),))
        conn.execute(
            "insert into admin_sessions (token_hash, expires_at) values (?,?)",
            (_admin_session_hash(token), expires),
        )
        conn.commit()
    finally:
        conn.close()
    return token


def _admin_session_valid(token):
    if not token:
        return False
    conn = _connect_community()
    try:
        row = conn.execute(
            "select expires_at from admin_sessions where token_hash = ?",
            (_admin_session_hash(token),),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return False
    try:
        expires = datetime.strptime(
            row["expires_at"][:26], "%Y-%m-%dT%H:%M:%S.%f"
        ).replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    return expires > _utcnow()


def _destroy_admin_session(token):
    if not token:
        return
    conn = _connect_community()
    try:
        conn.execute(
            "delete from admin_sessions where token_hash = ?",
            (_admin_session_hash(token),),
        )
        conn.commit()
    finally:
        conn.close()


def _set_admin_session_cookie(response, token):
    response.set_cookie(
        ADMIN_SESSION_COOKIE,
        token,
        max_age=ADMIN_SESSION_HOURS * 3600,
        httponly=True,
        samesite="Lax",
        secure=_cookie_secure(),
    )
    response.delete_cookie(ADMIN_LEGACY_COOKIE)
    return response


def _is_admin():
    """Admin = a valid server-side session token. The raw key is never a credential."""
    return _admin_session_valid(request.cookies.get(ADMIN_SESSION_COOKIE) or "")


@app.before_request
def _gate_admin():
    """The review desk and /admin endpoints answer only to the archive keeper."""
    if not request.path.startswith(ADMIN_AREA_PREFIXES):
        return None
    if request.path in (ADMIN_LOGIN_PATH, ADMIN_LOGOUT_PATH):
        return None
    if _is_admin():
        return None
    return render_template(
        "admin_gate.html", active_path="", wanted_path=request.path,
        key_error=False, rate_limited=False,
    ), 401


@app.post(ADMIN_LOGIN_PATH)
def admin_login():
    """Exchange the keeper key (posted, never in the URL) for a session token."""
    if _rate_limited(f"admin-login:{_client_ip()}", 10, 15 * 60):
        response = make_response(render_template(
            "admin_gate.html", active_path="", wanted_path="/review",
            key_error=False, rate_limited=True,
        ), 429)
        response.headers["Retry-After"] = "900"
        return response
    supplied = (request.form.get("key") or "").strip()
    wanted = request.form.get("next") or "/review"
    if (
        not wanted.startswith(ADMIN_AREA_PREFIXES)
        or "//" in wanted or "\\" in wanted or ".." in wanted or ":" in wanted
    ):
        wanted = "/review"
    if supplied and secrets.compare_digest(supplied, _admin_key()):
        return _set_admin_session_cookie(redirect(wanted), _create_admin_session())
    return render_template(
        "admin_gate.html", active_path="", wanted_path=wanted,
        key_error=True, rate_limited=False,
    ), 401


@app.post(ADMIN_LOGOUT_PATH)
def admin_logout():
    _destroy_admin_session(request.cookies.get(ADMIN_SESSION_COOKIE) or "")
    response = redirect("/")
    response.delete_cookie(ADMIN_SESSION_COOKIE)
    response.delete_cookie(ADMIN_LEGACY_COOKIE)
    return response


PRIVATE_ROBOTS_PREFIXES = ("/admin", "/review", "/profile", "/rooms", "/auth", "/login")


@app.after_request
def _security_headers(response):
    """Central, low-risk security headers on every response.

    The CSP allows the site's own scripts, Google Tag Manager and Google
    Analytics, plus Google Fonts. Inline styles are allowed because two
    templates set style attributes. Scripts remain external only.
    """
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy", "geolocation=(), microphone=(), camera=(), payment=()"
    )
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    # Private and utility routes never belong in a search index, even when a
    # page is linked from somewhere public. Routes that set their own, stricter
    # value keep it.
    if request.path == "/login" or request.path.startswith(PRIVATE_ROBOTS_PREFIXES):
        response.headers.setdefault("X-Robots-Tag", "noindex")
    # Error pages (404, 410, 500 …) must never be indexed either.
    if response.status_code >= 400:
        response.headers.setdefault("X-Robots-Tag", "noindex")
    if request.is_secure or _base_url().startswith("https://"):
        # Only meaningful (and only safe) once the site is genuinely served over
        # HTTPS: it tells browsers to refuse plain-http visits for a year.
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    image_sources = "'self' data: blob:"
    storage_url = urllib.parse.urlsplit((os.environ.get("SUPABASE_URL") or "").strip())
    if storage_url.scheme == "https" and storage_url.netloc and not storage_url.username and not storage_url.password:
        image_sources += f" {storage_url.scheme}://{storage_url.netloc}"
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "script-src 'self' https://static.cloudflareinsights.com https://www.googletagmanager.com; "
        "script-src-elem 'self' https://static.cloudflareinsights.com https://www.googletagmanager.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        f"img-src {image_sources} https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com https://*.google.com; "
        "connect-src 'self' https://cloudflareinsights.com https://www.googletagmanager.com https://*.google-analytics.com https://*.analytics.google.com https://*.google.com; "
        "form-action 'self'; "
        "base-uri 'self'; "
        "frame-ancestors 'self'; "
        "object-src 'none'",
    )
    return response


# ------------------------------------------------------------- errors & health

ERROR_PAGES = {
    400: ("That request could not be read",
          "Please reload the page and try again."),
    401: ("Not available",
          "This part of the archive is for the keeper."),
    403: ("Not allowed",
          "Your browser does not have access to this page."),
    404: ("That page isn\u2019t in the archive.",
          "The address may have changed, or the story may not be published yet."),
    413: ("That was too large",
          "Please send a smaller amount of text and try again."),
    429: ("Please slow down",
          "Too many requests in a short time \u2014 wait a moment and try again."),
    500: ("Something went wrong on our side.",
          "The archive hit an unexpected problem. Please try again shortly."),
    503: ("The archive is resting briefly",
          "The archive database is not answering right now. Please try again in a short while."),
}


class DatabaseUnavailable(RuntimeError):
    """The archive database is down and the route has no static fallback."""


STRICT_DATABASE_PREFIXES = (
    "/community", "/profile", "/u/", "/rooms",
    "/api/notifications", "/api/profile", "/api/auth", "/api/subscribe",
    "/api/story-", "/api/profiles", "/api/contributions",
)


def _is_strict_database_path(path):
    """True for pages and API routes that can only answer from the database."""
    path = path or ""
    if path in ("/people", "/impact"):
        return True
    return path.startswith(STRICT_DATABASE_PREFIXES)


def _database_unavailable_response():
    """503 with Retry-After for routes that have no static fallback."""
    if _wants_json():
        response = jsonify({
            "error": "The archive database is not answering right now. "
                     "Please try again later."
        })
        response.status_code = 503
    else:
        title, message = ERROR_PAGES[503]
        response = make_response(render_template(
            "error.html", active_path="", status=503, title=title, message=message
        ), 503)
    response.headers["Retry-After"] = "3600"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.before_request
def _guard_strict_database_routes():
    if not _is_strict_database_path(request.path):
        return None
    if DATABASE_URL and not _postgres_allowed():
        return _database_unavailable_response()
    try:
        health = _db_health()
    except Exception:
        return _database_unavailable_response()
    if not health.get("ok", True):
        return _database_unavailable_response()
    return None


@app.errorhandler(DatabaseUnavailable)
def _database_unavailable(error):
    return _database_unavailable_response()


@app.errorhandler(404)
def _not_found(error):
    """Branded not-found page with the archive header, footer and search bar."""
    if _wants_json():
        return jsonify({"error": error.description}), 404
    return render_template("404.html", active_path=""), 404


@app.errorhandler(500)
def _internal_error(error):
    """Branded server-error page that never leaks internals."""
    app.logger.error("HTTP 500 on %s", request.path)
    if _wants_json():
        return jsonify({"error": "Something went wrong on our side."}), 500
    return render_template("500.html", active_path=""), 500


@app.errorhandler(HTTPException)
def _http_error(error):
    """Branded error pages that never leak internals for 5xx."""
    code = error.code or 500
    if code >= 500:
        app.logger.error("HTTP %s on %s", code, request.path)
    if _wants_json():
        message = "Something went wrong on our side." if code >= 500 else error.description
        return jsonify({"error": message}), code
    if code == 404:
        return render_template("404.html", active_path=""), 404
    if code == 500:
        return render_template("500.html", active_path=""), 500
    title, message = ERROR_PAGES.get(code, (error.name, error.description))
    return (
        render_template(
            "error.html", active_path="", status=code, title=title, message=message
        ),
        code,
    )


if not FLASK_DEBUG:
    # With debug off, turn any unexpected exception into a tidy page (the full
    # traceback goes to the log). In debug mode Flask's own traceback is kept.
    @app.errorhandler(Exception)
    def _server_error(error):
        app.logger.exception("Unhandled error on %s", request.path)
        if _wants_json():
            return jsonify({"error": "Something went wrong on our side."}), 500
        return render_template("500.html", active_path=""), 500


@app.get(LIVENESS_PATH)
def livez():
    """Fast process-liveness probe for a host or load balancer; no DB work."""
    return "ok\n", 200, {
        "Content-Type": "text/plain; charset=utf-8",
        "Cache-Control": "no-store",
    }


@app.get(HEALTH_PING_PATH)
def health():
    """Uptime probe with one minimal Supabase read, so pings keep it awake."""
    ok = _supabase_health_ping()
    body = (
        {"status": "ok", "db": "ok"}
        if ok else {"status": "degraded", "db": "error"}
    )
    response = jsonify(body)
    response.status_code = 200 if ok else 503
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.get(HEALTH_PATH)
def healthz():
    """Tiny liveness/readiness probe for a host or uptime checker.

    Answers 200 when the process is up and both databases answer; 503 when
    something is broken, so the platform can restart or alert.
    """
    checks = {}
    if DATABASE_URL:
        # The SQLite fallback still answers queries, so probing the fallback
        # would report a healthy site while the real archive is unreachable.
        healthy, detail = _postgres_health()
        checks["community_db"] = "ok" if healthy else "error"
        checks["contributions_db"] = "ok" if healthy else "error"
        checks["postgres"] = detail
    else:
        healthy = True
        for label, opener in (
            ("community_db", _connect_community),
            ("contributions_db", _connect_contributions),
        ):
            try:
                conn = opener()
                try:
                    conn.execute("select 1").fetchone()
                finally:
                    conn.close()
                checks[label] = "ok"
            except Exception:
                app.logger.exception("Health check failed for %s", label)
                checks[label] = "error"
                healthy = False
        checks["storage"] = "sqlite"
    checks["data_dir"] = "ok" if os.access(DATA_DIR, os.W_OK) else "read-only"
    checks["base_url"] = _base_url()
    return jsonify({"status": "ok" if healthy else "degraded", "checks": checks}), (
        200 if healthy else 503
    )


def _health_db_liveness():
    """Run one minimal SELECT 1 against the configured store."""
    if DATABASE_URL:
        if not _postgres_allowed():
            return False
        conn = None
        try:
            conn = _postgres_connect()
            conn.execute("select 1").fetchone()
            return True
        except Exception:
            app.logger.error("Panchang health database check failed")
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    for opener in (_connect_community, _connect_contributions):
        conn = None
        try:
            conn = opener()
            conn.execute("select 1").fetchone()
        except Exception:
            app.logger.error("Panchang health database check failed")
            return False
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    return True


@app.get(PANCHANG_HEALTH_PATH)
def health_panchang():
    """Public read-only probe with today's Srinagar panchang."""
    db_ok = False
    try:
        db_ok = _health_db_liveness()
    except Exception:
        app.logger.error("Panchang health database check failed")
    if not db_ok:
        response = jsonify({"status": "error", "db": "error", "error": "db_unavailable"})
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response
    try:
        day = _ist_now().date()
        engine = _engine_day(day)
        date_ist = day.isoformat()
        tithi = engine.get("tithi")
        paksha = engine.get("paksha")
        lunar_month = engine.get("lunarMonth")
        if not all(
            isinstance(value, str) and value.strip()
            for value in (tithi, paksha, lunar_month)
        ):
            raise ValueError("incomplete panchang fields")
    except Exception:
        app.logger.error("Panchang health calculation failed")
        response = jsonify({"status": "error", "db": "ok", "error": "panchang_unavailable"})
        response.status_code = 503
        response.headers["Cache-Control"] = "no-store"
        return response
    response = jsonify({
        "status": "ok",
        "db": "ok",
        "date_ist": date_ist,
        "tithi": tithi.strip(),
        "paksha": paksha.strip(),
        "lunar_month": lunar_month.strip(),
    })
    response.headers["Cache-Control"] = "no-store"
    return response


VISITOR_COOKIE_SALT = "satisar-visitor-cookie-v1"


def _sign_visitor_id(visitor_id):
    payload = base64.urlsafe_b64encode(visitor_id.encode("utf-8")).rstrip(b"=").decode("ascii")
    signed = f"{VISITOR_COOKIE_SALT}.{payload}".encode("ascii")
    signature = hmac.new(_app_secret(), signed, hashlib.sha256).hexdigest()
    return f"{payload}.{signature}"


def _unsign_visitor_id(cookie_value):
    if not cookie_value:
        return None
    try:
        payload, signature = cookie_value.rsplit(".", 1)
        signed = f"{VISITOR_COOKIE_SALT}.{payload}".encode("ascii")
        expected = hmac.new(_app_secret(), signed, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        padded = payload + "=" * (-len(payload) % 4)
        visitor_id = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return None
    if not visitor_id or len(visitor_id) > 128:
        return None
    return visitor_id


def _visitor_id():
    return (
        _unsign_visitor_id(request.cookies.get("satisar_vid"))
        or getattr(g, "new_visitor", None)
        or "anon"
    )


# ------------------------------------------------------------------ core pages

def _with_symbols(tales):
    return [
        {**tale, "symbol": TALE_SYMBOLS[i % 3]}
        for i, tale in enumerate(tales)
    ]


# A specific question is what turns an observance into a contribution. The
# archive knows its festivals, so the homepage can ask about the next one.
OBSERVANCE_QUESTIONS = [
    ("herath", "What was cooked the night before Herath, and who kept that recipe?"),
    ("navreh", "What did the Navreh thaal look like in your house?"),
    ("shivratri", "How did your family keep Shivratri — the vatuk, the walnuts, the lamp?"),
    ("amarnath", "Who in your family made the yatra, and what did they carry?"),
    ("ashtami", "What do you remember of the Kheer Bhawani day at Tulmulla?"),
]


def _observance_question(title):
    lowered = (title or "").lower()
    for needle, question in OBSERVANCE_QUESTIONS:
        if needle in lowered:
            return question
    return f"What do you remember about {title}?"


def _week_label(day):
    """'18–24 November', or both months when the week straddles one."""
    monday = day - timedelta(days=day.weekday())
    sunday = monday + timedelta(days=6)
    if monday.month == sunday.month:
        return f"{monday.day}–{sunday.day} {MONTH_NAMES[sunday.month - 1]}"
    return (
        f"{monday.day} {MONTH_NAMES[monday.month - 1]} – "
        f"{sunday.day} {MONTH_NAMES[sunday.month - 1]}"
    )


def _weekly_observance(today):
    """The next named day, and a question to ask about it.

    The curated 2026 calendar is checked first: it carries the household
    observances the multi-year file never learned — Tiky Mavas, Gaad Bhatta —
    and those are the days "around the corner" should actually name. Only when
    nothing is named within a fortnight does the flagged-festival index answer.
    """
    for offset in range(0, 15):
        day = today + timedelta(days=offset)
        named = observances.on_date(day.isoformat())
        if not named:
            continue
        observance = named[0]["festival"]
        return {
            "title": observance,
            "slug": named[0]["slug"],
            "href": f"/calendar?year={day.year}&month={day.month}&date={day.isoformat()}",
            "date": day.isoformat(),
            "days": offset,
            "question": _observance_question(observance),
        }
    best = None
    for entry in _festival_index().values():
        next_day = _next_festival_date(entry["dates"], today.isoformat())
        if not next_day:
            continue
        if best is None or next_day < best[0]:
            best = (next_day, entry)
    if best is None:
        return None
    day_key, entry = best
    try:
        days = (date.fromisoformat(day_key) - today).days
    except ValueError:
        days = None
    return {
        "title": entry["title"],
        "slug": entry["slug"],
        "href": f"/festivals/{entry['slug']}",
        "date": day_key,
        "days": days,
        "question": _observance_question(entry["title"]),
    }


@app.route("/")
def home():
    featured = FOLKTALES[0] if FOLKTALES else None
    latest = _published_stories(limit=3)
    stats = _stats_for([s["slug"] for s in latest])
    for story in latest:
        story["stats"] = stats[story["slug"]]
        story["emoji"] = REACTION_EMOJI

    today = date.today()
    prompt_index = today.isocalendar()[1] % len(PROMPTS)
    week_start = today - timedelta(days=today.weekday())
    month_start = today.replace(day=1).isoformat()
    week_ago = (today - timedelta(days=7)).isoformat()

    conn = _connect_community()
    try:
        owner = _profile_owner_id(conn, _visitor_id())
        recent_posts = _community_feed(conn, owner, limit=3)
        members_to_follow = _public_people(conn, viewer_owner=owner, limit=3)
        counts = conn.execute(
            f"""select
                 (select count(*) from profiles where is_public = 1 and is_hidden = 0) members,
                 (select count(*) from community_posts where {_actor_is_public('visitor_id')}) posts,
                 (select count(*) from published_stories where published_at >= ?
                    and (author_handle is null or author_handle not in
                         (select handle from profiles where is_hidden = 1))) memories,
                 (select count(*) from comments where created_at >= ?
                    and {_actor_not_hidden('visitor_id')})
                   + (select count(*) from post_comments where created_at >= ?
                      and {_actor_is_public('visitor_id')}) replies,
                 (select max(published_at) from published_stories
                    where author_handle is null or author_handle not in
                          (select handle from profiles where is_hidden = 1)) last_memory""",
            (month_start, week_ago, week_ago),
        ).fetchone()
        community_counts = {"members": counts["members"], "posts": counts["posts"]}
        activity = {
            "members": counts["members"],
            "memories": counts["memories"],
            "replies": counts["replies"],
            "last_memory": counts["last_memory"],
        }
    finally:
        conn.close()

    return render_template(
        "home.html",
        active_path="/",
        featured=featured,
        paths=HOME_PATHS,
        latest=latest,
        recent_posts=recent_posts,
        members_to_follow=members_to_follow,
        community_counts=community_counts,
        weekly={
            "label": _week_label(today),
            "observance": _weekly_observance(today),
            "activity": activity,
            "prompt": PROMPTS[prompt_index],
            "prompt_index": prompt_index,
            "week_start": week_start.isoformat(),
        },
        interviews=INTERVIEW_MEMORIES[:3],
        songs=SONGS[:4],
        counts={
            "stories": len(RECORDED_ARCHIVE_STORIES) + len(RAJATARANGINI_STORIES),
            "interviews": len(INTERVIEW_MEMORIES),
            "folktales": len(FOLKTALES),
            "chronicle": len(RAJATARANGINI_STORIES),
            "songs": len(SONGS),
        },
        structured_data=[
            _jsonld_website(_base_url(), HOME_META_DESCRIPTION),
            _jsonld_organization(_base_url()),
            {
                "@context": "https://schema.org",
                "@type": "WebPage",
                "@id": f"{_base_url()}/#webpage",
                "url": f"{_base_url()}/",
                "name": SITE_NAME,
                "isPartOf": {"@id": f"{_base_url()}/#website"},
                "primaryImageOfPage": {
                    "@type": "ImageObject",
                    "url": f"{_base_url()}/static/img/search-thumb-square.png",
                    "width": 1080,
                    "height": 1080,
                },
            },
        ],
    )


@app.route("/folktales")
def folktales():
    # The separate folktale shelf duplicated /stories, which now holds the
    # folktale section itself. The old address keeps working as a jump link.
    return redirect("/stories#folktales", code=302)


@app.route("/folktales/<slug>")
def folktale_detail(slug):
    tale = next((t for t in FOLKTALES if t["slug"] == slug), None)
    if tale is None:
        return render_template("404.html", active_path=""), 404
    paragraphs = [p for p in re.split(r"\n\s*\n", tale.get("storyText", "")) if p.strip()]
    place = PLACE_LINKS.get(tale.get("placeSlug") or "")
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        is_favorite = bool(profile and _is_story_favorite(conn, profile["visitor_id"], "folktale", slug))
        engagement = _story_engagement(conn, "folktale", slug, profile)
    finally:
        conn.close()
    return render_template(
        "folktale_detail.html",
        active_path="/folktales",
        tale=tale,
        paragraphs=paragraphs,
        place=place,
        my_profile=profile,
        is_favorite=is_favorite,
        engagement=engagement,
        reading_minutes=_reading_minutes(tale.get("storyText", "")),
        continue_reading=_folktale_continue_reading(slug),
        related_links=FOLKTALE_RELATED_LINKS.get(slug, []),
        structured_data=[
            _article_jsonld(
                headline=tale.get("title") or "",
                description=(
                    tale.get("summary")
                    or tale.get("subtitle")
                    or tale.get("title")
                    or ""
                ),
                url=f"{_base_url()}/folktales/{tale['slug']}",
                author=tale.get("contributor") or tale.get("author"),
                image=f"{_base_url()}/og/folktale/{tale['slug']}.png",
                published=tale.get("published_at") or tale.get("date"),
                modified=tale.get("updated_at"),
            ),
            _breadcrumb_jsonld(
                ("Home", "/"),
                ("Stories", "/stories"),
                (tale.get("title") or "Folktale", f"/folktales/{tale['slug']}"),
            ),
        ],
    )


@app.route("/songs")
def songs():
    categories = ["All songs"] + list(dict.fromkeys(song["category"] for song in SONGS))
    return render_template(
        "songs.html",
        active_path="/songs",
        songs=SONGS,
        categories=categories,
        structured_data=[_collection_jsonld(
            "Kashmiri Songs, Bhajans & Chants",
            "Traditional Kashmiri songs, wedding verses, bhajans and chants with"
            " Romanized lyrics, English meanings and cultural context.",
            "/songs",
            [(song.get("title") or song["slug"], f"/songs/{song['slug']}")
             for song in SONGS if _is_public_entry(song) and song.get("slug")],
        )],
    )


@app.route("/songs/<slug>")
def song_detail(slug):
    song = next((item for item in SONGS if item["slug"] == slug), None)
    if song is None:
        return render_template("404.html", active_path=""), 404
    position = next(i for i, item in enumerate(SONGS) if item["slug"] == slug)
    song_lyrics_text = "\n\n".join(
        "\n".join(stanza.get("original") or [])
        for stanza in song.get("stanzas", [])
    ).strip()
    song_base = _base_url().rstrip("/")
    song_jsonld = _article_jsonld(
        schema_type="MusicComposition",
        headline=song.get("title") or "",
        description=song.get("excerpt") or song.get("subtitle") or song.get("title") or "",
        url=f"{song_base}/songs/{song['slug']}",
        author=song.get("contributor") or song.get("author"),
        image=f"{song_base}/og/song/{song['slug']}.png",
        published=song.get("published_at") or song.get("date"),
        modified=song.get("updated_at"),
        extra={
            "name": song.get("title") or "",
            "alternateName": song.get("subtitle") or "",
            "genre": song.get("category") or "",
            "creditText": song.get("attribution") or "",
            "lyrics": {"@type": "CreativeWork", "text": song_lyrics_text},
           
        },
    )
    return render_template(
        "song_detail.html",
        active_path="/songs",
        song=song,
        song_lyrics_text=song_lyrics_text,
        structured_data=[
            song_jsonld,
            _breadcrumb_jsonld(
                ("Home", "/"),
                ("Songs & Chants", "/songs"),
                (song.get("title") or "Song", f"/songs/{song['slug']}"),
            ),
        ],
        word_notes=[
            {"number": number, "text": stanza["note"]}
            for number, stanza in enumerate(song.get("stanzas", []), start=1)
            if stanza.get("note")
        ],
        previous_song=SONGS[position - 1] if position > 0 else None,
        next_song=SONGS[position + 1] if position < len(SONGS) - 1 else None,
    )


@app.route("/api/folktales")
def folktales_api():
    return jsonify(FOLKTALES)


@app.post("/api/story-favorites/<collection>/<slug>")
def story_favorite_toggle(collection, slug):
    body = _json_dict()
    saved = body.get("saved")
    if not isinstance(saved, bool):
        return jsonify({"error": "Choose whether to save or remove this story."}), 400
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return jsonify({"error": "Create a profile to save stories."}), 403
        if collection == "archive":
            exists = any(item["id"] == slug for item in RECORDED_ARCHIVE_STORIES)
        elif collection == "rajatarangini":
            exists = any(item["slug"] == slug for item in RAJATARANGINI_STORIES)
        elif collection == "folktale":
            exists = any(item["slug"] == slug for item in FOLKTALES)
        elif collection == "interview":
            exists = any(item["slug"] == slug for item in INTERVIEW_MEMORIES)
        elif collection == "community":
            exists = conn.execute("select 1 from published_stories where slug = ?", (slug,)).fetchone() is not None
        else:
            exists = False
        if not exists:
            return jsonify({"error": "That story could not be found."}), 404
        owner = profile["visitor_id"]
        story_key = f"{collection}:{slug}"
        if saved:
            conn.execute(
                "insert or ignore into story_favorites (profile_visitor_id, story_key) values (?, ?)",
                (owner, story_key),
            )
        else:
            conn.execute(
                "delete from story_favorites where profile_visitor_id = ? and story_key = ?",
                (owner, story_key),
            )
        conn.commit()
        return jsonify({"ok": True, "saved": saved})
    finally:
        conn.close()


def _sign_in_href(href):
    return "/profile?next=" + urllib.parse.quote(href, safe="")


@app.post("/api/story-likes/<collection>/<slug>")
def story_like_toggle(collection, slug):
    """Appreciate a story once per member.

    The row is keyed by (story_key, profile), so a second tap removes the same
    appreciation instead of adding another — one member, one heart, whichever
    route they arrived from. CSRF is enforced globally; a burst of taps is
    rate-limited per member.
    """
    payload = _json_dict()
    liked = payload.get("liked", request.form.get("liked"))
    if isinstance(liked, str):
        liked = liked.strip().lower() in ("1", "true", "yes", "on")
    if not isinstance(liked, bool):
        return jsonify({"error": "Choose whether to appreciate this story."}), 400
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        info = _story_lookup(conn, collection, slug)
        if info is None:
            return jsonify({"error": "That story could not be found."}), 404
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return jsonify({
                "error": "Create a profile to appreciate a story.",
                "needProfile": True,
                "signIn": _sign_in_href(info["href"]),
            }), 403
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        owner = profile["visitor_id"]
        if _rate_limited(
            f"story-like:{owner}", STORY_LIKE_RATE_LIMIT, STORY_LIKE_RATE_WINDOW_MIN * 60
        ):
            return jsonify({"error": "That is a lot of taps — give it a moment."}), 429
        key = _story_key(collection, slug)
        if liked:
            conn.execute(
                "insert or ignore into story_likes (story_key, profile_visitor_id)"
                " values (?,?)",
                (key, owner),
            )
        else:
            conn.execute(
                "delete from story_likes where story_key = ? and profile_visitor_id = ?",
                (key, owner),
            )
        conn.commit()
        count = conn.execute(
            f"select count(*) n from story_likes where story_key = ?"
            f" and {_actor_not_hidden('profile_visitor_id')}",
            (key,),
        ).fetchone()["n"]
        href = info["href"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "liked": liked, "count": count})
    return redirect(href)


@app.post("/api/story-comments/<collection>/<slug>")
def story_comment_create(collection, slug):
    """A member's reflection below a story, escaped on the way in and out."""
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    payload = _json_dict()
    body = " ".join((_text(payload.get("body")) or _text(request.form.get("body"))).split())
    conn = _connect_community()
    try:
        info = _story_lookup(conn, collection, slug)
        if info is None:
            return jsonify({"error": "That story could not be found."}), 404
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return jsonify({
                "error": "Create a profile to add a reflection.",
                "needProfile": True,
                "signIn": _sign_in_href(info["href"]),
            }), 403
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        owner = profile["visitor_id"]
        if not 2 <= len(body) <= STORY_COMMENT_MAX:
            return jsonify({
                "error": f"Write between 2 and {STORY_COMMENT_MAX} characters."
            }), 400
        if _rate_limited(
            f"story-comment:{owner}",
            STORY_COMMENT_RATE_LIMIT,
            STORY_COMMENT_RATE_WINDOW_MIN * 60,
        ):
            return jsonify({
                "error": "You have added a few reflections already — wait a moment."
            }), 429
        key = _story_key(collection, slug)
        comment_id = uuid.uuid4().hex
        created_at = _iso_now()
        conn.execute(
            "insert into story_comments"
            " (id, story_key, profile_visitor_id, author_name, body, created_at)"
            " values (?,?,?,?,?,?)",
            (comment_id, key, owner, profile["display_name"], body, created_at),
        )
        conn.commit()
        total = conn.execute(
            f"select count(*) n from story_comments"
            f" where story_key = ? and deleted_at is null and {_actor_not_hidden('profile_visitor_id')}",
            (key,),
        ).fetchone()["n"]
        comment = {
            "id": comment_id,
            "body": body,
            "author_name": profile["display_name"],
            "handle": profile["handle"],
            "avatar_color": profile["avatar_color"] or "moss",
            "avatar_url": image_url(profile["avatar_path"]),
            "created_at": created_at,
            "is_mine": True,
        }
        href = info["href"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "comment": comment, "total": total}), 201
    return redirect(href + "#reflections")


@app.post("/api/story-comments/<collection>/<slug>/<comment_id>/delete")
def story_comment_delete(collection, slug, comment_id):
    """An author may withdraw their own reflection; nobody else may."""
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        info = _story_lookup(conn, collection, slug)
        if info is None:
            return jsonify({"error": "That story could not be found."}), 404
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return jsonify({
                "error": "Create a profile to manage a reflection.",
                "needProfile": True,
            }), 403
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        key = _story_key(collection, slug)
        row = conn.execute(
            "select * from story_comments where id = ? and story_key = ?",
            (comment_id, key),
        ).fetchone()
        if row is None or row["deleted_at"]:
            return jsonify({"error": "That reflection is no longer here."}), 404
        if row["profile_visitor_id"] != profile["visitor_id"]:
            return jsonify({"error": "That reflection belongs to another member."}), 403
        conn.execute(
            "update story_comments set deleted_at = ? where id = ?",
            (_iso_now(), comment_id),
        )
        conn.commit()
        total = conn.execute(
            f"select count(*) n from story_comments"
            f" where story_key = ? and deleted_at is null and {_actor_not_hidden('profile_visitor_id')}",
            (key,),
        ).fetchone()["n"]
        href = info["href"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "total": total})
    return redirect(href + "#reflections")


@app.route("/stories")
def stories():
    return render_template(
        "stories.html",
        active_path="/stories",
        recorded_stories=[
            {**story, "href": _archive_story_href(story["id"])}
            for story in RECORDED_ARCHIVE_STORIES
        ],
        rajatarangini_stories=RAJATARANGINI_STORIES,
        interview_memories=INTERVIEW_MEMORIES,
        folktales=_with_symbols(FOLKTALES),
        trending=_trending(),
        topics=STORY_TOPICS,
        editorial=[{**story, "read_minutes": story["read_time"]} for story in _trinity_records("stories")],
        structured_data=[_collection_jsonld(
            "Kashmiri Stories, Folktales & Interviews",
            "Kashmiri folktales, Rajatarangini chronicles, archived folktales and"
            " first-hand interviews from Satisar Archives.",
            "/stories",
            [(tale.get("title") or tale["slug"], f"/folktales/{tale['slug']}")
             for tale in FOLKTALES if _is_public_entry(tale) and tale.get("slug")]
            + [(story.get("title") or story["id"], f"/stories/archive/{story['id']}")
               for story in RECORDED_ARCHIVE_STORIES
               if _is_public_entry(story) and story.get("id")
               and story["id"] not in ARCHIVE_FOLKTALE_REDIRECTS]
            + [(story.get("title") or story["slug"], f"/stories/rajatarangini/{story['slug']}")
               for story in RAJATARANGINI_STORIES
               if _is_public_entry(story) and story.get("slug")]
            + [(memory.get("title") or memory["slug"], f"/memories/{memory['slug']}")
               for memory in INTERVIEW_MEMORIES
               if _is_public_entry(memory) and memory.get("slug")],
        )],
    )


@app.route("/interviews")
def interviews():
    # The standalone interviews shelf duplicated the Interviews tab on /stories.
    # The old address keeps working as a jump link.
    return redirect("/stories#interviews", code=302)


def _memory_photo_for(row):
    """The safe stored photo path for an approved contribution, or ''."""
    candidate = _row_get(row, "photo_path")
    if isinstance(candidate, str):
        candidate = candidate.strip()
        if candidate and (
            CONTRIBUTION_PHOTO_PATH_RE.fullmatch(candidate)
            or IMAGE_PATH_RE.fullmatch(candidate)
        ):
            return candidate
    images = _image_paths_for(row)
    return images[0] if images else ""


def _memory_date_label(created):
    """A human date label such as 10 December 2026, with a safe fallback."""
    day = str(created or "")[:10]
    try:
        parsed = date.fromisoformat(day)
    except ValueError:
        return day
    return f"{parsed.day} {MONTH_NAMES[parsed.month - 1]} {parsed.year}"


def _memory_blocks(body):
    """Split approved prose into escaped-ready blocks, marking numbered leads."""
    blocks = []
    first_paragraph = True
    for paragraph in re.split(r"\n\s*\n", body):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        lines = paragraph.split("\n")
        head = lines[0].strip()
        match = re.match(r"^(\d+[.)])\s+(.+)$", head)
        if match and len(head) <= 140:
            blocks.append({
                "kind": "heading",
                "number": match.group(1),
                "text": match.group(2),
            })
            rest = "\n".join(lines[1:]).strip()
            if rest:
                blocks.append({
                    "kind": "paragraph",
                    "text": rest,
                    "opening": first_paragraph,
                })
                first_paragraph = False
            continue
        blocks.append({
            "kind": "paragraph",
            "text": paragraph,
            "opening": first_paragraph,
        })
        first_paragraph = False
    return blocks


def _memory_contributor(row):
    """Public contributor identity for a memory, with handle link only on opt-in."""
    credit, handle = _attribution_for(row)
    include_handle = _as_bool(_row_get(row, "include_handle", 0))
    profile = None
    resolved_handle = ""
    if include_handle:
        resolved_handle = str(handle or _row_get(row, "contributor_handle") or "").strip().lstrip("@").lower()
        try:
            conn = _connect_community()
            try:
                visitor_id = str(_row_get(row, "contributor_visitor_id") or "").strip()
                if visitor_id:
                    profile = conn.execute(
                        "select display_name, handle, avatar_color, avatar_path"
                        " from profiles where visitor_id = ? and is_hidden = 0 limit 1",
                        (visitor_id,),
                    ).fetchone()
                if profile is None and resolved_handle:
                    profile = conn.execute(
                        "select display_name, handle, avatar_color, avatar_path"
                        " from profiles where handle = ? and is_hidden = 0 limit 1",
                        (resolved_handle,),
                    ).fetchone()
                if profile is None:
                    email = (_row_get(row, "email") or "").strip().lower()
                    if email:
                        profile = conn.execute(
                            "select display_name, handle, avatar_color, avatar_path"
                            " from profiles where lower(trim(email)) = ? and is_hidden = 0 limit 1",
                            (email,),
                        ).fetchone()
            finally:
                conn.close()
        except Exception:
            app.logger.warning("memory contributor lookup failed", exc_info=True)
            profile = None
    if include_handle and profile is not None:
        profile_handle = str(profile["handle"] or resolved_handle or "").strip().lstrip("@").lower()
        if profile_handle:
            credit, _ = _attribution_for(row, profile_handle)
            display_name = str(profile["display_name"] or credit or f"@{profile_handle}").strip()
            return {
                "linked": True,
                "credit": credit or display_name,
                "display_name": display_name,
                "handle": profile_handle,
                "profile_url": f"/u/{profile_handle}",
                "avatar_color": profile["avatar_color"] or "moss",
                "avatar_path": profile["avatar_path"] or "",
                "initials": (display_name or credit or "?")[:1].upper(),
            }
    fallback = credit or "Anonymous"
    return {
        "linked": False,
        "credit": fallback,
        "display_name": fallback,
        "handle": "",
        "profile_url": "",
        "avatar_color": "moss",
        "avatar_path": "",
        "initials": fallback[:1].upper(),
    }


def _memory_record(row, with_contributor=False):
    """The complete public view of one approved contribution."""
    category = _row_get(row, "category") or "Other"
    body = _public_text_for(row).strip()
    photo_path = _memory_photo_for(row)
    created = str(_row_get(row, "created_at") or "")
    return {
        "id": row["id"],
        "url": f"/memories/{row['id']}",
        "title": row["story_title"],
        "category": category,
        "credit": _public_credit_for(row),
        "location": _row_get(row, "location") or "",
        "time_period": _row_get(row, "time_period") or "",
        "date": created[:10],
        "date_label": _memory_date_label(created),
        "reading_minutes": _reading_minutes(body),
        "body": body,
        "paragraphs": [p for p in re.split(r"\n\s*\n", body) if p.strip()],
        "paragraph_blocks": _memory_blocks(body),
        "excerpt": _excerpt_of(body),
        "photo_path": photo_path,
        "photo_url": image_url(photo_path) if photo_path else "",
        "photo_caption": (_row_get(row, "photo_caption") or "").strip(),
        "contributor": _memory_contributor(row) if with_contributor else None,
        "filter_keys": ["all"] + [
            key for key, _label, categories in MEMORY_FILTERS
            if categories is not None and category in categories
        ],
    }


def _continue_reading_card(url, meta, title, excerpt):
    """One small, public card for the Continue reading section."""
    return {
        "url": url,
        "meta": meta,
        "title": title,
        "excerpt": _excerpt_of(str(excerpt or ""), limit=150),
    }


def _entry_theme_terms(item):
    terms = set()
    for key in ("category", "kind", "placeSlug"):
        value = str(item.get(key) or "").strip().lower()
        if value:
            terms.add(value)
    for key in ("tags", "themes"):
        value = item.get(key)
        if isinstance(value, (list, tuple)):
            terms.update(str(part).strip().lower() for part in value if str(part).strip())
        elif isinstance(value, str) and value.strip():
            terms.add(value.strip().lower())
    return terms


def _folktale_continue_reading(slug, limit=2):
    """Two other folktales: shared themes first, then adjacent order wrapping."""
    index = next((i for i, tale in enumerate(FOLKTALES) if tale.get("slug") == slug), None)
    if index is None or len(FOLKTALES) < 2:
        return []
    current_terms = _entry_theme_terms(FOLKTALES[index])
    ranked = []
    for offset in range(1, len(FOLKTALES)):
        idx = (index + offset) % len(FOLKTALES)
        if idx == index:
            continue
        tale = FOLKTALES[idx]
        score = len(current_terms & _entry_theme_terms(tale))
        ranked.append((score, offset, tale))
    selected = [
        tale for _score, _offset, tale in sorted(
            (item for item in ranked if item[0] > 0),
            key=lambda item: (-item[0], item[1]),
        )
    ][:limit]
    chosen = {tale["slug"] for tale in selected}
    if len(selected) < limit:
        for _score, _offset, tale in ranked:
            if len(selected) >= limit:
                break
            if tale["slug"] in chosen:
                continue
            selected.append(tale)
            chosen.add(tale["slug"])
    return [
        _continue_reading_card(
            f"/folktales/{tale['slug']}",
            f"Folktale · {tale.get('category') or 'Story'}",
            tale.get("title") or "",
            tale.get("summary") or tale.get("subtitle") or "",
        )
        for tale in selected
    ]


def _rajatarangini_continue_reading(slug, limit=2):
    """The other Rajatarangini chronicles, in collection order."""
    index = next(
        (i for i, item in enumerate(RAJATARANGINI_STORIES) if item.get("slug") == slug),
        None,
    )
    if index is None:
        return []
    others = [item for i, item in enumerate(RAJATARANGINI_STORIES) if i != index]
    return [
        _continue_reading_card(
            f"/stories/rajatarangini/{item['slug']}",
            f"Rajatarangini · {item.get('period') or 'Chronicle'}",
            item.get("title") or "",
            item.get("summary") or item.get("subtitle") or "",
        )
        for item in others[:limit]
    ]


def _interview_continue_reading(slug, limit=2):
    """The next two interviews in collection order, wrapping at the ends."""
    index = next(
        (i for i, item in enumerate(INTERVIEW_MEMORIES) if item.get("slug") == slug),
        None,
    )
    if index is None or len(INTERVIEW_MEMORIES) < 2:
        return []
    selected = []
    chosen = {slug}
    for offset in range(1, len(INTERVIEW_MEMORIES)):
        if len(selected) >= limit:
            break
        item = INTERVIEW_MEMORIES[(index + offset) % len(INTERVIEW_MEMORIES)]
        if item.get("slug") in chosen:
            continue
        selected.append(item)
        chosen.add(item.get("slug"))
    return [
        _continue_reading_card(
            f"/memories/{item['slug']}",
            "Memories of home",
            item.get("title") or "",
            item.get("excerpt") or item.get("subtitle") or "",
        )
        for item in selected
    ]


def _related_memories(exclude_id, limit=2, category=None):
    """Up to two other approved memories: same category first, then newest."""
    related = []
    try:
        conn = _connect_contributions()
        try:
            rows = conn.execute(
                "select * from story_contributions"
                " where status = 'approved' and publication_permission = 1 and id <> ?"
                " order by case when category = ? then 0 else 1 end,"
                " created_at desc, id asc limit ?",
                (exclude_id, category or "", int(limit)),
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            item = _memory_record(row)
            related.append(_continue_reading_card(
                item["url"],
                item["category"] or "Member memory",
                item["title"],
                item["excerpt"],
            ))
    except Exception:
        app.logger.warning("related memories lookup failed", exc_info=True)
    return related[:limit]


def _approved_contribution_row(item_id):
    """One approved contribution with publication permission, or None."""
    if not item_id:
        return None
    try:
        conn = _connect_contributions()
        try:
            return conn.execute(
                "select * from story_contributions"
                " where id = ? and status = 'approved' and publication_permission = 1",
                (item_id,),
            ).fetchone()
        finally:
            conn.close()
    except Exception:
        app.logger.warning("memory detail could not read contribution %s", item_id, exc_info=True)
        return None


@app.route("/memories")
def memories_index():
    """Member Memories: approved community contributions only."""
    active_filter = (request.args.get("category") or request.args.get("filter") or "all").strip().lower()
    filter_row = next((item for item in MEMORY_FILTERS if item[0] == active_filter), None)
    if filter_row is None:
        active_filter, filter_row = "all", MEMORY_FILTERS[0]
    rows = []
    try:
        conn = _connect_contributions()
        try:
            rows = conn.execute(
                "select * from story_contributions"
                " where status = 'approved' and publication_permission = 1"
                " order by created_at desc limit 200"
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        app.logger.warning("memories page could not read contributions", exc_info=True)
    total_approved = len(rows)
    memories = []
    for row in rows:
        item = _memory_record(row)
        item["matches"] = active_filter in item["filter_keys"]
        memories.append(item)
    # Every approved memory is rendered in chronological order so the pills
    # can filter in place; the active server-side filter hides the rest as a
    # no-JS fallback.
    matched_memories = [m for m in memories if m["matches"]]
    filters = [{
        "key": key,
        "label": label,
        "href": "/memories" if key == "all" else f"/memories?category={key}",
        "active": key == active_filter,
    } for key, label, _categories in MEMORY_FILTERS]
    return render_template(
        "memories.html",
        active_path="/memories",
        filters=filters,
        active_filter=active_filter,
        memories=memories,
        total_approved=total_approved,
        memories_count=len(matched_memories),
        structured_data=[
            _collection_jsonld(
                "Memories — Satisar Archives",
                "Elder oral-history interviews and approved member memories from "
                "Kashmiri families, with photographs, puja notes, recipes and stories.",
                "/memories",
                [(memory.get("title") or memory["slug"], f"/memories/{memory['slug']}")
                 for memory in INTERVIEW_MEMORIES],
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Memories", "/memories")),
        ],
    )


@app.route("/memories/<slug>")
def interview_memory_detail(slug):
    memory = next((item for item in INTERVIEW_MEMORIES if item["slug"] == slug), None)
    if memory is None:
        row = _approved_contribution_row(slug)
        if row is None:
            return render_template("404.html", active_path=""), 404
        record = _memory_record(row, with_contributor=True)
        photo_url = str(record.get("photo_url") or "").strip()
        og_image_url = photo_url if photo_url.startswith("https://") else ""
        og_image_alt = record.get("photo_caption") or f"{record['title']} — Satisar Archives"
        memory_base = _base_url().rstrip("/")
        memory_path = record.get("url") or f"/memories/{record['id']}"
        memory_jsonld = _article_jsonld(
            headline=record.get("title") or "",
            description=record.get("excerpt") or record.get("title") or "",
            url=f"{memory_base}{memory_path}",
            author=record.get("credit")
            or (record.get("contributor") or {}).get("credit")
            or (record.get("contributor") or {}).get("display_name"),
            image=og_image_url or f"{memory_base}/static/img/og-card.png",
            published=record.get("date"),
            modified=record.get("updated_at"),
        )
        return render_template(
            "memory_detail.html",
            active_path="/memories",
            memory=record,
            continue_reading=_related_memories(
                row["id"], category=_row_get(row, "category") or ""
            ),
            og_image_url=og_image_url,
            og_image_width=1200,
            og_image_height=630,
            og_image_alt=og_image_alt,
            structured_data=[
                memory_jsonld,
                _breadcrumb_jsonld(
                    ("Home", "/"),
                    ("Member Memories", "/memories"),
                    (record.get("title") or "Memory", memory_path),
                ),
            ],
        )
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        engagement = _story_engagement(conn, "interview", slug, profile)
    finally:
        conn.close()
    memory_base = _base_url().rstrip("/")
    memory_jsonld = _article_jsonld(
        headline=memory.get("title") or "",
        description=(
            memory.get("subtitle")
            or memory.get("excerpt")
            or memory.get("title")
            or ""
        ),
        url=f"{memory_base}/memories/{memory['slug']}",
        author=memory.get("byline") or memory.get("author"),
        contributor=memory.get("interviewer") or memory.get("recorded_by"),
        image=f"{memory_base}/og/interview/{memory['slug']}.png",
        published=memory.get("published_at") or memory.get("date"),
        modified=memory.get("updated_at"),
    )
    return render_template(
        "interview_memory_detail.html",
        active_path="/stories",
        memory=memory,
        my_profile=profile,
        engagement=engagement,
        reading_minutes=_reading_minutes(" ".join(memory["paragraphs"])),
        continue_reading=_interview_continue_reading(slug),
        related_links=INTERVIEW_RELATED_LINKS.get(slug, []),
        structured_data=[
            memory_jsonld,
            _breadcrumb_jsonld(
                ("Home", "/"),
                ("Stories", "/stories"),
                ("Interviews", "/stories"),
                (memory.get("title") or "Memory", f"/memories/{memory['slug']}"),
            ),
        ],
    )


@app.route("/stories/archive/<slug>")
def recorded_story_detail(slug):
    if slug in ARCHIVE_FOLKTALE_REDIRECTS:
        return redirect(f"/folktales/{ARCHIVE_FOLKTALE_REDIRECTS[slug]}", code=301)
    tale = next((item for item in RECORDED_ARCHIVE_STORIES if item["id"] == slug), None)
    if tale is None:
        return render_template("404.html", active_path=""), 404
    full_tale = next((item for item in FOLKTALES if item["title"] == tale["title"]), None)
    own_body = tale.get("body")
    if full_tale:
        body = full_tale.get("storyText", "")
        paragraphs = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    elif own_body:
        # Recorded archive entries now carry their own multi-paragraph telling.
        # The snippet stays short because the /stories cards still use it.
        paragraphs = (
            list(own_body)
            if isinstance(own_body, list)
            else [p for p in re.split(r"\n\s*\n", own_body) if p.strip()]
        )
        body = "\n\n".join(paragraphs)
    else:
        body = tale["snippet"]
        paragraphs = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        is_favorite = bool(profile and _is_story_favorite(conn, profile["visitor_id"], "archive", slug))
        engagement = _story_engagement(conn, "archive", slug, profile)
    finally:
        conn.close()
    return render_template(
        "archive_story_detail.html",
        active_path="/stories",
        collection="archive",
        story=tale,
        paragraphs=paragraphs,
        full_reading=bool(full_tale or own_body),
        source=full_tale.get("sourceLabel") if full_tale else tale["contributor"],
        profile=profile,
        my_profile=profile,
        is_favorite=is_favorite,
        engagement=engagement,
        reading_minutes=_reading_minutes(body),
        related_links=ARCHIVE_RELATED_LINKS.get(slug, []),
        structured_data=[
            _archive_story_jsonld(tale, "archive"),
            _breadcrumb_jsonld(
                ("Home", "/"),
                ("Stories", "/stories"),
                (tale.get("title") or "Archive story", f"/stories/archive/{slug}"),
            ),
        ],
    )


@app.route("/stories/rajatarangini/<slug>")
def rajatarangini_story_detail(slug):
    tale = next((item for item in RAJATARANGINI_STORIES if item["slug"] == slug), None)
    if tale is None:
        return render_template("404.html", active_path=""), 404
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        is_favorite = bool(profile and _is_story_favorite(conn, profile["visitor_id"], "rajatarangini", slug))
        engagement = _story_engagement(conn, "rajatarangini", slug, profile)
    finally:
        conn.close()
    local_og_image = _static_og_image_info(tale.get("image"))
    structured_data = [
        _archive_story_jsonld(tale, "rajatarangini"),
        _breadcrumb_jsonld(
            ("Home", "/"),
            ("Stories", "/stories"),
            (tale.get("title") or "Rajatarangini chronicle", f"/stories/rajatarangini/{slug}"),
        ),
    ]
    faq_jsonld = _rajatarangini_faq_jsonld(tale)
    if faq_jsonld:
        structured_data.append(faq_jsonld)
    return render_template(
        "archive_story_detail.html",
        active_path="/stories",
        collection="rajatarangini",
        story=tale,
        paragraphs=tale["paragraphs"],
        full_reading=True,
        source=tale["source"],
        profile=profile,
        my_profile=profile,
        is_favorite=is_favorite,
        engagement=engagement,
        reading_minutes=_reading_minutes(" ".join(tale["paragraphs"])),
        continue_reading=_rajatarangini_continue_reading(slug),
        related_links=RAJATARANGINI_RELATED_LINKS.get(slug, []),
        og_image_url=local_og_image[0] if local_og_image else "",
        og_image_width=local_og_image[1] if local_og_image else 1200,
        og_image_height=local_og_image[2] if local_og_image else 630,
        og_image_alt=tale.get("image_alt") or f"{tale.get('title') or 'Rajatarangini chronicle'} — Satisar Archives",
        structured_data=structured_data,
    )


@app.route("/stories/<slug>")
def story_detail(slug):
    conn = _connect_community()
    try:
        story = conn.execute("select * from published_stories where slug = ?", (slug,)).fetchone()
        if story is None or _story_is_hidden(conn, story):
            abort(404)
        story = dict(story)
        # Private source-document references never leave the review desk.
        story.pop("source_doc_name", None)
        story.pop("source_doc_url", None)
        story["image_paths_list"] = _image_paths_for(story)
        # First attached photograph, for the Open Graph card; empty when the
        # submission arrived without one, so templates can fall back.
        cover = (story["image_paths_list"] or [None])[0] or story.get("image_path")
        story["share_image"] = image_url(cover) if cover else ""
        visitor = _visitor_id()
        my_reactions = [
            row["kind"]
            for row in conn.execute(
                "select kind from reactions where slug = ? and visitor_id = ?", (slug, visitor)
            )
        ]
        comments = _enrich_comments(
            conn,
            conn.execute(
                f"select * from comments where slug = ? and {_actor_not_hidden('visitor_id')}"
                " order by created_at desc limit 100",
                (slug,),
            ).fetchall(),
        )
        my_profile = _public_profile_fields(conn, visitor)
        favorite_profile = _get_profile(conn, visitor)
        is_favorite = bool(
            favorite_profile
            and _is_story_favorite(conn, favorite_profile["visitor_id"], "community", slug)
        )
        engagement = _story_engagement(conn, "community", slug, favorite_profile)
    finally:
        conn.close()

    stats = _stats_for([slug])[slug]
    paragraphs = [p for p in re.split(r"\n\s*\n", story["body"]) if p.strip()]
    reading_minutes = _reading_minutes(story["body"])
    related = [s for s in _published_stories(limit=6) if s["slug"] != slug][:3]
    related_stats = _stats_for([s["slug"] for s in related])
    for rel in related:
        rel["stats"] = related_stats[rel["slug"]]

    story_base = _base_url().rstrip("/")
    story_jsonld = _article_jsonld(
        headline=story.get("title") or "",
        description=(story.get("excerpt") or story.get("body") or story.get("title") or "")[:200],
        url=f"{story_base}/stories/{story['slug']}",
        author=story.get("author_name") or story.get("author"),
        image=story.get("share_image") or f"{story_base}/og/story/{story['slug']}.png",
        published=story.get("published_at") or story.get("created_at"),
        modified=story.get("updated_at") or story.get("modified_at"),
    )
    return render_template(
        "story_detail.html",
        active_path="/stories",
        structured_data=[
            story_jsonld,
            _breadcrumb_jsonld(
                ("Home", "/"),
                ("Stories", "/stories"),
                (story.get("title") or "Story", f"/stories/{story['slug']}"),
            ),
        ],
        story=story,
        paragraphs=paragraphs,
        stats=stats,
        my_reactions=my_reactions,
        comments=comments,
        my_profile=my_profile,
        is_favorite=is_favorite,
        engagement=engagement,
        related=related,
        reading_minutes=reading_minutes,
        reaction_kinds=REACTION_KINDS,
        provenance=_provenance_for(story),
    )


# ------------------------------------------------------------- engagement API

def _get_story_or_none(slug):
    conn = _connect_community()
    try:
        row = conn.execute(
            "select slug, author_handle from published_stories where slug = ?", (slug,)
        ).fetchone()
        if row is not None and _story_is_hidden(conn, row):
            row = None
    finally:
        conn.close()
    return row


@app.post("/api/stories/<slug>/reactions")
def story_reaction(slug):
    if not _get_story_or_none(slug):
        return jsonify({"error": "Story not found."}), 404
    kind = _text(_json_dict().get("kind"))
    if kind not in REACTION_KINDS:
        return jsonify({"error": "Unknown reaction."}), 400
    visitor = _visitor_id()
    if _rate_limited(f"story-reaction:{visitor}", 60, 600):
        return jsonify({"error": "That is a lot of reactions \u2014 give it a moment."}), 429
    conn = _connect_community()
    try:
        existing = conn.execute(
            "select 1 from reactions where slug = ? and kind = ? and visitor_id = ?",
            (slug, kind, visitor),
        ).fetchone()
        if existing:
            conn.execute(
                "delete from reactions where slug = ? and kind = ? and visitor_id = ?",
                (slug, kind, visitor),
            )
            active_now = False
        else:
            conn.execute(
                "insert into reactions (slug, kind, visitor_id) values (?,?,?)",
                (slug, kind, visitor),
            )
            active_now = True
        conn.commit()
        counts = {
            row["kind"]: row["n"]
            for row in conn.execute(
                f"select kind, count(*) n from reactions where slug = ?"
                f" and {_actor_not_hidden('visitor_id')} group by kind",
                (slug,),
            )
        }
    finally:
        conn.close()
    return jsonify({"ok": True, "active": active_now, "counts": counts})


@app.post("/api/stories/<slug>/view")
def story_view(slug):
    if not _get_story_or_none(slug):
        return jsonify({"error": "Story not found."}), 404
    conn = _connect_community()
    try:
        conn.execute(
            "insert or ignore into story_views (slug, visitor_id, day) values (?,?,?)",
            (slug, _visitor_id(), date.today().isoformat()),
        )
        conn.commit()
        total = conn.execute(
            f"select count(*) n from story_views where slug = ?"
            f" and {_actor_not_hidden('visitor_id')}",
            (slug,),
        ).fetchone()["n"]
    finally:
        conn.close()
    return jsonify({"ok": True, "views": total})


@app.post("/api/stories/<slug>/share")
def story_share(slug):
    if not _get_story_or_none(slug):
        return jsonify({"error": "Story not found."}), 404
    channel = _text(_json_dict().get("channel"))
    if channel not in SHARE_CHANNELS:
        return jsonify({"error": "Unknown share channel."}), 400
    visitor = _visitor_id()
    if _rate_limited(f"story-share:{visitor}", 30, 600):
        return jsonify({"error": "That is a lot of shares \u2014 give it a moment."}), 429
    conn = _connect_community()
    try:
        conn.execute("insert into shares (slug, channel) values (?,?)", (slug, channel))
        conn.commit()
        total = conn.execute(
            "select count(*) n from shares where slug = ?", (slug,)
        ).fetchone()["n"]
    finally:
        conn.close()
    return jsonify({"ok": True, "shares": total})


@app.get("/api/stories/<slug>/comments")
def comments_list(slug):
    if not _get_story_or_none(slug):
        return jsonify({"error": "Story not found."}), 404
    conn = _connect_community()
    try:
        rows = conn.execute(
            f"select * from comments where slug = ? and {_actor_not_hidden('visitor_id')}"
            " order by created_at desc limit 100",
            (slug,),
        ).fetchall()
    finally:
        conn.close()
    return jsonify({"ok": True, "comments": [dict(r) for r in rows]})


@app.post("/api/stories/<slug>/comments")
def comment_create(slug):
    if not _get_story_or_none(slug):
        return jsonify({"error": "Story not found."}), 404
    body_json = _json_dict()
    name = _text(body_json.get("authorName"))
    body = _text(body_json.get("body"))

    visitor = _visitor_id()
    conn = _connect_community()
    try:
        signed_in = _get_profile(conn, visitor)
    finally:
        conn.close()
    if signed_in is not None:
        blocked = _moderation_block_response(signed_in)
        if blocked is not None:
            return blocked

    if not 2 <= len(name) <= 40:
        return jsonify({"error": "Please use a name between 2 and 40 characters."}), 400
    if not 2 <= len(body) <= 1200:
        return jsonify({"error": "Comments should be between 2 and 1,200 characters."}), 400
    if _rate_limited(f"story-comment-guest:{visitor}", 5, 600):
        return jsonify({"error": "You're commenting quickly \u2014 please pause a moment."}), 429

    conn = _connect_community()
    try:
        profile = _public_profile_fields(conn, visitor)
        display_name = (profile or {}).get("display_name") or name
        comment = {
            "id": uuid.uuid4().hex,
            "slug": slug,
            "author_name": display_name,
            "body": body,
            "handle": (profile or {}).get("handle"),
            "profile": profile,
            "avatar_url": image_url((profile or {}).get("avatar_path")),
            "avatar_color": (profile or {}).get("avatar_color") or "moss",
            "created_at": _iso_now(),
        }
        conn.execute(
            "insert into comments (id, slug, author_name, body, visitor_id) values (?,?,?,?,?)",
            (comment["id"], slug, display_name, body, visitor),
        )
        conn.commit()
        total = conn.execute(
            f"select count(*) n from comments where slug = ?"
            f" and {_actor_not_hidden('visitor_id')}",
            (slug,),
        ).fetchone()["n"]
    finally:
        conn.close()
    return jsonify({"ok": True, "comment": comment, "total": total}), 201


@app.post("/api/subscribe")
def subscribe():
    email = _text(_json_dict().get("email"))
    if len(email) > 254 or not EMAIL_RE.match(email):
        return jsonify({"error": "Please enter a valid email address."}), 400
    if _rate_limited(f"subscribe:{_client_ip()}", SUBSCRIBE_RATE_LIMIT, 3600):
        return jsonify({"error": "Too many sign-ups from here \u2014 please try later."}), 429
    conn = _connect_community()
    try:
        conn.execute("insert or ignore into subscribers (email) values (?)", (email.lower(),))
        conn.commit()
        total = conn.execute("select count(*) n from subscribers").fetchone()["n"]
    finally:
        conn.close()
    return jsonify({"ok": True, "total": total})


# ------------------------------------------------------------- profiles & dates

HANDLE_MAX = 24


def _handle_slug(raw):
    """Turn a typed name into the username a profile keeps.

    A handle is a username: it is what a member signs back in with, and the
    name the site shows publicly at /u/<handle>. Nobody should have to learn a
    format, so "Sehaj Dhar", "@sehaj.dhar" and "Sehaj_D" all tidy into
    "sehaj_dhar" instead of being rejected.
    """
    text = (raw or "").strip()
    while text.startswith("@"):
        text = text[1:].strip()
    text = re.sub(r"[^\w]+", "_", text, flags=re.UNICODE).strip("_")
    return text[:HANDLE_MAX].strip("_").lower()
AVATAR_COLORS = ["moss", "clay", "river", "saffron", "walnut", "pine"]
PUBLIC_REASONS = {
    "stories-comments": "Read and react to stories, and join comment threads",
    "contribute": "Send memories to the private review desk",
    "dates": "Keep personal dates on the community calendar",
    "follow": "Follow storytellers and topics as the archive grows",
}


def _get_profile(conn, visitor_id):
    """Resolve a device key to its profile — either one it owns directly, or one
    it has bound to via a verified email sign-in code (multi-device).

    A read-only request asks for the same visitor several times (route, navbar,
    engagement helpers). One cache per request keeps that to a single query.
    Writes never use the cache, so a save is always visible.
    """
    if not visitor_id:
        return None
    cache = None
    if has_request_context() and request.method == "GET":
        cache = getattr(g, "_profile_lookup_cache", None)
        if cache is None:
            cache = {}
            g._profile_lookup_cache = cache
        if visitor_id in cache:
            return cache[visitor_id]
    row = conn.execute("select * from profiles where visitor_id = ?", (visitor_id,)).fetchone()
    if row is None:
        row = conn.execute(
            """select p.* from device_bindings b
               join profiles p on p.visitor_id = b.profile_visitor_id
               where b.visitor_id = ?""",
            (visitor_id,),
        ).fetchone()
    if cache is not None:
        cache[visitor_id] = row
    return row


def _profile_owner_id(conn, visitor_id):
    """Canonical profile owner id for this device (the device id itself when it
    owns the profile row). Personal dates and follows live under the owner id."""
    if not visitor_id:
        return visitor_id
    row = conn.execute(
        "select visitor_id from profiles where visitor_id = ?", (visitor_id,)
    ).fetchone()
    if row:
        return visitor_id
    row = conn.execute(
        "select profile_visitor_id v from device_bindings where visitor_id = ?", (visitor_id,)
    ).fetchone()
    return row["v"] if row else visitor_id


# ------------------------------------------------------- member moderation state
# Tier 1 is a temporary mute that expires on its own; Tier 2 is a permanent,
# non-restorable flag. A flag always wins over a mute. These helpers are shared
# by every interactive write route, the keeper desk and the member's own page.
MODERATION_MUTE_DURATIONS = {
    "24h": timedelta(hours=24),
    "72h": timedelta(hours=72),
    "7d": timedelta(days=7),
}
MODERATION_REASON_MAX = 300


def _moderation_timestamp(value):
    """Parse an ISO text timestamp written by SQLite or Postgres."""
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.endswith(("Z", "z")):
        raw = raw[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _member_muted_until(profile):
    return _moderation_timestamp(_row_get(profile, "muted_until"))


def _member_is_flagged(profile):
    return _as_bool(_row_get(profile, "is_flagged", 0))


def _member_moderation_state(profile):
    """Return ACTIVE, MUTED or FLAGGED. A permanent flag takes precedence."""
    if profile is None:
        return "ACTIVE"
    if _member_is_flagged(profile):
        return "FLAGGED"
    until = _member_muted_until(profile)
    if until is not None and until > _utcnow():
        return "MUTED"
    return "ACTIVE"


def _moderation_ist_label(value):
    """Format a moderation timestamp in IST for member and keeper messages."""
    dt = value if isinstance(value, datetime) else _moderation_timestamp(value)
    if dt is None:
        return ""
    ist = dt.astimezone(timezone.utc) + timedelta(hours=5, minutes=30)
    return f"{ist.day} {MONTH_NAMES[ist.month - 1]} {ist.year}, {ist.strftime('%H:%M')} IST"


def _moderation_reason_text(profile):
    raw = " ".join(str(_row_get(profile, "moderation_reason") or "").split())
    return raw[:MODERATION_REASON_MAX]


def _member_moderation_message(profile, state=None):
    state = state or _member_moderation_state(profile)
    reason = _moderation_reason_text(profile)
    if state == "FLAGGED":
        message = (
            "This account is permanently flagged. Posting, replies, likes, "
            "private notes and family room actions are disabled."
        )
    elif state == "MUTED":
        when = _moderation_ist_label(_member_muted_until(profile)) or "a short while"
        message = (
            f"This account is temporarily muted until {when}. Posting, replies, "
            "likes, private notes and family room actions are paused."
        )
    else:
        return ""
    if reason:
        message += f" Reason: {reason}"
    return message


def _member_moderation_badge(profile):
    state = _member_moderation_state(profile)
    if state == "MUTED":
        return f"MUTED until {_moderation_ist_label(_member_muted_until(profile))}"
    return state


def _moderation_block_response(profile, wants_json=None):
    """Return a clean 403 for a muted/flagged member, or None when active."""
    state = _member_moderation_state(profile)
    if state == "ACTIVE":
        return None
    message = _member_moderation_message(profile, state)
    if wants_json is None:
        wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    if wants_json:
        payload = {"error": message, "moderation": state.lower()}
        if state == "MUTED":
            until = _member_muted_until(profile)
            payload["muted_until"] = (
                until.isoformat().replace("+00:00", "Z") if until is not None else None
            )
        return jsonify(payload), 403
    return render_template(
        "error.html", active_path="", status=403,
        title="Account restricted", message=message,
    ), 403


def _is_story_favorite(conn, profile_visitor_id, collection, slug):
    return conn.execute(
        "select 1 from story_favorites where profile_visitor_id = ? and story_key = ?",
        (profile_visitor_id, f"{collection}:{slug}"),
    ).fetchone() is not None


# ------------------------------------------------------------ story identities
# Every story page shares one identity so a like, a save and a reflection follow
# the same story through the archive, the chronicle, the interviews and the
# community shelf: "<collection>:<slug>". The saved-stories shelf has used that
# spelling since it shipped, so this simply extends it to the newer tables.
STORY_COLLECTIONS = {
    "folktale": "Folktale",
    "archive": "Folktales",
    "rajatarangini": "Rajatarangini",
    "interview": "Interview",
    "community": "Community story",
}
STORY_COMMENT_MAX = 1500
STORY_COMMENT_RATE_LIMIT = 8
STORY_COMMENT_RATE_WINDOW_MIN = 10
STORY_LIKE_RATE_LIMIT = 40
STORY_LIKE_RATE_WINDOW_MIN = 5


def _story_key(collection, slug):
    return f"{collection}:{slug}"


def _story_lookup(conn, collection, slug):
    """Resolve one collection + slug to its title and public address, or None."""
    if collection == "folktale":
        tale = next((item for item in FOLKTALES if item["slug"] == slug), None)
        if tale:
            return {"title": tale["title"], "href": f"/folktales/{slug}"}
    elif collection == "archive":
        tale = next((item for item in RECORDED_ARCHIVE_STORIES if item["id"] == slug), None)
        if tale:
            return {"title": tale["title"], "href": _archive_story_href(slug)}
    elif collection == "rajatarangini":
        tale = next((item for item in RAJATARANGINI_STORIES if item["slug"] == slug), None)
        if tale:
            return {"title": tale["title"], "href": f"/stories/rajatarangini/{slug}"}
    elif collection == "interview":
        memory = next((item for item in INTERVIEW_MEMORIES if item["slug"] == slug), None)
        if memory:
            return {"title": memory["title"], "href": f"/memories/{slug}"}
    elif collection == "community":
        row = conn.execute(
            "select slug, title from published_stories where slug = ?", (slug,)
        ).fetchone()
        if row is not None:
            return {"title": row["title"], "href": f"/stories/{slug}"}
    return None


def _story_comment_authors(conn, rows):
    """Attach a public handle/avatar to reflections in one query, not one each."""
    keys = {row["profile_visitor_id"] for row in rows if row.get("profile_visitor_id")}
    people = {}
    if keys:
        marks = ",".join("?" for _ in keys)
        for person in conn.execute(
            f"select * from profiles where visitor_id in ({marks})", tuple(keys)
        ).fetchall():
            people[person["visitor_id"]] = person
    for row in rows:
        person = people.get(row["profile_visitor_id"])
        row["profile"] = None
        if person is not None and person["is_public"] and not _row_get(person, "is_hidden", 0):
            row["profile"] = {
                "handle": person["handle"],
                "display_name": person["display_name"],
                "avatar_color": person["avatar_color"] or "moss",
                "avatar_path": person["avatar_path"],
            }
    return rows


def _story_engagement(conn, collection, slug, profile):
    """Like, save and reflection state for one story page."""
    key = _story_key(collection, slug)
    owner = profile["visitor_id"] if profile else None
    info = _story_lookup(conn, collection, slug)
    rows = [dict(row) for row in conn.execute(
        f"select * from story_comments where story_key = ? and deleted_at is null"
        f" and {_actor_not_hidden('profile_visitor_id')}"
        " order by created_at desc limit 60",
        (key,),
    ).fetchall()]
    for row in rows:
        row["is_mine"] = bool(owner and row["profile_visitor_id"] == owner)
    return {
        "key": key,
        "collection": collection,
        "slug": slug,
        "href": info["href"] if info else "/stories",
        "title": info["title"] if info else "",
        "like_count": conn.execute(
            f"select count(*) n from story_likes where story_key = ?"
            f" and {_actor_not_hidden('profile_visitor_id')}",
            (key,),
        ).fetchone()["n"],
        "liked": bool(owner and conn.execute(
            "select 1 from story_likes where story_key = ? and profile_visitor_id = ?",
            (key, owner),
        ).fetchone()),
        "saved": bool(owner and _is_story_favorite(conn, owner, collection, slug)),
        "comments": _story_comment_authors(conn, rows),
        "comment_count": len(rows),
    }


def _safe_next(raw):
    """A same-site path to come back to after signing in, or '' when unusable.

    Only a rooted path is allowed: no scheme, no host, no backslash, no control
    characters. Anything else falls back to the profile page.
    """
    value = (raw or "").strip()
    if not value.startswith("/") or value.startswith("//") or "\\" in value:
        return ""
    if any(character in value for character in "\r\n\t"):
        return ""
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme or parsed.netloc:
        return ""
    return value[:300]


# ------------------------------------------------------------ optional links
# A member may point to their own work elsewhere. Nothing here is trusted: each
# value is normalised (@handle or a bare domain) and then must resolve to a
# strict https:// URL, so javascript:, data: and insecure http: are all refused
# before anything reaches the database.
SOCIAL_MAX_LENGTH = 300
SOCIAL_PLATFORMS = (
    ("linkedin", "LinkedIn", ("linkedin.com",), None),
    ("instagram", "Instagram", ("instagram.com",), "https://instagram.com/"),
    ("medium", "Medium", ("medium.com",), "https://medium.com/@"),
    ("x", "X / Twitter", ("x.com", "twitter.com"), "https://x.com/"),
    ("website", "Personal website", (), None),
)


def _social_host_allowed(host, allowed):
    host = (host or "").lower().strip(".")
    return any(host == name or host.endswith("." + name) for name in allowed)


def _normalise_social_url(raw, allowed, handle_prefix):
    """One social field → (https URL or None, error message or None)."""
    value = " ".join((raw or "").split())
    if not value:
        return None, None
    if len(value) > SOCIAL_MAX_LENGTH:
        return None, "Keep each link under 300 characters."
    lowered = value.lower()
    for scheme in ("javascript:", "data:", "vbscript:", "file:", "ftp:"):
        if lowered.startswith(scheme):
            return None, "Links must start with https:// — that address was refused."
    if lowered.startswith("http://"):
        # Upgraded rather than rejected: nobody should lose a link over the
        # scheme they typed, and the stored value is always secure.
        value = "https://" + value[len("http://"):]
    elif value.startswith("@"):
        if not handle_prefix:
            return None, "Enter a full https:// link, not a handle."
        value = handle_prefix + value[1:]
    elif "://" not in value:
        if handle_prefix and "/" not in value and "." not in value:
            value = handle_prefix + value
        else:
            value = "https://" + value.lstrip("/")
    try:
        parsed = urllib.parse.urlsplit(value)
        host = parsed.hostname or ""
    except ValueError:
        return None, "That link does not look right."
    if parsed.scheme != "https" or not host:
        return None, "Use a full https:// link."
    if parsed.username or parsed.password or "." not in host:
        return None, "That link does not look right."
    if allowed and not _social_host_allowed(host, allowed):
        return None, f"That link is not on {allowed[0]} — paste the address of your own profile there."
    if len(value) > SOCIAL_MAX_LENGTH:
        return None, "Keep each link under 300 characters."
    return value, None


def _social_links_input(form, stored_raw=None):
    """Read the five optional link fields → (json text or None, error or None)."""
    if not any(f"social_{key}" in form for key, *_ in SOCIAL_PLATFORMS):
        # A form that never rendered these fields (the reminders panel, the
        # guest card) leaves the stored links exactly as they were.
        return stored_raw, None
    links = {}
    for key, label, allowed, handle_prefix in SOCIAL_PLATFORMS:
        url, error = _normalise_social_url(form.get(f"social_{key}"), allowed, handle_prefix)
        if error:
            return None, f"{label}: {error}"
        if url:
            links[key] = url
    if not links:
        return None, None
    return json.dumps(links, ensure_ascii=False), None


def _parse_social_links(raw):
    """Stored JSON → {key: https url}, dropping anything else."""
    if not raw:
        return {}
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    clean = {}
    for key, _label, _allowed, _prefix in SOCIAL_PLATFORMS:
        value = data.get(key)
        if isinstance(value, str) and value.startswith("https://") \
                and len(value) <= SOCIAL_MAX_LENGTH:
            clean[key] = value
    return clean


def _handle_taken(conn, handle, except_visitor=None):
    row = conn.execute(
        "select visitor_id from profiles where handle = ?", (handle,)
    ).fetchone()
    return bool(row and row["visitor_id"] != except_visitor)


def _upcoming_dates(conn, visitor_id, horizon_days=90):
    """This visitor's reminder-worthy dates within the horizon, nearest first.

    Uses the caller's connection so a request never opens a second one.
    Uses simple calendar arithmetic: a date "occurs" on its (month, day).
    """
    rows = conn.execute(
        "select * from personal_dates where visitor_id = ? order by month, day", (visitor_id,)
    ).fetchall()
    upcoming = []
    today = date.today()
    for row in rows:
        occurrence = _next_occurrence(today, row["month"], row["day"])
        days_until = (occurrence - today).days
        if days_until <= horizon_days:
            label = _format_human(occurrence)
            if row["year"]:
                label += f" · turns {occurrence.year - row['year']}"
            # Calculate Kashmiri Tithi
            tithi_meta = None
            try:
                base_year = row["year"] if row["year"] else today.year
                target_date = date(base_year, row["month"], row["day"])
                tithi_info = calendar_tithi.get_tithi(target_date)
                upcoming_lunar = calendar_tithi.find_upcoming_tithi(tithi_info["index"], today)
                tithi_meta = {
                    "tithi_name": tithi_info["tithi_name"],
                    "paksha": tithi_info["paksha"],
                    "full_label": tithi_info["full_label"],
                    "significance": tithi_info.get("significance", ""),
                    "next_occurrence": upcoming_lunar
                }
            except Exception:
                pass

            upcoming.append({
                "id": row["id"],
                "title": row["title"],
                "month": row["month"],
                "day": row["day"],
                "year": row["year"],
                "notes": row["notes"],
                "date_label": label,
                "days_until": days_until,
                "remind": bool(row["remind"]),
                "days_before": row["days_before"],
                "is_public": bool(row["is_public"]),
                "tithi": tithi_meta
            })
    upcoming.sort(key=lambda d: d["days_until"])
    return upcoming


def _next_occurrence(today, month, day):
    try:
        candidate = date(today.year, month, day)
    except ValueError:
        # Feb 29 → celebrate Mar 1 on common years
        candidate = date(today.year, month, 1) + timedelta(days=day - 1)
    if candidate < today:
        try:
            candidate = date(today.year + 1, month, day)
        except ValueError:
            candidate = date(today.year + 1, month, 1) + timedelta(days=day - 1)
    return candidate


def _profile_payload(conn, visitor_id):
    profile = _get_profile(conn, visitor_id)
    if profile is None:
        return None
    data = dict(profile)
    data.pop("password_hash", None)
    data["upcoming"] = _upcoming_dates(conn, profile["visitor_id"])
    data["social_links_map"] = _parse_social_links(_row_get(profile, "social_links"))
    data["moderation_state"] = _member_moderation_state(profile)
    data["moderation_message"] = _member_moderation_message(
        profile, data["moderation_state"]
    )
    return data


COMPLETENESS_FIELDS = [
    ("display_name", "your display name"),
    ("handle", "your username"),
    ("bio", "a line about you"),
    ("location", "where your family is from"),
    ("family_name", "your family name"),
    ("birthday", "your birthday"),
    ("email", "your email — it unlocks sign-in and reminders"),
]


def _profile_completeness(profile):
    """Small, honest progress meter for the profile page."""
    if not profile:
        return None
    done = sum(1 for key, _ in COMPLETENESS_FIELDS if profile.get(key))
    missing = [label for key, label in COMPLETENESS_FIELDS if not profile.get(key)]
    return {"done": done, "total": len(COMPLETENESS_FIELDS), "missing": missing}


@app.route("/profile/delete", methods=["POST"])
def profile_delete():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _get_profile(conn, visitor)
        if not profile:
            return redirect(url_for("profile_page"))

        owner_id = _profile_owner_id(conn, visitor) or profile["visitor_id"]
        email_key = (profile["email"] or "").strip().lower()
        old_avatar_path = profile["avatar_path"]

        # Every table that keys off this profile. Each statement names a table
        # in the schema, so a failure here is a real error and gets logged
        # instead of quietly orphaning the member's data.
        handle_key = (profile["handle"] or "").strip().lower()
        cleanups = (
            ("device bindings", "delete from device_bindings where profile_visitor_id = ? or visitor_id = ?", (owner_id, visitor)),
            ("personal dates", "delete from personal_dates where visitor_id = ?", (owner_id,)),
            ("follows", "delete from follows where follower_key = ? or followee_key = ?", (owner_id, owner_id)),
            ("saved stories", "delete from story_favorites where profile_visitor_id = ?", (owner_id,)),
            ("notifications", "delete from notifications where recipient_key = ? or actor_key = ?", (owner_id, owner_id)),
            ("story likes", "delete from story_likes where profile_visitor_id = ?", (owner_id,)),
            ("story reflections", "delete from story_comments where profile_visitor_id = ?", (owner_id,)),
            ("story reactions", "delete from reactions where visitor_id = ?", (owner_id,)),
            ("story views", "delete from story_views where visitor_id = ?", (owner_id,)),
            ("story comments", "delete from comments where visitor_id = ?", (owner_id,)),
            ("community post likes", "delete from post_likes where post_id in (select id from community_posts where visitor_id = ?)", (owner_id,)),
            ("community comment likes", "delete from post_comment_likes where comment_id in (select id from post_comments where post_id in (select id from community_posts where visitor_id = ?))", (owner_id,)),
            ("community post comments", "delete from post_comments where post_id in (select id from community_posts where visitor_id = ?)", (owner_id,)),
            ("community posts", "delete from community_posts where visitor_id = ?", (owner_id,)),
            ("post likes", "delete from post_likes where visitor_id = ?", (owner_id,)),
            ("post comment likes", "delete from post_comment_likes where visitor_id = ? or comment_id in (select id from post_comments where visitor_id = ?)", (owner_id, owner_id)),
            ("post comments", "delete from post_comments where visitor_id = ?", (owner_id,)),
            ("family room memberships", "delete from family_room_members where visitor_id = ?", (owner_id,)),
        )
        if email_key:
            cleanups += (
                ("subscribers", "delete from subscribers where lower(email) = ?", (email_key,)),
                ("email outbox", "delete from email_outbox where lower(to_email) = ?", (email_key,)),
            )
        for label, sql, params in cleanups:
            try:
                conn.execute(sql, params)
            except Exception as exc:
                app.logger.error("Profile delete: could not clear %s: %s", label, exc)
        if handle_key:
            # Approved stories stay in the archive, but the link back to the
            # deleted profile is removed so the old handle is not advertised.
            try:
                conn.execute(
                    "update published_stories set author_handle = null"
                    " where lower(author_handle) = ?",
                    (handle_key,),
                )
            except Exception as exc:
                app.logger.error("Profile delete: could not unlink published stories: %s", exc)
        if email_key:
            # Leave no live sign-in or registration code pointing at a
            # profile that no longer exists.
            conn.execute("delete from signin_codes where email = ?", (email_key,))
            conn.execute("delete from pending_verifications where email = ?", (email_key,))

        conn.execute("delete from profiles where visitor_id = ?", (owner_id,))
        conn.commit()
        # The profile row is gone, so its picture is no longer referenced.
        if old_avatar_path:
            _delete_media_if_unreferenced(old_avatar_path)

        resp = redirect(url_for("profile_page"))
        # Hand this browser a fresh device key (the old names are cleared for
        # cookies issued by earlier releases), then let it land on the guest card.
        for cookie_key in ["satisar_visitor_id", "satisar_client_id", "visitor_id"]:
            resp.delete_cookie(cookie_key)
        g.new_visitor = uuid.uuid4().hex
        return resp
    except Exception as e:
        app.logger.error("Error deleting profile: %s", e)
        return redirect(url_for("profile_page"))
    finally:
        conn.close()


@app.route("/profile", methods=["GET", "POST"])
def profile_page():
    visitor = _visitor_id()
    conn = _connect_community()

    def _prefill_email():
        value = (request.args.get("email") or "").strip()
        return value if len(value) <= 254 and EMAIL_RE.match(value) else ""

    def _render(error=None, saved=False, salutation=None):
        """The only render path for GET, saves and every validation failure, so
        a rejected edit never drops a signed-in member back onto the guest card."""
        current = _profile_payload(conn, visitor)
        saved_stories = []
        stored_profile = _get_profile(conn, visitor)
        has_password = bool(stored_profile and stored_profile["password_hash"])
        if current is not None:
            current["followers"], current["following"] = _follow_counts(conn, current["visitor_id"])
            current["is_bound_here"] = current["visitor_id"] != visitor
            saved_rows = conn.execute(
                "select story_key from story_favorites where profile_visitor_id = ? order by created_at desc",
                (current["visitor_id"],),
            ).fetchall()
            catalogues = {
                "archive": RECORDED_ARCHIVE_STORIES,
                "rajatarangini": RAJATARANGINI_STORIES,
                "folktale": FOLKTALES,
                "interview": INTERVIEW_MEMORIES,
            }
            for saved_row in saved_rows:
                collection, _, key = saved_row["story_key"].partition(":")
                if collection == "community":
                    item = conn.execute(
                        "select slug, title, category from published_stories where slug = ?", (key,)
                    ).fetchone()
                    if item:
                        saved_stories.append({**dict(item), "href": f"/stories/{key}", "collection": "Community story", "key": saved_row["story_key"]})
                    continue
                item = next(
                    (entry for entry in catalogues.get(collection, [])
                     if entry.get("id") == key or entry.get("slug") == key),
                    None,
                )
                if item:
                    if collection == "archive":
                        href = _archive_story_href(key)
                    else:
                        href = {
                            "rajatarangini": f"/stories/rajatarangini/{key}",
                            "interview": f"/memories/{key}",
                        }.get(collection, f"/folktales/{key}")
                    saved_stories.append({
                        "title": item["title"],
                        "href": href,
                        "collection": STORY_COLLECTIONS.get(collection, "Story"),
                        "key": saved_row["story_key"],
                    })
        return render_template(
            "profile.html",
            active_path="",
            profile=current,
            avatar_colors=AVATAR_COLORS,
            public_reasons=PUBLIC_REASONS,
            saved=saved,
            error=error,
            salutation=salutation,
            completeness=_profile_completeness(current),
            prefill_email=_prefill_email(),
            saved_stories=saved_stories,
            has_password=has_password,
            next_url=_safe_next(request.args.get("next") or request.form.get("next")),
        )

    is_new_profile = False
    try:
        if request.method == "POST":
            form = request.form
            existing = _get_profile(conn, visitor)
            owner_id = existing["visitor_id"] if existing is not None else visitor
            creating = existing is None
            next_url = _safe_next(request.args.get("next") or form.get("next"))

            def stored(key, default=None):
                """The row's current value, or the default on a first save."""
                if existing is not None and key in existing.keys():
                    return existing[key]
                return default

            password_hash = stored("password_hash")
            if creating:
                new_password = form.get("password") or ""
                if len(new_password) < 12 or len(new_password) > 128:
                    return _render(error="Choose a password with 12 to 128 characters."), 400
                password_hash = generate_password_hash(new_password)

            def field(key, limit=None, default=None):
                """A control the template didn't render leaves the stored value alone;
                the guest form and the reminders form each post only their own fields."""
                if key not in form:
                    return stored(key, default)
                value = (form.get(key) or "").strip()
                return value[:limit] if limit else value

            def flag(key, default=0):
                """Checkbox tri-state: the forms that render a switch also render a
                hidden 0 after it, so "unchecked" reaches the server as 0 instead
                of looking like a field the template never rendered."""
                raw = form.get(key)
                if raw is None:
                    value = stored(key)
                    return (1 if value else 0) if value is not None else default
                return 0 if str(raw).strip().lower() in ("", "0", "false", "off", "no") else 1

            display_name = field("display_name", 60, "")
            handle = _handle_slug(field("handle", 60, ""))
            if not 2 <= len(display_name) <= 60:
                return _render(error="Please use a display name between 2 and 60 characters."), 400
            if len(handle) < 2:
                return _render(error="Please use a username with at least two letters or numbers — spaces and capitals are fine."), 400
            if _handle_taken(conn, handle, owner_id):
                return _render(error="That handle is already taken — try another."), 400

            if "birthday" in form:
                birthday_raw = (form.get("birthday") or "").strip()
                birthday = None
                if birthday_raw:
                    try:
                        parsed = date.fromisoformat(birthday_raw)
                        birthday = f"{parsed.month:02d}-{parsed.day:02d}"
                    except ValueError:
                        return _render(error="Birthday should be a real date."), 400
            else:
                birthday = stored("birthday")

            email = field("email", 254, "")
            if len(email) > 254 or (email and not EMAIL_RE.match(email)):
                return _render(error="That email address doesn't look right."), 400
            phone = (
                re.sub(r"[^\d+]", "", (form.get("phone") or ""))[:20] or None
                if "phone" in form
                else stored("phone")
            )

            # ---- OTP gate: no new profile row until this address is proven ----
            email_key = email.strip().lower()
            previous_email = (stored("email") or "").strip().lower()
            if email_key and conn.execute(
                "select 1 from profiles where lower(email) = ? and visitor_id != ?",
                (email_key, owner_id),
            ).fetchone():
                # A profile registered over a live address would inherit that
                # account's sign-in codes — always send those members to Sign in.
                return _render(error="That email already belongs to a profile — use the Sign In tab instead."), 400
            if creating or (email_key and email_key != previous_email):
                if not email_key:
                    return _render(error=VERIFY_MISSING), 400
                verified, reason = _consume_registration_code(
                    conn, email_key, form.get("verification_code")
                )
                if not verified:
                    return _render(error=reason), 400
                email_verified = 1
            else:
                # Unchanged address: keep whatever state it already had, so
                # accounts made before the OTP rule are never locked out.
                email_verified = 1 if (email_key and stored("email_verified")) else 0

            avatar_color = form.get("avatar_color") if "avatar_color" in form else None
            avatar_color = avatar_color or stored("avatar_color") or "moss"
            if avatar_color not in AVATAR_COLORS:
                avatar_color = "moss"
            # One optional profile photo. Older forms (the reminders panel, for
            # one) never send this field, so a saved photo survives them.
            avatar_path = stored("avatar_path")
            old_avatar_path = avatar_path
            if "avatar_path" in form:
                candidate = (form.get("avatar_path") or "").strip()
                if candidate and not PROFILE_AVATAR_RE.match(candidate):
                    return _render(error="That profile photo could not be saved. Please try again."), 400
                avatar_path = candidate or None
            archive_access = form.get("archive_access") if "archive_access" in form else None
            archive_access = archive_access or stored("archive_access") or "stories-comments"
            if archive_access not in PUBLIC_REASONS:
                archive_access = "stories-comments"

            # Optional links: normalised to https, validated per platform, and
            # stored as JSON. A refused value stops the whole save with a clear
            # message instead of silently dropping the member's work.
            social_links_value, social_error = _social_links_input(
                form, stored("social_links")
            )
            if social_error:
                return _render(error=social_error), 400

            # A new profile picture arrives with the save, not before it. The
            # browser keeps the crop in memory, so an abandoned edit uploads
            # nothing. Validation above has already passed at this point.
            avatar_upload = request.files.get("avatar_image")
            if avatar_upload is not None and avatar_upload.filename:
                if not _images_enabled():
                    return _render(error="Profile photos are not switched on yet."), 503
                if _rate_limited(f"image-upload:{owner_id}", IMAGE_UPLOAD_LIMIT, 3600):
                    return _render(
                        error="You have uploaded several photos recently. Please try again in an hour."
                    ), 429
                raw_avatar = avatar_upload.read(IMAGE_MAX_BYTES + 1)
                try:
                    avatar_payload = _process_upload_image(raw_avatar, PROFILE_AVATAR_EDGE)
                except ValueError as exc:
                    return _render(error=str(exc)), 400
                new_avatar_path = f"profiles/{uuid.uuid4().hex}.webp"
                try:
                    stored_avatar = _storage_upload(new_avatar_path, avatar_payload)
                except Exception:
                    app.logger.exception("profile photo upload failed")
                    return _render(error="The photo could not be stored. Please try again."), 502
                if not stored_avatar:
                    return _render(error="The photo could not be stored. Please try again."), 502
                avatar_path = new_avatar_path

            saved_values = (
                handle, display_name,
                field("bio", 400) or None,
                field("location", 160) or None,
                field("family_name", 160) or None,
                avatar_color,
                avatar_path,
                birthday,
                email or None,
                phone,
                # New profiles are discoverable, while personal fields remain
                # hidden until their owner opts in on the Privacy tab.
                flag("is_public", 1),
                flag("show_birthday", 0),
                flag("show_location", 0),
                flag("show_family_name", 0),
                flag("show_email", 0),
                flag("show_dates_publicly", 0),
                archive_access,
                flag("email_reminders", 0),
                email_verified,
                password_hash,
                field("gotra", 80) or None,
                field("bhairav", 80) or None,
                field("isht_deity", 80) or None,
                field("kuldevi", 80) or None,
                flag("show_gotra", 0),
                flag("show_bhairav", 0),
                flag("show_isht_deity", 0),
                flag("show_kuldevi", 0),
                social_links_value,
                flag("show_social_links", 0),
            )
            if existing is not None and owner_id != visitor:
                # Signed in on this device via email code: update the profile where
                # it lives (its original key) instead of creating a duplicate.
                conn.execute(
                    """update profiles set handle=?, display_name=?, bio=?, location=?,
                       family_name=?, avatar_color=?, avatar_path=?, birthday=?, email=?, phone=?, is_public=?,
                       show_birthday=?, show_location=?, show_family_name=?, show_email=?,
                       show_dates_publicly=?, archive_access=?, email_reminders=?,
                       email_verified=?, password_hash=?,
                       gotra=?, bhairav=?, isht_deity=?, kuldevi=?,
                       show_gotra=?, show_bhairav=?, show_isht_deity=?, show_kuldevi=?,
                       social_links=?, show_social_links=?,
                       updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
                       where visitor_id=?""",
                    saved_values + (owner_id,),
                )
            else:
                is_new_profile = creating
                conn.execute(
                    """
                    insert into profiles (visitor_id, handle, display_name, bio, location,
                        family_name, avatar_color, avatar_path, birthday, email, phone, is_public,
                        show_birthday, show_location, show_family_name, show_email,
                        show_dates_publicly, archive_access, email_reminders, email_verified, password_hash,
                        gotra, bhairav, isht_deity, kuldevi,
                        show_gotra, show_bhairav, show_isht_deity, show_kuldevi,
                        social_links, show_social_links,
                        created_at, updated_at)
                    values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?, strftime('%Y-%m-%dT%H:%M:%fZ','now'), strftime('%Y-%m-%dT%H:%M:%fZ','now'))
                    on conflict(visitor_id) do update set
                        handle=excluded.handle, display_name=excluded.display_name,
                        bio=excluded.bio, location=excluded.location,
                        family_name=excluded.family_name, avatar_color=excluded.avatar_color,
                        avatar_path=excluded.avatar_path,
                        birthday=excluded.birthday, email=excluded.email, phone=excluded.phone,
                        is_public=excluded.is_public, show_birthday=excluded.show_birthday,
                        show_location=excluded.show_location,
                        show_family_name=excluded.show_family_name,
                        show_email=excluded.show_email,
                        show_dates_publicly=excluded.show_dates_publicly,
                        archive_access=excluded.archive_access,
                        email_reminders=excluded.email_reminders,
                        email_verified=excluded.email_verified,
                        password_hash=excluded.password_hash,
                        gotra=excluded.gotra, bhairav=excluded.bhairav,
                        isht_deity=excluded.isht_deity,
                        kuldevi=excluded.kuldevi,
                        show_gotra=excluded.show_gotra, show_bhairav=excluded.show_bhairav,
                        show_isht_deity=excluded.show_isht_deity,
                        show_kuldevi=excluded.show_kuldevi,
                        social_links=excluded.social_links,
                        show_social_links=excluded.show_social_links,
                        updated_at=excluded.updated_at
                    """,
                    (visitor,) + saved_values,
                )
            conn.commit()
            # The old picture is safe to remove only after the new path is saved,
            # and only when no other row still uses it.
            if old_avatar_path and old_avatar_path != avatar_path:
                _delete_media_if_unreferenced(old_avatar_path)
            if creating and next_url:
                # They arrived from a story, so hand them straight back to it
                # with the account ready rather than dropping them on a
                # dashboard they never asked for.
                return redirect(next_url)
        salutation = None
        if request.method == "POST":
            current = _profile_payload(conn, visitor)
            if current is not None:
                words = (current["display_name"] or "").split()
                first = words[0] if words else "friend"
                salutation = (
                    f"Namaskar, {first} — your corner of the archive is ready."
                    if is_new_profile
                    else f"Welcome back, {first}."
                )
        return _render(
            saved=request.method == "POST" or request.args.get("photo") == "removed",
            salutation=salutation,
        )
    finally:
        conn.close()


# The privacy switches on /profile save themselves the moment they are flipped,
# so the column names accepted here are the only ones a request may name. An
# update built from a whitelist cannot be steered at another column.
PRIVACY_TOGGLE_FIELDS = (
    "is_public",
    "show_birthday",
    "show_location",
    "show_family_name",
    "show_email",
    "show_dates_publicly",
    "show_gotra",
    "show_bhairav",
    "show_isht_deity",
    "show_kuldevi",
    "show_social_links",
)


@app.post("/api/profile/privacy")
def profile_privacy_toggle():
    """Save one privacy switch on its own, for the instant toggle.

    Only members can reach it, only a known switch can be named, and only a
    real boolean is written. The form still carries every switch, so a reader
    without JavaScript loses nothing: they press Save profile instead.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _get_profile(conn, visitor)
        if profile is None:
            return jsonify({
                "ok": False,
                "error": "Create your profile first.",
                "needProfile": True,
                "signIn": url_for("profile_page"),
            }), 403
        payload = _json_dict()
        name = _text(payload.get("field"))
        if name not in PRIVACY_TOGGLE_FIELDS:
            return jsonify({
                "ok": False,
                "error": "That is not a privacy setting on a profile.",
            }), 400
        value = payload.get("value")
        if not isinstance(value, bool):
            return jsonify({"ok": False, "error": "A switch is either on or off."}), 400
        conn.execute(
            f"update profiles set {name} = ?, updated_at = ? where visitor_id = ?",
            (1 if value else 0, _iso_now(), profile["visitor_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True, "field": name, "value": value})


@app.post("/profile/photo/remove")
def profile_photo_remove():
    """Drop the member's profile photo and its stored object.

    The old path is read before the column is cleared, then the object is
    removed only after the save, and only if no other row still uses it.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    old_avatar_path = ""
    try:
        profile = _get_profile(conn, visitor)
        if profile is None:
            return redirect(url_for("profile_page"))
        owner_id = _profile_owner_id(conn, visitor) or profile["visitor_id"]
        old_avatar_path = profile["avatar_path"] or ""
        conn.execute(
            "update profiles set avatar_path = null,"
            " updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') where visitor_id = ?",
            (owner_id,),
        )
        conn.commit()
    finally:
        conn.close()
    if old_avatar_path:
        _delete_media_if_unreferenced(old_avatar_path)
    return redirect(url_for("profile_page") + "?photo=removed")


@app.post("/api/profile/photo")
def profile_photo_save():
    """Save or remove only the profile photo, for the inline button on /profile.

    Text edits in the profile form stay untouched because this writes one column.
    The photo still runs through the shared image pass: resized to 512px, WebP,
    EXIF stripped, and stored under profiles/ in the public bucket.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    old_avatar_path = ""
    new_path = ""
    try:
        profile = _get_profile(conn, visitor)
        if profile is None:
            return jsonify({
                "ok": False,
                "error": "Create your profile first.",
                "needProfile": True,
                "signIn": url_for("profile_page"),
            }), 403
        owner_id = _profile_owner_id(conn, visitor) or profile["visitor_id"]
        avatar_color = profile["avatar_color"] or "moss"
        initial = ((profile["display_name"] or "?").strip()[:1] or "?").upper()
        remove = (request.form.get("remove") or "").strip().lower() in ("1", "true", "yes")
        upload = request.files.get("avatar_image")

        if remove:
            old_avatar_path = profile["avatar_path"] or ""
            conn.execute(
                "update profiles set avatar_path = null, updated_at = ? where visitor_id = ?",
                (_iso_now(), owner_id),
            )
            conn.commit()
        elif upload is not None and upload.filename:
            if not _images_enabled():
                return jsonify({
                    "ok": False,
                    "error": "Profile photos are not switched on yet.",
                }), 503
            if _rate_limited(f"image-upload:{owner_id}", IMAGE_UPLOAD_LIMIT, 3600):
                return jsonify({
                    "ok": False,
                    "error": "You have uploaded several photos recently. Please try again in an hour.",
                }), 429
            raw_avatar = upload.read(IMAGE_MAX_BYTES + 1)
            try:
                avatar_payload = _process_upload_image(raw_avatar, PROFILE_AVATAR_EDGE)
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            new_path = f"profiles/{uuid.uuid4().hex}.webp"
            try:
                stored_avatar = _storage_upload(new_path, avatar_payload)
            except Exception:
                app.logger.exception("profile photo upload failed")
                return jsonify({
                    "ok": False,
                    "error": "The photo could not be stored. Please try again.",
                }), 502
            if not stored_avatar:
                return jsonify({
                    "ok": False,
                    "error": "The photo could not be stored. Please try again.",
                }), 502
            old_avatar_path = profile["avatar_path"] or ""
            try:
                conn.execute(
                    "update profiles set avatar_path = ?, updated_at = ? where visitor_id = ?",
                    (new_path, _iso_now(), owner_id),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                _storage_delete(new_path)
                app.logger.exception("profile photo record update failed")
                return jsonify({
                    "ok": False,
                    "error": "The photo could not be saved. Please try again.",
                }), 502
        else:
            return jsonify({"ok": False, "error": "Choose a photo to save."}), 400
    finally:
        conn.close()

    if old_avatar_path and old_avatar_path != new_path:
        _delete_media_if_unreferenced(old_avatar_path)
    return jsonify({
        "ok": True,
        "removed": remove,
        "avatar_path": new_path or None,
        "avatar_url": image_url(new_path),
        "avatar_color": avatar_color,
        "initial": initial,
    })


@app.post("/profile/saved/remove")
def profile_saved_remove():
    """Take one story off the reading shelf.

    This is the no-JavaScript path for the Remove button on /profile; the same
    button also calls the favourites endpoint when scripts are running.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _get_profile(conn, visitor)
        if profile is None:
            return redirect(url_for("profile_page"))
        story_key = (request.form.get("story_key") or "").strip()
        collection, _, slug = story_key.partition(":")
        if collection and slug:
            owner = _profile_owner_id(conn, visitor) or profile["visitor_id"]
            conn.execute(
                "delete from story_favorites where profile_visitor_id = ? and story_key = ?",
                (owner, story_key),
            )
            conn.commit()
    finally:
        conn.close()
    return redirect(url_for("profile_page") + "#saved-stories")


@app.post("/api/profile/dates")
def personal_date_create():
    visitor = _visitor_id()
    body = _json_dict()
    title = _text(body.get("title"))
    month, day = body.get("month"), body.get("day")
    year = body.get("year")
    try:
        month, day = int(month), int(day)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            raise ValueError
        date(2000, month, day)
    except (TypeError, ValueError):
        return jsonify({"error": "Please choose a valid month and day."}), 400
    if not 2 <= len(title) <= 80:
        return jsonify({"error": "Give the date a name between 2 and 80 characters."}), 400
    year_val = None
    if year not in (None, ""):
        try:
            year_val = int(year)
            if not 1 <= year_val <= 9999:
                raise ValueError
        except (TypeError, ValueError):
            return jsonify({"error": "Year should be a number like 1948."}), 400
    try:
        days_before = max(0, min(30, int(body.get("days_before", 1) or 1)))
    except (TypeError, ValueError):
        days_before = 1
    conn = _connect_community()
    try:
        if _get_profile(conn, visitor) is None:
            return jsonify({"error": "Create your free profile to keep personal dates.", "needProfile": True}), 403
        owner = _profile_owner_id(conn, visitor)
        conn.execute(
            """insert into personal_dates (id, visitor_id, title, month, day, year, notes,
               remind, days_before, is_public)
               values (?,?,?,?,?,?,?,?,?,?)""",
            (
                uuid.uuid4().hex, owner, title, month, day, year_val,
                _text(body.get("notes"))[:300] or None,
                1 if body.get("remind", True) else 0,
                days_before,
                1 if body.get("is_public") else 0,
            ),
        )
        conn.commit()
        upcoming = _upcoming_dates(conn, owner)
    finally:
        conn.close()
    return jsonify({"ok": True, "upcoming": upcoming}), 201


@app.post("/api/profile/dates/<date_id>/delete")
def personal_date_delete(date_id):
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        owner = _profile_owner_id(conn, visitor)
        conn.execute(
            "delete from personal_dates where id = ? and visitor_id = ?", (date_id, owner)
        )
        conn.commit()
        upcoming = _upcoming_dates(conn, owner)
    finally:
        conn.close()
    return jsonify({"ok": True, "upcoming": upcoming})


@app.get("/api/profile/reminders")
def reminders_api():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        owner = _profile_owner_id(conn, visitor)
        upcoming = _upcoming_dates(conn, owner, horizon_days=30)
    finally:
        conn.close()
    due = [d for d in upcoming if d["remind"] and 0 <= d["days_until"] <= d["days_before"]]
    return jsonify({"ok": True, "upcoming": upcoming, "due": due})


# -------------------------------------------------------------------- follows

def _follow_counts(conn, profile_visitor_id):
    followers = conn.execute(
        f"select count(*) n from follows where followee_key = ?"
        f" and {_actor_is_public('follower_key')} and {_actor_is_public('followee_key')}",
        (profile_visitor_id,),
    ).fetchone()["n"]
    following = conn.execute(
        f"select count(*) n from follows where follower_key = ?"
        f" and {_actor_is_public('follower_key')} and {_actor_is_public('followee_key')}",
        (profile_visitor_id,),
    ).fetchone()["n"]
    return followers, following


def _follow_list(conn, profile_visitor_id, kind):
    """Profiles in a member's followers or following list, newest first.

    kind is 'followers' (people who follow this profile) or 'following'
    (people this profile follows). Returns display info for each person; the
    caller is responsible for access control.
    """
    if kind == "followers":
        sql = (
            "select p.handle, p.display_name, p.avatar_color, p.avatar_path, p.is_public "
            "from follows f join profiles p on p.visitor_id = f.follower_key "
            "where f.followee_key = ? and p.is_hidden = 0"
            " and " + _actor_is_public("f.followee_key") +
            " order by f.created_at desc"
        )
    else:
        sql = (
            "select p.handle, p.display_name, p.avatar_color, p.avatar_path, p.is_public "
            "from follows f join profiles p on p.visitor_id = f.followee_key "
            "where f.follower_key = ? and p.is_hidden = 0"
            " and " + _actor_is_public("f.follower_key") +
            " order by f.created_at desc"
        )
    rows = conn.execute(sql, (profile_visitor_id,)).fetchall()
    return [
        {
            "handle": row["handle"],
            "display_name": row["display_name"],
            "avatar_color": row["avatar_color"] or "moss",
            "avatar_path": row["avatar_path"],
            "is_public": bool(row["is_public"]),
        }
        for row in rows
    ]


def _can_view_follow_lists(conn, target_visitor_id, viewer_profile):
    """True when the viewer may see a profile's follower/following lists.

    Only the profile owner and that profile's followers may see the lists.
    """
    if viewer_profile is None:
        return False
    viewer_id = viewer_profile["visitor_id"]
    if viewer_id == target_visitor_id:
        return True
    return bool(
        conn.execute(
            "select 1 from follows where follower_key = ? and followee_key = ?",
            (viewer_id, target_visitor_id),
        ).fetchone()
    )


# --------------------------------------------------- community feed and people

POST_MAX_CHARS = 1200
POST_COMMENT_MAX_CHARS = 600
FEED_LIMIT = 40
# A note is a line left for one member. It goes into their notification bell
# rather than a mailbox of its own, so personal contact costs us one row.
NOTE_MAX_CHARS = 400
NOTE_RATE_LIMIT = 5
NOTE_RATE_WINDOW_MIN = 10


def _member_or_none(conn, visitor):
    """The signed-in member's profile, or None for a guest device."""
    return _get_profile(conn, visitor) if visitor else None


def _notify(conn, recipient_key, actor_key, kind, post_id=None, excerpt=None, limit=140):
    """Record one notification, never for your own action."""
    if not recipient_key or not actor_key or recipient_key == actor_key:
        return
    conn.execute(
        "insert into notifications"
        " (id, recipient_key, actor_key, kind, post_id, excerpt, created_at)"
        " values (?,?,?,?,?,?,?)",
        (
            uuid.uuid4().hex, recipient_key, actor_key, kind, post_id,
            (excerpt or "")[:limit], _iso_now(),
        ),
    )


NOTIFICATION_LINES = {
    "like": "liked your post",
    "reply": "replied to your post",
    "comment_reply": "replied to your comment",
    "follow": "started following you",
    "note": "sent you a note",
}


@app.get("/api/notifications")
def notifications_api():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        owner = _profile_owner_id(conn, visitor)
        if not owner:
            return jsonify({"ok": True, "unread": 0, "items": []})
        rows = conn.execute(
            f"select * from notifications where recipient_key = ?"
            f" and (kind = 'review' or {_actor_is_public('actor_key')})"
            " order by created_at desc limit 15",
            (owner,),
        ).fetchall()
        unread = conn.execute(
            f"select count(*) n from notifications where recipient_key = ? and read_at is null"
            f" and (kind = 'review' or {_actor_is_public('actor_key')})",
            (owner,),
        ).fetchone()["n"]
        profiles = {
            row["visitor_id"]: row
            for row in conn.execute("select * from profiles").fetchall()
        }
    finally:
        conn.close()

    items = []
    for row in rows:
        kind = row["kind"]
        if kind == "review":
            items.append({
                "id": row["id"],
                "kind": kind,
                "line": row["excerpt"] or "New submission for review",
                "excerpt": "",
                "actor_name": "Submission",
                "actor_handle": None,
                "url": "/review",
                "when": timeago(row["created_at"]),
                "read": bool(row["read_at"]),
            })
            continue
        actor = profiles.get(row["actor_key"])
        if row["post_id"]:
            target = f"/community#post-{row['post_id']}"
        elif actor is not None:
            target = f"/u/{actor['handle']}"
        else:
            target = "/people"
        items.append({
            "id": row["id"],
            "kind": kind,
            "line": NOTIFICATION_LINES.get(kind, "sent you a note"),
            "excerpt": row["excerpt"] or "",
            "actor_name": actor["display_name"] if actor is not None else "A member",
            "actor_handle": actor["handle"] if actor is not None else None,
            "url": target,
            "when": timeago(row["created_at"]),
            "read": bool(row["read_at"]),
        })
    return jsonify({"ok": True, "unread": unread, "items": items})


@app.post("/api/notifications/read")
def notifications_read():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        owner = _profile_owner_id(conn, visitor)
        if owner:
            conn.execute(
                "update notifications set read_at = strftime('%Y-%m-%dT%H:%M:%fZ','now')"
                " where recipient_key = ? and read_at is null",
                (owner,),
            )
            conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


def _fold_text(value):
    """Case- and diacritic-insensitive form for search.

    Kashmiri transliterations arrive with macrons and underdots (Angār, Śāradā)
    while a reader types plain ASCII. NFKD splits an accented letter into its
    base plus a combining mark; dropping the marks lets "Angar" meet "Angār"
    without touching what is stored or displayed.
    """
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _matches_query(text, needle):
    """Exact folded match first, then a vowel-insensitive transliteration pass.

    NFKD alone turns Śāradā into "sarada", which still misses the common English
    spelling "Sharda" (the inherent vowel is dropped and ś is written sh). The
    second pass compares consonant skeletons, so those spellings meet without
    changing what is stored or shown; it only runs when the literal match fails.
    """
    folded = _fold_text(text)
    if needle in folded:
        return True

    def skeleton(value):
        value = value.replace("sh", "s")
        return "".join(ch for ch in value if ch not in "aeiou")

    needle_skeleton = skeleton(needle)
    return len(needle_skeleton) >= 3 and needle_skeleton in skeleton(folded)


def _reading_minutes(*texts, words_per_minute=200):
    """A calm estimate for the story header: never less than a minute."""
    words = len(" ".join(str(part or "") for part in texts).split())
    return max(1, math.ceil(words / words_per_minute))


def _snippet(text, needle, width=170):
    """A short window of text around the matched word, for search results."""
    flat = " ".join((text or "").split())
    if not flat:
        return ""
    at = _fold_text(flat).find(_fold_text(needle)) if needle else -1
    if at < 0:
        return flat[:width] + ("…" if len(flat) > width else "")
    start = max(0, at - width // 3)
    end = min(len(flat), start + width)
    return ("…" if start else "") + flat[start:end] + ("…" if end < len(flat) else "")


@app.route("/search")
def search():
    """One box over everything the archive holds: members, posts, stories, places."""
    query = (request.args.get("q") or "").strip()[:80]
    needle = _fold_text(query)
    results = {"members": [], "posts": [], "stories": [], "recorded": [],
               "chronicle": [], "folktales": [], "songs": [], "interviews": [],
               "places": [], "festivals": []}
    if needle:
        conn = _connect_community()
        try:
            owner = _profile_owner_id(conn, _visitor_id())
            results["members"] = _public_people(conn, query=query, viewer_owner=owner, limit=8)
            for post in _community_feed(conn, owner, limit=200):
                if _matches_query(post["body"], needle):
                    results["posts"].append({
                        **post,
                        "snippet": _snippet(post["body"], needle),
                    })
                    if len(results["posts"]) >= 8:
                        break
        finally:
            conn.close()

        for story in _published_stories():
            haystack = f"{story['title']} {story['category']} {story['excerpt']} {story['body']}"
            if _matches_query(haystack, needle):
                results["stories"].append({
                    "slug": story["slug"],
                    "title": story["title"],
                    "category": story["category"],
                    "snippet": _snippet(story["excerpt"] or story["body"], needle),
                    "meta": story["author_name"],
                })
                if len(results["stories"]) >= 8:
                    break

        for tale in RECORDED_ARCHIVE_STORIES:
            haystack = " ".join(str(tale.get(k) or "") for k in
                                ("title", "snippet", "region", "contributor", "tags"))
            if _matches_query(haystack, needle):
                results["recorded"].append({
                    "slug": tale["id"],
                    "href": _archive_story_href(tale["id"]),
                    "title": tale["title"],
                    "category": tale.get("region") or "Recorded",
                    "snippet": _snippet(tale.get("snippet") or "", needle),
                    "meta": tale.get("contributor") or "",
                })
                if len(results["recorded"]) >= 8:
                    break

        for tale in RAJATARANGINI_STORIES:
            haystack = " ".join([str(tale.get(k) or "") for k in
                                 ("title", "subtitle", "period", "summary")]
                                + [str(p) for p in tale.get("paragraphs") or []])
            if _matches_query(haystack, needle):
                results["chronicle"].append({
                    "slug": tale["slug"],
                    "title": tale["title"],
                    "category": tale.get("period") or "Chronicle",
                    "snippet": _snippet(tale.get("summary") or "", needle),
                    "meta": "Rajatarangini",
                })

        for tale in FOLKTALES:
            haystack = " ".join(str(tale.get(k) or "") for k in ("title", "summary", "category", "storyText"))
            if _matches_query(haystack, needle):
                results["folktales"].append({
                    "slug": tale["slug"],
                    "title": tale["title"],
                    "category": tale["category"],
                    "snippet": _snippet(tale.get("summary") or tale.get("storyText", ""), needle),
                    "meta": tale.get("readingUrl") or "Folktale",
                })

        for song in SONGS:
            haystack = " ".join(str(song.get(k) or "") for k in
                                ("title", "subtitle", "category", "when_sung",
                                 "attribution", "excerpt"))
            for stanza in song.get("stanzas") or []:
                haystack += " " + " ".join(stanza.get("original") or [])
                haystack += " " + " ".join(stanza.get("meaning") or [])
            if _matches_query(haystack, needle):
                results["songs"].append({
                    "slug": song["slug"],
                    "title": song["title"],
                    "category": song.get("category") or "Song",
                    "snippet": _snippet(song.get("excerpt") or "", needle),
                    "meta": song.get("when_sung") or "",
                })

        for memory in INTERVIEW_MEMORIES:
            haystack = " ".join(str(memory.get(k) or "") for k in
                                ("title", "subtitle", "excerpt", "place", "byline", "interviewer", "themes"))
            if _matches_query(haystack, needle):
                results["interviews"].append({
                    "slug": memory["slug"],
                    "title": memory["title"],
                    "category": "Interview",
                    "snippet": _snippet(memory.get("excerpt") or "", needle),
                    "meta": memory.get("byline") or "",
                })
                if len(results["interviews"]) >= 6:
                    break

        for place in _trinity_records("places"):
            haystack = " ".join(str(place.get(k) or "") for k in
                                ("name", "kashmiri_name", "description", "category", "coordinates"))
            if _matches_query(haystack, needle):
                results["places"].append({
                    "slug": place.get("id"),
                    "title": place.get("name") or "Place",
                    "category": place.get("category") or "Place",
                    "snippet": _snippet(place.get("description") or "", needle),
                    "meta": "Places",
                })

        for entry in sorted(_festival_index().values(), key=lambda item: item.get("title") or ""):
            seo = _festival_seo_copy(entry["slug"], entry)
            haystack = " ".join(str(part or "") for part in (
                entry.get("title"), entry.get("tithi"), entry.get("note"),
                seo.get("title"), seo.get("description"), seo.get("intro"),
            ))
            if _matches_query(haystack, needle):
                results["festivals"].append({
                    "slug": entry["slug"],
                    "title": entry.get("title") or "Observance",
                    "category": entry.get("tithi") or "Observance",
                    "snippet": _snippet(entry.get("note") or seo.get("intro")
                                       or entry.get("tithi") or "", needle),
                    "meta": "Observance",
                })

    total = sum(len(group) for group in results.values())
    return render_template(
        "search.html",
        active_path="/search",
        query=query,
        results=results,
        total=total,
    )


PEOPLE_SEARCH_FIELDS = {
    "any": "Every field",
    "name": "Name or handle",
    "gotra": "Gotra",
    "bhairav": "Bhairav",
    "isht": "Isht Devi / Devta",
    "kuldevi": "Kuldevi / Kuldevta",
    "place": "Ancestral place",
}


def _people_search_clauses(field):
    """Searchable columns for one filter, each behind its own privacy switch.

    A hidden heritage field is not merely absent from the card: it is never
    matched, so a search can neither return nor confirm it.
    """
    name = ["lower(handle) like ?", "lower(display_name) like ?"]
    gotra = ["(show_gotra = 1 and lower(coalesce(gotra, '')) like ?)"]
    bhairav = ["(show_bhairav = 1 and lower(coalesce(bhairav, '')) like ?)"]
    isht = ["(show_isht_deity = 1 and lower(coalesce(isht_deity, '')) like ?)"]
    kuldevi = ["(show_kuldevi = 1 and lower(coalesce(kuldevi, '')) like ?)"]
    place = [
        "(show_location = 1 and lower(coalesce(location, '')) like ?)",
        "(show_family_name = 1 and lower(coalesce(family_name, '')) like ?)",
    ]
    if field == "gotra":
        return gotra
    if field == "bhairav":
        return bhairav
    if field == "isht":
        return isht
    if field == "kuldevi":
        return kuldevi
    if field == "place":
        return place
    if field == "name":
        return name
    return name + gotra + bhairav + isht + kuldevi + place


def _public_people(conn, query="", viewer_owner=None, limit=60, field="any"):
    """Public members, with follow state and follower counts for the viewer."""
    sql = "select * from profiles where is_public = 1 and is_hidden = 0"
    params = []
    if query:
        clauses = _people_search_clauses(field)
        sql += " and (" + " or ".join(clauses) + ")"
        params.extend([f"%{query.lower()}%"] * len(clauses))
    sql += " order by lower(display_name) limit ?"
    params.append(int(limit))
    rows = conn.execute(sql, params).fetchall()

    following = set()
    if viewer_owner:
        following = {
            row["followee_key"]
            for row in conn.execute(
                "select followee_key from follows where follower_key = ?", (viewer_owner,)
            ).fetchall()
        }

    # Two aggregates for the whole page instead of two queries per member. The
    # database sits in another region, so ten members used to mean twenty round
    # trips before a single card could be drawn.
    follower_totals = {
        r["followee_key"]: r["n"]
        for r in conn.execute(
            f"select followee_key, count(*) n from follows"
            f" where {_actor_is_public('follower_key')} and {_actor_is_public('followee_key')}"
            " group by followee_key"
        ).fetchall()
    }
    following_totals = {
        r["follower_key"]: r["n"]
        for r in conn.execute(
            f"select follower_key, count(*) n from follows"
            f" where {_actor_is_public('follower_key')} and {_actor_is_public('followee_key')}"
            " group by follower_key"
        ).fetchall()
    }

    members = []
    for row in rows:
        key = row["visitor_id"]
        if viewer_owner and key == viewer_owner:
            continue
        followers = follower_totals.get(key, 0)
        following_count = following_totals.get(key, 0)
        members.append({
            "handle": row["handle"],
            "display_name": row["display_name"],
            "avatar_color": row["avatar_color"] or "moss",
            "avatar_path": row["avatar_path"],
            "bio": row["bio"],
            "location": row["location"] if row["show_location"] else None,
            "family_name": row["family_name"] if row["show_family_name"] else None,
            "gotra": row["gotra"] if row["show_gotra"] else None,
            "bhairav": row["bhairav"] if row["show_bhairav"] else None,
            "isht_deity": (
                _row_get(row, "isht_deity")
                if _row_get(row, "show_isht_deity", 1) else None
            ),
            "kuldevi": (
                _row_get(row, "kuldevi")
                if _row_get(row, "show_kuldevi", 1) else None
            ),
            "followers": followers,
            "following_count": following_count,
            "viewer_follows": key in following,
        })
    return members


def _community_feed(conn, viewer_owner, limit=FEED_LIMIT, topic=None):
    """Newest posts with author, likes and replies, in one pass of queries."""
    posts = conn.execute(
        f"select * from community_posts where {_actor_is_public('visitor_id')}"
        f" and visitor_id not in ({HIDDEN_VISITOR_IDS_SQL})"
        + (" and topic = ?" if topic else "")
        + " order by created_at desc limit ?",
        ((topic, int(limit)) if topic else (int(limit),)),
    ).fetchall()
    if not posts:
        return []
    ids = [row["id"] for row in posts]
    marks = ",".join(["?"] * len(ids))

    author_ids = {row["visitor_id"] for row in posts if row["visitor_id"]}
    people = {}
    if author_ids:
        author_marks = ",".join("?" for _ in author_ids)
        people = {
            row["visitor_id"]: row
            for row in conn.execute(
                f"select * from profiles where visitor_id in ({author_marks})",
                tuple(author_ids),
            ).fetchall()
        }
    like_counts = {}
    for row in conn.execute(
        f"select post_id, count(*) n from post_likes where post_id in ({marks})"
        f" and {_actor_is_public('visitor_id')} group by post_id",
        ids,
    ).fetchall():
        like_counts[row["post_id"]] = row["n"]

    mine = set()
    if viewer_owner:
        mine = {
            row["post_id"]
            for row in conn.execute(
                f"select post_id from post_likes where visitor_id = ? and post_id in ({marks})",
                [viewer_owner] + ids,
            ).fetchall()
        }

    comments = {}
    for row in conn.execute(
        f"select * from post_comments where post_id in ({marks})"
        f" and {_actor_is_public('visitor_id')}"
        f" and visitor_id not in ({HIDDEN_VISITOR_IDS_SQL})"
        " order by created_at asc",
        ids,
    ).fetchall():
        comments.setdefault(row["post_id"], []).append(dict(row))

    feed = []
    for row in posts:
        person = people.get(row["visitor_id"])
        feed.append({
            "id": row["id"],
            "body": row["body"],
            "topic": _row_get(row, "topic"),
            "created_at": row["created_at"],
            "author_handle": person["handle"] if person else None,
            "author_name": person["display_name"] if person else "A member",
            "avatar_color": (person["avatar_color"] if person else None) or "moss",
            "avatar_path": person["avatar_path"] if person else None,
            "likes": like_counts.get(row["id"], 0),
            "liked": row["id"] in mine,
            "comments": comments.get(row["id"], []),
            "comment_count": len(comments.get(row["id"], [])),
            "is_mine": bool(viewer_owner) and row["visitor_id"] == viewer_owner,
        })
    return feed


@app.route("/community")
def community():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _member_or_none(conn, visitor)
        owner = _profile_owner_id(conn, visitor) if profile else None
        allowed_topics = ("memories", "phrases", "recipes", "questions")
        selected_topic = (request.args.get("topic") or "").strip().lower()
        if selected_topic not in allowed_topics:
            selected_topic = ""
        posts = _community_feed(conn, owner, topic=selected_topic or None)
        people = _public_people(conn, viewer_owner=owner, limit=5)
    finally:
        conn.close()
    return render_template(
        "community.html",
        active_path="/community",
        profile=profile,
        posts=posts,
        people=people,
        selected_topic=selected_topic,
        community_topics=(("memories", "Memories"), ("phrases", "Phrases"), ("recipes", "Recipes"), ("questions", "Questions")),
        structured_data=[
            _webpage_jsonld(
                "Community Notes & Memories — Satisar Archives",
                "The community table of Satisar Archives: short notes, questions and "
                "remembered details shared by Kashmiri families, answered by others who remember.",
                "/community",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Community", "/community")),
        ],
    )


@app.post("/community/post")
def community_post_create():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _member_or_none(conn, visitor)
        if profile is None:
            return redirect(url_for("profile_page"))
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        owner = _profile_owner_id(conn, visitor)
        body = " ".join((request.form.get("body") or "").split())
        if not 2 <= len(body) <= POST_MAX_CHARS:
            return redirect(url_for("community"))
        if _rate_limited(f"post:{owner}", 8, 600):
            return redirect(url_for("community"))
        topic = (request.form.get("topic") or "").strip().lower()
        if topic not in {"memories", "phrases", "recipes", "questions"}:
            topic = None
        conn.execute(
            "insert into community_posts (id, visitor_id, body, topic, created_at)"
            " values (?,?,?,?,?)",
            (uuid.uuid4().hex, owner, body, topic, _iso_now()),
        )
        conn.commit()
    finally:
        conn.close()
    # posted=1 tells the page this submit succeeded, so the draft it kept while
    # the member was typing is thrown away instead of being restored on arrival.
    return redirect(url_for("community", posted=1) + "#feed")


@app.post("/community/<post_id>/like")
def community_post_like(post_id):
    visitor = _visitor_id()
    # The feed posts here with fetch(), so a like updates in place instead of
    # reloading the page under the reader. Same rule, two answers.
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        post = conn.execute(
            f"select visitor_id from community_posts where id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()
        if post is None:
            abort(404)
        profile = _member_or_none(conn, visitor)
        if profile is None:
            if wants_json:
                return jsonify({
                    "error": "Create a profile to like posts.",
                    "needProfile": True,
                }), 403
            return redirect(url_for("profile_page"))
        blocked = _moderation_block_response(profile, wants_json=wants_json)
        if blocked is not None:
            return blocked
        owner = _profile_owner_id(conn, visitor)
        already = conn.execute(
            "select 1 from post_likes where post_id = ? and visitor_id = ?", (post_id, owner)
        ).fetchone()
        if already:
            conn.execute(
                "delete from post_likes where post_id = ? and visitor_id = ?", (post_id, owner)
            )
            liked_now = False
        else:
            conn.execute(
                "insert or ignore into post_likes (post_id, visitor_id, created_at)"
                " values (?,?,?)",
                (post_id, owner, _iso_now()),
            )
            _notify(conn, post["visitor_id"], owner, "like", post_id)
            liked_now = True
        conn.commit()
        likes = conn.execute(
            f"select count(*) n from post_likes where post_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()["n"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "liked": liked_now, "likes": likes})
    return redirect(url_for("community") + f"#post-{post_id}")


@app.post("/community/<post_id>/comment")
def community_post_comment(post_id):
    visitor = _visitor_id()
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        post = conn.execute(
            f"select visitor_id from community_posts where id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()
        if post is None:
            abort(404)
        profile = _member_or_none(conn, visitor)
        if profile is None:
            if wants_json:
                return jsonify({
                    "error": "Create a profile to reply.",
                    "needProfile": True,
                }), 403
            return redirect(url_for("profile_page"))
        blocked = _moderation_block_response(profile, wants_json=wants_json)
        if blocked is not None:
            return blocked
        owner = _profile_owner_id(conn, visitor)
        # A reply can point at an existing comment on this same post. Anything
        # else (missing, deleted, or from another post) becomes a top-level
        # reply, so a stale form can never link across posts.
        parent_id = (request.form.get("parent_id") or "").strip() or None
        if parent_id and conn.execute(
            f"select 1 from post_comments where id = ? and post_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (parent_id, post_id),
        ).fetchone() is None:
            parent_id = None
        body = " ".join((request.form.get("body") or "").split())
        if not 2 <= len(body) <= POST_COMMENT_MAX_CHARS:
            if wants_json:
                return jsonify({
                    "error": f"A reply needs 2 to {POST_COMMENT_MAX_CHARS} characters."
                }), 400
            return redirect(url_for("community") + f"#post-{post_id}")
        if _rate_limited(f"post-comment:{owner}", 12, 600):
            if wants_json:
                return jsonify({
                    "error": "That is a lot of replies in a short time — wait a moment."
                }), 429
            return redirect(url_for("community") + f"#post-{post_id}")
        comment_id = uuid.uuid4().hex
        conn.execute(
            "insert into post_comments"
            " (id, post_id, visitor_id, author_name, body, parent_id, created_at)"
            " values (?,?,?,?,?,?,?)",
            (
                comment_id, post_id, owner, profile["display_name"], body,
                parent_id, _iso_now(),
            ),
        )
        _notify(conn, post["visitor_id"], owner, "reply", post_id, body)
        # A reply aimed at someone's line also reaches that member: before this,
        # only the post's author was told, so a conversation between two people
        # left one of them without a bell.
        if parent_id:
            parent = conn.execute(
                "select visitor_id from post_comments where id = ?", (parent_id,)
            ).fetchone()
            if parent is not None:
                _notify(
                    conn, parent["visitor_id"], owner, "comment_reply", post_id, body
                )
        conn.commit()
        comment_count = conn.execute(
            f"select count(*) n from post_comments where post_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()["n"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({
            "ok": True,
            "comment": {
                "id": comment_id,
                "parent_id": parent_id,
                "author_name": profile["display_name"],
                "avatar_color": profile["avatar_color"] or "moss",
                "avatar_url": image_url(profile["avatar_path"]),
                "body": body,
            },
            "comment_count": comment_count,
        })
    return redirect(url_for("community_post_page", post_id=post_id) + f"#comment-{comment_id}")


@app.route("/community/<post_id>")
def community_post_page(post_id):
    """One post and its whole conversation, on a page of its own.

    The feed is for skimming; replies, likes on replies and deleting happen
    here, the way a post opens up on LinkedIn or Instagram.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _member_or_none(conn, visitor)
        owner = _profile_owner_id(conn, visitor) if profile else None
        row = conn.execute(
            f"select * from community_posts where id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()
        if row is None:
            abort(404)
        author = conn.execute(
            "select * from profiles where visitor_id = ? and is_hidden = 0",
            (row["visitor_id"],),
        ).fetchone()
        likes = conn.execute(
            f"select count(*) n from post_likes where post_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (post_id,),
        ).fetchone()["n"]
        liked = bool(owner and conn.execute(
            "select 1 from post_likes where post_id = ? and visitor_id = ?",
            (post_id, owner),
        ).fetchone())
        rows = conn.execute(
            f"select * from post_comments where post_id = ?"
            f" and {_actor_is_public('visitor_id')} order by created_at asc",
            (post_id,),
        ).fetchall()
        people = {
            person["visitor_id"]: person
            for person in conn.execute(
                "select visitor_id, display_name, handle, avatar_color, avatar_path"
                " from profiles where is_hidden = 0"
            ).fetchall()
        }
        like_counts, liked_by_me = {}, set()
        if rows:
            ids = [item["id"] for item in rows]
            marks = ",".join(["?"] * len(ids))
            like_counts = {
                item["comment_id"]: item["n"]
                for item in conn.execute(
                    f"select comment_id, count(*) n from post_comment_likes"
                    f" where comment_id in ({marks}) and {_actor_is_public('visitor_id')}"
                    " group by comment_id",
                    ids,
                ).fetchall()
            }
            if owner:
                liked_by_me = {
                    item["comment_id"]
                    for item in conn.execute(
                        f"select comment_id from post_comment_likes"
                        f" where visitor_id = ? and comment_id in ({marks})",
                        [owner] + ids,
                    ).fetchall()
                }
    finally:
        conn.close()

    post = {
        "id": row["id"],
        "body": row["body"],
        "created_at": row["created_at"],
        "author_name": author["display_name"] if author else "A member",
        "author_handle": author["handle"] if author else None,
        "avatar_color": (author["avatar_color"] if author else None) or "moss",
        "avatar_path": author["avatar_path"] if author else None,
        "is_mine": bool(owner) and row["visitor_id"] == owner,
        "likes": likes,
        "liked": liked,
        "comment_count": len(rows),
    }

    comments, by_id = [], {}
    for item in rows:
        person = people.get(item["visitor_id"])
        comment = dict(item)
        comment["author_name"] = item["author_name"] or (
            person["display_name"] if person else "A member"
        )
        comment["avatar_color"] = (person["avatar_color"] if person else None) or "moss"
        comment["avatar_path"] = person["avatar_path"] if person else None
        comment["likes"] = like_counts.get(item["id"], 0)
        comment["liked"] = item["id"] in liked_by_me
        comment["is_mine"] = bool(owner) and item["visitor_id"] == owner
        # The person who wrote the post can clear any reply under it.
        comment["can_delete"] = bool(owner) and (
            item["visitor_id"] == owner or row["visitor_id"] == owner
        )
        comment["replies"] = []
        comments.append(comment)
        by_id[item["id"]] = comment

    top_level = []
    for comment in comments:
        parent = by_id.get(comment.get("parent_id"))
        if parent is not None and parent is not comment:
            parent["replies"].append(comment)
        else:
            top_level.append(comment)

    return render_template(
        "community_post.html",
        active_path="/community",
        profile=profile,
        post=post,
        comments=top_level,
    )


@app.post("/community/comment/<comment_id>/like")
def community_comment_like(comment_id):
    """Toggle a heart on one reply."""
    visitor = _visitor_id()
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        comment = conn.execute(
            f"select c.post_id from post_comments c"
            f" join community_posts p on p.id = c.post_id"
            f" where c.id = ? and {_actor_is_public('c.visitor_id')}"
            f" and {_actor_is_public('p.visitor_id')}",
            (comment_id,),
        ).fetchone()
        if comment is None:
            abort(404)
        profile = _member_or_none(conn, visitor)
        if profile is None:
            if wants_json:
                return jsonify({
                    "error": "Create a profile to like replies.",
                    "needProfile": True,
                }), 403
            return redirect(url_for("profile_page"))
        blocked = _moderation_block_response(profile, wants_json=wants_json)
        if blocked is not None:
            return blocked
        owner = _profile_owner_id(conn, visitor)
        already = conn.execute(
            "select 1 from post_comment_likes where comment_id = ? and visitor_id = ?",
            (comment_id, owner),
        ).fetchone()
        if already:
            conn.execute(
                "delete from post_comment_likes where comment_id = ? and visitor_id = ?",
                (comment_id, owner),
            )
            liked_now = False
        else:
            conn.execute(
                "insert or ignore into post_comment_likes"
                " (comment_id, visitor_id, created_at) values (?,?,?)",
                (comment_id, owner, _iso_now()),
            )
            liked_now = True
        conn.commit()
        likes = conn.execute(
            f"select count(*) n from post_comment_likes where comment_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (comment_id,),
        ).fetchone()["n"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "liked": liked_now, "likes": likes})
    return redirect(
        url_for("community_post_page", post_id=comment["post_id"]) + f"#comment-{comment_id}"
    )


@app.post("/community/comment/<comment_id>/delete")
def community_comment_delete(comment_id):
    """Remove a reply — its author, or the member who wrote the post."""
    visitor = _visitor_id()
    wants_json = _wants_json() or request.headers.get("X-Requested-With") == "fetch"
    conn = _connect_community()
    try:
        comment = conn.execute(
            f"select c.* from post_comments c"
            f" join community_posts p on p.id = c.post_id"
            f" where c.id = ? and {_actor_is_public('c.visitor_id')}"
            f" and {_actor_is_public('p.visitor_id')}",
            (comment_id,),
        ).fetchone()
        if comment is None:
            if wants_json:
                return jsonify({"error": "That reply is already gone."}), 404
            abort(404)
        profile = _member_or_none(conn, visitor)
        if profile is None:
            if wants_json:
                return jsonify({
                    "error": "Create a profile to manage replies.",
                    "needProfile": True,
                }), 403
            return redirect(url_for("profile_page"))
        owner = _profile_owner_id(conn, visitor)
        post = conn.execute(
            "select visitor_id from community_posts where id = ?", (comment["post_id"],)
        ).fetchone()
        allowed = comment["visitor_id"] == owner or (
            post is not None and post["visitor_id"] == owner
        )
        if not allowed:
            if wants_json:
                return jsonify({"error": "You can only delete your own replies."}), 403
            abort(403)
        children = [
            item["id"]
            for item in conn.execute(
                "select id from post_comments where parent_id = ?", (comment_id,)
            ).fetchall()
        ]
        for child_id in children:
            conn.execute(
                "delete from post_comment_likes where comment_id = ?", (child_id,)
            )
        conn.execute("delete from post_comments where parent_id = ?", (comment_id,))
        conn.execute("delete from post_comment_likes where comment_id = ?", (comment_id,))
        conn.execute("delete from post_comments where id = ?", (comment_id,))
        conn.commit()
        remaining = conn.execute(
            f"select count(*) n from post_comments where post_id = ?"
            f" and {_actor_is_public('visitor_id')}",
            (comment["post_id"],),
        ).fetchone()["n"]
    finally:
        conn.close()
    if wants_json:
        return jsonify({"ok": True, "comment_count": remaining})
    return redirect(
        url_for("community_post_page", post_id=comment["post_id"]) + "#comments"
    )


@app.post("/community/<post_id>/delete")
def community_post_delete(post_id):
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _member_or_none(conn, visitor)
        if profile is None:
            return redirect(url_for("profile_page"))
        owner = _profile_owner_id(conn, visitor)
        post = conn.execute(
            "select visitor_id from community_posts where id = ?", (post_id,)
        ).fetchone()
        if post is None:
            abort(404)
        if post["visitor_id"] != owner:
            abort(403)
        deleted_post = conn.execute(
            "delete from community_posts where id = ? and visitor_id = ?", (post_id, owner)
        )
        if deleted_post.rowcount != 1:
            conn.rollback()
            abort(404)
        conn.execute("delete from post_likes where post_id = ?", (post_id,))
        for item in conn.execute(
            "select id from post_comments where post_id = ?", (post_id,)
        ).fetchall():
            conn.execute(
                "delete from post_comment_likes where comment_id = ?", (item["id"],)
            )
        conn.execute("delete from post_comments where post_id = ?", (post_id,))
        conn.commit()
    finally:
        conn.close()
    return redirect(url_for("community") + "#feed")


@app.route("/people")
def people():
    query = (request.args.get("q") or "").strip()[:60]
    field = (request.args.get("field") or "any").strip().lower()
    if field not in PEOPLE_SEARCH_FIELDS:
        field = "any"
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _member_or_none(conn, visitor)
        owner = _profile_owner_id(conn, visitor) if profile else None
        members = _public_people(conn, query, owner, field=field)
        total = conn.execute(
            "select count(*) n from profiles where is_public = 1 and is_hidden = 0"
        ).fetchone()["n"]
    finally:
        conn.close()
    response = make_response(render_template(
        "people.html",
        active_path="/people",
        profile=profile,
        members=members,
        query=query,
        field=field,
        search_fields=PEOPLE_SEARCH_FIELDS,
        total=total,
    ))
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.post("/api/profiles/<handle>/follow")
def follow_toggle(handle):
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        viewer = _get_profile(conn, visitor)
        if viewer is None:
            return jsonify({
                "error": "Create your free profile to follow members.",
                "needProfile": True,
            }), 403
        target = conn.execute(
            "select * from profiles where handle = ? and is_hidden = 0", (handle.lower(),)
        ).fetchone()
        if target is None:
            return jsonify({"error": "No such member."}), 404
        if target["visitor_id"] == viewer["visitor_id"]:
            return jsonify({"error": "That's your own page — you're already home."}), 400
        existing = conn.execute(
            "select 1 from follows where follower_key = ? and followee_key = ?",
            (viewer["visitor_id"], target["visitor_id"]),
        ).fetchone()
        if existing:
            conn.execute(
                "delete from follows where follower_key = ? and followee_key = ?",
                (viewer["visitor_id"], target["visitor_id"]),
            )
            following = False
        else:
            conn.execute(
                "insert or ignore into follows (follower_key, followee_key) values (?,?)",
                (viewer["visitor_id"], target["visitor_id"]),
            )
            _notify(conn, target["visitor_id"], viewer["visitor_id"], "follow")
            following = True
        conn.commit()
        followers, target_following = _follow_counts(conn, target["visitor_id"])
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "following": following,
        "followers": followers,
        "target_following": target_following,
    })


@app.post("/api/profiles/<handle>/note")
def profile_note(handle):
    """Leave one member a private line.

    Notes are not a inbox: the text lands in the recipient's notification bell,
    where they can open the sender's page and answer. Nothing else is stored, so
    personal contact needs no mailbox, no email relay and no extra service.
    """
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        viewer = _get_profile(conn, visitor)
        if viewer is None:
            return jsonify({
                "error": "Create your free profile to send a note.",
                "needProfile": True,
            }), 403
        blocked = _moderation_block_response(viewer)
        if blocked is not None:
            return blocked
        target = conn.execute(
            "select * from profiles where handle = ? and is_hidden = 0", (handle.lower(),)
        ).fetchone()
        if target is None:
            return jsonify({"error": "No such member."}), 404
        if target["visitor_id"] == viewer["visitor_id"]:
            return jsonify({"error": "That's your own page — no note needed."}), 400
        if not target["is_public"]:
            return jsonify({
                "error": "This member keeps their profile private and cannot receive notes.",
            }), 403

        body = " ".join((request.form.get("body") or "").split())
        if len(body) < 2:
            return jsonify({"error": "Write a line or two first."}), 400
        if len(body) > NOTE_MAX_CHARS:
            return jsonify({
                "error": f"Keep a note under {NOTE_MAX_CHARS} characters.",
            }), 400

        since = (_utcnow() - timedelta(minutes=NOTE_RATE_WINDOW_MIN)).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        sent = conn.execute(
            "select count(*) n from notifications"
            " where actor_key = ? and kind = 'note' and created_at >= ?",
            (viewer["visitor_id"], since),
        ).fetchone()["n"]
        if sent >= NOTE_RATE_LIMIT:
            return jsonify({
                "error": "You've sent a few notes already. Try again in a few minutes.",
            }), 429

        _notify(
            conn, target["visitor_id"], viewer["visitor_id"], "note",
            excerpt=body, limit=NOTE_MAX_CHARS,
        )
        conn.commit()
        name = target["display_name"]
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "message": f"Note sent. {name} will see it in their notifications.",
    })


# -------------------------------------------------- email sending & sign-in codes

DIGEST_HOUR_UTC = 3    # 03:30 UTC == 09:00 India Standard Time (IST = UTC+5:30)
DIGEST_MINUTE_UTC = 30
IST_OFFSET = timedelta(hours=5, minutes=30)
SIGNIN_CODE_TTL_MINUTES = _int_env("SIGNIN_CODE_TTL_MINUTES", 10)
SIGNIN_MAX_ATTEMPTS = _int_env("SIGNIN_MAX_ATTEMPTS", 5)
SIGNIN_REQUEST_LIMIT = _int_env("SIGNIN_REQUEST_LIMIT", 3)
SIGNIN_REQUEST_WINDOW_MIN = _int_env("SIGNIN_REQUEST_WINDOW_MIN", 15)
SIGNIN_VERIFY_EMAIL_LIMIT = _int_env("SIGNIN_VERIFY_EMAIL_LIMIT", 10)
SIGNIN_VERIFY_IP_LIMIT = _int_env("SIGNIN_VERIFY_IP_LIMIT", 30)
SIGNIN_VERIFY_WINDOW_MIN = _int_env("SIGNIN_VERIFY_WINDOW_MIN", 15)
# Registration OTP — a profile row is only created once this code comes back
# from the address it was sent to. Same clock and ceilings as sign-in codes.
VERIFY_CODE_TTL_MINUTES = _int_env("VERIFY_CODE_TTL_MINUTES", SIGNIN_CODE_TTL_MINUTES)
VERIFY_MAX_ATTEMPTS = _int_env("VERIFY_MAX_ATTEMPTS", SIGNIN_MAX_ATTEMPTS)
VERIFY_SEND_LIMIT = _int_env("VERIFY_SEND_LIMIT", SIGNIN_REQUEST_LIMIT)
VERIFY_SEND_WINDOW_MIN = _int_env("VERIFY_SEND_WINDOW_MIN", SIGNIN_REQUEST_WINDOW_MIN)
VERIFY_ATTEMPT_LIMIT = _int_env("VERIFY_ATTEMPT_LIMIT", SIGNIN_VERIFY_EMAIL_LIMIT)
VERIFY_ATTEMPT_WINDOW_MIN = _int_env("VERIFY_ATTEMPT_WINDOW_MIN", SIGNIN_VERIFY_WINDOW_MIN)
ADMIN_SESSION_HOURS = _int_env("ADMIN_SESSION_HOURS", 12)
DIGEST_STAMP_PATH = DATA_DIR / "last_digest.txt"
SMTP_TIMEOUT_SECONDS = _int_env("SMTP_TIMEOUT_SECONDS", 20)


def _utcnow():
    return datetime.now(timezone.utc)


def _iso_now():
    return _utcnow().strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _ist_now():
    return _utcnow() + IST_OFFSET


def _mask_email(address):
    """Partial address for logs: se***@example.com (never the full address)."""
    address = (address or "").strip()
    if "@" not in address:
        return "(no address)"
    local, _, domain = address.partition("@")
    return f"{local[:2]}***@{domain}" if local else f"***@{domain}"


def _smtp_config():
    host = (os.environ.get("SMTP_HOST") or "").strip()
    if not host:
        return None
    return {
        "host": host,
        "port": int((os.environ.get("SMTP_PORT") or "587").strip() or 587),
        "user": (os.environ.get("SMTP_USER") or "").strip(),
        "password": os.environ.get("SMTP_PASSWORD") or "",
        "from": (os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER") or "").strip(),
        "secure": (os.environ.get("SMTP_SECURE") or "tls").strip().lower(),
    }


def _send_email(to_email, subject, body_text, kind="general"):
    """Send via Google Apps Script HTTPS relay, Resend, or SMTP; outbox is journalled."""
    raw_url = os.environ.get("GMAIL_RELAY_URL") or ""
    relay_url = raw_url.strip().strip("[]" + chr(39) + chr(34))
    resend_key = (os.environ.get("RESEND_API_KEY") or "").strip()
    sent_via = "log"

    if relay_url:
        try:
            payload = json.dumps({
                "to": to_email,
                "subject": subject,
                "body": body_text,
            }).encode("utf-8")
            # Google Apps Script redirects 302 -> script.googleusercontent.com
            # Standard urllib converts POST to GET on 302, which drops body.
            # Using requests handles redirect POST cleanly if installed, else urllib with follow.
            try:
                import requests
                r = requests.post(
                    relay_url,
                    data=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=25,
                    allow_redirects=True,
                )
                if r.status_code in (200, 201, 302):
                    sent_via = "smtp"
            except ImportError:
                req = urllib.request.Request(
                    relay_url,
                    data=payload,
                    headers={"Content-Type": "application/json", "User-Agent": "SatisarArchives/1.0"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=25) as resp:
                    if resp.status in (200, 201, 302):
                        sent_via = "smtp"
        except Exception:
            app.logger.exception("Apps Script relay failed for %s", _mask_email(to_email))
            sent_via = "failed"

    if sent_via == "log" and resend_key:
        try:
            req_data = json.dumps({
                "from": os.environ.get("RESEND_FROM", "onboarding@resend.dev"),
                "to": [to_email],
                "subject": subject,
                "text": body_text,
            }).encode("utf-8")
            req = urllib.request.Request(
                "https://api.resend.com/emails",
                data=req_data,
                headers={
                    "Authorization": f"Bearer {resend_key}",
                    "Content-Type": "application/json",
                    "User-Agent": "SatisarArchives/1.0",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status in (200, 201):
                    sent_via = "smtp"
        except Exception:
            app.logger.exception("Resend delivery failed for %s", _mask_email(to_email))
            sent_via = "failed"

    if sent_via == "log":
        config = _smtp_config()
        if config:
            try:
                message = EmailMessage()
                message["From"] = config["from"]
                message["To"] = to_email
                message["Subject"] = subject
                message.set_content(body_text)
                if config["secure"] == "ssl":
                    tls_context = ssl.create_default_context()
                    with smtplib.SMTP_SSL(
                        config["host"], config["port"], timeout=SMTP_TIMEOUT_SECONDS,
                        context=tls_context,
                    ) as server:
                        server.ehlo()
                        if config["user"]:
                            server.login(config["user"], config["password"])
                        server.send_message(message)
                else:
                    with smtplib.SMTP(
                        config["host"], config["port"], timeout=SMTP_TIMEOUT_SECONDS
                    ) as server:
                        server.ehlo()
                        if config["secure"] != "none":
                            server.starttls(context=ssl.create_default_context())
                            server.ehlo()
                        if config["user"]:
                            server.login(config["user"], config["password"])
                        server.send_message(message)
                sent_via = "smtp"
            except Exception:
                app.logger.exception(
                    "Email send failed for %s", _mask_email(to_email)
                )
                sent_via = "failed"
    kind_lower = kind.lower()
    is_auth_email = any(token in kind_lower for token in ("sign-in", "signin", "verification"))
    if sent_via != "smtp":
        # Desk mode: nothing left the machine. Keep personal data and sign-in
        # codes out of the log entirely — ordinary message bodies are readable
        # on the review desk outbox, and codes are never shown anywhere.
        note = (
            "sign-in code withheld from logs"
            if is_auth_email
            else "full text on the review desk outbox"
        )
        app.logger.info(
            "[satisar-mail] %s for %s prepared (%s)", kind, _mask_email(to_email), note
        )
        if FLASK_DEBUG and not is_auth_email:
            for line in body_text.splitlines():
                app.logger.debug("    | %s", line)
    stored_body = (
        "[redacted: this message contained a sign-in code]"
        if is_auth_email
        else body_text
    )
    conn = _connect_community()
    try:
        conn.execute(
            "insert into email_outbox (to_email, subject, body, kind, sent_via) values (?,?,?,?,?)",
            (to_email, subject, stored_body, kind, sent_via),
        )
        conn.execute(
            "delete from email_outbox where id not in "
            "(select id from email_outbox order by id desc limit 200)"
        )
        conn.commit()
    finally:
        conn.close()
    return sent_via



def _mask_email(addr):
    if not addr or "@" not in addr:
        return "your registered email"
    user, domain = addr.split("@", 1)
    if len(user) <= 2:
        masked_user = user[0] + "*"
    else:
        masked_user = user[0] + ("*" * (len(user) - 2)) + user[-1]
    return f"{masked_user}@{domain}"


def _find_profile_by_identifier(conn, identifier):
    raw = (identifier or "").strip()
    if not raw:
        return None
    # 1. Exact match on email
    if "@" in raw:
        return conn.execute("select * from profiles where lower(email) = ?", (raw.lower(),)).fetchone()
    # 2. Match on the username, however it was typed
    clean_handle = _handle_slug(raw)
    row = conn.execute("select * from profiles where lower(handle) = ?", (clean_handle,)).fetchone() if clean_handle else None
    if row:
        return row
    # 3. Match on phone (digits and optional +)
    clean_phone = re.sub(r"[^\d+]", "", raw)
    if clean_phone:
        return conn.execute("select * from profiles where phone = ?", (clean_phone,)).fetchone()
    return None


# ----------------------------------------------- registration OTP (email verify)

VERIFY_MISSING = "Please verify your email before creating a profile."


def _pending_not_expired(row):
    try:
        expires = datetime.strptime(
            row["expires_at"][:26], "%Y-%m-%dT%H:%M:%S.%f"
        ).replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False
    return expires >= _utcnow()


def _latest_pending_code(conn, email):
    """Newest registration code on file for this address, if any."""
    return conn.execute(
        "select * from pending_verifications where email = ? "
        "order by created_at desc, id desc limit 1",
        (email,),
    ).fetchone()


def _consume_registration_code(conn, email, code):
    """Check a 6-digit registration code for this address and burn it.

    Returns (True, None) only for a live, matching, unused code. Everything
    else comes back as the copy to show on the profile form; a wrong or
    missing code always reads the same sentence, so the endpoint never tells
    an attacker which part was off.
    """
    email = (email or "").strip().lower()
    code = (code or "").strip()
    if not email or not re.fullmatch(r"\d{6}", code):
        return False, VERIFY_MISSING
    row = _latest_pending_code(conn, email)
    if row is None:
        return False, VERIFY_MISSING
    if row["used_at"]:
        return False, "That verification code has already been used — request a fresh one."
    if not _pending_not_expired(row):
        return False, "That verification code has expired — request a fresh one."
    if row["attempts"] >= VERIFY_MAX_ATTEMPTS:
        return False, "Too many tries for this code — request a fresh one."
    if not secrets.compare_digest(_hash_code(code), row["code"] or ""):
        conn.execute(
            "update pending_verifications set attempts = attempts + 1 where id = ?",
            (row["id"],),
        )
        conn.commit()
        return False, VERIFY_MISSING
    conn.execute(
        "update pending_verifications set used_at = ?, attempts = attempts + 1 where id = ?",
        (_iso_now(), row["id"]),
    )
    return True, None


@app.post("/auth/send-code")
def auth_send_code():
    """Email a 6-digit registration code. No profile row exists until the
    visitor proves they own this address (POST /profile consumes the code)."""
    body = _json_dict()
    action = _text(body.get("action")).lower() or "register"
    email = _text(body.get("email")).lower()
    if action != "register":
        return jsonify({"error": "That verification action is not supported."}), 400
    if len(email) > 254 or not EMAIL_RE.match(email):
        return jsonify({"error": "That email address doesn't look right."}), 400
    ip = _client_ip()
    if _rate_limited(
        f"register-send-ip:{ip}", VERIFY_SEND_LIMIT * 3, VERIFY_SEND_WINDOW_MIN * 60
    ):
        return jsonify({"error": "Too many code requests — please wait and try again."}), 429

    conn = _connect_community()
    try:
        taken = conn.execute(
            "select 1 from profiles where lower(email) = ?", (email,)
        ).fetchone()
        if taken:
            # Registering over a live address would hand the new profile the
            # old account's sign-in codes — always send them to Sign in instead.
            return jsonify({
                "error": "That email already belongs to a profile — use the Sign In tab instead."
            }), 409
        cutoff = (
            _utcnow() - timedelta(minutes=VERIFY_SEND_WINDOW_MIN)
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        recent = conn.execute(
            "select count(*) n from pending_verifications "
            "where email = ? and created_at >= ? and used_at is null",
            (email, cutoff),
        ).fetchone()["n"]
        if recent >= VERIFY_SEND_LIMIT:
            return jsonify({
                "error": f"A few codes were already sent to this address — try again in {VERIFY_SEND_WINDOW_MIN} minutes."
            }), 429

        code = f"{secrets.randbelow(1000000):06d}"
        expires = (
            _utcnow() + timedelta(minutes=VERIFY_CODE_TTL_MINUTES)
        ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        # One live code per address: any earlier one dies here.
        conn.execute(
            "update pending_verifications set used_at = ? where email = ? and used_at is null",
            (_iso_now(), email),
        )
        conn.execute(
            "insert into pending_verifications (email, code, action, requested_ip, expires_at) "
            "values (?,?,?,?,?)",
            (email, _hash_code(code), action, ip, expires),
        )
        conn.commit()
    finally:
        conn.close()

    body_text = (
        "Hello,\n\n"
        "Your Satisar Archives verification code is:\n\n"
        f"    {code}\n\n"
        f"It works for {VERIFY_CODE_TTL_MINUTES} minutes and can be used once.\n"
        "Enter it on the Profile page to confirm this address and create your profile.\n\n"
        "If you didn't request this code, you can safely ignore this email.\n\n"
        "— Satisar Archives"
    )
    sent_via = _send_email(
        email, "Your Satisar Archives verification code", body_text, kind="verification code"
    )
    return jsonify({
        "ok": True,
        "email": email,
        "masked_email": _mask_email(email),
        "delivery": "email" if sent_via == "smtp" else "desk",
        "expires_in_minutes": VERIFY_CODE_TTL_MINUTES,
    })


@app.post("/auth/verify-code")
def auth_verify_code():
    """Check a registration code without burning it, so the form can confirm
    ownership before it is submitted. POST /profile checks it again."""
    body = _json_dict()
    email = _text(body.get("email")).lower()
    code = _text(body.get("code"))
    if not email or not re.fullmatch(r"\d{6}", code):
        return jsonify({"error": "Enter the 6-digit code from your email."}), 400
    ip = _client_ip()
    window = VERIFY_ATTEMPT_WINDOW_MIN * 60
    if _rate_limited(f"register-verify-email:{email}", VERIFY_ATTEMPT_LIMIT, window) or \
            _rate_limited(f"register-verify-ip:{ip}", VERIFY_ATTEMPT_LIMIT * 3, window):
        return jsonify({"error": "Too many attempts — please wait and try again."}), 429

    conn = _connect_community()
    try:
        row = _latest_pending_code(conn, email)
        if row is None:
            return jsonify({"error": VERIFY_MISSING}), 400
        if row["used_at"]:
            return jsonify({"error": "That verification code has already been used — request a fresh one."}), 400
        if not _pending_not_expired(row):
            return jsonify({"error": "That verification code has expired — request a fresh one."}), 400
        if row["attempts"] >= VERIFY_MAX_ATTEMPTS:
            return jsonify({"error": "Too many tries for this code — request a fresh one."}), 429
        if not secrets.compare_digest(_hash_code(code), row["code"] or ""):
            conn.execute(
                "update pending_verifications set attempts = attempts + 1 where id = ?",
                (row["id"],),
            )
            conn.commit()
            return jsonify({"error": VERIFY_MISSING}), 400
        conn.commit()
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "email": email,
        "masked_email": _mask_email(email),
        "verified": True,
    })


@app.post("/api/auth/request-code")
def auth_request_code():
    body = _json_dict()
    identifier = _text(body.get("identifier")) or _text(body.get("email"))
    if not identifier:
        return jsonify({"error": "Enter your handle, email, or phone number."}), 400
    ip = _client_ip()
    if _rate_limited(
        f"signin-request-ip:{ip}",
        SIGNIN_REQUEST_LIMIT * 3,
        SIGNIN_REQUEST_WINDOW_MIN * 60,
    ):
        return jsonify({"error": "Too many code requests — please wait and try again."}), 429
    conn = _connect_community()
    try:
        profile = _find_profile_by_identifier(conn, identifier)
        if not profile or not profile["email"]:
            return jsonify({
                "error": "No account found with this identifier and a registered email. Please check and try again."
            }), 404
        target_email = profile["email"].strip().lower()
        cutoff = (_utcnow() - timedelta(minutes=SIGNIN_REQUEST_WINDOW_MIN)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        recent = conn.execute(
            "select count(*) n from signin_codes where email = ? and created_at >= ?",
            (target_email, cutoff),
        ).fetchone()["n"]
        if recent >= SIGNIN_REQUEST_LIMIT:
            return jsonify({
                "error": f"A few codes were already sent to this address — try again in {SIGNIN_REQUEST_WINDOW_MIN} minutes."
            }), 429

        code = f"{secrets.randbelow(1000000):06d}"
        expires = (_utcnow() + timedelta(minutes=SIGNIN_CODE_TTL_MINUTES)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        conn.execute(
            "update signin_codes set used_at = ? where email = ? and used_at is null",
            (_iso_now(), target_email),
        )
        conn.execute(
            "insert into signin_codes (email, code, requested_by, expires_at, requested_ip) values (?,?,?,?,?)",
            (target_email, _hash_code(code), _visitor_id(), expires, ip),
        )
        conn.commit()
    finally:
        conn.close()
    words = (profile["display_name"] if profile else "").split()
    first = words[0] if words else "there"
    body_text = (
        f"Hello {first},\n\n"
        f"Your Satisar Archives sign-in code is:\n\n    {code}\n\n"
        f"It works for {SIGNIN_CODE_TTL_MINUTES} minutes and can be used once, on any browser.\n"
        "Enter it on the Profile page to bind that device to your profile.\n\n"
        "If you didn't request this code, you can safely ignore this email.\n\n"
        "— Satisar Archives"
    )
    sent_via = _send_email(target_email, "Your Satisar Archives sign-in code", body_text, kind="sign-in code")
    return jsonify({
        "ok": True,
        "email": target_email,
        "masked_email": _mask_email(target_email),
        "delivery": "email" if sent_via == "smtp" else "desk",
    })


PASSWORD_DUMMY_HASH = generate_password_hash("not-a-real-account-password")


@app.post("/api/auth/password-login")
def auth_password_login():
    body = _json_dict()
    raw_handle = body.get("handle")
    raw_password = body.get("password")
    handle = _handle_slug(raw_handle) if isinstance(raw_handle, str) else ""
    password = raw_password if isinstance(raw_password, str) else ""
    ip = _client_ip()
    if _rate_limited(f"password-login-ip:{ip}", 20, 15 * 60) or (
        handle and _rate_limited(f"password-login-handle:{handle}", 10, 15 * 60)
    ):
        return jsonify({"error": "Too many sign-in attempts. Please wait and try again."}), 429

    conn = _connect_community()
    try:
        profile = conn.execute(
            "select * from profiles where lower(handle) = ?", (handle,)
        ).fetchone() if handle else None
        stored_hash = profile["password_hash"] if profile else None
        try:
            password_matches = check_password_hash(stored_hash or PASSWORD_DUMMY_HASH, password)
            valid = bool(profile and stored_hash and password and password_matches)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            return jsonify({"error": "Username or password is incorrect."}), 401

        visitor = _visitor_id()
        canonical = profile["visitor_id"]
        owns_here = conn.execute(
            "select 1 from profiles where visitor_id = ?", (visitor,)
        ).fetchone()
        if visitor == canonical:
            conn.execute("delete from device_bindings where visitor_id = ?", (visitor,))
        elif owns_here:
            return jsonify({
                "error": "This browser already has its own profile. Sign out first, then sign in."
            }), 409
        else:
            conn.execute(
                """insert into device_bindings (visitor_id, profile_visitor_id, bound_email)
                   values (?,?,?)
                   on conflict(visitor_id) do update set
                     profile_visitor_id = excluded.profile_visitor_id,
                     bound_email = excluded.bound_email,
                     created_at = excluded.created_at""",
                (visitor, canonical, (profile["email"] or "").strip().lower()),
            )
        conn.commit()
        return jsonify({"ok": True, "handle": profile["handle"]})
    finally:
        conn.close()


@app.post("/api/auth/password/set")
def auth_password_set():
    body = _json_dict()
    raw_new_password = body.get("new_password")
    raw_current_password = body.get("current_password")
    new_password = raw_new_password if isinstance(raw_new_password, str) else ""
    current_password = raw_current_password if isinstance(raw_current_password, str) else ""
    if len(new_password) < 12 or len(new_password) > 128:
        return jsonify({"error": "Choose a password with 12 to 128 characters."}), 400

    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return jsonify({"error": "Sign in before setting a password."}), 401
        existing_hash = profile["password_hash"]
        if existing_hash:
            try:
                current_valid = bool(current_password and check_password_hash(existing_hash, current_password))
            except (TypeError, ValueError):
                current_valid = False
            if not current_valid:
                if _rate_limited(
                    f"password-change:{profile['visitor_id']}", 10, 15 * 60
                ):
                    return jsonify({"error": "Too many attempts. Please wait and try again."}), 429
                return jsonify({"error": "Current password is incorrect."}), 400
        conn.execute(
            "update profiles set password_hash = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') where visitor_id = ?",
            (generate_password_hash(new_password), profile["visitor_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify({"ok": True})


@app.post("/api/auth/verify")
def auth_verify():
    body = _json_dict()
    email = _text(body.get("email")).lower()
    code = _text(body.get("code"))
    if not email or not re.fullmatch(r"\d{6}", code):
        return jsonify({"error": "Enter the 6-digit code from your email."}), 400
    ip = _client_ip()
    window = SIGNIN_VERIFY_WINDOW_MIN * 60
    if _rate_limited(f"signin-verify-email:{email}", SIGNIN_VERIFY_EMAIL_LIMIT, window) or \
            _rate_limited(f"signin-verify-ip:{ip}", SIGNIN_VERIFY_IP_LIMIT, window):
        return jsonify({"error": "Too many attempts — please wait and try again."}), 429
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        row = conn.execute(
            "select * from signin_codes where email = ? order by created_at desc limit 1",
            (email,),
        ).fetchone()
        if row is None:
            return jsonify({"error": "That code isn't right — check the digits and try again."}), 400
        if row["used_at"]:
            return jsonify({"error": "That code has already been used — request a fresh one."}), 400
        try:
            expires = datetime.strptime(
                row["expires_at"][:26], "%Y-%m-%dT%H:%M:%S.%f"
            ).replace(tzinfo=timezone.utc)
        except ValueError:
            expires = None
        if expires is not None and expires < _utcnow():
            return jsonify({"error": "That code has expired — request a fresh one."}), 400
        if row["attempts"] >= SIGNIN_MAX_ATTEMPTS:
            return jsonify({"error": "Too many tries for this code — request a fresh one."}), 429
        if not secrets.compare_digest(_hash_code(code), row["code"] or ""):
            attempts = row["attempts"] + 1
            conn.execute(
                "update signin_codes set attempts = attempts + 1 where id = ?", (row["id"],)
            )
            conn.commit()
            if attempts >= SIGNIN_MAX_ATTEMPTS:
                return jsonify({"error": "Too many tries for this code — request a fresh one."}), 429
            return jsonify({"error": "That code isn't right — check the digits and try again."}), 400
        conn.execute(
            "update signin_codes set used_at = ?, attempts = attempts + 1 where id = ?",
            (_iso_now(), row["id"]),
        )
        profile = conn.execute(
            "select * from profiles where lower(email) = ?", (email,)
        ).fetchone()
        if profile is None:
            conn.commit()
            return jsonify({
                "ok": True,
                "noProfile": True,
                "email": email,
                "redirect": "/profile?email=" + urllib.parse.quote(email),
            })
        canonical = profile["visitor_id"]
        owns_here = conn.execute(
            "select 1 from profiles where visitor_id = ?", (visitor,)
        ).fetchone()
        if visitor == canonical:
            conn.execute("delete from device_bindings where visitor_id = ?", (visitor,))
        elif owns_here:
            conn.commit()
            return jsonify({
                "error": "This browser already has its own profile. Use the Sign out button on the Profile page first, then sign in."
            }), 409
        else:
            conn.execute(
                """insert into device_bindings (visitor_id, profile_visitor_id, bound_email)
                   values (?,?,?)
                   on conflict(visitor_id) do update set
                     profile_visitor_id = excluded.profile_visitor_id,
                     bound_email = excluded.bound_email,
                     created_at = excluded.created_at""",
                (visitor, canonical, email),
            )
        conn.commit()
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "handle": profile["handle"],
        "displayName": profile["display_name"],
    })


@app.post("/api/auth/signout")
def auth_signout():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        conn.execute("delete from device_bindings where visitor_id = ?", (visitor,))
        conn.commit()
    finally:
        conn.close()
    # Fresh guest key for this browser; the profile itself stays reachable
    # from any device through its email sign-in code.
    g.new_visitor = uuid.uuid4().hex
    if not request.is_json:
        # The sign-out pill on the profile header is a real form, so it also
        # works with JavaScript off.
        return redirect(url_for("profile_page"))
    return jsonify({"ok": True})


# ------------------------------------------------------------- 9am IST digests

def _digest_items_for(owner_id, horizon_days=60):
    conn = _connect_community()
    try:
        upcoming = _upcoming_dates(conn, owner_id, horizon_days=horizon_days)
    finally:
        conn.close()
    due = [d for d in upcoming if d["remind"] and d["days_until"] <= d["days_before"]]
    soon = [d for d in upcoming if d["remind"] and d not in due and d["days_until"] <= 14]
    return due, soon


def _compose_digest(profile, due, soon):
    words = (profile.get("display_name") or "").split()
    first = words[0] if words else "there"
    lines = [
        f"Good morning {first},",
        "",
        "Here are the family dates you asked the archive to remember:",
        "",
    ]
    if due:
        for d in due:
            when = "Today" if d["days_until"] == 0 else ("Tomorrow" if d["days_until"] == 1 else f"In {d['days_until']} days")
            lines.append(f"  • {when}: {d['title']} — {d['date_label']}")
    else:
        lines.append("  (nothing due today)")
    if soon:
        lines.append("")
        lines.append("Coming up in the next two weeks:")
        for d in soon:
            lines.append(f"  • In {d['days_until']} days: {d['title']} — {d['date_label']}")
    lines += [
        "",
        f"Manage your dates and reminders: {_base_url()}/profile#dates",
        "To stop these emails, untick “Email reminders” on your profile page.",
        "",
        "— Satisar Archives · preserving our roots, one story at a time",
    ]
    return "\n".join(lines)


def send_digests(force=False):
    """Send the daily reminder digest to every opted-in member. Returns (sent, skipped)."""
    conn = _connect_community()
    try:
        members = [
            dict(row)
            for row in conn.execute(
                """select * from profiles
                   where email is not null and email != ''
                     and coalesce(email_reminders, 0) = 1"""
            ).fetchall()
        ]
    finally:
        conn.close()
    today_label = _format_human(_ist_now().date())
    sent = skipped = 0
    for member in members:
        due, soon = _digest_items_for(member["visitor_id"])
        if not due and not force:
            skipped += 1
            continue
        subject = f"Satisar Archives — reminders for {today_label}"
        _send_email(member["email"], subject, _compose_digest(member, due, soon), kind="daily digest")
        sent += 1
    return sent, skipped


def _last_digest_day():
    """The IST date of the last completed digest run, read from the database.

    Older installs recorded this in data/last_digest.txt; that file is still
    read once as a fallback so upgrading never re-sends a digest that already
    went out. New runs are recorded in the ``digest_runs`` table instead, which
    cannot be lost by a redeploy and is visible to every worker process.
    """
    conn = _connect_community()
    try:
        row = conn.execute("select max(run_day) d from digest_runs").fetchone()
        if row and row["d"]:
            return row["d"]
    finally:
        conn.close()
    try:
        return DIGEST_STAMP_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _digest_claim(ist_day):
    """Atomically claim today's digest run. True for exactly one caller.

    The INSERT .. ON CONFLICT DO NOTHING is the entire guard: whichever process
    wins the write is the only one that sends. A restart, a second worker or an
    extra scheduler therefore can never email members twice in a day.
    """
    conn = _connect_community()
    try:
        cursor = conn.execute(
            "insert into digest_runs (run_day, started_at) values (?, ?) "
            "on conflict(run_day) do nothing",
            (ist_day, _iso_now()),
        )
        conn.commit()
        return cursor.rowcount == 1
    finally:
        conn.close()


def _record_digest_run(ist_day, sent, skipped):
    conn = _connect_community()
    try:
        conn.execute(
            """update digest_runs set finished_at = ?, sent = ?, skipped = ?
               where run_day = ?""",
            (_iso_now(), sent, skipped, ist_day),
        )
        conn.commit()
    finally:
        conn.close()


def _run_daily_digest(ist_day):
    """Send once for this IST day. Returns True when this call did the work."""
    if not _digest_claim(ist_day):
        app.logger.info(
            "Daily digest for %s was already handled by another process.", ist_day
        )
        return False
    sent, skipped = send_digests()
    _record_digest_run(ist_day, sent, skipped)
    app.logger.info(
        "[satisar-digest] %s: %s digest(s) sent, %s member(s) with nothing due",
        ist_day, sent, skipped,
    )
    return True


def _digest_scheduler():
    """Once a day at 09:00 IST (03:30 UTC), email opted-in members their due dates."""
    while True:
        try:
            ist_today = _ist_now().date().isoformat()
            now = _utcnow()
            slot = now.replace(hour=DIGEST_HOUR_UTC, minute=DIGEST_MINUTE_UTC, second=0, microsecond=0)
            if _last_digest_day() == ist_today:
                target = slot + timedelta(days=1)
            elif now >= slot:
                _run_daily_digest(ist_today)  # catch-up after downtime
                target = slot + timedelta(days=1)
            else:
                target = slot
            while True:
                remaining = (target - _utcnow()).total_seconds()
                if remaining <= 0:
                    break
                time.sleep(min(120, remaining))
            ist_now = _ist_now().date().isoformat()
            if _last_digest_day() != ist_now:
                _run_daily_digest(ist_now)
        except Exception:
            app.logger.exception("Digest scheduler hiccup")
            time.sleep(30)


def _start_digest_scheduler():
    threading.Thread(target=_digest_scheduler, name="satisar-digest", daemon=True).start()


def _ensure_keeper_key():
    """Make sure the keeper key file exists from the very first start.

    Both ``python app.py`` and a WSGI host (``python serve.py``) need it, so it
    is written here at import rather than only inside the dev launcher.
    """
    try:
        _admin_key()
    except Exception:
        app.logger.exception("Could not prepare the keeper key")


def _maybe_start_scheduler_from_import():
    """Optional in-process scheduler for a single-process deployment.

    Production normally runs the scheduler as its own process
    (``python tools/run_digest.py --loop``). Set START_DIGEST_SCHEDULER=1 to
    keep it inside this process instead - useful on a host where running a
    second process is awkward. The per-day claim in SQLite still makes a
    duplicate send impossible even if two workers both start it.
    """
    if _env_flag("START_DIGEST_SCHEDULER", False):
        _start_digest_scheduler()


def _digest_status():
    now = _utcnow()
    ist_today = _ist_now().date().isoformat()
    stamp = _last_digest_day()
    slot = now.replace(hour=DIGEST_HOUR_UTC, minute=DIGEST_MINUTE_UTC, second=0, microsecond=0)
    if stamp == ist_today:
        target = slot + timedelta(days=1)
    elif now >= slot:
        target = now  # catch-up fires within seconds of the scheduler waking
    else:
        target = slot
    minutes = max(0, int((target - now).total_seconds() // 60))
    conn = _connect_community()
    try:
        opted = conn.execute(
            """select count(*) n from profiles
               where email is not null and email != '' and coalesce(email_reminders, 0) = 1"""
        ).fetchone()["n"]
    finally:
        conn.close()
    return {
        "last": stamp or "never",
        "next_in_minutes": minutes,
        "opted_in": opted,
        "smtp_configured": _smtp_config() is not None,
        "sent_today": stamp == ist_today,
    }


@app.post("/api/profile/digest-test")
def profile_digest_test():
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        profile = _get_profile(conn, visitor)
        if profile is None:
            return jsonify({"error": "Create your profile first."}), 403
        if _rate_limited(f"digest-test:{profile['visitor_id']}", 3, 3600):
            return jsonify({
                "error": "You have sent several previews recently. Please try again in an hour.",
            }), 429
        if not profile["email"]:
            return jsonify({"error": "Add your email above first — the preview is sent to it."}), 400
        due, soon = _digest_items_for(profile["visitor_id"])
        if not due and not soon:
            return jsonify({"error": "No upcoming dates yet — add one below, then send yourself a preview."}), 400
        member = dict(profile)
    finally:
        conn.close()
    subject = f"Satisar Archives — reminder preview for {_format_human(_ist_now().date())}"
    sent_via = _send_email(profile["email"], subject, _compose_digest(member, due, soon), kind="digest preview")
    return jsonify({"ok": True, "delivery": "email" if sent_via == "smtp" else "desk"})


@app.route("/u/<handle>")
def public_profile(handle):
    conn = _connect_community()
    try:
        profile = conn.execute(
            "select * from profiles where handle = ? and is_hidden = 0",
            (handle.lower(),),
        ).fetchone()
        if profile is None:
            abort(404)
        profile = dict(profile)
        viewer = _get_profile(conn, _visitor_id())
        is_owner = _profile_owner_id(conn, _visitor_id()) == profile["visitor_id"]
        is_admin = _is_admin()
        private_preview = not bool(profile["is_public"]) and is_owner
        if not profile["is_public"] and not is_owner and not is_admin:
            # Never pass hidden fields or account activity into a private
            # visitor view; even template regressions cannot leak them.
            private_profile = {
                "display_name": profile["display_name"],
                "handle": profile["handle"],
                "avatar_color": profile.get("avatar_color"),
                "avatar_path": profile.get("avatar_path"),
                "is_public": False,
            }
            return render_template(
                "public_profile.html",
                active_path="",
                profile=private_profile,
                public_dates=[],
                comments=[],
                posts=[],
                private_preview=False,
                private_profile=True,
            )
        profile.pop("password_hash", None)
        # Only validated https links are ever handed to the template, whatever
        # an older row or a hand edit may have left in the column.
        profile["social_links_map"] = _parse_social_links(profile.get("social_links"))
        profile["followers"], profile["following_count"] = _follow_counts(conn, profile["visitor_id"])
        profile["viewer_has_profile"] = viewer is not None
        profile["is_me"] = bool(viewer and viewer["visitor_id"] == profile["visitor_id"])
        profile["viewer_follows"] = bool(
            viewer
            and viewer["visitor_id"] != profile["visitor_id"]
            and conn.execute(
                "select 1 from follows where follower_key = ? and followee_key = ?",
                (viewer["visitor_id"], profile["visitor_id"]),
            ).fetchone()
        )
        profile["viewer_can_see_follow_lists"] = _can_view_follow_lists(
            conn, profile["visitor_id"], viewer
        )
        public_dates = []
        if profile["show_dates_publicly"]:
            public_dates = [
                dict(r) for r in conn.execute(
                    "select title, month, day, year from personal_dates where visitor_id = ? and is_public = 1 order by month, day",
                    (profile["visitor_id"],),
                )
            ]
        comments = _enrich_comments(
            conn,
            conn.execute(
                """select c.*, p.title as story_title, p.slug as story_slug
                   from comments c left join published_stories p on p.slug = c.slug
                   where c.visitor_id = ? order by c.created_at desc limit 20""",
                (profile["visitor_id"],),
            ).fetchall(),
        )
        posts = [
            {
                "id": row["id"],
                "body": row["body"],
                "created_at": row["created_at"],
                "likes": 0,
                "comment_count": 0,
            }
            for row in conn.execute(
                "select * from community_posts where visitor_id = ?"
                " order by created_at desc limit 10",
                (profile["visitor_id"],),
            ).fetchall()
        ]
        if posts:
            post_ids = [p["id"] for p in posts]
            marks = ",".join(["?"] * len(post_ids))
            likes = {
                row["post_id"]: row["n"]
                for row in conn.execute(
                    f"select post_id, count(*) n from post_likes"
                    f" where post_id in ({marks}) and {_actor_is_public('visitor_id')}"
                    " group by post_id",
                    post_ids,
                ).fetchall()
            }
            replies = {
                row["post_id"]: row["n"]
                for row in conn.execute(
                    f"select post_id, count(*) n from post_comments"
                    f" where post_id in ({marks}) and {_actor_is_public('visitor_id')}"
                    " group by post_id",
                    post_ids,
                ).fetchall()
            }
            for item in posts:
                item["likes"] = likes.get(item["id"], 0)
                item["comment_count"] = replies.get(item["id"], 0)
    finally:
        conn.close()
    return render_template(
        "public_profile.html",
        active_path="",
        profile=profile,
        public_dates=public_dates,
        comments=comments,
        posts=posts,
        private_preview=private_preview,
        private_profile=False,
    )


def _follow_list_page(handle, kind):
    conn = _connect_community()
    try:
        target = conn.execute(
            "select * from profiles where handle = ? and is_hidden = 0", (handle.lower(),)
        ).fetchone()
        if target is None:
            abort(404)
        viewer = _get_profile(conn, _visitor_id())
        if not _can_view_follow_lists(conn, target["visitor_id"], viewer):
            abort(403)
        target = dict(target)
        target.pop("password_hash", None)
        people = _follow_list(conn, target["visitor_id"], kind)
        title = "Followers" if kind == "followers" else "Following"
    finally:
        conn.close()
    return render_template(
        "follow_list.html",
        active_path="",
        target=target,
        people=people,
        kind=kind,
        list_title=title,
    )


@app.get("/u/<handle>/followers")
def profile_followers(handle):
    return _follow_list_page(handle, "followers")


@app.get("/u/<handle>/following")
def profile_following(handle):
    return _follow_list_page(handle, "following")


# ------------------------------------------------------- calendar day API (no-jump)

@app.get("/api/calendar/day/<date_key>")
def calendar_day_api(date_key):
    try:
        year, month, day = (int(p) for p in date_key.split("-"))
        parsed = date(year, month, day)
    except (TypeError, ValueError):
        return jsonify({"error": "Unknown date."}), 404
    data = CALENDAR_2026.get(date_key)
    if data is None:
        # The year dial makes 2027-2030 reachable, so a day there must answer
        # too: the multi-year records first, then the same computed tithi the
        # grid itself falls back to. Outside the archive's horizon the old 404
        # still stands.
        multi_index = {
            item["date"]: item for item in _load_multiyear_calendar()
            if isinstance(item, dict) and "date" in item
        }
        data = multi_index.get(date_key)
    if data is None:
        if not (2026 <= year <= 2030):
            return jsonify({"error": "Outside the archive calendar."}), 404
        data = _engine_day(parsed)
    else:
        data = dict(data)
        data.setdefault("date", date_key)
    data = _lunar_fields(data)
    parts = get_tithi_parts(data.get("tithi"))
    parts["paksha"] = data.get("paksha") or parts["paksha"]
    parts["lunarMonth"] = data.get("lunarMonth") or parts["lunarMonth"]
    personal = []
    visitor = _visitor_id()
    conn = _connect_community()
    try:
        personal = [
            dict(r) for r in conn.execute(
                "select title, notes, is_public from personal_dates where visitor_id = ? and month = ? and day = ?",
                (_profile_owner_id(conn, visitor), parsed.month, parsed.day),
            )
        ]
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "key": date_key,
        "label": _format_human(parsed, with_year=True),
        "tithi": data.get("tithi"),
        "lunarDay": data.get("lunarDay"),
        "paksha": parts["paksha"],
        "lunarMonth": parts["lunarMonth"],
        "isAdhik": bool(data.get("isAdhik")),
        "observance": data.get("observance"),
        "nakshatra": data.get("nakshatra"),
        "yoga": data.get("yoga"),
        "karana": data.get("karana"),
        "sunrise": data.get("sunrise"),
        "sunset": data.get("sunset"),
        "tithiTiming": data.get("tithiTiming"),
        "significance": data.get("significance"),
        "customs": data.get("customs"),
        # Zanthri fields, computed
        "lunarMonthKashmiri": data.get("lunarMonthKashmiri"),
        "pakshaKashmiri": data.get("pakshaKashmiri"),
        "tithiEndLabel": data.get("tithiEndLabel"),
        "tithiStart": data.get("tithiStart"),
        "tithiEnd": data.get("tithiEnd"),
        "nakshatraEnd": data.get("nakshatraEnd"),
        "panchak": bool(data.get("panchak")),
        "isKshaya": bool(data.get("isKshaya")),
        "kshayaTithi": data.get("kshayaTithi"),
        "kshayaNote": data.get("kshayaNote"),
        "isVriddhi": bool(data.get("isVriddhi")),
        "saptarshi": data.get("saptarshi"),
        "personal": personal,
    })



def _moon_phase(day):
    """Phase ratio and illumination from the true elongation at sunrise.

    The old value came from a mean synodic month, which put the full moon
    several hours from where the sky puts it.
    """
    jd = panchang.sunrise_jd(day)
    elong = panchang.elongation(jd) if jd is not None else 0.0
    illum = round((1.0 - math.cos(math.radians(elong))) / 2.0 * 100.0, 1)
    return (elong % 360.0) / 360.0, illum


def _generate_moon_svg(phase_ratio, illum):
    p = phase_ratio % 1.0
    r = 7.0
    if p < 0.015 or p > 0.985:
        return '<svg class="moon-svg phase-amavasya" viewBox="0 0 16 16" aria-hidden="true"><circle class="moon-rim" cx="8" cy="8" r="7" /></svg>'
    if 0.485 <= p <= 0.515:
        return '<svg class="moon-svg phase-purnima" viewBox="0 0 16 16" aria-hidden="true"><circle class="moon-rim" cx="8" cy="8" r="7" /><circle class="moon-fill" cx="8" cy="8" r="7" /></svg>'

    rx = max(round(r * abs(math.cos(2 * math.pi * p)), 2), 0.05)
    if p < 0.5:
        sweep = 0 if p < 0.25 else 1
        d_path = f"M 8 1 A 7 7 0 0 1 8 15 A {rx} 7 0 0 {sweep} 8 1 Z"
        phase_cls = "phase-waxing"
    else:
        sweep = 0 if p < 0.75 else 1
        d_path = f"M 8 1 A 7 7 0 0 0 8 15 A {rx} 7 0 0 {sweep} 8 1 Z"
        phase_cls = "phase-waning"

    return f'<svg class="moon-svg {phase_cls}" viewBox="0 0 16 16" aria-hidden="true"><circle class="moon-rim" cx="8" cy="8" r="7" /><path class="moon-fill" d="{d_path}" /></svg>'

@app.get("/api/calendar/month/<int:month>")
def calendar_month_api(month):
    if not 1 <= month <= 12:
        return jsonify({"error": "Unknown month."}), 404
    today = date.today()
    year = request.args.get("year", type=int)
    if year is None or not (1900 <= year <= 2100):
        year = today.year if 1900 <= today.year <= 2100 else 2026
    today_key = today.isoformat()
    multi_index = {
        item["date"]: item for item in _load_multiyear_calendar()
        if isinstance(item, dict) and "date" in item
    }
    days = []
    for day_num in range(1, 32):
        try:
            cur_d = date(year, month, day_num)
        except ValueError:
            continue
        key = f"{year}-{month:02d}-{day_num:02d}"
        data = _with_curated_observance(key, multi_index.get(key))
        if data is None and year == 2026:
            data = CALENDAR_2026.get(key)
        if data is None:
            data = _engine_day(cur_d)
        else:
            try:
                extra = _lunar_fields(dict(data, date=key))
                if isinstance(extra, dict):
                    data.update(extra)
            except Exception:
                pass
        if not data.get("lunarMonth"):
            data["lunarMonth"] = _estimate_lunar_month(cur_d)

        p_ratio, illum_pct = _moon_phase(cur_d)
        moon_svg_markup = _generate_moon_svg(p_ratio, illum_pct)

        days.append({
            "key": key,
            "day": day_num,
            "paksha": data.get("paksha"),
            "lunarDay": data.get("lunarDay"),
            "lunarMonth": data.get("lunarMonth"),
            "isAdhik": bool(data.get("isAdhik")),
            "observance": data.get("observance"),
            "isToday": key == today_key,
            "isAdhik": bool(data.get("isAdhik")),
            "panchak": bool(data.get("panchak")),
            "isKshaya": bool(data.get("isKshaya")),
            "tithiEndLabel": data.get("tithiEndLabel"),
            "lunarMonthKashmiri": data.get("lunarMonthKashmiri"),
            "saptarshi": data.get("saptarshi"),
            "illumination": illum_pct,
            "moonSvg": moon_svg_markup,
        })

    prev_year = year - 1 if month == 1 else year
    prev_month = 12 if month == 1 else month - 1
    next_year = year + 1 if month == 12 else year
    next_month = 1 if month == 12 else month + 1

    return jsonify({
        "ok": True,
        "month": month,
        "year": year,
        "monthName": MONTH_NAMES[month - 1],
        "prevYear": prev_year,
        "prevMonth": prev_month,
        "nextYear": next_year,
        "nextMonth": next_month,
        "canGoPrevious": not (year == 1900 and month == 1),
        "canGoNext": not (year == 2100 and month == 12),
        "days": days,
    })

_CULTURE_HOME_IDS = [
    ("archive", "kangri-winters"),
    ("memory", "songs-at-the-neighbourhood-wedding"),
    ("archive", "coppersmith-zaina-kadal"),
]
_CULTURE_LANGUAGE_TERMS = ["kangri", "harissa", "vakh"]
_CULTURE_FOOD_IDS = [
    ("archive", "harissa-samovar"),
    ("archive", "dum-aloo-wedding"),
    ("memory", "rituals-around-a-kashmiri-home"),
]
_CULTURE_SONG_SLUGS = ["harmukh-bartal", "hukus-bukus", "traditional-wanvun-three-moments"]


def _culture_story_item(story_id):
    story = next((item for item in RECORDED_ARCHIVE_STORIES if item["id"] == story_id), None)
    if not story:
        return None
    return {
        "title": story["title"],
        "meta": f"Archive story · {story.get('region', 'Kashmir')}",
        "text": story.get("snippet", ""),
        "href": _archive_story_href(story["id"]),
    }


def _culture_memory_item(slug):
    memory = next((item for item in INTERVIEW_MEMORIES if item["slug"] == slug), None)
    if not memory:
        return None
    return {
        "title": memory["title"],
        "meta": f"Interview memory · {memory.get('byline', '')}".rstrip(" ·"),
        "text": memory.get("excerpt", ""),
        "href": f"/memories/{memory['slug']}",
    }


def _culture_themes_with_content():
    """Fill each /culture theme from the live archive sources it describes."""
    today = date.today()
    horizon = today + timedelta(days=365)
    upcoming = [
        row
        for row in observances.rows(years=(today.year, today.year + 1, today.year + 2))
        if today <= date.fromisoformat(row["date"]) <= horizon
    ]
    major_rows = [row for row in upcoming if row["major"]]
    festival_rows = (major_rows + [row for row in upcoming if not row["major"]])[:3]
    festival_items = [
        {
            "title": row["festival"],
            "meta": f"{_format_human(date.fromisoformat(row['date']), with_year=True)} · {row['lunar']}",
            "text": row.get("note", ""),
            "href": f"/calendar?date={row['date']}",
        }
        for row in festival_rows
    ]

    home_items = []
    for kind, slug in _CULTURE_HOME_IDS:
        item = _culture_story_item(slug) if kind == "archive" else _culture_memory_item(slug)
        if item:
            home_items.append(item)
    for story in RECORDED_ARCHIVE_STORIES:
        if len(home_items) >= 3:
            break
        if "family" in story.get("tags", []) and story["id"] not in {slug for _, slug in _CULTURE_HOME_IDS}:
            item = _culture_story_item(story["id"])
            if item:
                home_items.append(item)

    groups, glossary_total = _glossary_groups()
    all_terms = [entry for group in groups for entry in group["entries"]]
    group_titles = {group.get("id"): group.get("title") for group in groups}
    chosen_terms = []
    for wanted in _CULTURE_LANGUAGE_TERMS:
        entry = next((e for e in all_terms if e["term"].lower() == wanted), None)
        if entry and entry not in chosen_terms:
            chosen_terms.append(entry)
    for entry in all_terms:
        if len(chosen_terms) >= 3:
            break
        if entry not in chosen_terms:
            chosen_terms.append(entry)
    language_items = [
        {
            "title": entry.get("written") or entry["term"],
            "meta": group_titles.get(entry.get("group")) or "Glossary",
            "text": entry.get("meaning", ""),
            "href": f"/glossary#{_glossary_anchor(entry['term'])}",
        }
        for entry in chosen_terms[:3]
    ]

    food_memories = [item for item in INTERVIEW_MEMORIES if "Food" in item.get("themes", [])]
    food_stories = [
        story for story in RECORDED_ARCHIVE_STORIES
        if story["id"] in ("harissa-samovar", "dum-aloo-wedding")
    ]
    kitchen_terms = [entry for entry in all_terms if entry.get("group") == "kitchen"]
    food_items = []
    for kind, slug in _CULTURE_FOOD_IDS:
        item = _culture_story_item(slug) if kind == "archive" else _culture_memory_item(slug)
        if item:
            food_items.append(item)
    for entry in kitchen_terms:
        if len(food_items) >= 3:
            break
        food_items.append({
            "title": entry.get("written") or entry["term"],
            "meta": "Glossary · The kitchen",
            "text": entry.get("meaning", ""),
            "href": f"/glossary#{_glossary_anchor(entry['term'])}",
        })

    song_items = []
    for wanted in _CULTURE_SONG_SLUGS:
        song = next((item for item in SONGS if item["slug"] == wanted), None)
        if song:
            song_items.append(song)
    for song in SONGS:
        if len(song_items) >= 3:
            break
        if song not in song_items:
            song_items.append(song)
    song_cards = [
        {
            "title": song["title"],
            "meta": f"{song.get('category', 'Song')} · {song.get('when_sung', '')}".rstrip(" ·"),
            "text": song.get("excerpt", ""),
            "href": f"/songs/{song['slug']}",
        }
        for song in song_items[:3]
    ]

    content = {
        "festivals": {
            "count": len(upcoming),
            "count_label": "observances in the next year",
            "featured_label": "Next on the calendar",
            "featured": festival_items,
        },
        "traditions": {
            "count": len(RECORDED_ARCHIVE_STORIES) + len(INTERVIEW_MEMORIES) + len(FOLKTALES),
            "count_label": "stories, memories and tales",
            "featured_label": "From the archive",
            "featured": home_items[:3],
        },
        "language": {
            "count": glossary_total,
            "count_label": "glossary terms",
            "featured_label": "Words to start with",
            "featured": language_items,
        },
        "food": {
            "count": len(food_memories) + len(food_stories) + len(kitchen_terms),
            "count_label": "food memories and kitchen words",
            "featured_label": "Food in the archive",
            "featured": food_items[:3],
            "help": True,
            "help_text": "The archive has no recipe shelf yet. Share a family recipe or a food memory to help build this section.",
            "help_title": "Help build this section",
            "help_link": "/contribute",
        },
        "songs": {
            "count": len(SONGS),
            "count_label": "songs and chants",
            "featured_label": "Songs to hear",
            "featured": song_cards,
        },
    }
    return [{**theme, **content.get(theme["id"], {})} for theme in CULTURE_THEMES]


@app.route("/culture")
def culture():
    return render_template(
        "culture.html",
        active_path="/culture",
        themes=_culture_themes_with_content(),
        structured_data=[
            _webpage_jsonld(
                "Kashmiri Culture, Customs & Language — Satisar Archives",
                "Kashmiri festivals, home customs, language, food and songs remembered "
                "in context, with links to archive stories, glossary and calendar observances.",
                "/culture",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Culture", "/culture")),
        ],
    )


def _clip_meta_text(value, limit=155):
    """One concise meta-description line, safe inside an HTML attribute."""
    text = " ".join(str(value or "").split()).replace("'", "\u2019")
    if len(text) <= limit:
        return text
    cut = text[:limit - 1].rstrip()
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:.-") + "\u2026"


def _place_archive_links(place_id):
    """Every archive entry that mentions a place, deduplicated by URL."""
    links, seen = [], set()

    def add(kind, label, href):
        if href and href not in seen:
            seen.add(href)
            links.append({"kind": kind, "label": label, "href": href})

    for item in PLACE_ARCHIVE_LINKS.get(place_id, []):
        add(item.get("kind"), item.get("label"), item.get("href"))
    for tale in FOLKTALES:
        if _is_public_entry(tale) and tale.get("placeSlug") == place_id and tale.get("slug"):
            add("Folktale", tale.get("title") or tale["slug"], f"/folktales/{tale['slug']}")
    return links


def _place_detail_jsonld(place):
    """Place or LandmarksOrHistoricalBuildings node for one Sacred Geography site."""
    base = _base_url().rstrip("/")
    slug = place.get("id") or ""
    url = f"{base}/places/{slug}"
    node = {
        "@context": "https://schema.org",
        "@type": (
            "LandmarksOrHistoricalBuildings"
            if place.get("category") == "Ruin"
            else "Place"
        ),
        "@id": f"{url}#place",
        "name": place.get("name") or slug,
        "description": place.get("description") or "",
        "url": url,
        "isPartOf": {"@id": f"{base}/#website"},
        "address": {
            "@type": "PostalAddress",
            "addressRegion": "Jammu and Kashmir",
            "addressCountry": "IN",
        },
    }
    if place.get("kashmiri_name"):
        node["alternateName"] = place["kashmiri_name"]
    if place.get("category"):
        node["keywords"] = place["category"]
    coords = re.search(
        r"(\d+(?:\.\d+)?)\s*N.*?(\d+(?:\.\d+)?)\s*E",
        place.get("coordinates") or "",
    )
    if coords:
        node["geo"] = {
            "@type": "GeoCoordinates",
            "latitude": float(coords.group(1)),
            "longitude": float(coords.group(2)),
        }
    return node


@app.route("/places")
def places():
    cards = []
    for place in _trinity_records("places"):
        cards.append({
            **place,
            "text": place["description"],
            "type": place["category"],
            "symbol": "⌖",
            "map_url": _map_url_for(place["name"]),
            "archive_links": PLACE_ARCHIVE_LINKS.get(place["id"], []),
        })
    counts = {"Shrine": 0, "Spring": 0, "Ruin": 0}
    for card in cards:
        label = card.get("category") or "Shrine"
        counts[label] = counts.get(label, 0) + 1
    return render_template(
        "places.html",
        active_path="/places",
        place_cards=cards,
        category_counts=counts,
        structured_data=[_places_jsonld(cards)],
    )


@app.route("/places/<slug>")
def place_detail(slug):
    place = next((p for p in _trinity_records("places") if p.get("id") == slug), None)
    if place is None:
        return render_template("404.html", active_path=""), 404
    name = place.get("name") or slug
    base = _base_url().rstrip("/")
    path = f"/places/{slug}"
    seo_title = f"{name} — Satisar Archives"
    if len(seo_title) > 65:
        seo_title = name[:65].rstrip()
    seo_description = _clip_meta_text(place.get("description"), 155)
    structured_data = [
        {
            "@context": "https://schema.org",
            "@type": "WebPage",
            "@id": f"{base}{path}#webpage",
            "name": seo_title,
            "description": seo_description,
            "url": f"{base}{path}",
            "isPartOf": {"@id": f"{base}/#website"},
            "about": {"@id": f"{base}{path}#place"},
        },
        _place_detail_jsonld(place),
        _breadcrumb_jsonld(("Home", "/"), ("Places", "/places"), (name, path)),
    ]
    return render_template(
        "place_detail.html",
        active_path="/places",
        place=place,
        place_type=place.get("category") or "Place",
        symbol="⌖",
        map_url=_map_url_for(name),
        archive_links=_place_archive_links(slug),
        seo_title=seo_title,
        seo_description=seo_description,
        structured_data=structured_data,
    )


@app.route("/calendar")
def calendar_view():
    _note_calendar_open()
    today = date.today()
    year = request.args.get("year", type=int)
    if year is None or not (1900 <= year <= 2100):
        year = today.year if 1900 <= today.year <= 2100 else 2026

    # A shared link may carry only the day (?date=2026-12-08). It names its own
    # month and year, so a family member who opens it lands on that page with
    # the day already chosen. A malformed date is ignored, never an error.
    raw_date = request.args.get("date", type=str)
    shared_day = None
    if raw_date:
        try:
            candidate = date.fromisoformat(raw_date)
        except ValueError:
            candidate = None
        if candidate is not None and 1900 <= candidate.year <= 2100:
            shared_day = candidate

    month = request.args.get("month", type=int)
    if (shared_day is not None
            and request.args.get("year") is None
            and request.args.get("month") is None):
        year, month = shared_day.year, shared_day.month
    if month is None or not (1 <= month <= 12):
        month = today.month if year == today.year else 1

    can_go_previous = not (year == 1900 and month == 1)
    can_go_next = not (year == 2100 and month == 12)
    prev_year = year - 1 if month == 1 else year
    prev_month = 12 if month == 1 else month - 1
    next_year = year + 1 if month == 12 else year
    next_month = 1 if month == 12 else month + 1

    selected = shared_day.isoformat() if shared_day is not None else None
    prefix_expected = f"{year}-{month:02d}-"
    if not selected or not selected.startswith(prefix_expected):
        if year == today.year and month == today.month:
            selected = today.isoformat()
        else:
            selected = f"{year}-{month:02d}-01"

    multi_records = _load_multiyear_calendar()
    multi_index = {item["date"]: item for item in multi_records if isinstance(item, dict) and "date" in item}
    selected_day = _with_curated_observance(
        selected,
        multi_index.get(selected) or (CALENDAR_2026.get(selected) if year == 2026 else None),
    )

    try:
        s_parts = [int(p) for p in selected.split("-")]
        selected_dt = date(s_parts[0], s_parts[1], s_parts[2])
    except Exception:
        selected_dt = date(year, month, 1)
        selected = selected_dt.isoformat()

    if not selected_day:
        selected_day = _engine_day(selected_dt)
    else:
        try:
            extra = _lunar_fields(dict(selected_day, date=selected))
            if isinstance(extra, dict):
                selected_day.update(extra)
        except Exception:
            pass
    if not selected_day.get("lunarMonth"):
        selected_day["lunarMonth"] = _estimate_lunar_month(selected_dt)

    parts = get_tithi_parts(selected_day.get("tithi")) if selected_day else {"paksha": None, "lunarMonth": None}
    if selected_day and not parts.get("paksha"):
        parts["paksha"] = selected_day.get("paksha")
    if selected_day and not parts.get("lunarMonth"):
        parts["lunarMonth"] = selected_day.get("lunarMonth")

    selected_formatted = f"{selected_dt.strftime('%A')}, {selected_dt.day} {selected_dt.strftime('%B %Y')}"

    # A shared day link must preview as that day, not as the calendar index.
    # Only a valid ?date= earns these; a malformed one falls back to the
    # calendar's own tags.
    share_title = None
    share_description = None
    if shared_day is not None and request.args.get("date"):
        day_label = f"{selected_dt:%a}, {selected_dt.day} {selected_dt:%b %Y}"
        subject = (selected_day or {}).get("observance") or ""
        if not subject:
            subject = " ".join(part for part in (
                (selected_day or {}).get("lunarMonthKashmiri") or "",
                (selected_day or {}).get("pakshaKashmiri") or "",
                (selected_day or {}).get("lunarDay") or "",
            ) if part)
        share_title = f"{day_label} · {subject} — Satisar Archives" if subject else f"{day_label} — Satisar Archives"
        lunar_label = (selected_day or {}).get("lunarMonthKashmiri") or parts.get("lunarMonth") or ""
        paksha_label = (selected_day or {}).get("pakshaKashmiri") or parts.get("paksha") or ""
        tithi_name = (selected_day or {}).get("lunarDay") or ""
        tithi_end = (selected_day or {}).get("tithiEndLabel") or ""
        tithi_line = " ".join(part for part in (paksha_label, tithi_name, tithi_end) if part)
        details = " · ".join(part for part in (lunar_label, tithi_line) if part)
        share_description = f"Srinagar Panchang: {details}."
        nakshatra = (selected_day or {}).get("nakshatra")
        if nakshatra:
            share_description += f" Nakshatra: {nakshatra}."
    first_of_month = date(year, month, 1)
    first_weekday = (first_of_month.weekday() + 1) % 7

    days = []
    for day_num in range(1, 32):
        key = f"{year}-{month:02d}-{day_num:02d}"
        try:
            cur_d = date(year, month, day_num)
        except ValueError:
            continue

        data = _with_curated_observance(key, multi_index.get(key))
        if data is None and year == 2026:
            data = CALENDAR_2026.get(key)

        if data is None:
            data = _engine_day(cur_d)
        else:
            try:
                extra = _lunar_fields(dict(data, date=key))
                if isinstance(extra, dict):
                    data.update(extra)
            except Exception:
                pass

        _p_ratio, _illum = _moon_phase(cur_d)
        data["illumination"] = _illum
        data["moonSvg"] = _generate_moon_svg(_p_ratio, _illum)

        days.append({
            "key": key,
            "day": day_num,
            "data": data,
            "is_today": key == today.isoformat(),
            "is_selected": key == selected,
        })

    ritual_timeline = _ritual_timeline(today)

    return render_template(
        "calendar.html",
        active_path="/calendar",
        month=month,
        month_name=MONTH_NAMES[month - 1],
        year=year,
        current_year=year,
        prev_year=prev_year,
        prev_month=prev_month,
        next_year=next_year,
        next_month=next_month,
        can_go_previous=can_go_previous,
        can_go_next=can_go_next,
        days=days,
        weekdays=WEEKDAYS,
        first_weekday=first_weekday,
        selected=selected,
        selected_day=selected_day,
        selected_formatted=selected_formatted,
        share_title=share_title,
        share_description=share_description,
        parts=parts,
        today=today,
        today_key=today.isoformat(),
        today_month=today.month,
        month_observances=sum(1 for d in days if d["data"].get("observance")),
        month_adhik=any(d["data"].get("isAdhik") for d in days),
        ritual_timeline=ritual_timeline,
        # The ritual year is read forward-first: what is still coming sits at
        # the top, and days already kept collapse into one quiet panel.
        ritual_upcoming=[node for node in ritual_timeline if node["days_until"] >= 0],
        ritual_past=[node for node in ritual_timeline if node["days_until"] < 0],
        structured_data=[
            _collection_jsonld(
                "Kashmiri Lunar Calendar — Satisar Archives",
                f"The traditional Kashmiri lunar calendar for Srinagar with daily "
                f"tithi, lunar month and {len(_festival_index())} computed observances.",
                "/calendar",
                [(entry.get("title") or slug, f"/festivals/{slug}")
                 for slug, entry in _festival_index().items()],
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Calendar", "/calendar")),
        ],
    )

# The ritual timeline carries hand-written prose, but never a hand-typed date:
# each record's id names the rule it belongs to, and the date comes from the
# engine. Where no rule exists yet, the record's own stated lunar tithi is
# resolved against the same panchang, and a record whose tithi the year does
# not contain is left out rather than shown with a stamp it cannot support.
RITUAL_RULE_ALIASES = {
    "khetsimavas": "khetsimavas",
    "tiky-tsoram": "tiky-tsoram-gauri-tsoram",
    "herath": "herath-shivratri",
    "doon-mavas": "doon-mavas-duni-amavasi",
    "navreh": "navreh-kashmiri-new-year",
    "zang-trai": "zang-trai",
    "kheer-bhawani-mela": "zyeth-atham-kheer-bhawani-mela",
    "zarmae-satam": "zarmae-satam-janmashtami",
    "pann-roth-pooja": "pann-pooja-vinayak-tsoram",
    "diwali-prakash-diwas": "diwali",
    "gaad-batt": "gaad-batt",
    "hur-ashtami": "hur-ashtami",
}


def _record_year(entry: dict) -> int | None:
    try:
        return int(str(entry.get("id") or "").rsplit("-", 1)[1])
    except (IndexError, ValueError):
        return None


def _record_tithi_index(entry: dict) -> int | None:
    stated = str(entry.get("lunar_tithi") or "")
    match = re.search(r"(Shukla|Krishna)\s+([A-Za-z]+)", stated)
    if not match:
        return None
    for index in range(1, 31):
        if panchang.tithi_name(index) != match.group(2):
            continue
        if (index <= 15) != (match.group(1) == "Shukla"):
            continue
        return index
    return None


def _resolve_record_tithi(entry: dict, year: int) -> date | None:
    """The day in `year` whose sunrise carries the tithi the record names."""
    stated = str(entry.get("lunar_tithi") or "")
    match = re.match(
        r"(?:(?P<month>[A-Za-z]+)\s+)?(?P<paksha>Shukla|Krishna)\s+(?P<tithi>[A-Za-z]+)",
        stated,
    )
    if not match:
        return None
    month = match.group("month")
    day = date(year, 1, 1)
    while day.year == year:
        info = panchang.panchang(day)
        if (
            info["paksha"] == match.group("paksha")
            and info["tithi_name"] == match.group("tithi")
            and (month is None or (info["month"] == month and not info["adhik"]))
        ):
            return day
        day += timedelta(days=1)
    return None


def _ritual_timeline(today: date) -> list[dict]:
    """Prose records, re-dated from the computed panchang for their own year."""
    rows = observances.rows(years=(today.year - 1, today.year, today.year + 1))
    festival_slugs = _festival_index()
    nodes = []
    claimed = set()
    entries = _trinity_records("calendar")
    # Rule-dated records claim their day first; a prose-only record then steps
    # back to the eve instead of displacing a computed festival.
    entries.sort(
        key=lambda entry: 0 if RITUAL_RULE_ALIASES.get(
            re.sub(r"-\d{4}$", "", str(entry.get("id")))
        ) else 1
    )
    for entry in entries:
        year = _record_year(entry)
        if year is None:
            continue
        prefix = re.sub(r"-\d{4}$", "", str(entry.get("id")))
        slug = RITUAL_RULE_ALIASES.get(prefix)
        when = None
        lunar = None
        if slug:
            for row in rows:
                if row["slug"] == slug and row["date"].startswith(str(year)):
                    when = date.fromisoformat(row["date"])
                    lunar = row["lunar"]
                    break
        else:
            when = _resolve_record_tithi(entry, year)
            lunar = entry.get("lunar_tithi")
            # A ritual kept on the eve of another (Thaal Barun the night before
            # Navreh) shares its tithi across two sunrises: keep the earlier day
            # when the later one is already spoken for.
            if when is not None and when.isoformat() in claimed:
                eve = when - timedelta(days=1)
                stated = _record_tithi_index(entry)
                if year == when.year and stated in panchang.panchang(eve)["tithi_starts_today"]:
                    when = eve
                else:
                    continue
        if when is None:
            continue
        info = panchang.panchang(when)
        claimed.add(when.isoformat())
        nodes.append({
            **entry,
            "festival_slug": slug if slug in festival_slugs else "",
            "gregorian_date": when.isoformat(),
            "lunar_date": lunar or f'{info["month"]} {info["paksha"]} {info["tithi_name"]}',
            "date_label": _format_human(when, with_year=True),
            "days_until": (when - today).days,
            "is_estimated": False,
        })
    return sorted(nodes, key=lambda node: node["gregorian_date"])


@app.route("/contribute")
def contribute():
    prompt_index = request.args.get("prompt", type=int)
    prompt_text = ""
    if prompt_index is not None and 0 <= prompt_index < len(PROMPTS):
        prompt_text = PROMPTS[prompt_index]
    referencing = re.sub(r"\s+", " ", request.args.get("ref") or "").strip()[:120]
    conn = _connect_community()
    try:
        contributor_profile = _get_profile(conn, _visitor_id())
    finally:
        conn.close()
    return render_template(
        "contribute.html",
        active_path="/contribute",
        prompt_text=prompt_text,
        referencing=referencing,
        categories=CONTRIBUTION_CATEGORIES,
        contribution_types=CONTRIBUTION_TYPES,
        contribution_steps=CONTRIBUTION_STEPS,
        images_enabled=_images_enabled(),
        contributor_profile=contributor_profile,
        structured_data=[
            _webpage_jsonld(
                "Contribute a Memory, Recipe, Story or Song — Satisar Archives",
                "Share a Kashmiri memory, recipe, story, song or bhajan with Satisar "
                "Archives. The team reviews every submission privately before publication.",
                "/contribute",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Contribute", "/contribute")),
        ],
    )


EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


# A memory is a precious thing, not a firehose: a handful per visitor per hour.
CONTRIBUTION_RATE_LIMIT = _int_env("CONTRIBUTION_RATE_LIMIT", 5)
CONTRIBUTION_RATE_WINDOW_MIN = _int_env("CONTRIBUTION_RATE_WINDOW_MIN", 60)
SUBSCRIBE_RATE_LIMIT = _int_env("SUBSCRIBE_RATE_LIMIT", 10)

# One optional document per contribution. The bytes are read in memory, never
# written to disk or Supabase Storage: they go straight to the archive desk's
# Apps Script webhook, untouched, and only its reference URL is kept.
DOCUMENT_MAX_BYTES = 25 * 1024 * 1024
PDF_PAGE_LIMIT = _int_env("PDF_PAGE_LIMIT", 50)
DOCUMENT_RATE_LIMIT = _int_env("DOCUMENT_RATE_LIMIT", 20)
DOCUMENT_MIME_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
}
DOCUMENT_EXTENSIONS = tuple(DOCUMENT_MIME_TYPES)


def _recent_duplicate_contribution(title, story_text, window_minutes=15):
    """True when the same memory was just submitted again (idempotent resubmit)."""
    cutoff = (_utcnow() - timedelta(minutes=window_minutes)).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ"
    )
    conn = _connect_contributions()
    try:
        row = conn.execute(
            """select 1 from story_contributions
               where story_title = ? and story_text = ? and created_at >= ?
               limit 1""",
            (title, story_text, cutoff),
        ).fetchone()
    finally:
        conn.close()
    return row is not None


def _document_extension(filename):
    """Lower-case extension of an uploaded document, or '' when unsupported."""
    name = os.path.basename(str(filename or "").replace("\\", "/"))
    suffix = os.path.splitext(name)[1].lower()
    return suffix if suffix in DOCUMENT_MIME_TYPES else ""


def _clean_document_text(raw_text):
    """Paragraph text from an extractor: no page numbers, no blank runs."""
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = []
    for line in text.split("\n"):
        line = line.rstrip()
        if re.fullmatch(r"\s*\d{1,4}\s*", line):
            continue  # a bare page number is not story text
        lines.append(line)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _suggest_document_title(text):
    """The first real line of a document, for an empty title field."""
    for line in str(text or "").splitlines():
        candidate = re.sub(r"\s+", " ", line).strip()
        if len(candidate) < 4:
            continue
        if not re.search(r"[^\W\d_]", candidate, re.UNICODE):
            continue
        return candidate[:120]
    return ""


def _extract_document(raw, extension):
    """Return (text, page_count, is_scanned) for one supported document."""
    if extension == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(raw))
            page_count = len(reader.pages)
        except Exception as exc:
            app.logger.info("PDF text extraction failed: %s", exc)
            raise ValueError(
                "This PDF could not be read. It may be password-protected or damaged."
            )
        if page_count > PDF_PAGE_LIMIT:
            raise ValueError(
                f"This PDF has {page_count} pages; the limit is {PDF_PAGE_LIMIT}. "
                "Please split it and upload a smaller part."
            )
        pages = []
        try:
            for page in reader.pages:
                try:
                    pages.append(page.extract_text() or "")
                except Exception:
                    pages.append("")
        except Exception as exc:
            app.logger.info("PDF text extraction failed: %s", exc)
            raise ValueError(
                "This PDF could not be read. It may be password-protected or damaged."
            )
        text = _clean_document_text("\n\n".join(pages))
        compact = re.sub(r"\s+", "", text)
        # A scan carries almost no selectable text. The threshold stays low so a
        # short but real PDF is not mistaken for an image-only one: one page
        # needs ten characters, and each further page raises it by ten.
        is_scanned = bool(page_count) and len(compact) < max(10, 10 * page_count)
        return text, page_count, is_scanned

    if extension == ".docx":
        try:
            from docx import Document

            document = Document(io.BytesIO(raw))
        except Exception as exc:
            app.logger.info("DOCX text extraction failed: %s", exc)
            raise ValueError("This DOCX could not be read. Try saving it again.")
        parts = [paragraph.text for paragraph in document.paragraphs
                 if paragraph.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return _clean_document_text("\n\n".join(parts)), 0, False

    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return _clean_document_text(raw.decode(encoding)), 0, False
        except UnicodeDecodeError:
            continue
    raise ValueError("This text file is not in a readable encoding.")


def _archive_doc_webhook():
    """URL and shared secret for the Apps Script document webhook."""
    return (
        (os.environ.get("ARCHIVE_DOC_WEBHOOK_URL") or "").strip(),
        (os.environ.get("ARCHIVE_DOC_WEBHOOK_SECRET") or "").strip(),
    )


def _webhook_url_is_safe(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme == "https" and parsed.netloc:
        return True
    return bool(
        parsed.scheme == "http"
        and parsed.hostname in ("localhost", "127.0.0.1", "::1")
    )


def _forward_archive_document(*, contribution_id, story_title, contributor_name,
                               email, filename, mime_type, payload):
    """POST the untouched document to the archive desk's Apps Script endpoint.

    Returns (drive_url, error). On error nothing has been stored, so the
    contribution can be refused without losing the contributor's file.
    """
    url, secret = _archive_doc_webhook()
    if not url or not secret:
        return None, (
            "Document delivery is not set up yet. Add ARCHIVE_DOC_WEBHOOK_URL "
            "and ARCHIVE_DOC_WEBHOOK_SECRET, then try again."
        )
    if not _webhook_url_is_safe(url):
        return None, "The document webhook address must use HTTPS."

    envelope = json.dumps({
        "secret": secret,
        "contribution_id": contribution_id,
        "story_title": story_title,
        "contributor_name": contributor_name,
        "email": email,
        "filename": filename,
        "mime_type": mime_type,
        "content_base64": base64.b64encode(payload).decode("ascii"),
    }).encode("utf-8")
    request_object = urllib.request.Request(
        url,
        data=envelope,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        # urllib follows Apps Script's 302 to script.googleusercontent.com.
        with urllib.request.urlopen(request_object, timeout=120) as response:
            answer = json.loads(response.read(200_000).decode("utf-8"))
    except Exception:
        app.logger.exception("archive document webhook failed")
        return None, (
            "The archive could not receive the document just now. "
            "Please try again in a minute."
        )
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return None, "The archive did not confirm the document. Please try again."
    drive_url = str(answer.get("drive_url") or answer.get("url") or "").strip()
    if not drive_url.startswith("https://"):
        return None, "The archive did not return a document link. Please try again."
    return drive_url, ""


@app.post("/api/extract-story-doc")
def extract_story_doc():
    """Read one document in memory and return its text, pages and scan hint."""
    if _rate_limited(f"extract-doc:{_client_ip()}", DOCUMENT_RATE_LIMIT, 3600):
        return jsonify({"error": "That is a lot of documents \u2014 try again in an hour."}), 429

    upload = request.files.get("document") or request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify({"error": "Choose a document first."}), 400
    extension = _document_extension(upload.filename)
    if not extension:
        return jsonify({"error": "Use a .pdf, .docx or .txt file."}), 400
    raw = upload.read(DOCUMENT_MAX_BYTES + 1)
    if len(raw) > DOCUMENT_MAX_BYTES:
        return jsonify({"error": "Keep the document under 25 MB."}), 413
    if not raw:
        return jsonify({"error": "That document is empty."}), 400
    try:
        text, page_count, is_scanned = _extract_document(raw, extension)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify({
        "ok": True,
        "text": text,
        "suggested_title": _suggest_document_title(text),
        "is_scanned": is_scanned,
        "page_count": page_count,
    })


def _using_supabase():
    """Only an explicit opt-in sends contributions straight to Supabase REST.

    SUPABASE_URL is now set for image storage too, so it can no longer be the
    thing that switches the whole submission path: the review desk reads the
    database, and a silent detour would hide every new memory from it.
    """
    return bool(
        os.environ.get("SUPABASE_URL")
        and os.environ.get("SUPABASE_PUBLISHABLE_KEY")
        and _env_flag("SUPABASE_CONTRIBUTIONS_REST", False)
    )


def _store_contribution_sqlite(values):
    conn = _connect_contributions()
    try:
        conn.execute(
            """
            insert into story_contributions
              (id, contributor_name, email, story_title, category, contribution_type, story_text,
               location, time_period, occasion, lyrics, meaning_notes, contributor_attribution,
               submission_consent, publication_consent, publication_permission,
               include_name, include_handle, contributor_handle, contributor_visitor_id,
               attribution_ok, image_path, image_paths,
               photo_path, photo_caption, source_doc_name, source_doc_url)
            values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                values["id"], values["contributorName"], values["email"], values["storyTitle"],
                values["category"], values.get("contributionType", "memory"), values["storyText"],
                values["location"], values["timePeriod"], values.get("occasion") or None,
                values.get("lyrics") or None, values.get("meaningNotes") or None,
                values.get("contributorAttribution") or None,
                1, 1 if values["publicationPermission"] else 0, 1 if values["publicationPermission"] else 0,
                values["include_name"], values["include_handle"], values["contributor_handle"],
                values.get("contributor_visitor_id"), values["attribution_ok"],
                values["image_paths"][0] if values["image_paths"] else None,
                json.dumps(values["image_paths"]),
                values.get("photo_path") or None,
                values.get("photoCaption") or None,
                values.get("source_doc_name"),
                values.get("source_doc_url"),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _store_contribution_supabase(values):
    supabase_url = os.environ.get("SUPABASE_URL", "").rstrip("/")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY", "")
    payload = json.dumps({
        "contributor_name": values["contributorName"],
        "email": values["email"] or None,
        "story_title": values["storyTitle"],
        "category": values["category"],
        "contribution_type": values.get("contributionType", "memory"),
        "story_text": values["storyText"],
        "location": values["location"] or None,
        "time_period": values["timePeriod"] or None,
        "occasion": values.get("occasion") or None,
        "lyrics": values.get("lyrics") or None,
        "meaning_notes": values.get("meaningNotes") or None,
        "contributor_attribution": values.get("contributorAttribution") or None,
        "submission_consent": True,
        "publication_consent": values["publicationPermission"],
        "publication_permission": values["publicationPermission"],
        "include_name": values["include_name"],
        "include_handle": values["include_handle"],
        "contributor_handle": values["contributor_handle"],
        "contributor_visitor_id": values.get("contributor_visitor_id"),
        "attribution_ok": values["attribution_ok"],
        "image_path": values["image_paths"][0] if values["image_paths"] else None,
        "image_paths": json.dumps(values["image_paths"]),
        "photo_path": values.get("photo_path") or None,
        "photo_caption": values.get("photoCaption") or None,
        "source_doc_name": values.get("source_doc_name"),
        "source_doc_url": values.get("source_doc_url"),
    }).encode()
    req = urllib.request.Request(
        supabase_url + "/rest/v1/story_contributions",
        data=payload,
        method="POST",
        headers={
            "apikey": key,
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as response:
        return 200 <= response.status < 300


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _as_bool(value):
    """Accept JSON booleans and the strings a multipart form sends."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


KEEPER_NOTIFY_HANDLE_DEFAULT = "sehaj_d"
_DEFAULT_SEND_EMAIL = _send_email


def _keeper_notify_handle():
    raw = (os.environ.get("KEEPER_NOTIFY_HANDLE") or "").strip().lstrip("@").lower()
    return raw or KEEPER_NOTIFY_HANDLE_DEFAULT


def _keeper_notify_email():
    return (os.environ.get("KEEPER_NOTIFY_EMAIL") or "").strip()


def _notify_keeper_review_bell(title, category, contributor_visitor_id=None):
    """Put one review-desk line in the keeper's bell. Never raises."""
    line = f'New submission for review: "{title}" ({category})'
    try:
        conn = _connect_community()
        try:
            keeper = conn.execute(
                "select visitor_id from profiles where lower(handle) = ? limit 1",
                (_keeper_notify_handle(),),
            ).fetchone()
            if not keeper:
                return False
            conn.execute(
                "insert into notifications"
                " (id, recipient_key, actor_key, kind, post_id, excerpt, created_at)"
                " values (?,?,?,?,?,?,?)",
                (
                    uuid.uuid4().hex,
                    keeper["visitor_id"],
                    contributor_visitor_id or "submission",
                    "review",
                    None,
                    line,
                    _iso_now(),
                ),
            )
            conn.commit()
            return True
        finally:
            conn.close()
    except Exception:
        app.logger.warning("keeper review bell notification failed", exc_info=True)
        return False


def _keeper_review_link():
    base = (os.environ.get("BASE_URL") or "").strip().rstrip("/")
    if not base:
        try:
            base = request.url_root.rstrip("/")
        except RuntimeError:
            base = _base_url().rstrip("/")
    return f"{base}/review"


def _keeper_review_email(title, category, contributor_name, story_text,
                         photo_attached, document_attached, review_link):
    credit = (contributor_name or "").strip() or "Anonymous"
    excerpt = re.sub(r"\s+", " ", story_text or "").strip()
    if len(excerpt) > 240:
        excerpt = excerpt[:239].rstrip() + "…"
    subject = f"[Satisar Archives] New submission for review: {title}"
    body = "\n".join([
        "A new contribution is waiting at the review desk.",
        "",
        f"Title: {title}",
        f"Category: {category}",
        f"Contributor: {credit}",
        f"Photo attached: {'Yes' if photo_attached else 'No'}",
        f"Document attached: {'Yes' if document_attached else 'No'}",
        "",
        "Excerpt:",
        excerpt or "(no text supplied)",
        "",
        f"Review it: {review_link}",
        "",
        "Satisar Archives",
    ])
    return subject, body


def _keeper_review_email_worker(to_email, subject, body):
    try:
        _send_email(to_email, subject, body, kind="keeper submission alert")
    except Exception:
        app.logger.warning("keeper review email failed", exc_info=True)


def _dispatch_keeper_review_email(to_email, subject, body):
    """Send the alert in a daemon thread so a slow relay never blocks submit."""
    if not to_email:
        return False
    try:
        if (
            app.config.get("TESTING")
            and _send_email is _DEFAULT_SEND_EMAIL
            and not _env_flag("KEEPER_NOTIFY_ALLOW_TEST", False)
        ):
            app.logger.info("keeper review email skipped while TESTING")
            return False
        thread = threading.Thread(
            target=_keeper_review_email_worker,
            args=(to_email, subject, body),
            daemon=True,
            name="satisar-keeper-notify",
        )
        thread.start()
        return True
    except Exception:
        app.logger.warning("keeper review email could not start", exc_info=True)
        return False


def _notify_keeper_new_submission(values, photo_attached=False, document_attached=False):
    """Keeper bell + email alert for a newly saved pending submission. Never raises."""
    try:
        title = values.get("storyTitle") or ""
        category = values.get("category") or ""
        _notify_keeper_review_bell(
            title, category, values.get("contributor_visitor_id")
        )
        to_email = _keeper_notify_email()
        if not to_email:
            return
        subject, body = _keeper_review_email(
            title,
            category,
            values.get("contributorName") or "",
            values.get("storyText") or "",
            photo_attached,
            document_attached,
            _keeper_review_link(),
        )
        _dispatch_keeper_review_email(to_email, subject, body)
    except Exception:
        app.logger.warning("keeper submission notification failed", exc_info=True)


@app.route("/api/contributions", methods=["POST"])
def contributions_api():
    multipart = "multipart/form-data" in (request.content_type or "").lower()
    if multipart:
        body = request.form.to_dict(flat=True)
        document = request.files.get("document")
        contribution_photo = request.files.get("photo")
    else:
        body = _json_payload()
        document = None
        contribution_photo = None
    if not isinstance(body, dict):
        return jsonify({"error": "Please check the form and try again."}), 400

    # Quietly discard simple automated submissions caught by the hidden field.
    if _text(body.get("website")):
        return jsonify({"ok": True})

    if _rate_limited(
        f"contribution:{_client_ip()}",
        CONTRIBUTION_RATE_LIMIT,
        CONTRIBUTION_RATE_WINDOW_MIN * 60,
    ):
        return jsonify({
            "error": "You have sent several memories already \u2014 please try again later."
        }), 429

    values = {
        "contributorName": _text(body.get("contributorName")),
        "email": _text(body.get("email")),
        "storyTitle": _text(body.get("storyTitle") or body.get("songTitle")),
        "category": _text(body.get("category")),
        "contributionType": _text(body.get("contributionType") or body.get("contribution_type")) or "memory",
        "storyText": _text(body.get("storyText")),
        "location": _text(body.get("location")),
        "timePeriod": _text(body.get("timePeriod")),
        "occasion": _text(body.get("occasion")),
        "lyrics": _text(body.get("lyrics")),
        "meaningNotes": _text(body.get("meaningNotes") or body.get("meaning_notes")),
        "contributorAttribution": _text(
            body.get("contributorAttribution") or body.get("contributor_attribution")
        ),
        "publicationPermission": _as_bool(body.get("publicationPermission")),
        "image_paths": body.get("image_paths"),
        "photoCaption": _text(body.get("photo_caption") or body.get("photoCaption")),
    }
    contribution_type = values["contributionType"].strip().lower()
    if contribution_type in ("song / bhajan", "song/bhajan", "song_bhajan", "bhajan"):
        contribution_type = "song"
    if contribution_type not in CONTRIBUTION_TYPE_LABELS:
        return jsonify({"error": "Please choose a contribution type."}), 400
    values["contributionType"] = contribution_type
    submission_consent = _as_bool(body.get("submissionConsent"))

    # One optional source document. Its bytes stay in memory: no disk, no
    # Supabase Storage, no database blob.
    document_bytes = b""
    document_name = ""
    document_mime = ""
    if document is not None and document.filename:
        document_name = os.path.basename(document.filename.replace("\\", "/"))[:200]
        extension = _document_extension(document_name)
        if not extension:
            return jsonify({"error": "Use a .pdf, .docx or .txt document."}), 400
        document_bytes = document.read(DOCUMENT_MAX_BYTES + 1)
        if len(document_bytes) > DOCUMENT_MAX_BYTES:
            return jsonify({"error": "Keep the document under 25 MB."}), 413
        if not document_bytes:
            return jsonify({"error": "That document is empty."}), 400
        document_mime = DOCUMENT_MIME_TYPES[extension]

    # Photographs arrive with the submit, not on file selection, so an abandoned
    # form leaves nothing in the bucket.
    image_uploads = request.files.getlist("images") if multipart else []
    if len(image_uploads) > MAX_CONTRIBUTION_IMAGES:
        return jsonify({"error": "Choose up to five photographs."}), 400

    # Attribution is opt-in per field. The browser only sends include_handle
    # when a signed-in member has a handle, but the server checks again so a
    # guest can never publish a handle by posting the field directly.
    include_name = _as_bool(body.get("include_name", body.get("includeName")))
    include_handle = _as_bool(body.get("include_handle", body.get("includeHandle")))
    contributor_handle = None
    contributor_visitor_id = None
    if include_handle:
        community = _connect_community()
        try:
            profile = _get_profile(community, _visitor_id())
        finally:
            community.close()
        if profile and profile["handle"]:
            contributor_handle = profile["handle"].strip().lstrip("@").lower()
            contributor_visitor_id = profile["visitor_id"]
        else:
            include_handle = False
    values["include_name"] = 1 if include_name else 0
    values["include_handle"] = 1 if include_handle else 0
    values["contributor_handle"] = contributor_handle
    values["contributor_visitor_id"] = contributor_visitor_id
    values["attribution_ok"] = 1 if (include_name or include_handle) else 0

    name = values["contributorName"]
    if not 1 <= len(name) <= 120:
        return jsonify({"error": "Please enter a name up to 120 characters."}), 400
    email = values["email"]
    if len(email) > 254 or (email and not EMAIL_RE.match(email)):
        return jsonify({"error": "Please enter a valid email address, or leave it blank."}), 400
    title = values["storyTitle"]
    if not 3 <= len(title) <= 120:
        return jsonify({"error": "Give the story a title between 3 and 120 characters."}), 400
    if contribution_type == "song" and values["category"] not in CONTRIBUTION_CATEGORIES:
        values["category"] = "Song / Bhajan"
    if values["category"] not in CONTRIBUTION_CATEGORIES:
        return jsonify({"error": "Please choose a story topic."}), 400
    if len(values["occasion"]) > 160 or len(values["contributorAttribution"]) > 200:
        return jsonify({"error": "Please shorten the occasion or attribution detail."}), 400
    if len(values["photoCaption"]) > 200:
        return jsonify({"error": "Please keep the photo caption under 200 characters."}), 400
    if len(values["lyrics"]) > CONTRIBUTION_TEXT_MAX or len(values["meaningNotes"]) > 20_000:
        return jsonify({"error": "Please shorten the song lyrics or notes."}), 400
    if contribution_type == "song":
        lyrics = values["lyrics"] or values["storyText"]
        if not 10 <= len(lyrics) <= CONTRIBUTION_TEXT_MAX:
            return jsonify({
                "error": "Add the song lyrics between 10 and 50,000 characters."
            }), 400
        values["lyrics"] = lyrics
        combined = lyrics
        if values["meaningNotes"]:
            combined += "\n\nMeaning / notes:\n" + values["meaningNotes"]
        values["storyText"] = combined
    else:
        # An attached document may be a scan with no selectable text, so a short
        # context summary is enough. The long-form minimum still applies to a plain
        # written memory.
        minimum_text = 1 if document_bytes else CONTRIBUTION_TEXT_MIN
        if not minimum_text <= len(values["storyText"]) <= CONTRIBUTION_TEXT_MAX:
            if document_bytes:
                return jsonify({
                    "error": "Add a short summary so the archive desk can place the document."
                }), 400
            return jsonify({
                "error": (
                    f"Your memory should be between {CONTRIBUTION_TEXT_MIN:,} and "
                    f"{CONTRIBUTION_TEXT_MAX:,} characters."
                )
            }), 400
    if len(values["location"]) > 160 or len(values["timePeriod"]) > 120:
        return jsonify({"error": "Please shorten the place or time-period detail."}), 400
    if not submission_consent:
        return jsonify({"error": "Please confirm permission to submit this story for review."}), 400
    # The JSON path keeps older clients working; a browser that uploads with
    # the form sends files instead and never names an existing object.
    submitted_paths = values["image_paths"]
    if image_uploads:
        submitted_paths = []
    elif isinstance(submitted_paths, str):
        try:
            submitted_paths = json.loads(submitted_paths)
        except ValueError:
            submitted_paths = []
    if not isinstance(submitted_paths, list):
        submitted_paths = []
    if not submitted_paths and not image_uploads and _text(body.get("image_path")):
        submitted_paths = [_text(body.get("image_path"))]
    if len(submitted_paths) > MAX_CONTRIBUTION_IMAGES or any(
        not isinstance(path, str) or not IMAGE_PATH_RE.fullmatch(path.strip())
        for path in submitted_paths
    ):
        return jsonify({"error": "Choose up to five valid photographs."}), 400
    values["image_paths"] = list(dict.fromkeys(path.strip() for path in submitted_paths))
    values["image_path"] = values["image_paths"][0] if values["image_paths"] else ""
    has_contribution_photo = bool(contribution_photo is not None and contribution_photo.filename)
    if (values["image_paths"] or image_uploads or has_contribution_photo) and not _images_enabled():
        return jsonify({"error": "That photograph could not be attached. Add it again."}), 400
    photo_bytes = b""
    if has_contribution_photo:
        extension = os.path.splitext(str(contribution_photo.filename).replace("\\", "/"))[1].lower()
        if extension not in (".jpg", ".jpeg", ".png", ".webp"):
            return jsonify({"error": "Use a JPG, PNG or WebP photograph."}), 400
        photo_bytes = contribution_photo.read(CONTRIBUTION_PHOTO_MAX_BYTES + 1)
        if len(photo_bytes) > CONTRIBUTION_PHOTO_MAX_BYTES:
            return jsonify({"error": "Keep the photograph under 4 MB."}), 413
        if not photo_bytes:
            return jsonify({"error": "That photograph is empty."}), 400

    if _recent_duplicate_contribution(values["storyTitle"], values["storyText"]):
        # The same memory arriving twice in a few minutes is the same memory.
        return jsonify({"ok": True, "duplicate": True})

    values["id"] = uuid.uuid4().hex
    values["source_doc_name"] = None
    values["source_doc_url"] = None
    values["photo_path"] = None
    new_image_paths = []
    new_photo_path = ""

    if document_bytes:
        drive_url, doc_error = _forward_archive_document(
            contribution_id=values["id"],
            story_title=values["storyTitle"],
            contributor_name=values["contributorName"],
            email=values["email"],
            filename=document_name,
            mime_type=document_mime,
            payload=document_bytes,
        )
        if doc_error:
            return jsonify({"error": doc_error}), 502
        values["source_doc_name"] = document_name
        values["source_doc_url"] = drive_url

    # Store the photographs only now: every field has passed validation and the
    # document webhook (if any) has confirmed. A failure below removes the new
    # objects again before the contributor sees an error.
    if image_uploads:
        for upload in image_uploads:
            if upload is None or not upload.filename:
                continue
            raw_image = upload.read(IMAGE_MAX_BYTES + 1)
            try:
                image_payload = _process_upload_image(raw_image, IMAGE_MAX_EDGE)
            except ValueError as exc:
                for path in new_image_paths:
                    _storage_delete(path)
                return jsonify({"error": str(exc)}), 400
            image_path = f"stories/{uuid.uuid4().hex}.webp"
            try:
                stored_image = _storage_upload(image_path, image_payload)
            except Exception:
                app.logger.exception("contribution photograph upload failed")
                for path in new_image_paths:
                    _storage_delete(path)
                return jsonify({"error": "A photograph could not be stored. Please try again."}), 502
            if not stored_image:
                for path in new_image_paths:
                    _storage_delete(path)
                return jsonify({"error": "A photograph could not be stored. Please try again."}), 502
            new_image_paths.append(image_path)
        if not new_image_paths:
            return jsonify({"error": "Choose a photograph first."}), 400
        values["image_paths"] = new_image_paths
        values["image_path"] = new_image_paths[0]

    if photo_bytes:
        try:
            photo_payload = _process_upload_image(
                photo_bytes, IMAGE_MAX_EDGE, max_bytes=CONTRIBUTION_PHOTO_MAX_BYTES
            )
        except ValueError as exc:
            for path in new_image_paths:
                _storage_delete(path)
            return jsonify({"error": str(exc)}), 400
        candidate_photo = f"contributions/{uuid.uuid4().hex}.webp"
        try:
            stored_photo = _storage_upload(candidate_photo, photo_payload)
        except Exception:
            app.logger.exception("contribution photo upload failed")
            for path in new_image_paths:
                _storage_delete(path)
            return jsonify({"error": "A photograph could not be stored. Please try again."}), 502
        if not stored_photo:
            for path in new_image_paths:
                _storage_delete(path)
            return jsonify({"error": "A photograph could not be stored. Please try again."}), 502
        new_photo_path = candidate_photo
        values["photo_path"] = new_photo_path

    try:
        if _using_supabase():
            saved = _store_contribution_supabase(values)
            if not saved:
                for path in new_image_paths:
                    _storage_delete(path)
                if new_photo_path:
                    _storage_delete(new_photo_path)
                return jsonify({"error": "We couldn't save this contribution. Please try again later."}), 502
        else:
            _store_contribution_sqlite(values)
    except Exception:
        for path in new_image_paths:
            _storage_delete(path)
        if new_photo_path:
            _storage_delete(new_photo_path)
        app.logger.exception("Failed to store contribution")
        return jsonify({"error": "We couldn't save this contribution. Please try again later."}), 502

    try:
        _notify_keeper_new_submission(
            values,
            photo_attached=bool(values.get("photo_path") or values.get("image_paths")),
            document_attached=bool(document_bytes or values.get("source_doc_url")),
        )
    except Exception:
        app.logger.warning("keeper submission notification failed", exc_info=True)

    return jsonify({"ok": True}), 201


@app.route("/suggest", methods=["GET", "POST"])
def suggest_correction():
    """The public form for proposing a correction to an archive entry."""
    entries = _suggestion_entries()
    values = {
        "target": request.args.get("target", ""),
        "field_name": request.args.get("field_name", ""),
        "suggested_value": "",
        "rationale": "",
        "contributor_name": "",
        "email": "",
    }
    errors = []
    sent = request.args.get("sent") == "1"
    if request.method == "POST":
        sent = False
        if request.is_json:
            body = _json_payload()
            if not isinstance(body, dict):
                body = {}
        else:
            body = request.form
        values.update({key: _text(body.get(key)) for key in values})

    table, target_id = _suggestion_split_target(values["target"])
    if not values["target"] and entries:
        values["target"] = entries[0]["value"]
        table, target_id = _suggestion_split_target(values["target"])

    if request.method == "POST":
        if table is None:
            errors.append("Choose the entry you would like to correct.")
        if len(values["suggested_value"]) < 3:
            errors.append("Write the corrected wording you propose.")
        elif len(values["suggested_value"]) > SUGGESTION_MAX_LENGTH:
            errors.append("Please keep the proposed wording under %d characters." % SUGGESTION_MAX_LENGTH)
        if not values["contributor_name"]:
            errors.append("Add the name a keeper can credit this suggestion to.")
        elif len(values["contributor_name"]) > 120:
            errors.append("Please keep your name under 120 characters.")
        if values["email"] and not EMAIL_RE.match(values["email"]):
            errors.append("That email address does not look right.")
        if table is not None and values["field_name"] not in SUGGESTION_TARGETS[table]["fields"]:
            errors.append("Choose which part of the entry needs correcting.")
        if not errors and _rate_limited(
            "suggest:" + _client_ip(), SUGGESTION_RATE_LIMIT, SUGGESTION_RATE_WINDOW_MIN * 60
        ):
            errors.append("That is a few suggestions in a short time. Please try again a little later.")
        if errors and _wants_json():
            return jsonify({"ok": False, "errors": errors}), 400
        if not errors:
            current = _suggestion_current(table, target_id) or {}
            label = next(
                (entry["label"] for entry in entries if entry["value"] == values["target"]), target_id
            )
            try:
                _store_correction_suggestion(
                    secrets.token_hex(8), table, target_id, label, values["field_name"],
                    str(current.get(values["field_name"]) or ""), values["suggested_value"],
                    values["rationale"] or None, values["contributor_name"],
                    values["email"] or None,
                )
            except Exception:
                app.logger.exception("Failed to store correction suggestion")
                message = (
                    "Your suggestion could not be saved right now. "
                    "Your draft is safe — please try again in a moment."
                )
                if _wants_json():
                    return jsonify({"ok": False, "errors": [message]}), 502
                errors.append(message)
            else:
                if _wants_json():
                    return jsonify({
                        "ok": True,
                        "message": "Thank you — your suggestion is with the archive team. Nothing in the archive changes until a keeper reviews it.",
                    }), 200
                return redirect("/suggest?sent=1")

    current = _suggestion_current(table, target_id) if table else None
    return render_template(
        "suggest.html",
        active_path="",
        entries=entries,
        targets=SUGGESTION_TARGETS,
        values=values,
        errors=errors,
        sent=sent,
        current=current,
        structured_data=[
            _webpage_jsonld(
                "Suggest a Correction — Satisar Archives",
                "Suggest a correction to a story, place, date or name in Satisar "
                "Archives. Every suggestion is reviewed by the archive team before publication.",
                "/suggest",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Suggest a correction", "/suggest")),
        ],
    )


@app.post("/review/corrections/<suggestion_id>/status")
def review_correction_status(suggestion_id):
    """Approve (and apply) or reject a reader's suggested correction."""
    status = request.form.get("status", "")
    if status not in ("approved", "rejected"):
        return jsonify({"error": "Unknown status."}), 400
    conn = _connect_corrections()
    try:
        suggestion = conn.execute(
            "select * from correction_suggestions where id = ?", (suggestion_id,)
        ).fetchone()
        if suggestion is None:
            return redirect("/review#corrections")
        if status == "approved":
            # The suggestion row may live in Postgres; the entry it corrects
            # still lives in the editorial tables, so the write goes there and
            # both sides roll back together when the target row is gone.
            archive = _sqlite_connect(TRINITY_DB_PATH)
            try:
                if not _apply_correction(archive, suggestion):
                    archive.rollback()
                    conn.rollback()
                    return redirect("/review#corrections")
                archive.commit()
            finally:
                archive.close()
        conn.execute(
            "update correction_suggestions set status = ?, reviewed_at = ? where id = ?",
            (status, _iso_now(), suggestion_id),
        )
        conn.commit()
    finally:
        conn.close()
    return redirect("/review#corrections")


@app.route("/devlog")
def devlog_page():
    """The public build log: dated engineering notes from the archive."""
    known = []
    for entry in DEVLOG_ENTRIES:
        category = entry.get("category")
        if category and category not in known:
            known.append(category)
    preferred = ["Infrastructure", "Frontend", "Backend", "Archive", "Architecture"]
    categories = [category for category in preferred if category in known]
    categories += [category for category in known if category not in categories]
    tier_counts = {
        tier: sum(1 for entry in DEVLOG_ENTRIES if entry.get("tier") == tier)
        for tier in ("major", "moderate", "standard")
    }
    response = make_response(render_template(
        "devlog.html",
        active_path="/devlog",
        entries=DEVLOG_ENTRIES,
        categories=categories,
        tier_counts=tier_counts,
    ))
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


@app.route("/about")
def about():
    return render_template(
        "about.html",
        active_path="/about",
        principles=PRINCIPLES,
        structured_data=[_jsonld_about_page(_base_url(), ABOUT_META_DESCRIPTION)],
    )


# --------------------------------------------------------------- transparency


def _impact_counts():
    """Aggregate, privacy-free totals for /impact.

    Only counts leave this function: no row, name, address or story text is
    ever read into the page. Each source is wrapped separately so one missing
    table (a fresh SQLite database, say) cannot blank the whole page.
    """
    counts = {
        "tales": len(FOLKTALES),
        "interviews": len(INTERVIEW_MEMORIES),
        "chronicles": len(RAJATARANGINI_STORIES),
        "published": 0,
        "approved": 0,
        "members": 0,
        "posts": 0,
        "comments": 0,
        "follows": 0,
    }
    counts["curated"] = counts["tales"] + counts["interviews"] + counts["chronicles"]

    try:
        conn = _connect_community()
        try:
            for key, sql in (
                ("published", "select count(*) as n from published_stories"
                              " where author_handle is null or author_handle not in"
                              " (select handle from profiles where is_hidden = 1)"),
                ("members", "select count(*) as n from profiles where is_hidden = 0"),
                ("posts", f"select count(*) as n from community_posts"
                          f" where {_actor_is_public('visitor_id')}"),
                ("comments", f"select count(*) as n from comments"
                             f" where {_actor_not_hidden('visitor_id')}"),
                ("follows", f"select count(*) as n from follows"
                            f" where {_actor_is_public('follower_key')}"
                            f" and {_actor_is_public('followee_key')}"),
            ):
                row = conn.execute(sql).fetchone()
                counts[key] = int(row["n"]) if row else 0
        finally:
            conn.close()
    except Exception:
        app.logger.warning("impact: community counts unavailable", exc_info=True)

    try:
        conn = _connect_contributions()
        try:
            row = conn.execute(
                "select count(*) as n from story_contributions where status = 'approved'"
            ).fetchone()
            counts["approved"] = int(row["n"]) if row else 0
        finally:
            conn.close()
    except Exception:
        app.logger.warning("impact: contribution counts unavailable", exc_info=True)

    return counts


def _impact_growth(months=6):
    """Per-month counts for the last `months` calendar months, zeros included."""
    today = date.today()
    year, month = today.year, today.month
    keys = []
    for _ in range(months):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    keys.reverse()

    rows = {
        key: {
            "label": f"{MONTH_NAMES[int(key[5:]) - 1]} {key[:4]}",
            "members": 0,
            "approved": 0,
            "published": 0,
            "posts": 0,
            "comments": 0,
        }
        for key in keys
    }
    since = keys[0]

    def fill(conn, sql, field):
        try:
            for row in conn.execute(sql, (since,)).fetchall():
                key = (row["month"] or "")[:7]
                if key in rows:
                    rows[key][field] = int(row["n"])
        except Exception:
            app.logger.warning("impact: growth query failed for %s", field, exc_info=True)

    try:
        conn = _connect_community()
        try:
            fill(conn, f"select substr(created_at,1,7) as month, count(*) as n"
                       f" from community_posts where created_at >= ?"
                       f" and {_actor_is_public('visitor_id')} group by 1", "posts")
            fill(conn, f"select substr(created_at,1,7) as month, count(*) as n"
                       f" from comments where created_at >= ?"
                       f" and {_actor_not_hidden('visitor_id')} group by 1", "comments")
            fill(conn, "select substr(published_at,1,7) as month, count(*) as n"
                       " from published_stories where published_at >= ?"
                       " and (author_handle is null or author_handle not in"
                       " (select handle from profiles where is_hidden = 1)) group by 1", "published")
            fill(conn, "select substr(created_at,1,7) as month, count(*) as n"
                       " from profiles where created_at is not null and created_at >= ?"
                       " and is_hidden = 0 group by 1",
                 "members")
        finally:
            conn.close()
    except Exception:
        app.logger.warning("impact: growth unavailable", exc_info=True)

    try:
        conn = _connect_contributions()
        try:
            fill(conn, "select substr(created_at,1,7) as month, count(*) as n"
                       " from story_contributions where status = 'approved'"
                       " and created_at >= ? group by 1", "approved")
        finally:
            conn.close()
    except Exception:
        app.logger.warning("impact: contribution growth unavailable", exc_info=True)

    return [rows[key] for key in keys]


@app.route("/impact")
def impact():
    return render_template(
        "impact.html",
        active_path="/impact",
        counts=_impact_counts(),
        growth=_impact_growth(),
        structured_data=[
            _webpage_jsonld(
                "Archive Impact & Public Numbers — Satisar Archives",
                "Aggregate numbers from Satisar Archives: curated entries, community "
                "stories, approved submissions, members and monthly growth, counted from the database.",
                "/impact",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Impact", "/impact")),
        ],
    )


# ----- Private review desk (local SQLite mode only) -----
# Not linked from the navigation; used to triage submissions locally.
# Approving a submission with publication permission publishes it to /stories.

def _storage_mode(conn):
    """Which engine actually answered, not which one is configured."""
    postgres = isinstance(conn, (_PostgresConnection, _RequestConnection))
    return "PostgreSQL · appdata" if postgres else "SQLite · local"


def _archive_engine_status():
    """One read-only glance at storage, row counts and the deployed build.

    Each subsystem is probed with the same opener the site uses, so a silent
    fallback from Postgres to SQLite is visible here rather than guessed at.
    """
    subsystems = []
    counts = {"story_contributions": 0, "correction_suggestions": 0, "story_comments": 0}
    contributions_by_rest = _using_supabase()
    probes = (
        ("Profiles & community", _connect_community, None),
        ("Story contributions", _connect_contributions, "story_contributions"),
        ("Reader corrections", _connect_corrections, "correction_suggestions"),
    )
    for label, opener, table in probes:
        if table == "story_contributions" and contributions_by_rest:
            # Submissions travel through Supabase REST in this mode; the local
            # count would be a misleading zero.
            subsystems.append({"label": label, "mode": "Supabase REST · external"})
            counts[table] = None
            continue
        conn = None
        mode = "unavailable"
        try:
            conn = opener()
            mode = _storage_mode(conn)
            if table:
                counts[table] = conn.execute(f"select count(*) n from {table}").fetchone()["n"]
            elif label == "Profiles & community":
                counts["story_comments"] = conn.execute(
                    "select count(*) n from story_comments where deleted_at is null"
                ).fetchone()["n"]
        except Exception:
            app.logger.warning("engine probe failed for %s", label, exc_info=True)
        finally:
            if conn is not None:
                conn.close()
        subsystems.append({"label": label, "mode": mode})

    commit = (os.environ.get("RENDER_GIT_COMMIT") or "").strip()
    return {
        "subsystems": subsystems,
        "counts": counts,
        "deploy": f"Render commit {commit[:7]}" if commit else "Local / non-Render",
        "cache": "Immutable static assets · private pages no-store",
        "base_url": _base_url(),
        "debug": bool(FLASK_DEBUG),
    }


@app.route("/review")
def review():
    engine = _archive_engine_status()
    moderation_notice = {
        "muted": "Member muted.",
        "cleared": "Mute cleared early.",
        "flagged": "Member permanently flagged (non-restorable).",
    }.get((request.args.get("moderation") or "").strip().lower(), "")
    if _using_supabase():
        return render_template("review.html", active_path="/review", supabase_mode=True,
                               submissions=[], comments=[], story_comments=[], totals=None,
                               corrections=[], pending_corrections=0, engine=engine,
                               moderation_notice=moderation_notice)
    conn = _connect_contributions()
    try:
        rows = [dict(row) for row in conn.execute(
            "select * from story_contributions order by created_at desc limit 300"
        )]
        for row in rows:
            row["image_paths_list"] = _image_paths_for(row)
            row["contribution_type_label"] = CONTRIBUTION_TYPE_LABELS.get(
                row.get("contribution_type") or "memory", "Memory"
            )
    finally:
        conn.close()

    corrections, pending_corrections = _correction_suggestions()

    conn = _connect_community()
    try:
        published_slugs = {
            row["contribution_id"]: row["slug"]
            for row in conn.execute(
                "select contribution_id, slug from published_stories where contribution_id is not null"
            )
        }
        # Two grouped counts instead of two queries per profile: the desk lists
        # up to a hundred members, and the old loop opened a fresh connection
        # for each of them.
        followers_by_key = {
            row["followee_key"]: row["n"]
            for row in conn.execute(
                "select followee_key, count(*) n from follows group by followee_key"
            )
        }
        following_by_key = {
            row["follower_key"]: row["n"]
            for row in conn.execute(
                "select follower_key, count(*) n from follows group by follower_key"
            )
        }
        comment_rows = [dict(row) for row in conn.execute(
            """select c.*, p.title as story_title from comments c
               left join published_stories p on p.slug = c.slug
               order by c.created_at desc limit 200"""
        )]
        # Reflections left on archive tales, chronicles and interviews. Each is
        # resolved to the page it belongs to so the keeper can read it in place.
        reflection_rows = [dict(row) for row in conn.execute(
            "select * from story_comments where deleted_at is null"
            " order by created_at desc limit 40"
        )]
        for reflection in reflection_rows:
            collection, _, key = reflection["story_key"].partition(":")
            resolved = _story_lookup(conn, collection, key)
            reflection["story_title"] = resolved["title"] if resolved else key
            reflection["story_href"] = resolved["href"] if resolved else "/stories"
            reflection["kind_label"] = STORY_COLLECTIONS.get(collection, "Story")
        totals = {
            "stories": conn.execute("select count(*) n from published_stories").fetchone()["n"],
            "reactions": conn.execute("select count(*) n from reactions").fetchone()["n"],
            "comments": conn.execute("select count(*) n from comments").fetchone()["n"],
            "views": conn.execute("select count(*) n from story_views").fetchone()["n"],
            "subscribers": conn.execute("select count(*) n from subscribers").fetchone()["n"],
            "profiles": conn.execute("select count(*) n from profiles").fetchone()["n"],
            "follows": conn.execute("select count(*) n from follows").fetchone()["n"],
        }
        profiles = [dict(r) for r in conn.execute(
            "select * from profiles order by updated_at desc limit 100"
        )]
        for profile in profiles:
            profile.pop("password_hash", None)
            profile["moderation_state"] = _member_moderation_state(profile)
            profile["moderation_label"] = _member_moderation_badge(profile)
        outbox = [dict(r) for r in conn.execute(
            """select id, to_email, subject, kind, sent_via, created_at, body
               from email_outbox order by created_at desc limit 8"""
        )]
    finally:
        conn.close()

    # Never surface an authentication-code body, even from older rows.
    for mail in outbox:
        kind = (mail.get("kind") or "").lower()
        if "sign-in" in kind or "signin" in kind:
            mail["body"] = "[redacted: this message contained a sign-in code]"

    for profile in profiles:
        profile["followers"] = followers_by_key.get(profile["visitor_id"], 0)
        profile["following"] = following_by_key.get(profile["visitor_id"], 0)

    for row in rows:
        row["published_slug"] = published_slugs.get(row["id"])

    return render_template(
        "review.html",
        active_path="/review",
        supabase_mode=False,
        submissions=rows,
        corrections=corrections,
        pending_corrections=pending_corrections,
        comments=comment_rows,
        story_comments=reflection_rows,
        profiles=profiles,
        totals=totals,
        outbox=outbox,
        digest_status=_digest_status(),
        smtp_configured=_smtp_config() is not None,
        digest_notice=request.args.get("digest"),
        calendar_week=_calendar_opens_week(),
        engine=engine,
        moderation_notice=moderation_notice,
    )


def _review_profile_target(conn, member_key):
    """Find a profile by visitor id or handle for a keeper moderation action."""
    row = conn.execute(
        "select * from profiles where visitor_id = ?", (member_key,)
    ).fetchone()
    if row is None:
        row = conn.execute(
            "select * from profiles where lower(handle) = ?", (member_key.lower(),)
        ).fetchone()
    return row


def _moderation_input(name):
    """Read a keeper form field, with a JSON fallback for API callers."""
    value = request.form.get(name)
    if value is None:
        value = _json_dict().get(name)
    return value


def _moderation_admin_error(message, status=400):
    if _wants_json():
        return jsonify({"error": message}), status
    return render_template(
        "error.html", active_path="", status=status,
        title="Moderation action refused", message=message,
    ), status


def _clear_member_mute(member_key):
    conn = _connect_community()
    try:
        target = _review_profile_target(conn, member_key)
        if target is None:
            return _moderation_admin_error("That member could not be found.", 404)
        if _member_is_flagged(target):
            return _moderation_admin_error(
                "This account is permanently flagged and cannot be restored or changed to active or muted.",
                409,
            )
        conn.execute(
            "update profiles set muted_until = null, moderation_reason = null,"
            " updated_at = ? where visitor_id = ? and coalesce(is_flagged, 0) = 0",
            (_iso_now(), target["visitor_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return redirect("/review?moderation=cleared#profiles")


@app.post("/review/profiles/<member_key>/mute")
def review_profile_mute(member_key):
    """Tier 1: mute a member for 24h, 72h or 7d. A flagged member is never touched."""
    action = str(_moderation_input("action") or "").strip().lower()
    if action == "clear":
        return _clear_member_mute(member_key)
    duration_key = str(_moderation_input("duration") or "").strip().lower()
    if duration_key not in MODERATION_MUTE_DURATIONS:
        return _moderation_admin_error(
            "Choose a mute duration of 24h, 72h or 7d.", 400
        )
    reason = " ".join(str(_moderation_input("reason") or "").split())[:MODERATION_REASON_MAX] or None
    conn = _connect_community()
    try:
        target = _review_profile_target(conn, member_key)
        if target is None:
            return _moderation_admin_error("That member could not be found.", 404)
        if _member_is_flagged(target):
            return _moderation_admin_error(
                "This account is permanently flagged and cannot be muted or restored.",
                409,
            )
        until = (_utcnow() + MODERATION_MUTE_DURATIONS[duration_key]).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
        updated = conn.execute(
            "update profiles set muted_until = ?, moderation_reason = ?, updated_at = ?"
            " where visitor_id = ? and coalesce(is_flagged, 0) = 0",
            (until, reason, _iso_now(), target["visitor_id"]),
        )
        conn.commit()
        if updated.rowcount != 1:
            return _moderation_admin_error(
                "This account is permanently flagged and cannot be muted or restored.",
                409,
            )
    finally:
        conn.close()
    return redirect("/review?moderation=muted#profiles")


@app.post("/review/profiles/<member_key>/clear-mute")
def review_profile_clear_mute(member_key):
    """Clear an active mute early. A permanent flag is never cleared."""
    return _clear_member_mute(member_key)


@app.post("/review/profiles/<member_key>/flag")
def review_profile_flag(member_key):
    """Tier 2: permanently flag a member. There is no route back to active."""
    confirmed = any(
        _as_bool(_moderation_input(name))
        for name in ("confirm_flag", "confirm", "confirmed")
    )
    if not confirmed:
        return _moderation_admin_error(
            "Confirm that a permanent flag cannot be restored before continuing.",
            400,
        )
    reason = " ".join(str(_moderation_input("reason") or "").split())[:MODERATION_REASON_MAX] or None
    conn = _connect_community()
    try:
        target = _review_profile_target(conn, member_key)
        if target is None:
            return _moderation_admin_error("That member could not be found.", 404)
        if _member_is_flagged(target):
            return _moderation_admin_error(
                "This account is already permanently flagged and cannot be restored or changed.",
                409,
            )
        now = _iso_now()
        updated = conn.execute(
            "update profiles set is_flagged = 1, flagged_at = ?, muted_until = null,"
            " moderation_reason = ?, updated_at = ?"
            " where visitor_id = ? and coalesce(is_flagged, 0) = 0",
            (now, reason, now, target["visitor_id"]),
        )
        conn.commit()
        if updated.rowcount != 1:
            return _moderation_admin_error(
                "This account is already permanently flagged and cannot be restored or changed.",
                409,
            )
    finally:
        conn.close()
    return redirect("/review?moderation=flagged#profiles")


@app.post("/review/<submission_id>/status")
def review_set_status(submission_id):
    status = request.form.get("status", "")
    if status not in ("submitted", "approved", "archived"):
        return jsonify({"error": "Unknown status."}), 400
    conn = _connect_contributions()
    try:
        before = conn.execute(
            "select status from story_contributions where id = ?", (submission_id,)
        ).fetchone()
        conn.execute(
            "update story_contributions set status = ? where id = ?",
            (status, submission_id),
        )
        conn.commit()
        row = conn.execute(
            "select * from story_contributions where id = ?", (submission_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return redirect("/review")
    try:
        if status == "approved" and row["publication_permission"]:
            slug = _publish_submission(row)
            if before is None or before["status"] != "approved":
                _notify_contributor_published(row, slug)
        else:
            _unpublish_contribution(submission_id)
    except Exception:
        app.logger.exception("Publish sync failed for %s", submission_id)
    return redirect("/review")


MAX_PUBLIC_TEXT = 20000


@app.post("/review/<submission_id>/fields")
def review_update_fields(submission_id):
    """Save the keeper's public text, credit, notes and private source reference.

    This is the step between raw source material and a public archive entry: the
    private submission is left untouched, and only what is saved here can reach
    /stories. If the entry is already live the edited public text is pushed
    through immediately.
    """
    public_text = (request.form.get("public_text") or "").strip()
    internal_notes = (request.form.get("internal_notes") or "").strip()
    credited_as = (request.form.get("credited_as") or "").strip()
    raw_source_ref = (request.form.get("raw_source_ref") or "").strip()
    attribution_ok = 1 if request.form.get("attribution_ok") else 0
    if len(public_text) > MAX_PUBLIC_TEXT:
        public_text = public_text[:MAX_PUBLIC_TEXT]
    conn = _connect_contributions()
    try:
        conn.execute(
            """update story_contributions
               set public_text = ?, internal_notes = ?, credited_as = ?,
                   attribution_ok = ?, raw_source_ref = ?,
                   include_name = case when ? = 1 then include_name else 0 end,
                   include_handle = case when ? = 1 then include_handle else 0 end
               where id = ?""",
            (
                public_text or None, internal_notes or None, credited_as or None,
                attribution_ok, raw_source_ref or None,
                attribution_ok, attribution_ok, submission_id,
            ),
        )
        conn.commit()
        row = conn.execute(
            "select * from story_contributions where id = ?", (submission_id,)
        ).fetchone()
    finally:
        conn.close()
    if row is not None and row["status"] == "approved" and row["publication_permission"]:
        try:
            _publish_submission(row)
        except Exception:
            app.logger.exception("Re-publish after edit failed for %s", submission_id)
    return redirect("/review#sub-" + submission_id)


@app.post("/review/<submission_id>/delete")
def review_delete(submission_id):
    row = None
    conn = _connect_contributions()
    try:
        row = conn.execute(
            "select image_path, image_paths, photo_path from story_contributions where id = ?",
            (submission_id,),
        ).fetchone()
        conn.execute("delete from story_contributions where id = ?", (submission_id,))
        conn.commit()
    finally:
        conn.close()
    _unpublish_contribution(submission_id)
    if row is not None:
        # The legacy single path and the JSON list, all of them. The published
        # row is already gone, so a path still used by another row is kept.
        for path in _submission_image_paths(row):
            _delete_media_if_unreferenced(path)
    return redirect("/review")


@app.post("/review/comments/<comment_id>/delete")
def review_comment_delete(comment_id):
    conn = _connect_community()
    try:
        conn.execute("delete from comments where id = ?", (comment_id,))
        conn.commit()
    finally:
        conn.close()
    return redirect("/review")


@app.post("/review/story-comments/<comment_id>/delete")
def review_story_comment_delete(comment_id):
    """A keeper can withdraw a reflection from any story or interview page."""
    conn = _connect_community()
    try:
        conn.execute("delete from story_comments where id = ?", (comment_id,))
        conn.commit()
    finally:
        conn.close()
    return redirect("/review#story-comments")


@app.post("/admin/digest/send")
def admin_digest_send():
    sent, _skipped = send_digests(force=True)
    return redirect("/review?digest=" + str(sent) + "#digest")


SEHAJ_MEMORY_TITLE = "The Seven Exoduses of Kashmiri Pandits"
SEHAJ_MEMORY_CONTRIBUTOR = "Sehaj Dhar"
SEHAJ_MEMORY_HANDLE = "sehaj_d"


def _backfill_memory_handle(title, contributor_name, handle):
    """Attach handle credit to one legacy approved memory when it is missing.

    Idempotent: once include_handle is 1 and contributor_handle is set, the
    update matches no row. Errors are logged and never block startup.
    """
    clean_handle = (handle or "").strip().lstrip("@").lower()
    if not clean_handle:
        return 0
    conn = _connect_contributions()
    try:
        cur = conn.execute(
            """update story_contributions
               set include_handle = 1, contributor_handle = ?, attribution_ok = 1
               where story_title = ? and contributor_name = ?
                 and lower(status) = 'approved'
                 and (include_handle is null or include_handle = 0
                      or contributor_handle is null or trim(contributor_handle) = '')""",
            (clean_handle, title, contributor_name),
        )
        conn.commit()
        return cur.rowcount or 0
    finally:
        conn.close()


def _backfill_sehaj_memory_handle():
    try:
        updated = _backfill_memory_handle(
            SEHAJ_MEMORY_TITLE, SEHAJ_MEMORY_CONTRIBUTOR, SEHAJ_MEMORY_HANDLE
        )
        if updated:
            app.logger.info("Backfilled handle credit for %s memory row(s)", updated)
        return updated
    except Exception:
        app.logger.warning("Memory handle backfill failed", exc_info=True)
        return 0


def _start_dev_server():
    """Run the local development server.

    This is the ONLY place the digest thread starts. Production runs the WSGI
    object (``waitress-serve app:app`` / ``gunicorn app:app``), which imports
    the module and never executes this function — so no scheduler is started
    once per worker. Run the digest as its own process in production.
    """
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    try:
        port = int(os.environ.get("FLASK_PORT", "5000"))
    except ValueError:
        port = 5000
    if FLASK_DEBUG and host not in ("127.0.0.1", "localhost"):
        app.logger.warning(
            "FLASK_DEBUG is on and the dev server is bound to %s. The Werkzeug "
            "debugger must never be reachable from the internet.",
            host,
        )
    use_reloader = FLASK_DEBUG
    # The Werkzeug reloader runs this module twice; only the serving process
    # starts the scheduler so the 9am digest is never sent twice locally.
    if not use_reloader or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
        _start_digest_scheduler()
    # Make sure the keeper's key exists from the very first start — the review
    # desk gate reads it (or accepts ?key=) but never writes it on a 401.
    _admin_key()
    app.run(host=host, port=port, debug=FLASK_DEBUG, use_reloader=use_reloader)


# A WSGI host imports this module instead of running it, so anything the very
# first start must do has to happen here rather than in _start_dev_server().
_ensure_keeper_key()
_backfill_sehaj_memory_handle()

# Opt-in in-process scheduler (START_DIGEST_SCHEDULER=1). Importing this module
# never starts a thread unless that flag is set, so a WSGI host with several
# workers does not spin up one scheduler per worker by accident.
_maybe_start_scheduler_from_import()


# NOTE: the `if __name__ == "__main__": _start_dev_server()` call lives at the
# very end of this file. `app.run()` blocks, so anything defined below it was
# never defined when the app was started with `python app.py` — the home page
# and /sw.js failed while the same module imported by a WSGI host worked.

# ===========================================================================
# Growth: discoverability, calendar feeds, health alarms, prompts
# ---------------------------------------------------------------------------
# Everything below is additive. It is written as one section so the older code
# above stays readable; nothing here changes an existing route's behaviour.
# ===========================================================================

import io as _io
from flask import Response


def _slugify(value):
    """Lower-case, hyphenated key for a festival or a title."""
    text = re.sub(r"[^a-z0-9]+", "-", (value or "").lower())
    return text.strip("-")


# --------------------------------------------------------------- observances
_OBSERVANCES = []


def _observance_rows():
    """Calendar days that carry a named observance, as plain dicts.

    Each row comes from a rule in observances.py — month, paksha and tithi, or
    a weekday inside a paksha — evaluated against the panchang, so a date can
    never be stamped on a day the rule does not support. The old source was a
    bracketed gloss inside calendar_multiyear.json, which is how "Monjehar
    Taher" reached five unrelated Sundays and "Gaad Bhatta" the 8 December
    Amavasya.
    """
    if _OBSERVANCES:
        return _OBSERVANCES
    for row in observances.rows():
        _OBSERVANCES.append({
            "date": row["date"],
            "festival": row["festival"],
            "lunar": row["lunar"],
            "tithi": row["tithi"],
            "major": row["major"],
            "slug": row["slug"],
            "note": row.get("note", ""),
        })
    return _OBSERVANCES


# Navreh is Chaitra Shukla Pratipada — the new year that falls in March or
# April. The multi-year file once stamped that name on the Shukla Pratipada of
# *every* month, which put a "Kashmiri New Year" on 10 December. A Navreh
# outside Chaitra is not Navreh, so the index refuses to publish one there.
_CHAITRA_MONTHS = (3, 4)


def _public_observance_rows():
    """Only the flagged festivals.

    The multi-year file annotates hundreds of ordinary lunar days with a
    bracketed gloss, so publishing everything as an "observance" would bury the
    six real festivals under fifty Ekadashis.
    """
    rows = []
    for row in _observance_rows():
        if not row["major"]:
            continue
        if "navreh" in row["slug"] or "nav-varsh" in row["slug"]:
            try:
                if int(row["date"][5:7]) not in _CHAITRA_MONTHS:
                    continue
            except (TypeError, ValueError):
                continue
        rows.append(row)
    return rows


def _festival_index():
    """slug -> {title, slug, dates: [...], tithi} for every public observance."""
    index = {}
    for row in _public_observance_rows():
        entry = index.setdefault(row["slug"], {
            "slug": row["slug"],
            "title": row["festival"],
            "tithi": row["tithi"],
            "note": row.get("note", ""),
            "dates": [],
        })
        if row["date"] not in [d["date"] for d in entry["dates"]]:
            entry["dates"].append({"date": row["date"], "major": row["major"]})
    return index


def _next_festival_date(dates, today=None):
    """The next date this observance falls on (dates are [{date, major}, ...])."""
    today = today or date.today().isoformat()
    future = sorted(d["date"] for d in dates if d["date"] >= today)
    return future[0] if future else (sorted(d["date"] for d in dates)[-1] if dates else None)


def _festival_event_end_date(entry, ordered_dates, start):
    """Return the Event endDate for one observance occurrence.

    A single-day festival ends on its start date. Explicit range metadata or
    consecutive recorded dates extend the end date for a multi-day observance.
    """
    explicit = str(entry.get("end_date") or entry.get("endDate") or "").strip()
    if explicit:
        return explicit
    if not start:
        return start
    end = start
    try:
        end_day = date.fromisoformat(start)
    except (TypeError, ValueError):
        return start
    for item in ordered_dates:
        value = str(item.get("date") if isinstance(item, dict) else item or "").strip()
        if not value or value <= end:
            continue
        try:
            candidate = date.fromisoformat(value)
        except ValueError:
            continue
        if candidate == end_day + timedelta(days=1):
            end = value
            end_day = candidate
        else:
            break
    return end


def _festival_seo_copy(slug, entry):
    """Resolve FESTIVAL_SEO_COPY placeholders from the computed rule rows.

    The date, tithi and year come from observances.rows() through the same
    computed rows the festival page prints, so the copy never carries a stale
    date. The next upcoming date names the year; the page still lists every
    recorded date.
    """
    template = FESTIVAL_SEO_COPY.get(slug)
    if not template:
        return {}
    rows = sorted(
        (row for row in _public_observance_rows() if row["slug"] == slug),
        key=lambda row: row["date"],
    )
    if not rows:
        return {}
    today = date.today().isoformat()
    upcoming = [row for row in rows if row["date"] >= today]
    chosen = upcoming[0] if upcoming else rows[-1]
    day = date.fromisoformat(chosen["date"])
    values = {
        "year": str(day.year),
        "date": f"{day.day} {MONTH_NAMES[day.month - 1]} {day.year}",
        "long_date": (
            f"{WEEKDAY_NAMES[day.weekday()]}, {day.day} "
            f"{MONTH_NAMES[day.month - 1]} {day.year}"
        ),
        "tithi": chosen["tithi"],
    }
    resolved = {}
    for key, value in template.items():
        if not isinstance(value, str):
            continue
        try:
            resolved[key] = value.format(**values)
        except (KeyError, IndexError, ValueError):
            resolved[key] = value
    return resolved


def _festival_faq_jsonld(entry, seo_copy):
    """FAQPage for a festival, built only from fields the page shows."""
    title = entry.get("title") or "Observance"
    dated = sorted(item["date"] for item in entry.get("dates") or [])
    tithi_by_date = {
        row["date"]: row["tithi"]
        for row in _public_observance_rows()
        if row["slug"] == entry.get("slug")
    }
    today = date.today().isoformat()
    upcoming = [key for key in dated if key >= today]
    chosen = upcoming[0] if upcoming else (dated[0] if dated else "")
    pairs = []
    if chosen:
        day = date.fromisoformat(chosen)
        long_day = (
            f"{WEEKDAY_NAMES[day.weekday()]}, {day.day} "
            f"{MONTH_NAMES[day.month - 1]} {day.year}"
        )
        chosen_tithi = tithi_by_date.get(chosen) or entry.get("tithi") or ""
        pairs.append((
            f"When is {title} in {day.year}?",
            f"{title} falls on {long_day}, on {chosen_tithi}.",
        ))
    if seo_copy.get("intro"):
        pairs.append((f"What is {title}?", seo_copy["intro"]))
    else:
        pairs.append((f"What tithi is {title} kept on?", entry.get("tithi") or ""))
    pairs.append((
        f"Do {title} dates differ by family tradition?",
        "Dates follow Srinagar as the reference location. Panchang timings "
        "can differ by family tradition.",
    ))
    return _faq_jsonld(pairs)


@app.template_filter("human_date")
def _human_date(value):
    """2026-01-02 -> 2 January 2026."""
    try:
        year, month, day = (int(part) for part in str(value).split("-"))
        return f"{day} {MONTH_NAMES[month - 1]} {year}"
    except Exception:
        return str(value)


@app.template_filter("month_year")
def _month_year(value):
    """2026-12-22 or an ISO timestamp -> December 2026; blank if unreadable."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError:
        return ""
    return f"{MONTH_NAMES[parsed.month - 1]} {parsed.year}"


# ------------------------------------------------------- 1. search & sharing
@app.get("/robots.txt")
def robots_txt():
    body = "\n".join([
        "User-agent: *",
        "Allow: /",
        "Disallow: /review",
        "Disallow: /admin",
        "Disallow: /profile",
        "Disallow: /auth",
        "Disallow: /login",
        "Disallow: /rooms",
        "Disallow: /api/",
        "",
        f"Sitemap: {_base_url()}/sitemap.xml",
        "",
    ])
    response = Response(body, mimetype="text/plain")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


def _is_public_entry(item):
    """True for a live archive entry; drafts and unpublished items stay out."""
    if not isinstance(item, dict):
        return False
    if item.get("published") is False:
        return False
    return str(item.get("status") or "published").strip().lower() == "published"


# The archive's last editorial update (the top devlog entry). Sitemap entries
# carry this date unless the record itself has a valid, no-later date.
SITEMAP_LASTMOD = "2026-12-27"


def _sitemap_lastmod(value=None):
    """A valid ISO YYYY-MM-DD date no later than the archive update date."""
    text = str(value or "").strip()[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) and text <= SITEMAP_LASTMOD:
        try:
            date.fromisoformat(text)
            return text
        except ValueError:
            pass
    return SITEMAP_LASTMOD


def _sitemap_entries():
    entries = []

    def add(path, priority="0.6", changefreq="monthly", lastmod=None):
        entries.append({
            "loc": f"{_base_url()}{path}",
            "priority": priority,
            "changefreq": changefreq,
            "lastmod": _sitemap_lastmod(lastmod),
        })

    for path, priority, changefreq in (
        ("/", "1.0", "daily"),
        # /folktales is a 302 to /stories#folktales; a redirect is not a page
        # a sitemap should name, so the shelf itself is listed instead.
        ("/calendar", "0.9", "weekly"),
        ("/stories", "0.8", "weekly"),
        ("/memories", "0.7", "weekly"),
        ("/festivals", "0.8", "weekly"),
        # /interviews is a 302 into /stories#interviews; only the real page is listed.
        ("/places", "0.7", "monthly"),
        ("/culture", "0.7", "monthly"),
        ("/community", "0.7", "daily"),
        ("/contribute", "0.6", "monthly"),
        ("/glossary", "0.7", "monthly"),
        ("/about", "0.6", "yearly"),
        ("/impact", "0.6", "monthly"),
        ("/suggest", "0.4", "yearly"),
        ("/tour", "0.4", "yearly"),
        ("/songs", "0.8", "monthly"),
    ):
        add(path, priority, changefreq)

    for place in TRINITY_PLACE_SEED:
        if place.get("id"):
            add(f"/places/{place['id']}", "0.7", "monthly")
    for song in SONGS:
        if _is_public_entry(song) and song.get("slug"):
            add(f"/songs/{song['slug']}", "0.7")
    for tale in FOLKTALES:
        if _is_public_entry(tale) and tale.get("slug"):
            add(f"/folktales/{tale['slug']}", "0.8")
    for story in RECORDED_ARCHIVE_STORIES:
        # Recorded entries are keyed by id, not slug; the route matches on id.
        # Entries with a fuller folktale telling 301 there and stay out of the map.
        if (_is_public_entry(story) and story.get("id")
                and story["id"] not in ARCHIVE_FOLKTALE_REDIRECTS):
            add(f"/stories/archive/{story['id']}", "0.6")
    for story in RAJATARANGINI_STORIES:
        if _is_public_entry(story) and story.get("slug"):
            add(f"/stories/rajatarangini/{story['slug']}", "0.6")
    for memory in INTERVIEW_MEMORIES:
        if _is_public_entry(memory) and memory.get("slug"):
            add(f"/memories/{memory['slug']}", "0.6")
    try:
        for story in _published_stories():
            add(f"/stories/{story['slug']}", "0.7", "monthly",
                (story.get("published_at") or "")[:10] or None)
    except Exception:
        app.logger.warning("sitemap: published stories unavailable", exc_info=True)
    for entry in _festival_index().values():
        add(f"/festivals/{entry['slug']}", "0.7", "yearly")

    return entries


@app.get("/sitemap.xml")
def sitemap_xml():
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for entry in _sitemap_entries():
        parts.append("  <url>")
        parts.append(f"    <loc>{entry['loc']}</loc>")
        if entry["lastmod"]:
            parts.append(f"    <lastmod>{entry['lastmod']}</lastmod>")
        parts.append(f"    <changefreq>{entry['changefreq']}</changefreq>")
        parts.append(f"    <priority>{entry['priority']}</priority>")
        parts.append("  </url>")
    parts.append("</urlset>")
    response = Response("\n".join(parts), mimetype="application/xml")
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


def _rss_text(value):
    """Escape text for XML character data and attributes."""
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value or ""))
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _rss_date(value):
    """An ISO timestamp as an RFC 822 date, or blank when unreadable."""
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return format_datetime(parsed.astimezone(timezone.utc))


def _feed_items(limit=100):
    """Public feed items: dated database entries first, then curated entries.

    The curated folktales, songs and chronicles are always present, so the
    feed is never empty when the database is down.
    """
    base = _base_url()
    dated, curated = [], []

    def add(bucket, title, link, description, pub_date="", category=""):
        title = re.sub(r"\s+", " ", str(title or "")).strip()
        if not title:
            return
        bucket.append({
            "title": title,
            "link": link,
            "description": str(description or "").strip(),
            "pub_date": pub_date,
            "category": str(category or "").strip(),
            "sort": pub_date,
        })

    try:
        for story in _published_stories(limit=15):
            slug = story.get("slug")
            if not slug:
                continue
            add(dated, story.get("title") or slug, f"{base}/stories/{slug}",
                _excerpt_of(story.get("excerpt") or story.get("body") or "", limit=280),
                _rss_date(story.get("published_at")), story.get("category") or "Story")
    except Exception:
        app.logger.warning("feed: published stories unavailable", exc_info=True)
    try:
        conn = _connect_contributions()
        try:
            rows = conn.execute(
                "select * from story_contributions"
                " where status = 'approved' and publication_permission = 1"
                " order by created_at desc limit 10"
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            item_id = _row_get(row, "id")
            if not item_id:
                continue
            add(dated, _row_get(row, "story_title") or "A member memory",
                f"{base}/memories/{item_id}",
                _excerpt_of(_public_text_for(row), limit=280),
                _rss_date(_row_get(row, "created_at")),
                _row_get(row, "category") or "Memory")
    except Exception:
        app.logger.warning("feed: member memories unavailable", exc_info=True)

    for tale in FOLKTALES:
        if _is_public_entry(tale) and tale.get("slug"):
            add(curated, tale.get("title"), f"{base}/folktales/{tale['slug']}",
                _excerpt_of(tale.get("summary") or tale.get("subtitle") or "", limit=280),
                category="Folktale")
    for song in SONGS:
        if _is_public_entry(song) and song.get("slug"):
            add(curated, song.get("title"), f"{base}/songs/{song['slug']}",
                _excerpt_of(song.get("subtitle") or song.get("excerpt") or "", limit=280),
                category="Song")
    for story in RAJATARANGINI_STORIES:
        if _is_public_entry(story) and story.get("slug"):
            add(curated, story.get("title"),
                f"{base}/stories/rajatarangini/{story['slug']}",
                _excerpt_of(story.get("summary") or story.get("subtitle")
                            or story.get("excerpt") or "", limit=280),
                category="Chronicle")
    for entry in sorted(_festival_index().values(), key=lambda item: item.get("title") or ""):
        if entry.get("slug"):
            add(curated, entry.get("title"), f"{base}/festivals/{entry['slug']}",
                _excerpt_of(entry.get("tithi") or entry.get("note") or "", limit=280),
                category="Observance")

    dated.sort(key=lambda item: item["sort"], reverse=True)
    kept_dated = dated[:max(0, limit - len(curated))]
    return kept_dated + curated


@app.get("/feed.xml")
@app.get("/rss.xml")
def feed_xml():
    """RSS 2.0 feed of the latest public items."""
    base = _rss_text(_base_url())
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
        "  <channel>",
        "    <title>Satisar Archives</title>",
        f"    <link>{base}/</link>",
        "    <description>A living archive of Kashmiri memory: folktales, songs,"
        " interviews, sacred places and the traditional calendar.</description>",
        "    <language>en</language>",
        f'    <atom:link href="{base}/feed.xml" rel="self" type="application/rss+xml" />',
        f"    <lastBuildDate>{format_datetime(datetime.now(timezone.utc))}</lastBuildDate>",
    ]
    for item in _feed_items():
        parts.append("    <item>")
        parts.append(f"      <title>{_rss_text(item['title'])}</title>")
        parts.append(f"      <link>{_rss_text(item['link'])}</link>")
        parts.append(f'      <guid isPermaLink="true">{_rss_text(item["link"])}</guid>')
        if item["description"]:
            parts.append(f"      <description>{_rss_text(item['description'])}</description>")
        if item["category"]:
            parts.append(f"      <category>{_rss_text(item['category'])}</category>")
        if item["pub_date"]:
            parts.append(f"      <pubDate>{item['pub_date']}</pubDate>")
        parts.append("    </item>")
    parts += ["  </channel>", "</rss>", ""]
    response = Response("\n".join(parts), content_type="application/rss+xml; charset=utf-8")
    response.headers["Cache-Control"] = "public, max-age=1800"
    return response


@app.get("/llms.txt")
def llms_txt():
    """Plain Markdown map of the archive for AI search crawlers."""
    base = _base_url()
    lines = [
        "# Satisar Archives",
        "",
        "> A living archive of Kashmiri memory: folktales, songs, interviews,"
        " sacred places, a glossary and the traditional calendar, kept for the next generation.",
        "",
        "## Collections",
        "",
        f"- [Stories]({base}/stories): Kashmiri folktales, Rajatarangini chronicles,"
        " archive stories and family memories.",
        f"- [Songs]({base}/songs): traditional Kashmiri songs, bhajans and chants,"
        " with Romanized lyrics and English meanings.",
        f"- [Memories]({base}/memories): interviews with Kashmiri elders and"
        " approved memories shared by readers.",
        f"- [Festivals]({base}/festivals): named Kashmiri observances with their"
        " lunar dates and the years they fall in.",
        f"- [Calendar]({base}/calendar): the traditional Kashmiri calendar with"
        " lunar month, tithi and daily observances.",
        f"- [Places]({base}/places): shrines, springs, temples and neighbourhoods"
        " that hold Kashmiri memory.",
        f"- [Glossary]({base}/glossary): Kashmiri words with meanings,"
        " pronunciation and context.",
        f"- [About]({base}/about): who runs the archive and how its sources are"
        " reviewed.",
        "",
    ]
    lines += ["## Rajatarangini chronicles", ""]
    for story in RAJATARANGINI_STORIES:
        if _is_public_entry(story) and story.get("slug"):
            lines.append(
                f"- [{story.get('title') or story['slug']}]"
                f"({base}/stories/rajatarangini/{story['slug']})"
            )
    lines += ["", "## Places", ""]
    for place in TRINITY_PLACE_SEED:
        if place.get("id"):
            lines.append(
                f"- [{place.get('name') or place['id']}]"
                f"({base}/places/{place['id']})"
            )
    lines += ["", "## Songs", ""]
    for song in SONGS:
        if _is_public_entry(song) and song.get("slug"):
            lines.append(
                f"- [{song.get('title') or song['slug']}]({base}/songs/{song['slug']})"
            )
    lines += ["", "## Folktales", ""]
    for tale in FOLKTALES:
        if _is_public_entry(tale) and tale.get("slug"):
            lines.append(
                f"- [{tale.get('title') or tale['slug']}]({base}/folktales/{tale['slug']})"
            )
    lines += ["", "## Festivals", ""]
    for entry in sorted(_festival_index().values(), key=lambda item: item.get("title") or ""):
        if entry.get("slug"):
            lines.append(
                f"- [{entry.get('title') or entry['slug']}]"
                f"({base}/festivals/{entry['slug']})"
            )
    lines += [
        "",
        "## Feeds and maps",
        "",
        f"- [Sitemap]({base}/sitemap.xml): every public page in the archive.",
        f"- [RSS feed]({base}/feed.xml): the latest public stories, memories,"
        " folktales, songs, chronicles and observances; also served at /rss.xml.",
        "",
    ]
    response = Response("\n".join(lines), mimetype="text/plain")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/.well-known/security.txt")
def security_txt():
    """RFC 9116 security contact file, using the public archive address."""
    base = _base_url().rstrip("/")
    body = "\n".join([
        "Contact: mailto:satisararchives@gmail.com",
        f"Canonical: {base}/.well-known/security.txt",
        "Preferred-Languages: en",
        "Expires: 2027-12-31T23:59:59.000Z",
        "",
    ])
    response = Response(body, mimetype="text/plain")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


_OG_CACHE = {}
_OG_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
    "C:/Windows/Fonts/georgia.ttf",
    "C:/Windows/Fonts/times.ttf",
)


def _static_og_image_info(path):
    """Absolute URL and pixel size for a verified local static image."""
    if not isinstance(path, str) or not path.startswith("/static/"):
        return None
    relative = path[len("/static/"):].replace("/", os.sep)
    full_path = os.path.join(app.static_folder, relative)
    if not os.path.isfile(full_path):
        return None
    width, height = 1200, 630
    try:
        from PIL import Image
        with Image.open(full_path) as image:
            width, height = image.size
    except Exception:
        pass
    return f"{_base_url()}{path}", width, height


def _og_font(size):
    from PIL import ImageFont

    for path in _OG_FONTS:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default(size=size)


def _og_wrap(draw, text, font, max_width):
    words, lines, line = (text or "").split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            line = trial
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _og_card(kicker, title, footer):
    """A 1200x630 share card, drawn once and kept in memory."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (1200, 630), (15, 22, 18))
    draw = ImageDraw.Draw(image)
    draw.rectangle([(0, 0), (1200, 8)], fill=(76, 195, 143))

    kicker_font = _og_font(26)
    title_font = _og_font(64)
    footer_font = _og_font(26)

    draw.text((90, 96), kicker.upper(), font=kicker_font, fill=(76, 195, 143))

    y = 190
    for line in _og_wrap(draw, title, title_font, 1020)[:4]:
        draw.text((90, y), line, font=title_font, fill=(244, 240, 230))
        y += 86

    draw.line([(90, 512), (300, 512)], fill=(40, 54, 47), width=2)
    draw.text((90, 536), footer, font=footer_font, fill=(157, 174, 164))
    return image


@app.get("/og/<kind>/<slug>.png")
def og_card(kind, slug):
    """Per-entry share image, so a shared story never previews as the homepage."""
    cached = _OG_CACHE.get((kind, slug))
    if cached is None:
        title, kicker, found = slug.replace("-", " ").title(), "Satisar Archives", None
        try:
            if kind == "folktale":
                found = next((t for t in FOLKTALES if t.get("slug") == slug), None)
                if found:
                    title, kicker = found.get("title", title), "Folktale"
            elif kind == "story":
                found = next((s for s in _published_stories() if s["slug"] == slug), None)
                if found:
                    title, kicker = found.get("title", title), "From the archive"
            elif kind == "festival":
                found = _festival_index().get(slug)
                if found:
                    title, kicker = found["title"], "Observance"
            elif kind == "song":
                found = next((s for s in SONGS if s.get("slug") == slug and _is_public_entry(s)), None)
                if found:
                    title, kicker = found.get("title", title), "Song / Bhajan"
            elif kind == "archive":
                found = next((s for s in RECORDED_ARCHIVE_STORIES if s.get("id") == slug and _is_public_entry(s)), None)
                if found:
                    title, kicker = found.get("title", title), "Folktales"
            elif kind == "chronicle":
                found = next((s for s in RAJATARANGINI_STORIES if s.get("slug") == slug and _is_public_entry(s)), None)
                if found:
                    title, kicker = found.get("title", title), "Rajatarangini"
            elif kind == "interview":
                found = next((s for s in INTERVIEW_MEMORIES if s.get("slug") == slug and _is_public_entry(s)), None)
                if found:
                    title, kicker = found.get("title", title), "Interview"
        except Exception:
            app.logger.warning("og: lookup failed for %s/%s", kind, slug, exc_info=True)
        if not found:
            abort(404)
        try:
            buffer = _io.BytesIO()
            _og_card(kicker, title, _public_host()).save(buffer, "PNG")
            cached = buffer.getvalue()
        except Exception:
            app.logger.exception("og: could not draw a card for %s/%s", kind, slug)
            abort(404)
        _OG_CACHE[(kind, slug)] = cached
    response = Response(cached, mimetype="image/png")
    response.headers["Cache-Control"] = "public, max-age=604800, immutable"
    return response


# ------------------------------------------------------- 2. calendar feeds
def _ics_escape(value):
    return ((value or "")
            .replace("\\", "\\\\")
            .replace(";", "\\;")
            .replace(",", "\\,")
            .replace("\n", "\\n"))


def _ics_fold(line):
    """RFC 5545 wants lines folded at 75 octets."""
    out, chunk = [], line
    while len(chunk.encode("utf-8")) > 73:
        cut = 73
        while len(chunk[:cut].encode("utf-8")) > 73:
            cut -= 1
        out.append(chunk[:cut])
        chunk = " " + chunk[cut:]
    out.append(chunk)
    return "\r\n".join(out)


def _ics_calendar(events, name, description):
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Satisar Archives//Observances//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_ics_escape(name)}",
        f"X-WR-CALDESC:{_ics_escape(description)}",
    ]
    for event in events:
        uid = f"{event['date']}-{event['slug']}@satisar-archives"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{event['date'].replace('-', '')}",
            f"SUMMARY:{_ics_escape(event['summary'])}",
            f"DESCRIPTION:{_ics_escape(event['description'])}",
            f"URL:{_base_url()}/festivals/{event['slug']}",
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


@app.get("/calendar.ics")
def calendar_ics():
    """Subscribe to every named observance — this is the weekly-habit surface."""
    events = []
    for row in _public_observance_rows():
        events.append({
            "date": row["date"],
            "slug": row["slug"],
            "summary": row["festival"],
            "description": f"{row['lunar']} · {row['tithi']}" if row["lunar"] else row["tithi"],
        })
    body = _ics_calendar(
        events,
        "Satisar Archives — Kashmiri observances",
        "Named observances from the Satisar Archives Kashmiri calendar.",
    )
    response = Response(body, mimetype="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = 'inline; filename="satisar-archives.ics"'
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


@app.get("/calendar/<date_key>.ics")
def calendar_day_ics(date_key):
    day = _lunar_fields(dict(CALENDAR_2026.get(date_key) or {}, date=date_key))
    labels = [row for row in _observance_rows() if row["date"] == date_key]
    summary = labels[0]["festival"] if labels else (day.get("tithi") or date_key)
    description = " · ".join(
        part for part in (day.get("tithi"), day.get("lunarMonth"), day.get("paksha")) if part
    ) or "Kashmiri calendar"
    body = _ics_calendar(
        [{"date": date_key, "slug": _slugify(summary) or date_key,
          "summary": summary, "description": description}],
        f"Satisar Archives — {summary}",
        description,
    )
    response = Response(body, mimetype="text/calendar; charset=utf-8")
    response.headers["Content-Disposition"] = f'attachment; filename="{date_key}.ics"'
    return response


@app.get("/festivals/<slug>")
def festival_detail(slug):
    entry = _festival_index().get(slug)
    if not entry:
        abort(404)
    upcoming = _next_festival_date(entry["dates"])
    ordered_dates = sorted(entry["dates"], key=lambda d: d["date"])
    today_key = date.today().isoformat()
    future_dates = [d["date"] for d in ordered_dates if d["date"] >= today_key]
    event_start = future_dates[0] if future_dates else (
        ordered_dates[0]["date"] if ordered_dates else ""
    )
    today_year = date.today().year
    summary_years = {str(today_year), str(today_year + 1)}
    date_summary = sorted(
        (row for row in _public_observance_rows()
         if row["slug"] == slug and row["date"][:4] in summary_years),
        key=lambda row: row["date"],
    )
    summary_years_present = sorted({row["date"][:4] for row in date_summary})
    date_summary_label = (
        " & ".join(summary_years_present) + " Dates" if summary_years_present else ""
    )
    festival_base = _base_url().rstrip("/")
    festival_url = f"{festival_base}/festivals/{entry['slug']}"
    seo_copy = _festival_seo_copy(slug, entry)
    title_text = str(entry.get("title") or "").strip()
    tithi_text = str(entry.get("tithi") or "").strip()
    if title_text and tithi_text:
        fallback_description = (
            f"{title_text} is a Kashmiri Pandit observance kept on {tithi_text}. "
            "Dates follow the Srinagar panchang, with differences by family tradition; "
            "see the upcoming dates and add them to your calendar."
        )
    else:
        fallback_description = (
            "A Kashmiri heritage festival or observance recorded in the "
            "Satisar Archives calendar."
        )
    seo_description = str(seo_copy.get("description") or "").strip()
    festival_description = seo_description or fallback_description
    event_end = _festival_event_end_date(entry, ordered_dates, event_start)
    festival_jsonld = _article_jsonld(
        schema_type="CreativeWork",
        headline=entry.get("title") or "",
        description=festival_description,
        url=festival_url,
        author=entry.get("contributor") or entry.get("author"),
        image=f"{festival_base}/og/festival/{entry['slug']}.png",
        published=entry.get("published_at") or entry.get("date"),
        modified=entry.get("updated_at"),
        extra={
            "name": entry.get("title") or "",
            "about": {
                "@type": "Event",
                "name": entry.get("title") or "",
                "description": festival_description,
                "startDate": event_start,
                "endDate": event_end,
                "eventStatus": "https://schema.org/EventScheduled",
                "isAccessibleForFree": True,
                "url": festival_url,
                "offers": {
                    "@type": "Offer",
                    "price": 0,
                    "priceCurrency": "INR",
                    "availability": "https://schema.org/InStock",
                    "url": festival_url,
                },
                "eventSchedule": [
                    {"@type": "Schedule", "startDate": item["date"]}
                    for item in ordered_dates
                ],
                "location": {
                    "@type": "Place",
                    "name": "Kashmir",
                    "address": {
                        "@type": "PostalAddress",
                        "addressRegion": "Jammu and Kashmir",
                        "addressCountry": "IN",
                    },
                },
                "organizer": _jsonld_publisher(festival_base),
            },
        },
    )
    structured_data = [
        festival_jsonld,
        _breadcrumb_jsonld(
            ("Home", "/"),
            ("Calendar", "/calendar"),
            (entry.get("title") or "Observance", f"/festivals/{entry['slug']}"),
        ),
    ]
    faq_jsonld = _festival_faq_jsonld(entry, seo_copy)
    if faq_jsonld:
        structured_data.append(faq_jsonld)
    return render_template(
        "festival.html",
        active_path="/calendar",
        festival=entry,
        seo_title=seo_copy.get("title"),
        seo_description=seo_copy.get("description"),
        seo_intro=seo_copy.get("intro"),
        upcoming=upcoming,
        dates=ordered_dates,
        date_summary=date_summary,
        date_summary_label=date_summary_label,
        event_start=event_start,
        related_links=FESTIVAL_RELATED_LINKS.get(slug, []),
        structured_data=structured_data,
    )


@app.get("/festivals")
def festivals_index():
    entries = sorted(_festival_index().values(), key=lambda e: e["title"])
    for entry in entries:
        entry["next"] = _next_festival_date(entry["dates"])
    return render_template(
        "festivals.html",
        active_path="/calendar",
        festivals=entries,
        structured_data=[_collection_jsonld(
            "Observances — Satisar Archives",
            "Named Kashmiri observances with their lunar dates, tithi and the years"
            " they fall in.",
            "/festivals",
            [(entry.get("title") or entry["slug"], f"/festivals/{entry['slug']}")
             for entry in entries],
        )],
    )


# ------------------------------------------------------------ 5. health alarm
_DB_HEALTH = {"checked_at": 0.0, "ok": True, "detail": "not checked yet", "alerted_at": 0.0}
_DB_HEALTH_TTL = float(os.environ.get("DB_HEALTH_TTL_SECONDS") or 30)
_ALERT_EMAIL = (os.environ.get("ALERT_EMAIL") or "").strip() or "satisararchives@gmail.com"


def _pg_drop_idle_connections():
    """Close this thread's idle sockets before a fresh health attempt."""
    bucket = _pg_idle_bucket()
    while bucket:
        item = bucket.pop()
        raw = item[0] if isinstance(item, tuple) else item
        try:
            raw.close()
        except Exception:
            pass


def _postgres_health():
    """Prove Postgres is reachable and still resolves the appdata schema.

    A Session pooler keeps the session search_path. A transaction pooler can
    hand the next transaction a different server connection, so `select 1` is
    not enough: the probe also reads `show search_path` and queries a real
    table. One failed pooled socket is retried on a fresh connection.
    """
    if not _postgres_allowed():
        return False, "postgres: reconnect backoff"
    last = None
    for attempt in (1, 2):
        try:
            conn = _postgres_connect()
            try:
                row = conn.execute("show search_path").fetchone()
                path = row.get("search_path") if isinstance(row, dict) else str(row)
                conn.execute("select count(*) as n from published_stories").fetchone()
                return True, f"postgres: ok (search_path={path})"
            finally:
                conn.close()
        except Exception as exc:
            last = exc
            if attempt == 1:
                _pg_drop_idle_connections()
    first_line = str(last).splitlines()[0] if str(last) else "no detail"
    return False, f"postgres: {type(last).__name__}: {first_line[:240]}"


def _supabase_health_ping():
    """Minimal one-row read against Supabase; keeps Render and Supabase awake.

    In SQLite mode it checks the local stores instead. Always probes even when
    the reconnect backoff is active, so a failed request cannot lock /health
    into a permanently degraded answer.
    """
    global _POSTGRES_BACKOFF_UNTIL
    if not DATABASE_URL:
        for opener in (_connect_community, _connect_contributions):
            conn = None
            try:
                conn = opener()
                conn.execute("select 1").fetchone()
            except Exception as exc:
                app.logger.error(
                    "Health database check failed: %s: %s",
                    exc.__class__.__name__, exc, exc_info=True,
                )
                return False
            finally:
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        return True
    _POSTGRES_BACKOFF_UNTIL = 0.0
    last_exc = None
    for attempt in (1, 2):
        conn = None
        try:
            conn = _postgres_connect()
            conn.execute("select 1 from published_stories limit 1").fetchone()
            return True
        except Exception as exc:
            last_exc = exc
            first_line = str(exc).splitlines()[0] if str(exc) else "no detail"
            app.logger.error(
                "Supabase health ping attempt %d/2 failed (%s: %s)",
                attempt, exc.__class__.__name__, first_line,
            )
            _pg_drop_idle_connections()
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    app.logger.error(
        "Supabase health ping failed after retry: %s: %s",
        last_exc.__class__.__name__ if last_exc is not None else "Error",
        last_exc,
        exc_info=(type(last_exc), last_exc, last_exc.__traceback__)
        if last_exc is not None else None,
    )
    if last_exc is not None:
        _postgres_failed(last_exc)
    return False


def _db_health(force=False):
    """Is the database answering? Cached, and loud when the answer changes.

    The failure this guards against is not a crash — it is the site staying up
    on an empty local database after a bad password, quietly serving nothing.
    """
    now = time.time()
    if not force and now - _DB_HEALTH["checked_at"] < _DB_HEALTH_TTL:
        return _DB_HEALTH

    if DATABASE_URL:
        ok, detail = _postgres_health()
        if not ok:
            app.logger.error("Database health check failed: %s", detail)
    else:
        ok, detail = True, "sqlite: ok"
        for label, opener in (
            ("community", _connect_community),
            ("contributions", _connect_contributions),
        ):
            try:
                conn = opener()
                try:
                    conn.execute("select 1").fetchone()
                finally:
                    conn.close()
            except Exception as exc:
                ok, detail = False, f"{label}: {type(exc).__name__}"
                app.logger.error("Database health check failed for %s: %s", label, exc)
                break

    was_ok = _DB_HEALTH["ok"]
    if ok and not was_ok:
        app.logger.warning("Database is answering again")
        try:
            _send_email(
                _ALERT_EMAIL,
                "Satisar Archives is back online",
                "The database is answering again, so the archive is serving real data.",
                kind="alert",
            )
        except Exception:
            app.logger.exception("Could not send the recovery alert")
    if not ok and (was_ok or now - _DB_HEALTH["alerted_at"] > 6 * 3600):
        try:
            _send_email(
                _ALERT_EMAIL,
                "Satisar Archives: the database is not answering",
                "A health check against the archive database failed.\n\n"
                f"Detail: {detail}\n\n"
                "Until this is fixed the site may be serving an empty archive. "
                "Check DATABASE_URL and the database host.",
                kind="alert",
            )
        except Exception:
            app.logger.exception("Could not send the database alert")
        _DB_HEALTH["alerted_at"] = now

    _DB_HEALTH.update(checked_at=now, ok=ok, detail=detail)
    return _DB_HEALTH


@app.context_processor
def _inject_db_health():
    try:
        health = _db_health()
        return {"db_degraded": not health["ok"], "db_degraded_detail": health["detail"]}
    except Exception:
        return {"db_degraded": False, "db_degraded_detail": ""}


# -------------------------------------------------------- 4. weekly prompts
def _prompt_of_the_week(today=None):
    today = today or date.today()
    return today.isocalendar()[1] % len(PROMPTS)


def _prompt_subscribers():
    """Everyone who asked for the newsletter — the prompt's natural audience."""
    conn = _connect_community()
    try:
        return [
            row["email"]
            for row in conn.execute("select email from subscribers order by created_at desc limit 500")
        ]
    finally:
        conn.close()


def _send_prompt_emails(index=None, dry_run=False):
    index = _prompt_of_the_week() if index is None else index
    prompt = PROMPTS[index % len(PROMPTS)]
    link = f"{_base_url()}/contribute?prompt={index % len(PROMPTS)}"
    subject = "This week's question for the archive"
    body = (
        f"{prompt}\n\n"
        "If something came to mind, you can add it here — it takes a few minutes, "
        "and nothing is published until you approve the words:\n\n"
        f"{link}\n\n"
        "You are reading this because you asked to hear from Satisar Archives.\n"
        "Write to satisararchives@gmail.com to stop these notes.\n"
    )
    recipients = _prompt_subscribers()
    if dry_run:
        return index, prompt, recipients, 0
    sent = 0
    for email in recipients:
        try:
            _send_email(email, subject, body, kind="prompt")
            sent += 1
        except Exception:
            app.logger.exception("Prompt email failed for %s", _mask_email(email))
    app.logger.info("Weekly prompt %s sent to %s of %s subscribers", index, sent, len(recipients))
    return index, prompt, recipients, sent


@app.post("/review/prompt/send")
def review_prompt_send():
    """Keeper's button: send this week's prompt now."""
    index, prompt, recipients, sent = _send_prompt_emails()
    return render_template(
        "prompt_sent.html",
        active_path="/review",
        index=index,
        prompt=prompt,
        recipients=len(recipients),
        sent=sent,
    )

# --------------------------------------------------- 10. installable offline shell
@app.get("/sw.js")
def service_worker():
    """Served from the site root so its scope covers every page."""
    from flask import send_from_directory

    response = send_from_directory(app.static_folder, "sw.js", mimetype="application/javascript")
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/offline.html")
def offline_page():
    """The service worker's fallback when a page cannot be reached."""
    from flask import send_from_directory

    response = send_from_directory(app.static_folder, "offline.html", mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    return response

# ===========================================================================
# Wave 3: provenance, exporting the archive, and one honest metric
# ===========================================================================

# ------------------------------------------------------------- 3. provenance
def _provenance_for(story):
    """What a reader is entitled to know about how this entry was made.

    Read from the published row alone. A community story is only ever published
    by the keeper approving it with publication permission on record, so asking
    the contributions database again would re-derive a fact that publishing
    already depended on. The contributor's own words and the keeper's notes are
    never touched either way.
    """
    author = (story.get("author_name") or "").strip()
    return {
        "credit": author or ANONYMOUS_CREDIT,
        "credited": bool(author),
        "kind": story.get("category") or "Archive entry",
        "published": (story.get("published_at") or "")[:10],
        "place": story.get("location"),
        "period": story.get("time_period"),
    }


# --------------------------------------------------- 11. download the archive
_ARCHIVE_ZIP = {"built_at": 0.0, "payload": b""}


def _markdown_for_story(story):
    lines = [
        f"# {story.get('title') or 'Untitled'}",
        "",
        f"- Credit: {story.get('author_name') or ANONYMOUS_CREDIT}",
        f"- Category: {story.get('category') or '—'}",
    ]
    if story.get("location"):
        lines.append(f"- Place: {story['location']}")
    if story.get("time_period"):
        lines.append(f"- Period: {story['time_period']}")
    if story.get("published_at"):
        lines.append(f"- Published: {story['published_at'][:10]}")
    lines += ["", "---", "", (story.get("body") or "").strip(), ""]
    return "\n".join(lines)


def _build_archive_zip():
    import zipfile

    buffer = _io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        readme = [
            "# Satisar Archives — exported copy",
            "",
            "This archive holds folktales from the public collection, and community memories",
            "that were published after their",
            "contributor gave publication permission.",
            "",
            "What is NOT in this file: interview transcripts, raw recordings, internal notes",
            "and anything a contributor asked to keep private. None of those are public.",
            "",
            "Credit is preserved exactly as published: a name only where the contributor",
            "asked to be credited, otherwise \"from the archive desk\".",
            "",
            f"Exported: {date.today().isoformat()}",
            f"Source: {_base_url()}",
            "",
        ]
        bundle.writestr("README.md", "\n".join(readme))
        for tale in FOLKTALES:
            if tale.get("slug"):
                body = [
                    f"# {tale.get('title', 'Untitled')}",
                    "",
                    f"- Type: {tale.get('kind') or 'Folktale'}",
                    f"- Category: {tale.get('category') or '—'}",
                    f"- Source: {tale.get('sourceLabel') or '—'}",
                    "",
                    "---",
                    "",
                    (tale.get("storyText") or "").strip(),
                    "",
                ]
                bundle.writestr(f"folktales/{tale['slug']}.md", "\n".join(body))
        try:
            stories = _published_stories()
        except Exception:
            stories = []
            app.logger.warning("export: published stories unavailable", exc_info=True)
        for story in stories:
            bundle.writestr(f"stories/{story['slug']}.md", _markdown_for_story(story))
        observations = [
            "# Observances",
            "",
        ]
        for entry in sorted(_festival_index().values(), key=lambda e: e["title"]):
            dates = ", ".join(d["date"] for d in entry["dates"])
            observations.append(f"## {entry['title']}\n\n{entry['tithi']}\n\nDates: {dates}\n")
        bundle.writestr("observances.md", "\n".join(observations))
    return buffer.getvalue()


@app.get("/download/archive.zip")
def download_archive():
    """The whole public archive as Markdown — so nobody's memory is held hostage."""
    now = time.time()
    if now - _ARCHIVE_ZIP["built_at"] > 3600 or not _ARCHIVE_ZIP["payload"]:
        _ARCHIVE_ZIP["payload"] = _build_archive_zip()
        _ARCHIVE_ZIP["built_at"] = now
    response = Response(_ARCHIVE_ZIP["payload"], mimetype="application/zip")
    response.headers["Content-Disposition"] = 'attachment; filename="satisar-archives.zip"'
    response.headers["Cache-Control"] = "public, max-age=3600"
    return response


# -------------------------------------------------------- 12. one honest metric
# One number, counted cheaply. A free-tier database on a single connection
# cannot take a write per page view, so opens are tallied in memory and written
# at most once a minute. A restart can lose the last handful of opens — the
# right trade for a number that only has to answer "is anyone using this".
_CALENDAR_OPENS = {"day": "", "count": 0, "flushed": 0.0}


def _note_calendar_open():
    today = date.today().isoformat()
    if _CALENDAR_OPENS["day"] != today:
        _CALENDAR_OPENS["day"], _CALENDAR_OPENS["count"] = today, 0
    _CALENDAR_OPENS["count"] += 1
    if _CALENDAR_OPENS["count"] >= 25 or time.time() - _CALENDAR_OPENS["flushed"] >= 60:
        _flush_calendar_opens()


def _flush_calendar_opens():
    day, count = _CALENDAR_OPENS["day"], _CALENDAR_OPENS["count"]
    if not count:
        return
    _CALENDAR_OPENS["count"] = 0
    _CALENDAR_OPENS["flushed"] = time.time()
    try:
        conn = _connect_community()
        try:
            conn.execute(
                "insert into metrics_daily (day, event, count) values (?, 'calendar', ?) "
                "on conflict(day, event) do update set count = count + excluded.count",
                (day, count),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        _CALENDAR_OPENS["count"] += count  # keep them for the next attempt
        app.logger.warning("calendar opens not recorded (%s from %s)", count, day, exc_info=True)


def _calendar_opens_week(days=7):
    conn = _connect_community()
    try:
        row = conn.execute(
            "select coalesce(sum(count), 0) as n from metrics_daily "
            "where event = 'calendar' and day >= ?",
            ((date.today() - timedelta(days=days)).isoformat(),),
        ).fetchone()
    finally:
        conn.close()
    return int(row["n"]) if row else 0


# ===========================================================================
# The guided tour: one page at a time, for a first-time visitor
# ===========================================================================

TOUR_STEPS = [
    {
        "path": "/",
        "label": "Home",
        "title": "Start on the front page",
        "what": "Everything here changes daily: today's lunar note, one featured folktale, "
                "the latest community memories, and a prompt to get you thinking.",
        "do": [
            "Scroll once, slowly — the front page is written to be read, not skimmed.",
            "Notice today's Kashmiri date at the top; it comes from the same calendar you will see in a minute.",
            "The community table shows how many people keep a page here. It is a small number on purpose.",
        ],
        "hint": "This page is the archive's front door — today's date, a story, and a question.",
    },
    {
        "path": "/calendar",
        "label": "Calendar",
        "title": "Five years of the Kashmiri panchang",
        "what": "A computed Kashmiri Hindu panchang — tithi, paksha and the moon for every day, "
                "with Srinagar as the reference place — covering 2026 through 2030, Navreh included.",
        "do": [
            "Tap today, or any day that carries a dot, and read the panel underneath.",
            "Turn the year dial: the same panchang answers for every year through 2030.",
            "Find Navreh on Chaitra Shukla Pratipada — the new year, never on any other lunar day.",
            "Press Subscribe if you would like these days in your own phone calendar.",
        ],
        "hint": "Tap a day — the panel underneath carries its tithi, its paksha and any observance.",
    },
    {
        "path": "/stories",
        "label": "Stories & interviews",
        "title": "The archive proper",
        "what": "Recorded stories, interview memories and retellings from the Rajatarangini, kept in separate "
                "shelves so you always know what you are reading. Every one carries the same reading tools.",
        "do": [
            "Browse the shelves: folktales, interview memories, Rajatarangini.",
            "Open any story and look at the row beside A− / A / A+: Listen reads the title and the prose aloud.",
            "Appreciate it, save it to your reading shelf, and share it — all three work without an account for reading.",
            "Add a reflection at the bottom: 'did your family tell this differently?'",
        ],
        "hint": "Listen, appreciate, save and reflect — the same controls on every shelf.",
    },
    {
        "path": "/songs",
        "label": "Songs & Chants",
        "title": "Words that are sung, not only said",
        "what": "Seven traditional songs, rhymes, wedding verses and devotional chants, each with Romanized "
                "verses, a line-by-line English meaning, notes on the words, and the occasion when it is sung.",
        "do": [
            "Open any song and read the verses beside their meaning, or switch to Verse only to chant along.",
            "Use Copy verses to keep the lyrics, and A+ if the print is small.",
            "Read the notes under the verses for the words that need explaining.",
            "Move to the next song from the bar at the bottom.",
        ],
        "hint": "Side by side for reading, Verse only for chanting.",
    },
    {
        "path": "/places",
        "label": "Places",
        "title": "Fifteen places that hold memory",
        "what": "Temples, springs and ruins connected to Kashmiri life, each with the story that makes it "
                "more than a pin on a map.",
        "do": [
            "Filter by type if you are looking for something specific.",
            "Open one place and read why it is remembered, not just where it is.",
            "Notice the stories linked to a place — a shrine and its telling are kept together.",
        ],
        "hint": "Each place is here because of a memory attached to it, not a landmark list.",
    },
    {
        "path": "/community",
        "label": "Community",
        "title": "Where members speak",
        "what": "Short memories posted by members, with comments and reactions. Small, and each post is a "
                "person who chose to be here.",
        "do": [
            "Read a post, then react or leave a comment of your own.",
            "Reply to a comment and the bell tells that person you answered them.",
            "Open a member's name to see their public page.",
        ],
        "hint": "Short memories from members — each one a person who chose to be here.",
    },
    {
        "path": "/people",
        "label": "People",
        "title": "Find a family, follow a thread",
        "what": "Public members you can search by name, gotra, bhairav, Kuldevi / Kuldevta, "
                "Isht Devi / Devta or ancestral place — and only the fields each member chose to share.",
        "do": [
            "Type a gotra or a kuldevi and narrow the search field beside it.",
            "A field someone has hidden is never matched and never shown — the search cannot confirm it.",
            "Open a profile and follow someone; the bell will tell you when they post.",
        ],
        "hint": "Hidden heritage fields are invisible to search, not just to the card.",
    },
    {
        "path": "/impact",
        "label": "Impact",
        "title": "What the archive has gathered",
        "what": "Honest totals — stories kept, memories received, members who joined — drawn from the "
                "database itself and containing nothing private.",
        "do": [
            "Read the counts against the growth curve: this is a small archive, and it says so.",
            "Compare the shelves to see which kind of memory people send most.",
        ],
        "hint": "Every number here is counted, never estimated.",
    },
    {
        "path": "/contribute",
        "label": "Contribute",
        "title": "How a memory gets in",
        "what": "The most important page in the archive. A memory arrives privately, is reviewed by the keeper, "
                "and is published only with recorded permission — never automatically.",
        "do": [
            "Read the checklist before the form; it is the rulebook in plain language.",
            "Start writing: the form keeps your draft as you type, so a lost connection is not a lost memory.",
            "Notice the consent questions. Nothing is published without them, and no account is needed to send one.",
        ],
        "hint": "Your draft is kept while you write — nothing is published without permission.",
    },
    {
        "path": "/profile",
        "label": "Your profile",
        "title": "Your own corner",
        "what": "A profile is optional. Heritage fields — gotra, bhairav, Kuldevi / Kuldevta, Isht Devi / Devta "
                "— sit beside your name, and every one of them is yours to show or hide.",
        "do": [
            "Sign in with a code sent to your email; no password needed.",
            "Fill in as much or as little heritage as you like, then add social links under the folded section.",
            "Flip any switch in 'Privacy, field by field' and it saves itself — watch for the quiet 'Saved'.",
            "Your saved stories and your personal dates live on the other tabs.",
        ],
        "hint": "Every privacy switch here is a decision you make, not the archive — and it saves as you flip it.",
    },
]


def _tour_payload(index):
    """Step data plus the links the bar needs, or None when the index is off."""
    try:
        number = int(index)
    except (TypeError, ValueError):
        return None
    if not 1 <= number <= len(TOUR_STEPS):
        return None
    step = dict(TOUR_STEPS[number - 1])
    step["number"] = number
    step["total"] = len(TOUR_STEPS)
    step["next"] = f"{TOUR_STEPS[number]['path']}?tour={number + 1}" if number < len(TOUR_STEPS) else None
    step["prev"] = f"{TOUR_STEPS[number - 2]['path']}?tour={number - 1}" if number > 1 else "/tour"
    return step


@app.context_processor
def _inject_tour():
    """The tour bar is absent unless the visitor asked for it (?tour=N)."""
    step = _tour_payload(request.args.get("tour"))
    return {"tour_step": step}


@app.get("/tour")
def tour_page():
    done = request.args.get("done") == "1"
    return render_template(
        "tour.html",
        active_path="/tour",
        steps=TOUR_STEPS,
        total=len(TOUR_STEPS),
        done=done,
        structured_data=[
            _webpage_jsonld(
                "Explore the Website — Satisar Archives",
                "A page-by-page tour of Satisar Archives: the Kashmiri panchang, "
                "folktales, interviews, places, the community and how to add a memory to the collection.",
                "/tour",
            ),
            _breadcrumb_jsonld(("Home", "/"), ("Tour", "/tour")),
        ],
    )


# ===========================================================================
# The glossary: words already carried by the archive's own stories
# ===========================================================================
_GLOSSARY = load_json("glossary.json") or {}


def _glossary_groups():
    """Grouped, alphabetical, and only entries that actually say something."""
    entries = [
        entry
        for entry in _GLOSSARY.get("entries", [])
        if (entry.get("term") or "").strip() and (entry.get("meaning") or "").strip()
    ]
    by_group = {}
    for entry in entries:
        by_group.setdefault(entry.get("group"), []).append(entry)
    groups = []
    for group in _GLOSSARY.get("groups", []):
        items = sorted(by_group.get(group.get("id")), key=lambda item: item["term"].lower())
        if items:
            groups.append(dict(group, entries=items))
    return groups, len(entries)


def _glossary_anchor(term):
    """The same fragment glossary.html prints: w-<term-with-dashes>."""
    return "w-" + (term or "").strip().lower().replace(" ", "-")


@app.get("/glossary")
def glossary_page():
    groups, total = _glossary_groups()
    base = _base_url().rstrip("/")
    terms = []
    for entry in _GLOSSARY.get("entries", []):
        term = str(entry.get("term") or "").strip()
        meaning = str(entry.get("meaning") or "").strip()
        if not term or not meaning:
            continue
        terms.append({
            "@type": "DefinedTerm",
            "name": term,
            "description": meaning,
            "url": f"{base}/glossary#w-{term.lower().replace(' ', '-')}",
        })
    glossary_jsonld = {
        "@context": "https://schema.org",
        "@type": "DefinedTermSet",
        "@id": f"{base}/glossary#glossary",
        "name": "Kashmiri Glossary",
        "url": f"{base}/glossary",
        "isPartOf": {"@id": f"{base}/#website"},
        "hasDefinedTerm": terms,
    }
    return render_template(
        "glossary.html",
        active_path="/glossary",
        groups=groups,
        total=total,
        note=_GLOSSARY.get("note"),
        structured_data=[glossary_jsonld],
    )


@app.get("/api/glossary")
def glossary_api():
    """Term, short definition and anchor for inline marks in story prose."""
    entries = []
    seen = set()
    for entry in _GLOSSARY.get("entries", []):
        term = (entry.get("term") or "").strip()
        meaning = (entry.get("meaning") or "").strip()
        if not term or not meaning or term.lower() in seen:
            continue
        seen.add(term.lower())
        entries.append({
            "term": term,
            "meaning": meaning,
            "anchor": _glossary_anchor(term),
        })
    return jsonify({"entries": entries})


# ===========================================================================
# Family rooms: a private table for one family, with the archive at its edge
# ===========================================================================
# A room is deliberately small. It holds members, the stories they write down,
# and an invite code. Nothing in a room is public; a member may send one story
# to the archive desk, where the same review and consent rules apply as any
# other submission.

ROOM_NAME_MAX = 60
ROOM_DESCRIPTION_MAX = 300
ROOM_STORY_MAX = 12000
ROOM_INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
ROOM_CREATE_RATE_LIMIT = _int_env("ROOM_CREATE_RATE_LIMIT", 10)
ROOM_JOIN_RATE_LIMIT = _int_env("ROOM_JOIN_RATE_LIMIT", 10)
ROOM_RATE_WINDOW_MIN = _int_env("ROOM_RATE_WINDOW_MIN", 15)


def _room_invite_code():
    return "".join(secrets.choice(ROOM_INVITE_ALPHABET) for _ in range(6))


def _room_error(message, status=302):
    response = redirect("/rooms?error=" + urllib.parse.quote(message))
    if status != 302:
        response.status_code = status
    return response


def _my_rooms(conn, visitor_id):
    return [
        dict(row) for row in conn.execute(
            """select r.*, m.role,
                      (select count(*) from family_room_members x where x.room_id = r.id) members,
                      (select count(*) from family_room_stories s where s.room_id = r.id) stories
               from family_rooms r join family_room_members m on m.room_id = r.id
               where m.visitor_id = ? order by r.created_at desc""",
            (visitor_id,),
        ).fetchall()
    ]


def _room_membership(conn, room_id, visitor_id):
    return conn.execute(
        "select r.*, m.role from family_rooms r"
        " join family_room_members m on m.room_id = r.id"
        " where r.id = ? and m.visitor_id = ?",
        (room_id, visitor_id),
    ).fetchone()


@app.get("/rooms")
def rooms():
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        my_rooms = _my_rooms(conn, profile["visitor_id"]) if profile else []
    finally:
        conn.close()
    return render_template(
        "rooms.html",
        active_path="/rooms",
        profile=profile,
        rooms=my_rooms,
        error=(request.args.get("error") or "")[:200],
    )


@app.post("/rooms")
def room_create():
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return _room_error("Create a profile before opening a family room.")
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        if _rate_limited(
            f"room-create:{profile['visitor_id']}",
            ROOM_CREATE_RATE_LIMIT, ROOM_RATE_WINDOW_MIN * 60,
        ):
            return _room_error(
                "Too many new rooms in a short time. Please wait a few minutes and try again.",
                429,
            )
        name = " ".join((request.form.get("name") or "").split())[:ROOM_NAME_MAX]
        if len(name) < 2:
            return _room_error("Give the room a name your family will recognise.")
        description = " ".join(
            (request.form.get("description") or "").split()
        )[:ROOM_DESCRIPTION_MAX]
        code = _room_invite_code()
        while conn.execute(
            "select 1 from family_rooms where invite_code = ?", (code,)
        ).fetchone():
            code = _room_invite_code()
        room_id = uuid.uuid4().hex
        conn.execute(
            "insert into family_rooms (id, name, description, invite_code, owner_key)"
            " values (?,?,?,?,?)",
            (room_id, name, description or None, code, profile["visitor_id"]),
        )
        conn.execute(
            "insert into family_room_members (room_id, visitor_id, role) values (?,?, 'owner')",
            (room_id, profile["visitor_id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return redirect(f"/rooms/{room_id}")


@app.post("/rooms/join")
def room_join():
    code = (request.form.get("code") or "").strip().upper().replace(" ", "")
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        if profile is None:
            return _room_error("Create a profile before joining a family room.")
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        if _rate_limited(
            f"room-join:{profile['visitor_id']}",
            ROOM_JOIN_RATE_LIMIT, ROOM_RATE_WINDOW_MIN * 60,
        ):
            return _room_error(
                "Too many invite attempts in a short time. Please wait a few minutes and try again.",
                429,
            )
        room = conn.execute(
            "select * from family_rooms where invite_code = ?", (code,)
        ).fetchone()
        if room is None:
            return _room_error("That invite code does not match a room.")
        conn.execute(
            "insert or ignore into family_room_members (room_id, visitor_id) values (?,?)",
            (room["id"], profile["visitor_id"]),
        )
        conn.commit()
        room_id = room["id"]
    finally:
        conn.close()
    return redirect(f"/rooms/{room_id}")


@app.get("/rooms/<room_id>")
def room_detail(room_id):
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        membership = _room_membership(conn, room_id, profile["visitor_id"]) if profile else None
        if membership is None:
            abort(404)
        stories = [
            dict(row) for row in conn.execute(
                "select * from family_room_stories where room_id = ?"
                " order by created_at desc",
                (room_id,),
            ).fetchall()
        ]
        members = [
            dict(row) for row in conn.execute(
                """select p.handle, p.display_name, p.avatar_color, p.avatar_path, m.role
                   from family_room_members m join profiles p on p.visitor_id = m.visitor_id
                   where m.room_id = ? order by m.joined_at""",
                (room_id,),
            ).fetchall()
        ]
    finally:
        conn.close()
    return render_template(
        "room.html",
        active_path="/rooms",
        profile=profile,
        room=dict(membership),
        stories=stories,
        members=members,
        error=(request.args.get("error") or "")[:200],
    )


@app.post("/rooms/<room_id>/stories")
def room_story_add(room_id):
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        membership = _room_membership(conn, room_id, profile["visitor_id"]) if profile else None
        if membership is None:
            abort(404)
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        title = " ".join((request.form.get("title") or "").split())[:120]
        body = (request.form.get("body") or "").strip()
        if len(title) < 2:
            return redirect(f"/rooms/{room_id}?error=" + urllib.parse.quote(
                "Give this memory a title."
            ))
        if len(body) < 20:
            return redirect(f"/rooms/{room_id}?error=" + urllib.parse.quote(
                "Write a little more — at least a sentence or two."
            ))
        conn.execute(
            """insert into family_room_stories
               (id, room_id, added_by, title, body, attribution, publication_permission)
               values (?,?,?,?,?,?,?)""",
            (
                uuid.uuid4().hex, room_id, profile["visitor_id"], title,
                body[:ROOM_STORY_MAX],
                " ".join((request.form.get("attribution") or "").split())[:120] or None,
                1 if request.form.get("publication_permission") else 0,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return redirect(f"/rooms/{room_id}")


@app.post("/rooms/<room_id>/stories/<story_id>/publish")
def room_story_publish(room_id, story_id):
    """Send one room story to the archive desk — never straight to /stories."""
    conn = _connect_community()
    try:
        profile = _get_profile(conn, _visitor_id())
        membership = _room_membership(conn, room_id, profile["visitor_id"]) if profile else None
        if membership is None:
            abort(404)
        blocked = _moderation_block_response(profile)
        if blocked is not None:
            return blocked
        story = conn.execute(
            "select * from family_room_stories where id = ? and room_id = ?",
            (story_id, room_id),
        ).fetchone()
        if story is None:
            abort(404)
        if not story["publication_permission"]:
            return redirect(f"/rooms/{room_id}?error=" + urllib.parse.quote(
                "The family marked this memory private. Add it again with permission to publish."
            ))
        if story["status"] != "private":
            return redirect(f"/rooms/{room_id}")
        contribution_id = uuid.uuid4().hex
        room_name = membership["name"]
        contributor = story["attribution"] or profile["display_name"]
        contributions = _connect_contributions()
        try:
            contributions.execute(
                """insert into story_contributions
                   (id, contributor_name, email, story_title, category, story_text,
                    submission_consent, publication_consent, publication_permission,
                    raw_source_ref)
                   values (?,?,?,?,?,?,?,?,?,?)""",
                (
                    contribution_id, contributor, profile["email"], story["title"],
                    "Family & home", story["body"], 1, 1, 1,
                    f"Family room: {room_name}",
                ),
            )
            contributions.commit()
        finally:
            contributions.close()
        conn.execute(
            "update family_room_stories set status = 'submitted', contribution_id = ?"
            " where id = ?",
            (contribution_id, story_id),
        )
        conn.commit()
    finally:
        conn.close()
    return redirect(f"/rooms/{room_id}")


# ===========================================================================
# Photographs: object storage, never database rows
# ===========================================================================
# The database keeps one short path; the bytes live in a public Supabase
# Storage bucket. Uploads are re-encoded with Pillow before they leave the
# server, which also strips EXIF — a phone photograph otherwise carries the
# coordinates of the house it was taken in.

IMAGE_BUCKET = (os.environ.get("SUPABASE_BUCKET") or "archive-images").strip()
IMAGE_MAX_BYTES = 2 * 1024 * 1024
CONTRIBUTION_PHOTO_MAX_BYTES = 4 * 1024 * 1024
IMAGE_MAX_EDGE = 1600
IMAGE_UPLOAD_LIMIT = _int_env("IMAGE_UPLOAD_LIMIT", 12)
IMAGE_PATH_RE = re.compile(r"^stories/[a-f0-9]{32}\.webp$")
CONTRIBUTION_PHOTO_PATH_RE = re.compile(r"^contributions/[a-f0-9]{32}\.webp$")
# Every object this app may own: story photographs, contribution photographs
# and profile pictures. Anything else in the bucket is not ours to delete.
MEDIA_PATH_RE = re.compile(r"^(?:profiles|stories|contributions)/[a-f0-9]{32}\.webp$")
# One optional profile photo per member, in the same public bucket but its own
# folder — never mixed with the story photographs.
PROFILE_AVATAR_RE = re.compile(r"^profiles/[a-f0-9]{32}\.webp$")
PROFILE_AVATAR_EDGE = 512
MAX_CONTRIBUTION_IMAGES = 5


def _supabase_server_key():
    return (os.environ.get("SUPABASE_SERVICE_ROLE_KEY") or "").strip()


def _images_enabled():
    return bool((os.environ.get("SUPABASE_URL") or "").strip() and _supabase_server_key())


@app.template_global()
def image_url(path):
    """Public URL for a stored photograph, or '' when none is attached.

    The bucket is public, so building the URL needs only SUPABASE_URL. Uploads
    and deletes still require the server key; reading must not depend on it, or
    a valid stored path renders empty when only the public key is configured.
    """
    if not path:
        return ""
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    if not base:
        return ""
    return f"{base}/storage/v1/object/public/{IMAGE_BUCKET}/{path}"


def _storage_upload(path, payload):
    key = _supabase_server_key()
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    request_object = urllib.request.Request(
        f"{base}/storage/v1/object/{IMAGE_BUCKET}/{path}",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "apikey": key,
            "Content-Type": "image/webp",
            "x-upsert": "false",
        },
    )
    with urllib.request.urlopen(request_object, timeout=20) as response:
        return 200 <= response.status < 300


def _media_path_is_referenced(path):
    """True when any table still points at this storage object.

    When a lookup fails the answer is True: keeping one extra file is safer
    than deleting a photograph that a page still shows.
    """
    if not path or not MEDIA_PATH_RE.fullmatch(path):
        return True
    # A plain substring match also catches JSON written with spaces.
    like = f"%{path}%"
    try:
        conn = _connect_community()
        try:
            if conn.execute(
                "select 1 from profiles where avatar_path = ? limit 1", (path,)
            ).fetchone():
                return True
            if conn.execute(
                "select 1 from published_stories"
                " where image_path = ? or image_paths like ? limit 1",
                (path, like),
            ).fetchone():
                return True
        finally:
            conn.close()
        conn = _connect_contributions()
        try:
            if conn.execute(
                "select 1 from story_contributions"
                " where image_path = ? or image_paths like ? or photo_path = ? limit 1",
                (path, like, path),
            ).fetchone():
                return True
        finally:
            conn.close()
    except Exception:
        app.logger.warning("could not check references for %s", path, exc_info=True)
        return True
    return False


def _delete_media_if_unreferenced(path):
    """Delete one uploaded image only after every table has let it go."""
    if not path or not MEDIA_PATH_RE.fullmatch(path):
        return False
    if _media_path_is_referenced(path):
        return False
    _storage_delete(path)
    return True


def _process_upload_image(raw, max_edge, max_bytes=IMAGE_MAX_BYTES):
    """Validate, resize and strip metadata from one uploaded photograph."""
    if len(raw) > max_bytes:
        raise ValueError("Keep the photograph under 4 MB." if max_bytes > IMAGE_MAX_BYTES
                         else "Keep the photograph under 2 MB.")
    from PIL import Image, ImageOps

    try:
        with Image.open(_io.BytesIO(raw)) as opened:
            opened.load()
            picture = ImageOps.exif_transpose(opened)
            picture.thumbnail((max_edge, max_edge))
            if picture.mode not in ("RGB", "RGBA"):
                picture = picture.convert("RGB")
            buffer = _io.BytesIO()
            picture.save(buffer, format="WEBP", quality=82, method=4)
    except Exception:
        raise ValueError("That file could not be read as a photograph.")
    payload = buffer.getvalue()
    if len(payload) > max_bytes:
        raise ValueError("That photograph is still too large after shrinking.")
    return payload


def _storage_delete(path):
    """Best-effort removal; a missing object must never break a page."""
    if not path or not _images_enabled():
        return
    key = _supabase_server_key()
    base = (os.environ.get("SUPABASE_URL") or "").strip().rstrip("/")
    try:
        request_object = urllib.request.Request(
            f"{base}/storage/v1/object/{IMAGE_BUCKET}/{path}",
            method="DELETE",
            headers={"Authorization": f"Bearer {key}", "apikey": key},
        )
        urllib.request.urlopen(request_object, timeout=10).close()
    except Exception:
        app.logger.warning("could not remove image %s", path, exc_info=True)


@app.post("/api/uploads/image")
def upload_image():
    """Retired: photographs now travel with the form that saves them.

    Keeping the old address as a clear refusal stops a cached page from
    creating an object that no submission would ever reference.
    """
    return jsonify({
        "error": "Add photographs with the form, then submit it. This upload step is closed."
    }), 410

@app.route("/a8c5cf2ac7c0421c8f60da489dd2abe9.txt")
def indexnow_key():
    return "a8c5cf2ac7c0421c8f60da489dd2abe9", 200, {"Content-Type": "text/plain"}

if __name__ == "__main__":
    _start_dev_server()
