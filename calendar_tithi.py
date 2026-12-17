"""
Kashmiri Tithi Engine
Calculates lunar phase (Tithi) and Kashmiri calendar attributes for personal dates.
"""
import math
from datetime import datetime, date, timedelta

import panchang

TITHI_NAMES = [
    "Prathama", "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
    "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
    "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Purnima",
    "Amavasya",
]

KASHMIRI_TITHIS = {
    13: "Purnimanta Trayodashi (Herath / Shivratri)",
    14: "Gauri Tritiya / Herath Truvah",
    1: "Navreh (Chaitra Nav Varsh)",
    8: "Durgashtami / Ashtami",
    11: "Ekadashi",
    15: "Purnima (Punam)",
    30: "Amavasya (Mavas)"
}

def _julian_day(d: date) -> float:
    """Compute Julian Day Number for a Gregorian date."""
    year = d.year
    month = d.month
    day = d.day
    if month <= 2:
        year -= 1
        month += 12
    A = math.floor(year / 100)
    B = 2 - A + math.floor(A / 4)
    jd = math.floor(365.25 * (year + 4716)) + math.floor(30.6001 * (month + 1)) + day + B - 1524.5
    return jd

def get_tithi(d: date) -> dict:  # noqa: D401 - kept as the public adapter
    """The udaya tithi for a date, from the true Srinagar panchang.

    This used to advance a mean synodic month from a fixed 2024 epoch and read
    it at 00:00, so every label was up to a day off and the error was invisible
    in the data: 8 December 2026 printed Krishna Chaturdashi on the Amavasya
    sunrise, and 9 December printed Amavasya on the Shukla Pratipada. The
    calculation now lives in panchang.py (true lunar longitude, Srinagar
    sunrise) and this function is the thin adapter the profile pages use.
    """
    info = panchang.panchang(d)
    tithi_index = info["tithi_index"]
    paksha = f"{info['paksha']} Paksha"
    return {
        "index": tithi_index,
        "paksha": paksha,
        "tithi_name": info["tithi_name"],
        "full_label": f"{paksha} {info['tithi_name']}",
        "significance": KASHMIRI_TITHIS.get(tithi_index, ""),
        "lunar_month": info["month"],
        "is_adhik": bool(info["adhik"]),
        "sunrise": f"{info['sunrise']:%H:%M}",
        "tithi_start": info["tithi_start"].isoformat(),
        "tithi_end": info["tithi_end"].isoformat(),
    }

def find_upcoming_tithi(target_tithi_index: int, from_date: date = None) -> dict:
    """The next date this tithi is kept, scanning 35 days forward.

    A kshaya tithi never owns a sunrise — the Purnima of 23 December 2026 runs
    10:47 to 06:58 and is kept on the day it begins — so the scan also accepts
    a day whose tithi *starts* inside it. That is what a lunar birthday saved
    against Purnima needs in order to match.
    """
    if from_date is None:
        from_date = date.today()

    for offset in range(1, 35):
        test_date = from_date + timedelta(days=offset)
        info = panchang.panchang(test_date)
        if info["tithi_index"] == target_tithi_index or target_tithi_index in info["tithi_starts_today"]:
            days_left = offset
            return {
                "next_date": test_date.isoformat(),
                "formatted_date": test_date.strftime("%B %d, %Y"),
                "days_away": days_left,
                "label": f"Coming in {days_left} day{'s' if days_left != 1 else ''}"
            }
    return None
