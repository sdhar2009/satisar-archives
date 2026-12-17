#!/usr/bin/env python3
"""Cross-check the archive panchang against Swiss Ephemeris.

Why this exists
---------------
``panchang.py`` is the only source of every tithi the archive
prints. It is checked by regression tests against known dates, but nothing
watches for slow drift or for a sunrise that sits within minutes of a tithi
boundary. This script recomputes the same days from the Swiss Ephemeris
(``pyswisseph``, Lahiri ayanamsa, Srinagar) and compares them.

It is deliberately NOT in ``requirements.txt``: Render does not
need it, and the GitHub Actions monitor installs it on its own.

Usage
-----
    python tools/verify_panchang_ephemeris.py --days 35
    python tools/verify_panchang_ephemeris.py --year 2026 --markdown-out report.md
    python tools/verify_panchang_ephemeris.py --days 35 --json

Exit status
-----------
0  no hard mismatch (warnings may still be printed)
1  a hard tithi mismatch, or the ephemeris could not be used
2  pyswisseph is not installed
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import panchang  # noqa: E402

# Imported in a way that lets the regression suite import this module to test
# the classifier on a machine without a C compiler. ``main`` still refuses to
# run a real comparison when the library is missing.
try:
    import swisseph as swe  # noqa: E402
except ImportError:  # pragma: no cover - the workflow installs it
    swe = None

LATITUDE = 34.0837
LONGITUDE = 74.7973
ALTITUDE = 1500.0
IST = timezone(timedelta(hours=5, minutes=30))
GEO = (LONGITUDE, LATITUDE, ALTITUDE)
FLAGS = 0

SUNRISE_DRIFT_MINUTES = 4.0
BORDERLINE_MINUTES = 12.0
TITHI_ARC = 12.0
NAKSHATRA_ARC = 360.0 / 27.0

MONTHS = [
    "Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada",
    "Ashwin", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna",
]


def setup() -> bool:
    """Prepare Lahiri sidereal mode. False when pyswisseph is absent."""
    global FLAGS
    if swe is None:
        return False
    swe.set_sid_mode(swe.SIDM_LAHIRI)
    swe.set_topo(LONGITUDE, LATITUDE, ALTITUDE)
    FLAGS = swe.FLG_MOSEPH | swe.FLG_SIDEREAL
    return True


def classify_tithi(ours_index: int, swe_index: int, boundary_minutes: float | None) -> str:
    """`match`, `borderline` or `hard` for one sunrise comparison.

    A tithi that changes within twelve minutes of sunrise is not an error in
    either engine — it is a day no honest panchang can pin without a published
    table. Such a day is reported as a warning and does not fail the build.
    """
    if ours_index == swe_index:
        return "match"
    if boundary_minutes is not None and boundary_minutes <= BORDERLINE_MINUTES:
        return "borderline"
    return "hard"


# --------------------------------------------------------------------------
# Small astronomy helpers, all on Julian Day in UT
# --------------------------------------------------------------------------
def _jd(moment: datetime) -> float:
    return panchang.julian_day(moment)


def _ist(jd: float) -> datetime:
    return panchang.datetime_from_jd(jd, IST)


def _sidereal_longitude(jd_ut: float, body: int) -> float:
    position, _retflag = swe.calc_ut(jd_ut, body, FLAGS)
    return position[0] % 360.0


def _elongation(jd_ut: float) -> float:
    return (_sidereal_longitude(jd_ut, swe.MOON) - _sidereal_longitude(jd_ut, swe.SUN)) % 360.0


def _tithi_index(jd_ut: float) -> int:
    return int(_elongation(jd_ut) // TITHI_ARC) + 1


def _nakshatra_index(jd_ut: float) -> int:
    return int(_sidereal_longitude(jd_ut, swe.MOON) // NAKSHATRA_ARC) + 1


def _solve_elongation(target: float, guess: float) -> float:
    jd = guess
    for _ in range(20):
        diff = (target - _elongation(jd) + 180.0) % 360.0 - 180.0
        jd += diff / 12.19075
        if abs(diff) < 1e-4:
            break
    return jd


def _new_moon_before(jd_ut: float) -> float:
    guess = jd_ut - (_elongation(jd_ut) % 360.0) / 12.19075
    return _solve_elongation(0.0, guess)


def _sunrise_jd(day: date) -> float | None:
    """The sunrise whose Srinagar civil date is ``day``.

    00:00 UT is 05:30 IST, which in early summer is already after sunrise.
    Searching forward from that instant returns the *next* morning, so a day
    is confirmed against its own IST date and the search backs up one day
    when it has to.
    """
    midnight = _jd(datetime(day.year, day.month, day.day, 0, 0))
    cursor = midnight - 1.0
    for _ in range(4):
        try:
            result = swe.rise_trans(cursor, swe.SUN, swe.CALC_RISE, GEO, 0.0, 0.0, swe.FLG_MOSEPH)
        except TypeError:  # older pyswisseph signature
            result = swe.rise_trans(cursor, swe.SUN, swe.CALC_RISE, GEO)
        status, values = result[0], result[1]
        if status != 0:
            return None
        risen = _ist(values[0])
        if risen.date() == day:
            return values[0]
        if risen.date() > day:
            return None
        cursor = values[0] + 0.001
    return None


def _boundary_near(jd_ut: float) -> float | None:
    """The instant the tithi changes, if it changes within a day of jd_ut."""
    before = _tithi_index(jd_ut - 0.75)
    after = _tithi_index(jd_ut + 0.75)
    if before == after:
        return None
    low, high = jd_ut - 0.75, jd_ut + 0.75
    for _ in range(50):
        mid = (low + high) / 2.0
        if _tithi_index(mid) == before:
            low = mid
        else:
            high = mid
    return (low + high) / 2.0


def _swiss_month(jd_sunrise: float) -> dict:
    """Amanta and Purnimanta month names plus the Adhik flag, from Swiss."""
    new_moon = _new_moon_before(jd_sunrise)
    next_new_moon = _solve_elongation(0.0, new_moon + panchang.SYNODIC_MONTH)
    sign_now = int(_sidereal_longitude(new_moon, swe.SUN) // 30) % 12
    sign_next = int(_sidereal_longitude(next_new_moon, swe.SUN) // 30) % 12
    adhik = sign_now == sign_next
    amanta = MONTHS[(sign_now + 1) % 12]
    if adhik:
        purnimanta = amanta
    elif _tithi_index(jd_sunrise) <= 15:
        purnimanta = amanta
    else:
        # The waning fortnight already belongs to the month that the next
        # new moon will open, named by the sankranti inside that lunation.
        purnimanta = MONTHS[(sign_next + 1) % 12]
    return {"amanta": amanta, "purnimanta": purnimanta, "adhik": adhik}


# --------------------------------------------------------------------------
# One day
# --------------------------------------------------------------------------
def compare_day(day: date) -> dict:
    ours = panchang.panchang(day)
    ours_sunrise = ours["sunrise"]
    swe_sunrise_jd = _sunrise_jd(day)
    row = {
        "date": day.isoformat(),
        "issues": [],
        "warnings": [],
        "borderline": False,
        "hard": False,
    }
    if swe_sunrise_jd is None:
        row["issues"].append("Swiss Ephemeris found no sunrise for this day")
        row["hard"] = True
        return row

    swe_sunrise = _ist(swe_sunrise_jd)
    row["ours_sunrise"] = f"{ours_sunrise:%H:%M:%S}"
    row["swe_sunrise"] = f"{swe_sunrise:%H:%M:%S}"
    drift = abs((swe_sunrise - ours_sunrise).total_seconds()) / 60.0
    row["sunrise_drift_minutes"] = round(drift, 2)
    if drift > SUNRISE_DRIFT_MINUTES:
        row["warnings"].append(
            f"sunrise differs by {drift:.1f} min (ours {ours_sunrise:%H:%M}, "
            f"Swiss {swe_sunrise:%H:%M})"
        )

    swe_index = _tithi_index(swe_sunrise_jd)
    row["ours_tithi"] = f"{ours['paksha']} {ours['tithi_name']}"
    row["swe_tithi"] = f"{panchang.paksha_of(swe_index)} {panchang.tithi_name(swe_index)}"
    boundary = _boundary_near(swe_sunrise_jd)
    minutes = abs((boundary - swe_sunrise_jd) * 1440.0) if boundary is not None else None
    row["boundary_minutes"] = round(minutes, 1) if minutes is not None else None
    verdict = classify_tithi(ours["tithi_index"], swe_index, minutes)
    row["tithi_match"] = verdict == "match"
    if verdict != "match":
        if verdict == "borderline":
            row["borderline"] = True
            row["warnings"].append(
                f"tithi changes {minutes:.1f} min from sunrise: ours "
                f"{row['ours_tithi']}, Swiss {row['swe_tithi']}"
            )
        else:
            row["hard"] = True
            row["issues"].append(
                f"sunrise tithi mismatch: ours {row['ours_tithi']}, "
                f"Swiss {row['swe_tithi']}"
                + (f" (boundary {minutes:.1f} min away)" if minutes is not None else "")
            )

    month = _swiss_month(swe_sunrise_jd)
    row["ours_month"] = ours["month"]
    row["swe_month"] = month["purnimanta"]
    row["month_match"] = (ours["month"] or "") == month["purnimanta"]
    if not row["month_match"]:
        row["warnings"].append(
            f"Purnimanta month: ours {ours['month']}, Swiss {month['purnimanta']}"
        )
    row["ours_adhik"] = bool(ours["adhik"])
    row["swe_adhik"] = bool(month["adhik"])
    row["adhik_match"] = row["ours_adhik"] == row["swe_adhik"]
    if not row["adhik_match"]:
        row["warnings"].append(
            f"Adhik flag: ours {row['ours_adhik']}, Swiss {row['swe_adhik']}"
        )

    swe_nakshatra = _nakshatra_index(swe_sunrise_jd)
    row["ours_nakshatra"] = ours["nakshatra"]
    row["swe_nakshatra"] = panchang.NAKSHATRAS[swe_nakshatra - 1]
    row["nakshatra_match"] = swe_nakshatra == ours["nakshatra_index"]
    if not row["nakshatra_match"]:
        row["warnings"].append(
            f"nakshatra: ours {ours['nakshatra']}, Swiss {row['swe_nakshatra']}"
        )
    # The archive counts the day Panchak *begins* as Panchak, when the Moon
    # enters Dhanishta after sunrise but before the next one. Compare like with
    # like instead of flagging that definition as a disagreement.
    swe_panchak = swe_nakshatra >= panchang.PANCHAK_FROM
    if not swe_panchak:
        next_sunrise = _sunrise_jd(day + timedelta(days=1))
        if next_sunrise is not None:
            swe_panchak = _nakshatra_index(next_sunrise) >= panchang.PANCHAK_FROM
    row["ours_panchak"] = bool(ours["panchak"])
    row["swe_panchak"] = bool(swe_panchak)
    row["panchak_match"] = swe_panchak == bool(ours["panchak"])
    if not row["panchak_match"]:
        row["warnings"].append(
            f"Panchak: ours {row['ours_panchak']}, Swiss {row['swe_panchak']}"
        )
    return row


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
def _markdown(rows: list[dict], window: str, hard: list[dict], warnings: list[dict],
              borderline: list[dict]) -> str:
    lines = [
        "## Swiss Ephemeris cross-check — Srinagar panchang",
        "",
        f"- Window: **{window}**",
        f"- Days checked: **{len(rows)}**",
        f"- Hard tithi mismatches: **{len(hard)}**",
        f"- Borderline sunrise days (tithi changes within "
        f"{BORDERLINE_MINUTES:.0f} min): **{len(borderline)}**",
        f"- Other warnings (sunrise, month, Adhik, nakshatra, Panchak): **{len(warnings)}**",
        "",
    ]
    if hard:
        lines += ["### Hard mismatches", "", "| Date | Ours | Swiss | Detail |", "| --- | --- | --- | --- |"]
        for row in hard:
            lines.append(
                f"| {row['date']} | {row.get('ours_tithi', '—')} | "
                f"{row.get('swe_tithi', '—')} | {'; '.join(row['issues'])} |"
            )
        lines.append("")
    if borderline:
        lines += ["### Borderline sunrise days", "", "| Date | Ours | Swiss | Minutes from sunrise |",
                  "| --- | --- | --- | --- |"]
        for row in borderline:
            lines.append(
                f"| {row['date']} | {row.get('ours_tithi', '—')} | "
                f"{row.get('swe_tithi', '—')} | {row.get('boundary_minutes', '—')} |"
            )
        lines.append("")
    if warnings:
        lines += ["### Other warnings", "", "| Date | Warning |", "| --- | --- |"]
        for row in warnings[:60]:
            lines.append(f"| {row['date']} | {'; '.join(row['warnings'])} |")
        if len(warnings) > 60:
            lines.append(f"| … | {len(warnings) - 60} more days |")
        lines.append("")
    if not (hard or borderline or warnings):
        lines += ["No mismatch, no borderline sunrise and no warning in this window.", ""]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=35,
                        help="days from today (default 35)")
    parser.add_argument("--year", type=int, default=None,
                        help="audit a whole calendar year instead")
    parser.add_argument("--start", type=str, default=None,
                        help="first date, YYYY-MM-DD (with --days)")
    parser.add_argument("--json", action="store_true", help="print JSON to stdout")
    parser.add_argument("--markdown-out", type=str, default=None,
                        help="write the markdown report to this path")
    args = parser.parse_args(argv)

    if not setup():
        print(
            "pyswisseph is not installed. Install it with:\n"
            "  python -m pip install pyswisseph\n"
            "It must NOT be added to requirements.txt.",
            file=sys.stderr,
        )
        return 2

    if args.year:
        first = date(args.year, 1, 1)
        last = date(args.year, 12, 31)
        window = str(args.year)
    else:
        first = (date.fromisoformat(args.start) if args.start
                 else datetime.now(IST).date())
        last = first + timedelta(days=max(1, args.days) - 1)
        window = f"{first.isoformat()} → {last.isoformat()}"

    rows = []
    day = first
    while day <= last:
        rows.append(compare_day(day))
        day += timedelta(days=1)

    hard = [row for row in rows if row["hard"]]
    borderline = [row for row in rows if row["borderline"]]
    warnings = [row for row in rows if row["warnings"] and not row["borderline"]]

    report = _markdown(rows, window, hard, warnings, borderline)
    if args.markdown_out:
        Path(args.markdown_out).write_text(report + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps({
            "window": window,
            "checked": len(rows),
            "hard_mismatches": hard,
            "borderline": borderline,
            "warnings": warnings,
            "rows": rows,
        }, indent=2, ensure_ascii=False))
    else:
        print(report)
        print(
            f"\nSummary: {len(rows)} days · {len(hard)} hard · "
            f"{len(borderline)} borderline · {len(warnings)} other warnings"
        )
    return 1 if hard else 0


if __name__ == "__main__":
    raise SystemExit(main())
