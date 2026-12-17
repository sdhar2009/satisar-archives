"""Normalize data/calendar2026.json.

Every day gets a uniform field set derived from its tithi string:
  tithi, lunarDay, paksha, lunarMonth  (derived), plus whatever
  observance / nakshatra / yoga / karana / sunrise / sunset /
  tithiTiming / significance / customs data already exists.

Usage (from ):
    python tools/derive_calendar_fields.py
"""
import json
import re
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "calendar2026.json"

TITHI_NAMES = [
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi",
    "Saptami", "Ashtami", "Navami", "Dashami", "Ekadashi", "Dwadashi",
    "Trayodashi", "Chaturdashi", "Purnima", "Amavasya",
]
LUNAR_MONTHS = [
    "Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
    "Ashwin", "Ashwina", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna",
]
# The seed data uses both spellings; map variants to a canonical name.
MONTH_CANON = {
    "ashwina": "Ashwin",
    "margashirsha": "Margashirsha",
    "margasirsha": "Margashirsha",
}


def derive(day):
    tithi = (day.get("tithi") or "").strip()
    if not tithi:
        return day
    words = re.split(r"\s+", tithi)
    paksha = next((w for w in words if w.lower() in ("shukla", "krishna")), None)
    lunar_month = next(
        (w for w in words if w.lower() in [m.lower() for m in LUNAR_MONTHS]), None
    )
    lunar_day = next(
        (w for w in words if w.lower() in [t.lower() for t in TITHI_NAMES]), None
    )
    if lunar_month:
        canonical = MONTH_CANON.get(lunar_month.lower(), lunar_month)
        day["lunarMonth"] = canonical
    # Preserve the intercalary (Adhik) month marker, e.g. "Jyeshtha (Adhik)".
    if "(adhik)" in tithi.lower():
        day["isAdhik"] = True
    if lunar_day:
        day["lunarDay"] = lunar_day
    # Amavasya closes Krishna paksha; Purnima closes Shukla paksha.
    if not paksha and lunar_day:
        paksha = {"Amavasya": "Krishna", "Purnima": "Shukla"}.get(lunar_day)
    if paksha:
        day["paksha"] = paksha.capitalize()
    return day


def fill_from_neighbors(calendar):
    """Days whose tithi lacks a month name ("Krishna Amavasya") borrow the
    lunar month of an adjacent day; when neighbours disagree, the earlier day
    wins because a lunar month ends on its final Purnima/Amavasya."""
    keys = sorted(calendar)
    def month_at(i):
        return calendar[keys[i]].get("lunarMonth")
    for i, key in enumerate(keys):
        if calendar[key].get("lunarMonth"):
            continue
        prev_m = month_at(i - 1) if i > 0 else None
        next_m = month_at(i + 1) if i + 1 < len(keys) else None
        chosen = prev_m or next_m
        if chosen:
            calendar[key]["lunarMonth"] = chosen


def main():
    with open(DATA, encoding="utf-8") as fh:
        calendar = json.load(fh)
    for key in sorted(calendar):
        calendar[key] = derive(calendar[key])
    for _ in range(3):
        fill_from_neighbors(calendar)
    with open(DATA, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(calendar, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    missing = [k for k, v in calendar.items() if not v.get("paksha") or not v.get("lunarMonth")]
    if missing:
        print("days still missing derived fields:", missing, file=sys.stderr)
        sys.exit(1)
    print(f"ok: {len(calendar)} days now carry tithi + paksha + lunarMonth + lunarDay")


if __name__ == "__main__":
    main()
