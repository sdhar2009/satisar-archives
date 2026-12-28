"""
Kashmiri observances, anchored to the panchang instead of to a stamp.

Why this module exists
----------------------
The archive used to read observances out of two data files: a bracketed gloss
in ``calendar_multiyear.json`` and an ``observance`` field typed into
``data/calendar2026.json``. Neither was tied to a rule, so a day could carry a
name it had no astronomical claim to — "Monjehar Taher" landed on five
different Sundays, "Gaad Bhatta" landed on the Amavasya of 8 December, and the
same gloss was pasted on eleventh days.

Here each observance is a rule — month, paksha and tithi, or a weekday inside
a paksha — evaluated against :mod:`panchang` for the target year. Nothing is
typed per date, so the dates follow the sky.

The time of day a rule is judged at matters and the choices are not
interchangeable:

* a **sunrise** (udaya) rule keeps the day whose sunrise falls in the tithi,
  with the day the tithi *begins* as the fallback when it never owns a sunrise
  (a kshaya tithi, like the Purnima of 23 December 2026);
* a **night** (nishita) rule keeps the day whose closing midnight falls in the
  tithi. Herath is the night of Phalguna Krishna Trayodashi — one day before
  the pan-Indian Chaturdashi;
* a **pradosh** rule keeps the evening whose sunset-to-2h24m window holds the
  tithi, which is how Diwali is fixed to the Kartika Amavasya at dusk (2027
  Amavasya only begins at 20:47 on the 28th, so the 29th is kept);
* a **madhyahna** rule keeps the day whose solar noon holds the tithi, with
  the sunrise day as fallback — Vinayak Chaturthi is a midday observance, and
  in 2027 the Chaturthi only begins at 14:18 on the 3rd, so the 4th is kept.

Where family practice genuinely varies the rule's ``note`` says so, because a
single "correct" date would misrepresent households that keep the other day.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from functools import lru_cache

import panchang

# Sunday is 0, as in date.weekday().
TUESDAY, SATURDAY = 1, 5

# Navreh is the one observance the archive verifies by hand for five years (the
# Chaitra Shukla Pratipada of 2026 is a kshaya tithi, so a naive sunrise scan
# lands a day late). Everything else is computed.
NAVREH = {
    2026: "2026-03-19",
    2027: "2027-04-07",
    2028: "2028-03-27",
    2029: "2029-04-14",
    2030: "2030-04-04",
}

# Kashmiri month names, as the Zanthri prints them beside the Sanskrit name.
KASHMIRI_MONTHS = {
    "Chaitra": "Tsithar",
    "Vaishakha": "Wahekh",
    "Jyeshtha": "Zyeth",
    "Ashadha": "Har",
    "Shravana": "Shravun",
    "Bhadrapada": "Badrpeth",
    "Ashwin": "Ashid",
    "Kartika": "Kartik",
    "Margashirsha": "Monjhor",
    "Pausha": "Poh",
    "Magha": "Mag",
    "Phalguna": "Phagun",
}

# Gattpachh is the dark fortnight, Zoonpachh the bright one.
KASHMIRI_PAKSHA = {"Krishna": "Gattpachh", "Shukla": "Zoonpachh"}

RULES = (
    {
        "slug": "navreh-kashmiri-new-year",
        "title": "Navreh / Kashmiri New Year",
        "month": "Chaitra",
        "paksha": "Shukla",
        "tithi": "Pratipada",
        "major": True,
        "note": "The first day of Chaitra, non-Adhik. The 2026 Pratipada is "
                "kshaya — it begins after sunrise on 19 March — so the day it "
                "begins is kept, as the printed Kashmiri panchang does.",
    },
    {
        "slug": "herath-shivratri",
        "title": "Herath / Shivratri",
        "month": "Phalguna",
        "paksha": "Krishna",
        "tithi": "Trayodashi",
        "rule_at": "nishita",
        # The night rule alone gives 14 February 2026 and 5 March 2027, which
        # match the Kashmir Vatuk Puja. 2027 is pinned as a verified date.
        "fixed": {"2027": "2027-03-05"},
        "major": True,
        "note": "The night of Phalguna Krishna Trayodashi (Truwah), one day "
                "before the pan-Indian Chaturdashi; Vatuk Puja is kept that "
                "evening. Some households keep the Chaturdashi night.",
    },
    {
        "slug": "hur-ashtami",
        "title": "Hur Ashtami / Hur Aetham",
        "month": "Phalguna",
        "paksha": "Krishna",
        "tithi": "Ashtami",
        "major": True,
        "note": "Phalguna Krishna Ashtami, the day the Herath cleaning begins. "
                "It is the Ashtami, not the Saptami: 9 February 2026 and "
                "28 February 2027.",
    },
    {
        "slug": "zang-trai",
        "title": "Zang Trai",
        "month": "Chaitra",
        "paksha": "Shukla",
        "tithi": "Tritiya",
        "major": True,
        "note": "The third of the bright half of Chaitra, kept with the "
                "household's first ritual of the new year.",
    },
    {
        "slug": "zyeth-atham-kheer-bhawani-mela",
        "title": "Zyeth Aetham / Kheer Bhawani Mela",
        "month": "Jyeshtha",
        "paksha": "Shukla",
        "tithi": "Ashtami",
        "major": True,
        "note": "Zyeshtha Ashtami, the mela at Tulmulla, in the nija Jyeshtha — "
                "never in an Adhik Jyeshtha.",
    },
    {
        "slug": "haar-atham",
        "title": "Haar Aetham",
        "month": "Ashadha",
        "paksha": "Shukla",
        "tithi": "Ashtami",
        "major": True,
        "note": "Ashadha Shukla Ashtami.",
    },
    {
        "slug": "shravan-punim-raksha-bandhan",
        "title": "Shravan Punim / Raksha Bandhan",
        "month": "Shravana",
        "paksha": "Shukla",
        "tithi": "Purnima",
        "major": True,
        "note": "Shravana Purnima. A kshaya Purnima is kept on the day it "
                "begins.",
    },
    {
        "slug": "zarmae-satam-janmashtami",
        "title": "Zarmae Satam / Janmashtami",
        "month": "Bhadrapada",
        "paksha": "Krishna",
        "tithi": "Ashtami",
        "rule_at": "nishita",
        "major": True,
        "note": "Bhadrapada Krishna Ashtami at nishita, the Kashmiri "
                "Janmashtami; the fast is broken after midnight.",
    },
    {
        "slug": "pann-pooja-vinayak-tsoram",
        "title": "Pann Puja / Vinayak Tsoram",
        "month": "Bhadrapada",
        "paksha": "Shukla",
        "tithi": "Chaturthi",
        # Madhyahna-pradhana: the Chaturthi has to hold at solar noon. When it
        # rises later in the afternoon (3 September 2027) the next sunrise,
        # which owns the Chaturthi, is kept instead.
        "rule_at": "madhyahna",
        "major": True,
        "note": "Bhadrapada Shukla Chaturthi, kept at midday (madhyahna); "
                "if it begins after noon, the day whose sunrise owns it is kept.",
    },
    {
        "slug": "kambari-mavas",
        "title": "Kambari Mavas",
        "month": "Ashwin",
        "paksha": "Krishna",
        "tithi": "Amavasya",
        "major": True,
        "note": "Ashwina Krishna Amavasya, kept for the ancestors.",
    },
    {
        "slug": "kaw-punim",
        "title": "Kaw Punim",
        "month": "Magha",
        "paksha": "Shukla",
        "tithi": "Purnima",
        "major": True,
        "note": "Magha Purnima. A kshaya Purnima is kept on the day it begins.",
    },
    {
        "slug": "diwali",
        "title": "Diwali",
        "month": "Kartika",
        "paksha": "Krishna",
        "tithi": "Amavasya",
        # Pradosh: the Amavasya must be in force from sunset to about 2h24m
        # after it. 2027 begins its Amavasya at 20:47 on 28 October, after
        # pradosh ends, so Diwali is the 29th.
        "rule_at": "pradosh",
        "major": True,
        "note": "Kartika Amavasya at pradosh (dusk, sunset to about 2h24m "
                "after), which is why the day can print Chaturdashi in the "
                "sunrise column.",
    },
    {
        "slug": "monjehar-taher",
        "title": "Monjehar Taher",
        "month": "Pausha",
        "paksha": "Krishna",
        "tithi": "Pratipada",
        "major": True,
        "note": "The first day of Poh — Pausha Krishna Pratipada, the day "
                "after Margashirsha Purnima — when the Matrikas are "
                "worshipped. Some households keep the Shukla Pratipada "
                "instead; the archive follows the Zanthri's Krishna Pratipada.",
    },
    {
        "slug": "gaad-batt",
        "title": "Gaad Batt",
        "month": "Pausha",
        "paksha": "Krishna",
        "tithi": None,
        "weekdays": (TUESDAY, SATURDAY),
        "avoid_panchak": True,
        "major": True,
        "note": "An auspicious Tuesday or Saturday in Poh Gattpachh (Pausha "
                "Krishna paksha), avoiding Panchak. Families pick their own "
                "day and ritual detail; the archive takes the first that "
                "qualifies.",
    },
    {
        "slug": "khetsimavas",
        "title": "Khetsimavas",
        "month": "Pausha",
        "paksha": "Krishna",
        "tithi": "Amavasya",
        # Strictly Poh: never borrowed from Magha. The consequence is honest —
        # calendar 2026 has no Pausha Krishna Amavasya at all (December 2025
        # and January 2027 hold it), and 2027 has two.
        "major": True,
        "note": "Pausha Krishna Amavasya (Yaksha Amavasya), strictly the Poh "
                "Amavasya; the khichri is offered the evening before, while "
                "the Amavasya runs into the next morning.",
    },
    {
        "slug": "tiky-tsoram-gauri-tsoram",
        "title": "Tiky Tsoram / Gauri Tsoram",
        "month": "Magha",
        "paksha": "Shukla",
        "tithi": "Chaturthi",
        "major": True,
        "note": "Magha Shukla Chaturthi, kept for Gauri.",
    },
    {
        "slug": "doon-mavas-duni-amavasi",
        "title": "Doon Mavas / Duni Amavasi",
        "month": "Phalguna",
        "paksha": "Krishna",
        "tithi": "Amavasya",
        "major": True,
        "note": "Phalguna Krishna Amavasya, kept with walnuts in the old "
                "households. Herath's Duni Amavasi is this day.",
    },
    {
        "slug": "punam",
        "title": "Punam",
        "month": None,
        "paksha": "Shukla",
        "tithi": "Purnima",
        "major": False,
        "note": "Every Purnima. A kshaya Purnima is kept on the day it begins.",
    },
    {
        "slug": "mavas",
        "title": "Mavas",
        "month": None,
        "paksha": "Krishna",
        "tithi": "Amavasya",
        "major": False,
        "note": "Every Amavasya.",
    },
)


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")


def claimed(label: str) -> bool:
    """Is this name one of the festivals a rule now owns?

    Editorial names the rules do not model stay in the day data; a name a rule
    owns can only come from the rule, so a stamp left over from the old
    generator cannot contradict the computed date.
    """
    tokens = set(_slugify(label).split("-"))
    return any(rule["slug"].split("-")[0] in tokens for rule in RULES)


def _target_index(rule: dict) -> int | None:
    """The tithi number a rule wants, in the right fortnight."""
    if not rule.get("tithi"):
        return None
    names = panchang.TITHI_NAMES
    offset = 0 if rule["paksha"] == "Shukla" else 15
    for position in range(offset, offset + 15):
        if names[position] == rule["tithi"]:
            return position + 1
    return None


def _lunar_text(rule: dict, info: dict) -> str:
    month = rule["month"] or info["month"] or ""
    text = " ".join(
        part for part in (month, f"{rule['paksha']} Paksha", rule["tithi"] or info["tithi_name"]) if part
    )
    return text


def month_label(name: str | None, adhik: bool = False) -> str:
    """`Monjhor (Margashirsha)`, with the Adhik marker when it applies."""
    if not name:
        return ""
    kashmiri = KASHMIRI_MONTHS.get(name)
    label = f"{kashmiri} ({name})" if kashmiri else name
    return f"{label} · Adhik" if adhik else label


def _tithi_at(moment) -> int:
    return panchang.tithi_index(panchang.elongation(panchang.julian_day(moment)))


def _pradosh_holds(info: dict, target: int) -> bool:
    """Is the tithi in force across pradosh, sunset to about 2h24m after?"""
    sunset = info["sunset"]
    return any(
        _tithi_at(sunset + timedelta(hours=hours)) == target for hours in (0.0, 1.2, 2.4)
    )


def _madhyahna_holds(info: dict, target: int) -> bool:
    """Is the tithi in force at solar noon, the midpoint of the day?"""
    noon = info["sunrise"] + (info["sunset"] - info["sunrise"]) / 2
    return _tithi_at(noon) == target


@lru_cache(maxsize=16)
def rows_for_year(year: int) -> tuple[dict, ...]:
    """Every observance the rules place in one year, in date order."""
    found = []
    for rule in RULES:
        if rule["slug"].startswith("navreh"):
            fixed = NAVREH.get(year)
            if fixed:
                info = panchang.panchang(date.fromisoformat(fixed))
                found.append(_row(rule, date.fromisoformat(fixed), info))
            continue

        fixed = (rule.get("fixed") or {}).get(str(year))
        if fixed:
            info = panchang.panchang(date.fromisoformat(fixed))
            found.append(_row(rule, date.fromisoformat(fixed), info))
            continue

        target = _target_index(rule)
        if target is None and not rule.get("weekdays"):
            continue

        rule_at = rule.get("rule_at")

        def scan(month_name):
            at_sunrise, begins, weekdays, at_night = [], [], [], []
            at_pradosh, at_noon = [], []
            day = date(year, 1, 1)
            while day.year == year:
                info = panchang.panchang(day)
                if (
                    (month_name is None or (info["month"] == month_name and not info["adhik"]))
                    and info["paksha"] == rule["paksha"]
                ):
                    if target is not None:
                        if info["nishita_tithi_index"] == target:
                            at_night.append((day, info))
                        if rule_at == "pradosh" and _pradosh_holds(info, target):
                            at_pradosh.append((day, info))
                        if rule_at == "madhyahna" and _madhyahna_holds(info, target):
                            at_noon.append((day, info))
                        if info["tithi_index"] == target:
                            at_sunrise.append((day, info))
                        elif target in info["tithi_starts_today"]:
                            begins.append((day, info))
                    elif day.weekday() in rule.get("weekdays", ()):
                        if not rule.get("avoid_panchak") or not info["panchak"]:
                            weekdays.append((day, info))
                day += timedelta(days=1)
            return at_sunrise, begins, weekdays, at_night, at_pradosh, at_noon

        at_sunrise, begins, weekdays, at_night, at_pradosh, at_noon = scan(rule["month"])

        if rule_at == "nishita" and at_night:
            hits = at_night
        elif rule_at == "pradosh" and at_pradosh:
            hits = at_pradosh
        elif rule_at == "madhyahna" and at_noon:
            hits = at_noon
        else:
            # A year where the tithi never reaches nishita falls back to the
            # sunrise rule rather than dropping the festival.
            # A kshaya tithi never owns a sunrise: keep the day it begins, but
            # only when no sunrise in the same fortnight already carries it
            # (which would be a vriddhi tithi lasting two sunrises).
            for day, info in begins:
                if any(abs((day - kept).days) <= 1 for kept, _ in at_sunrise):
                    continue
                at_sunrise.append((day, info))
            hits = at_sunrise

        # Weekday rules repeat inside a fortnight: keep the first qualifying
        # day of each, never every Tuesday and Saturday of the month.
        kept_weekday = None
        for day, info in weekdays:
            if kept_weekday is not None and (day - kept_weekday).days < 20:
                continue
            kept_weekday = day
            hits.append((day, info))

        # A tithi that lasts two sunrises (vriddhi) must not produce two
        # observances: keep the first day of the run.
        previous = None
        for day, info in sorted(hits):
            if previous is not None and (day - previous).days <= 1:
                continue
            previous = day
            found.append(_row(rule, day, info))
    found.sort(key=lambda row: (row["date"], row["slug"]))
    return tuple(found)


def _row(rule: dict, day: date, info: dict) -> dict:
    lunar = _lunar_text(rule, info)
    return {
        "date": day.isoformat(),
        "festival": rule["title"],
        "lunar": lunar,
        "tithi": lunar,
        "major": rule["major"],
        "slug": rule["slug"],
        "note": rule["note"],
    }


def rows(years=(2026, 2027, 2028, 2029, 2030)) -> list[dict]:
    """Observances across the archive's five years, earliest first.

    A Pausha fortnight can straddle New Year, so the per-year sweep can find
    the same observance twice. One per fortnight is the rule; anything closer
    than 25 days to the previous row for the same festival is the same one.
    """
    out = []
    for year in years:
        out.extend(rows_for_year(year))
    out.sort(key=lambda row: (row["date"], row["slug"]))
    kept = []
    last_seen = {}
    for row in out:
        previous = last_seen.get(row["slug"])
        day = date.fromisoformat(row["date"])
        if previous is not None and (day - previous).days < 25:
            continue
        last_seen[row["slug"]] = day
        kept.append(row)
    return kept


def on_date(date_key: str) -> list[dict]:
    """The observances on one date — built from that date's year alone.

    Asking for a day used to build all five years, which is why the first
    calendar request cost seconds. One year is enough, and it is cached.
    """
    try:
        year = int(str(date_key)[:4])
    except (TypeError, ValueError):
        return []
    return [row for row in rows_for_year(year) if row["date"] == date_key]


def labels_for(date_key: str) -> str:
    """What the grid prints in a day cell, or an empty string."""
    return " · ".join(row["festival"] for row in on_date(date_key))


def saptarshi_samvat(day: date) -> int:
    """The Kashmiri Saptarshi era year: 5102 from Navreh 2026.

    The era turns over at Navreh (Chaitra Shukla Pratipada), not on 1 January.
    """
    year = day.year + 3076
    navreh = NAVREH.get(day.year)
    if navreh and day < date.fromisoformat(navreh):
        return year - 1
    return year
