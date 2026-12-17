"""Optional demo seeding for data/community.db.

By default this script does NOT create any content — the archive starts empty
and fills only with real submissions. Set SEED_STARTERS=1 to re-add the three
"From the archive desk" starter stories (demo content), e.g.:

    python tools/seed_community.py                # schema init + publish approved contributions
    SEED_STARTERS=1 python tools/seed_community.py  # ...plus demo starter stories
"""
import os
import random
import sqlite3
import sys
import time
import uuid
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "community.db"

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "tools" / "community_schema.sql"
SCHEMA = SCHEMA_PATH.read_text(encoding="utf-8")

STARTERS = [
    {
        "slug": "the-lamplighter-of-habba-kadal",
        "title": "The lamplighter of Habba Kadal",
        "category": "Family & home",
        "excerpt": "Every evening at dusk he walked the wooden bridge with his long pole, and every window on the river learned what light meant.",
        "body": (
            "Every evening at dusk, Ghulam Rasool the lamplighter walked the Habba Kadal bridge with his long brass pole, "
            "and every window along the river learned what light meant.\n\n"
            "My grandmother says the lamps were lit in order, never at random — first the shrine, then the ghat, then the homes "
            "of anyone expecting a guest. The order was the same for thirty years, and the whole neighbourhood could read the "
            "evening like a sentence.\n\n"
            "When electricity came, the pole was hung on a nail behind the door and stayed there for a generation. "
            "She says she still checks the bridge first when a memory of Srinagar arrives uninvited.\n\n"
            "This telling was gathered by the archive desk from a recorded family conversation. Family versions differ, "
            "and the differences are welcome."
        ),
        "location": "Habba Kadal, Srinagar",
        "time_period": "1940s–1960s",
        "reactions": {"heart": 9, "lamp": 14, "bloom": 5},
        "views": 41,
        "comments": [
            ("Rohit", "My nani described the same order of lamps — shrine first. She said the bridge 'held the evening up'."),
            ("Sunita", "We have a photograph of Habba Kadal from 1958 with the lamps half-lit. Sending it to the archive."),
        ],
    },
    {
        "slug": "harvest-rice-in-the-karewa",
        "title": "Harvest hands in the Karewa fields",
        "category": "Traditions",
        "excerpt": "The whole village moved to the plateau at dawn. Nobody used the word 'help'; it was simply what September meant.",
        "body": (
            "The whole village moved up to the karewa plateau at dawn, and nobody used the word 'help' — it was simply what "
            "September meant.\n\n"
            "My mother remembers the sickles being sharpened three days early, the whetstones passed between households like "
            "news. Lunch was cooked in shifts and carried up in brass buckets, rice with nadru and a pickle so sour it made "
            "the children shout.\n\n"
            "The last sheaf of the day belonged to whoever sang loudest. My mother insists this rule was invented on the spot, "
            "every single year, by her aunt.\n\n"
            "Shared as a starter memory from the archive desk; the community's own harvest stories are invited below."
        ),
        "location": "Sumbal, Bandipora",
        "time_period": "1950s–1970s",
        "reactions": {"heart": 12, "lamp": 6, "bloom": 8},
        "views": 35,
        "comments": [
            ("Amit", "The whetstone detail is exactly right — my grandfather kept two, and lent one out every autumn."),
        ],
    },
    {
        "slug": "the-monsoon-letter",
        "title": "The letter that arrived with the rains",
        "category": "Change & migration",
        "excerpt": "In 1990 a letter took eleven days from Jammu to Srinagar. My mother read it four times and kept it inside a songbook.",
        "body": (
            "In the spring of 1990, a letter took eleven days to travel from Jammu to Srinagar, and my mother read it four "
            "times before folding it into her songbook.\n\n"
            "Letters were the family's calendar then. One arrived with the first snow, one before Herath, one whenever someone "
            "was born or left. The envelopes were kept, stamped corners facing up, in a tin that once held tea.\n\n"
            "The tin survived three house moves. The letters inside are still in order, and my mother can date any family event "
            "by which envelope it sits under.\n\n"
            "This starter memory marks the archive's migration stories; family letters and their dates are very welcome."
        ),
        "location": "Jammu · Srinagar",
        "time_period": "1990s",
        "reactions": {"heart": 16, "lamp": 9, "bloom": 4},
        "views": 52,
        "comments": [
            ("Meenakshi", "Our family tin held letters under a bundle of autumn saffron. The smell still brings the room back."),
            ("Vikas", "Please record more about the songbook — was it a particular collecton of Rouf songs?"),
        ],
    },
]

VISITOR_POOL = [uuid.uuid4().hex for _ in range(26)]


def main():
    random.seed(20260926)
    conn = sqlite3.connect(DATA)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)

    existing = conn.execute("select count(*) n from published_stories").fetchone()["n"]
    if os.environ.get("SEED_STARTERS") == "1" and existing == 0:
        for starter in STARTERS:
            published_at = time.strftime(
                "%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - random.randint(4, 60) * 3600)
            )
            conn.execute(
                """insert into published_stories
                   (slug, contribution_id, title, category, excerpt, body, author_name,
                    location, time_period, published_at, is_starter)
                   values (?,?,?,?,?,?,?,?,?,?,1)""",
                (
                    starter["slug"], None, starter["title"], starter["category"],
                    starter["excerpt"], starter["body"], "From the archive desk",
                    starter["location"], starter["time_period"], published_at,
                ),
            )
            for kind, n in starter["reactions"].items():
                visitors = random.sample(VISITOR_POOL, n)
                for visitor in visitors:
                    ago = random.randint(0, 6 * 86400)
                    conn.execute(
                        "insert or ignore into reactions (slug, kind, visitor_id, created_at) values (?,?,?,?)",
                        (starter["slug"], kind, visitor, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))),
                    )
            for _ in range(starter["views"]):
                visitor = random.choice(VISITOR_POOL)
                day = time.strftime("%Y-%m-%d", time.gmtime(time.time() - random.randint(0, 6) * 86400))
                conn.execute(
                    "insert or ignore into story_views (slug, visitor_id, day) values (?,?,?)",
                    (starter["slug"], visitor, day),
                )
            for name, body in starter["comments"]:
                ago = random.randint(1, 5 * 86400)
                conn.execute(
                    "insert into comments (id, slug, author_name, body, created_at) values (?,?,?,?,?)",
                    (uuid.uuid4().hex, starter["slug"], name, body,
                     time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago))),
                )
        conn.commit()
        print("seeded", len(STARTERS), "starter stories with reactions, views and comments")
    else:
        print("no demo seeding (set SEED_STARTERS=1 to add starter stories);",
              "community database has", existing, "stories")

    # Approved contributions that are not yet published become published stories.
    contrib_db = Path(__file__).resolve().parent.parent / "data" / "contributions.db"
    if contrib_db.exists():
        cconn = sqlite3.connect(contrib_db)
        cconn.row_factory = sqlite3.Row
        approved = cconn.execute(
            "select * from story_contributions where status = 'approved' and publication_permission = 1"
        ).fetchall()
        cconn.close()
        published = 0
        for row in approved:
            already = conn.execute(
                "select 1 from published_stories where contribution_id = ?", (row["id"],)
            ).fetchone()
            if already:
                continue
            slug = _slugify(row["story_title"], conn)
            ago = random.randint(1, 48)
            conn.execute(
                """insert into published_stories
                   (slug, contribution_id, title, category, excerpt, body, author_name,
                    location, time_period, published_at)
                   values (?,?,?,?,?,?,?,?,?,?)""",
                (
                    slug, row["id"], row["story_title"], row["category"],
                    _excerpt(row["story_text"]), row["story_text"], row["contributor_name"],
                    row["location"], row["time_period"],
                    time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - ago * 3600)),
                ),
            )
            published += 1
        conn.commit()
        if published:
            print("published", published, "approved submission(s) to the community archive")
    conn.close()
    sys.exit(0)


def _slugify(title, conn):
    import re
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or "story"
    slug, n = base, 2
    while conn.execute("select 1 from published_stories where slug = ?", (slug,)).fetchone():
        slug = f"{base}-{n}"
        n += 1
    return slug


def _excerpt(text, limit=190):
    import re
    first = re.split(r"\n\s*\n", text.strip())[0].strip()
    flat = re.sub(r"\s+", " ", first)
    if len(flat) <= limit:
        return flat
    return flat[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


if __name__ == "__main__":
    main()
