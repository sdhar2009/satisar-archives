"""Seed (or remove) ten demo members and a starter conversation.

Every demo row is tagged so it can be deleted from Supabase by hand:

    profiles.visitor_id      like 'demo-%'
    community_posts.id       like 'demo-post-%'
    community_posts.visitor_id like 'demo-%'
    post_likes / post_comments / follows / notifications carry the same keys

Usage, from :

    python tools/seed_demo_community.py            # create or refresh
    python tools/seed_demo_community.py --clean    # remove every demo row

Whatever storage the app is configured for is used: set DATABASE_URL to write
to Supabase Postgres, leave it unset to write the local SQLite file.
"""

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as site  # noqa: E402  - the app owns the connection and schema

DEMO_PREFIX = "demo-"
POST_PREFIX = "demo-post-"


def _stamp(minutes_ago):
    when = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


MEMBERS = [
    {
        "key": "demo-01", "handle": "sehaj_dhar", "name": "Sehaj Dhar",
        "bio": "Writing down what my grandmother remembered before I forgot to ask.",
        "location": "Srinagar", "family": "Dhar", "gotra": "Dhar", "bhairav": "Hanuman",
        "color": "moss",
    },
    {
        "key": "demo-02", "handle": "meera_kaul", "name": "Meera Kaul",
        "bio": "Cooking my way back to a kitchen that no longer exists.",
        "location": "Anantnag", "family": "Kaul", "gotra": "Kaul", "bhairav": "Sharika",
        "color": "clay",
    },
    {
        "key": "demo-03", "handle": "naseem_wali", "name": "Naseem Wali",
        "bio": "Old photographs, old lanes, old names. Ask me about Zero Bridge.",
        "location": "Baramulla", "family": "Wali", "gotra": "Wali", "bhairav": "Sharda",
        "color": "river",
    },
    {
        "key": "demo-04", "handle": "rahul_raina", "name": "Rahul Raina",
        "bio": "Chasing the taste of woodsmoke in a city kitchen.",
        "location": "Jammu", "family": "Raina", "gotra": "Raina", "bhairav": "Hanuman",
        "color": "walnut",
    },
    {
        "key": "demo-05", "handle": "anjali_sapru", "name": "Anjali Sapru",
        "bio": "Libraries, indexes, and the names we find in them.",
        "location": "Delhi", "family": "Sapru", "gotra": "Sapru", "bhairav": "Kheer Bhawani",
        "color": "pine",
    },
    {
        "key": "demo-06", "handle": "tanvi_bhat", "name": "Tanvi Bhat",
        "bio": "Kahwa, kanger, and a small tin of the right leaves.",
        "location": "Pune", "family": "Bhat", "gotra": "Bhat", "bhairav": "Sharda",
        "color": "saffron",
    },
    {
        "key": "demo-07", "handle": "bharti_zutshi", "name": "Bharti Zutshi",
        "bio": "Navreh almanacs, walnuts, and my mother's handwriting.",
        "location": "Lucknow", "family": "Zutshi", "gotra": "Zutshi", "bhairav": "Sharika",
        "color": "clay",
    },
    {
        "key": "demo-08", "handle": "sameer_teng", "name": "Sameer Teng",
        "bio": "Keeping a key to a door that has not opened in thirty years.",
        "location": "Srinagar", "family": "Teng", "gotra": "Teng", "bhairav": "Hanuman",
        "color": "moss",
    },
    {
        "key": "demo-09", "handle": "roopa_kachru", "name": "Roopa Kachru",
        "bio": "Collecting the words our families used and the way they said them.",
        "location": "Bengaluru", "family": "Kachru", "gotra": "Kachru", "bhairav": "Kheer Bhawani",
        "color": "river",
    },
    {
        "key": "demo-10", "handle": "vikas_pandit", "name": "Vikas Pandit",
        "bio": "Every mohalla had a chinar. Ours had the best one.",
        "location": "Noida", "family": "Pandit", "gotra": "Pandit", "bhairav": "Sharda",
        "color": "pine",
    },
]

POSTS = [
    ("demo-01", 55, "Amma lit the kangri for the first time this year. The whole room smelled of smoke and wool and, for a moment, of 1994."),
    ("demo-02", 140, "Herath question: my mother-in-law soaks nadru for a full week, mine only two days. How long does it take in your house? I want to get it right this year."),
    ("demo-03", 240, "Spent an hour trying to remember the name of the bakery near Zero Bridge that sold those hard little biscuits. Anyone? It is on the tip of my tongue and it has been there since Tuesday."),
    ("demo-04", 350, "My father still says the tsar from the old chulha tasted of woodsmoke and that nothing since has come close. I tried to recreate it in a Delhi kitchen with a gas stove. It was not close."),
    ("demo-05", 480, "Found my great-grandfather's name in the Rajatarangini index at the Jammu library. Seeing it printed, in a book, in a language he would have read — I sat down on the floor."),
    ("demo-06", 620, "First winter away from home, Pune, 2019. I made kahwa with the wrong tea and cried into it. Now I keep a small tin of the right leaves and it has become a whole ritual."),
    ("demo-07", 760, "Navreh: the walnut, the almanac, the curd, the rice. My mother still writes the year's date in the corner of the new almanac in her own hand, every single year."),
    ("demo-08", 900, "My mother keeps the key to the Rainawari house on the same ring as her car keys. It has not opened that door in thirty years and she will not take it off."),
    ("demo-09", 1120, "How do you say 'come in, sit down' in your house? My grandmother said 'waliv, nishiv' and I have never heard anyone else say it quite the same way."),
    ("demo-10", 1400, "The chinar in our mohalla was where the whole street met — weddings, arguments, cricket, everything. Someone should write down which chinar it was before the last of us forgets."),
    ("demo-02", 1700, "Reading the interviews on this site and hearing 'kangri' said properly for the first time in months. Thank you for that."),
    ("demo-05", 2000, "Question for the cooks: what is your family's version of dum aloo? Ours has no tomato at all, and my husband's family finds this scandalous."),
    ("demo-03", 2400, "Photograph or no photograph — does anyone remember what the old wooden bridge at Brari Nambal looked like from the Habba Kadal side?"),
    ("demo-07", 2900, "My father said a shloka before dinner every night and I never asked him what it meant. If anyone's family said something similar, I would love to hear the words."),
]

COMMENTS = [
    (0, "demo-02", 40, "Ours comes out the day the first snow settles on the window ledge. Never earlier."),
    (0, "demo-07", 20, "That smell is the whole of childhood, is it not."),
    (1, "demo-06", 110, "Two days in our house too, and my mother insists the water must be changed twice a day."),
    (1, "demo-09", 60, "A week sounds like a lot. Does she salt it?"),
    (3, "demo-01", 300, "The woodsmoke is the ingredient nobody writes down."),
    (4, "demo-10", 400, "Which library? I want to go and look for mine."),
    (8, "demo-06", 900, "We said 'waliv, nishiv' as well. My mother says it in the doorway, every time."),
    (9, "demo-08", 1200, "Ours had a bench built round it. Half the mohalla learned to read on that bench."),
    (11, "demo-04", 1500, "No tomato, and a little asafoetida at the end. That is the whole secret."),
]


CLEAN_SQL = [
    ("delete from notifications where recipient_key like ? or actor_key like ?", ("demo-%", "demo-%")),
    ("delete from follows where follower_key like ? or followee_key like ?", ("demo-%", "demo-%")),
    ("delete from post_likes where post_id like ? or visitor_id like ?", ("demo-post-%", "demo-%")),
    ("delete from post_comments where post_id like ? or visitor_id like ?", ("demo-post-%", "demo-%")),
    ("delete from community_posts where id like ? or visitor_id like ?", ("demo-post-%", "demo-%")),
    ("delete from profiles where visitor_id like ?", ("demo-%",)),
]


def clean(conn):
    for sql, params in CLEAN_SQL:
        conn.execute(sql, params)
    conn.commit()


def statements():
    """Every row, as (sql, params), so SQLite/Postgres and SQL export share one source."""
    out = list(CLEAN_SQL)

    for member in MEMBERS:
        out.append((
            "insert into profiles (visitor_id, handle, display_name, bio, location, family_name,"
            " avatar_color, is_public, is_hidden, show_location, show_family_name, gotra, bhairav,"
            " show_gotra, show_bhairav, email_verified)"
            " values (?,?,?,?,?,?,?,1,1,1,1,?,?,1,1,1)",
            (
                member["key"], member["handle"], member["name"], member["bio"],
                member["location"], member["family"], member["color"],
                member["gotra"], member["bhairav"],
            ),
        ))

    post_ids = [f"{POST_PREFIX}{index + 1:02d}" for index in range(len(POSTS))]
    for index, (owner, minutes_ago, body) in enumerate(POSTS):
        out.append((
            "insert into community_posts (id, visitor_id, body, created_at) values (?,?,?,?)",
            (post_ids[index], owner, body, _stamp(minutes_ago)),
        ))

    # Likes: a member likes every third post that is not their own.
    for index, (owner, minutes_ago, _body) in enumerate(POSTS):
        for offset, member in enumerate(MEMBERS):
            if member["key"] == owner or (index + offset) % 3 != 0:
                continue
            out.append((
                "insert into post_likes (post_id, visitor_id, created_at) values (?,?,?)",
                (post_ids[index], member["key"], _stamp(max(minutes_ago - 20, 1))),
            ))

    for post_index, owner, minutes_ago, body in COMMENTS:
        out.append((
            "insert into post_comments (id, post_id, visitor_id, author_name, body, created_at)"
            " values (?,?,?,?,?,?)",
            (
                f"{POST_PREFIX}{post_index + 1:02d}-c-{minutes_ago}",
                post_ids[post_index], owner,
                next(m["name"] for m in MEMBERS if m["key"] == owner),
                body, _stamp(max(minutes_ago, 1)),
            ),
        ))

    # Everyone follows the four members who joined after them.
    for index, member in enumerate(MEMBERS):
        for step in range(1, 5):
            other = MEMBERS[(index + step) % len(MEMBERS)]["key"]
            out.append((
                "insert into follows (follower_key, followee_key, created_at) values (?,?,?)",
                (member["key"], other, _stamp(600 + index * 7 + step)),
            ))
    return out


def seed(conn):
    """Delete then write, so re-running never duplicates anything."""
    for sql, params in statements():
        conn.execute(sql, params)
    conn.commit()


def as_sql():
    """The same rows as literal SQL, for Supabase's SQL editor (no driver needed)."""

    def lit(value):
        if value is None:
            return "null"
        if isinstance(value, int):
            return str(value)
        return "'" + str(value).replace("'", "''") + "'"

    lines = []
    for sql, params in statements():
        pieces = sql.split("?")
        if len(pieces) > 1:
            rendered = pieces[0]
            for value, tail in zip(params, pieces[1:]):
                rendered += lit(value) + tail
        else:
            rendered = sql
        lines.append(rendered + ";")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean", action="store_true", help="remove every demo row and stop")
    parser.add_argument("--sql", action="store_true",
                        help="print portable SQL for the Supabase SQL editor and exit")
    args = parser.parse_args()

    if args.sql:
        print("begin;\n" + as_sql() + "\ncommit;")
        return

    conn = site._connect_community()
    try:
        if args.clean:
            clean(conn)
            print("Removed every demo member, post, like, reply and follow.")
            return
        seed(conn)
        counts = {
            "members": conn.execute(
                "select count(*) n from profiles where visitor_id like 'demo-%'"
            ).fetchone()["n"],
            "posts": conn.execute(
                "select count(*) n from community_posts where id like 'demo-post-%'"
            ).fetchone()["n"],
            "likes": conn.execute(
                "select count(*) n from post_likes where post_id like 'demo-post-%'"
            ).fetchone()["n"],
            "replies": conn.execute(
                "select count(*) n from post_comments where post_id like 'demo-post-%'"
            ).fetchone()["n"],
            "follows": conn.execute(
                "select count(*) n from follows where follower_key like 'demo-%'"
            ).fetchone()["n"],
        }
        where = "Supabase Postgres" if site.DATABASE_URL else "local SQLite"
        print(f"Seeded into {where}: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
