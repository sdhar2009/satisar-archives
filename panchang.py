"""
True Srinagar panchang — the astronomy behind every tithi the archive prints.

Why this module exists
----------------------
The calendar used to estimate tithis with a mean synodic month counted from a
fixed epoch and evaluated at midnight, and it counted lunar months by walking
twelve names from Chaitra. Both are wrong in ways that show up on the page:

* A mean synodic month ignores the real (and uneven) speed of the moon, so the
  phase is right on average and wrong by hours on any given day. Evaluating it
  at 00:00 IST rather than at sunrise moves every label back another day. That
  combination printed Krishna Chaturdashi on 8 December 2026 (the Amavasya
  sunrise) and Amavasya on the 9th (which is Shukla Pratipada).
* Counting lunations never notices an intercalary month, so after the Adhik
  Jyeshtha of 2026 every month name ran one place ahead — December was called
  Pausha while it was still Margashirsha.

What is computed here
---------------------
* The apparent geocentric longitude of the Sun (Meeus, ch. 25) and of the Moon
  (Meeus, ch. 47, principal terms), in TT.
* Srinagar sunrise (34.0837 N, 74.7973 E) by the standard NOAA iteration.
* The tithi at sunrise: the udaya tithi, which is what a panchang prints, with
  its true start and end instants in IST.
* The lunar month from true new moons and true sidereal solar ingresses, so an
  Adhik month is the lunation that contains no sankranti, and the Purnimanta
  name follows the fortnight rather than a running count.
* Kshaya tithis — a tithi that begins after one sunrise and ends before the
  next — are named as such instead of being silently shifted.

Accuracy: the Sun to about 0.01°, the Moon to about 0.02–0.03°, which puts a
tithi boundary within a few minutes of the published panchang. That is far
inside the margin that decides which tithi a sunrise falls in.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

# Srinagar, and the clock the archive prints in.
LATITUDE = 34.0837
LONGITUDE = 74.7973
IST = timezone(timedelta(hours=5, minutes=30))
IST_OFFSET_DAYS = 5.5 / 24.0

SYNODIC_MONTH = 29.530588853
TITHI_ARC = 12.0  # degrees of elongation per tithi

TITHI_NAMES = [
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi",
    "Saptami", "Ashtami", "Navami", "Dashami", "Ekadashi", "Dwadashi",
    "Trayodashi", "Chaturdashi", "Purnima",
    "Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami", "Shashthi",
    "Saptami", "Ashtami", "Navami", "Dashami", "Ekadashi", "Dwadashi",
    "Trayodashi", "Chaturdashi", "Amavasya",
]

# Mesha … Meena. The month that begins at each ingress, amanta.
RASHI_MONTHS = [
    "Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shraavana", "Bhadrapada",
    "Ashwin", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna",
]
# The archive writes Shravana; keep one spelling in the output.
MONTH_SPELLINGS = {"Shraavana": "Shravana"}


def _norm_deg(value: float) -> float:
    return value % 360.0


def _sin(deg: float) -> float:
    return math.sin(math.radians(deg))


def _cos(deg: float) -> float:
    return math.cos(math.radians(deg))


# --------------------------------------------------------------------------
# Time scales
# --------------------------------------------------------------------------
def julian_day(moment: datetime) -> float:
    """Julian Day from an aware or naive datetime treated as UTC."""
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
    y, m = moment.year, moment.month
    day = (
        moment.day
        + (moment.hour + (moment.minute + (moment.second + moment.microsecond / 1e6) / 60.0) / 60.0) / 24.0
    )
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return (
        math.floor(365.25 * (y + 4716))
        + math.floor(30.6001 * (m + 1))
        + day
        + b
        - 1524.5
    )


def datetime_from_jd(jd: float, tz=IST) -> datetime:
    """Inverse of julian_day, returned in the given zone (IST by default)."""
    z = math.floor(jd + 0.5)
    f = (jd + 0.5) - z
    if z < 2299161:
        a = z
    else:
        alpha = math.floor((z - 1867216.25) / 36524.25)
        a = z + 1 + alpha - math.floor(alpha / 4)
    b = a + 1524
    c = math.floor((b - 122.1) / 365.25)
    d = math.floor(365.25 * c)
    e = math.floor((b - d) / 30.6001)
    day = b - d - math.floor(30.6001 * e) + f
    month = e - 1 if e < 14 else e - 13
    year = c - 4716 if month > 2 else c - 4715
    whole = math.floor(day)
    frac = day - whole
    seconds = frac * 86400.0
    base = datetime(year, month, int(whole), tzinfo=timezone.utc)
    return (base + timedelta(seconds=seconds)).astimezone(tz)


def _deltat_seconds(year: float) -> float:
    """TT − UT. Around 69 s in the 2020s; the difference never decides a tithi."""
    return 69.0 + (year - 2026.0) * 0.6


def _jd_tt(jd_ut: float) -> float:
    year = 2000.0 + (jd_ut - 2451545.0) / 365.25
    return jd_ut + _deltat_seconds(year) / 86400.0


# --------------------------------------------------------------------------
# Sun and Moon
# --------------------------------------------------------------------------
def sun_longitude(jd_tt: float) -> float:
    """Apparent geocentric longitude of the Sun, degrees (Meeus ch. 25)."""
    t = (jd_tt - 2451545.0) / 36525.0
    l0 = 280.46646 + 36000.76983 * t + 0.0003032 * t * t
    m = 357.52911 + 35999.05029 * t - 0.0001537 * t * t
    c = (
        (1.914602 - 0.004817 * t - 0.000014 * t * t) * _sin(m)
        + (0.019993 - 0.000101 * t) * _sin(2 * m)
        + 0.000289 * _sin(3 * m)
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    return _norm_deg(true_long - 0.00569 - 0.00478 * _sin(omega))


def moon_longitude(jd_tt: float) -> float:
    """Apparent geocentric longitude of the Moon, degrees (Meeus ch. 47).

    The principal periodic terms are enough: their sum below the cut-off is
    under 0.03°, which is about four minutes of tithi.
    """
    t = (jd_tt - 2451545.0) / 36525.0
    lp = (
        218.3164477 + 481267.88123421 * t - 0.0015786 * t * t
        + t ** 3 / 538841.0 - t ** 4 / 65194000.0
    )
    d = (
        297.8501921 + 445267.1114034 * t - 0.0018819 * t * t
        + t ** 3 / 545868.0 - t ** 4 / 113065000.0
    )
    m = 357.5291092 + 35999.0502909 * t - 0.0001536 * t * t + t ** 3 / 24490000.0
    mp = (
        134.9633964 + 477198.8675055 * t + 0.0087414 * t * t
        + t ** 3 / 69699.0 - t ** 4 / 14712000.0
    )
    f = (
        93.2720950 + 483202.0175233 * t - 0.0036539 * t * t
        - t ** 3 / 3526000.0 + t ** 4 / 863310000.0
    )

    # (sin coefficient, D, M, M', F), in units of 1e-6 degree.
    terms = (
        (6288774, 0, 0, 1, 0),
        (1274027, 2, 0, -1, 0),
        (658314, 2, 0, 0, 0),
        (213618, 0, 0, 2, 0),
        (-185116, 0, 1, 0, 0),
        (-114332, 0, 0, 0, 2),
        (58793, 2, 0, -2, 0),
        (57066, 2, -1, -1, 0),
        (53322, 2, 0, 1, 0),
        (45758, 2, -1, 0, 0),
        (-40923, 0, 1, -1, 0),
        (-34720, 1, 0, 0, 0),
        (-30383, 0, 1, 1, 0),
        (15327, 2, 0, 0, -2),
        (-12528, 0, 0, 1, 2),
        (10980, 0, 0, 1, -2),
        (10675, 4, 0, -1, 0),
        (10034, 0, 0, 3, 0),
        (8548, 4, 0, -2, 0),
        (-7888, 2, 1, -1, 0),
        (-6766, 2, 1, 0, 0),
        (-5163, 1, 0, -1, 0),
        (4987, 1, 1, 0, 0),
        (4036, 2, -1, 1, 0),
        (3994, 2, 0, 2, 0),
        (3861, 4, 0, 0, 0),
        (3665, 2, 0, -3, 0),
        (-2689, 0, 1, -2, 0),
        (-2602, 2, 0, -1, 2),
        (2390, 2, -1, -2, 0),
        (-2348, 1, 0, 1, 0),
        (2236, 2, -2, 0, 0),
        (-2120, 0, 1, 2, 0),
        (-2069, 0, 2, 0, 0),
        (2048, 2, -2, -1, 0),
        (-1773, 2, 0, 1, -2),
        (-1595, 2, 0, 0, 2),
        (1215, 4, -1, -1, 0),
        (-1110, 0, 0, 2, 2),
        (-892, 3, 0, -1, 0),
        (-810, 2, 1, 1, 0),
        (759, 4, -1, -2, 0),
        (-713, 0, 2, -1, 0),
        (-700, 2, 2, -1, 0),
        (691, 2, 1, -2, 0),
        (596, 2, -1, 0, -2),
        (549, 4, 0, 1, 0),
        (537, 0, 0, 4, 0),
        (520, 4, -1, 0, 0),
        (-487, 1, 0, -2, 0),
        (-399, 2, 1, 0, -2),
        (-381, 0, 0, 2, -2),
        (351, 1, 1, 1, 0),
        (-340, 3, 0, -2, 0),
        (330, 4, 0, -3, 0),
        (327, 2, -1, 2, 0),
        (-323, 0, 2, 1, 0),
        (299, 1, 1, -1, 0),
        (294, 2, 0, 3, 0),
    )

    sum_l = 0.0
    for coeff, cd, cm, cmp_, cf in terms:
        sum_l += coeff * _sin(cd * d + cm * m + cmp_ * mp + cf * f)

    # Additive terms for Venus, Jupiter and the flattening of the Earth.
    a1 = 119.75 + 131.849 * t
    a2 = 53.09 + 479264.290 * t
    a3 = 313.45 + 481266.484 * t
    e = 1.0 - 0.002516 * t - 0.0000074 * t * t
    # The larger terms carry the eccentricity factor where M appears.
    correction = 0.0
    for coeff, cd, cm, cmp_, cf in terms:
        if cm == 0:
            continue
        factor = e ** abs(cm)
        correction += coeff * (factor - 1.0) * _sin(
            cd * d + cm * m + cmp_ * mp + cf * f
        )
    sum_l += correction

    sum_l += 3958 * _sin(a1) + 1962 * _sin(lp - f) + 318 * _sin(a2)

    nutation_l = -0.004778 * _sin(125.04 - 1934.136 * t) - 0.0003667 * _sin(
        265.08 + 1335.53 * t
    )
    return _norm_deg(lp + sum_l / 1000000.0 + nutation_l)


def ayanamsa(jd_tt: float) -> float:
    """Lahiri ayanamsa, degrees. 23.853° at J2000, +50.29″ a year."""
    years = (jd_tt - 2451545.0) / 365.25
    return 23.85306 + years * (50.2888 / 3600.0) + (jd_tt - 2451545.0) ** 2 * 1.4e-9


def sidereal_sun_longitude(jd_ut: float) -> float:
    return _norm_deg(sun_longitude(_jd_tt(jd_ut)) - ayanamsa(_jd_tt(jd_ut)))


def elongation(jd_ut: float) -> float:
    """Moon minus Sun, apparent, in degrees, 0 … 360."""
    jd_tt = _jd_tt(jd_ut)
    return _norm_deg(moon_longitude(jd_tt) - sun_longitude(jd_tt))


# --------------------------------------------------------------------------
# Sunrise
# --------------------------------------------------------------------------
def _sun_declination_and_eot(jd_ut: float):
    jd_tt = _jd_tt(jd_ut)
    t = (jd_tt - 2451545.0) / 36525.0
    l0 = _norm_deg(280.46646 + 36000.76983 * t + 0.0003032 * t * t)
    m = 357.52911 + 35999.05029 * t - 0.0001537 * t * t
    e = 0.016708634 - 0.000042037 * t - 0.0000001267 * t * t
    epsilon = 23.0 + 26.0 / 60.0 + 21.448 / 3600.0 - (46.8150 * t) / 3600.0
    y = math.tan(math.radians(epsilon / 2.0)) ** 2
    eq_time = 4.0 * math.degrees(
        y * _sin(2 * l0)
        - 2 * e * _sin(m)
        + 4 * e * y * _sin(m) * _cos(2 * l0)
        - 0.5 * y * y * _sin(4 * l0)
        - 1.25 * e * e * _sin(2 * m)
    )
    app_long = sun_longitude(jd_tt)
    decl = math.degrees(
        math.asin(_sin(epsilon) * _sin(app_long))
    )
    return decl, eq_time


def sunrise_jd(day: date) -> float | None:
    """Julian Day (UT) of sunrise in Srinagar. None when the sun never rises."""
    # First guess: 06:00 IST on the day.
    jd = julian_day(datetime(day.year, day.month, day.day, 0, 30)) - IST_OFFSET_DAYS + 0.25
    for _ in range(3):
        decl, eq_time = _sun_declination_and_eot(jd)
        cos_ha = (
            math.cos(math.radians(90.833))
            - _sin(LATITUDE) * _sin(decl)
        ) / (_cos(LATITUDE) * _cos(decl))
        if cos_ha < -1.0 or cos_ha > 1.0:
            return None
        hour_angle = math.degrees(math.acos(cos_ha))
        solar_noon = 720.0 - 4.0 * LONGITUDE - eq_time  # minutes after 00:00 UT
        jd = (
            julian_day(datetime(day.year, day.month, day.day))
            + (solar_noon - 4.0 * hour_angle) / 1440.0
        )
    return jd


def sunrise(day: date) -> datetime:
    jd = sunrise_jd(day)
    if jd is None:
        # Srinagar never has a polar day; keep a sane fallback for odd inputs.
        return datetime(day.year, day.month, day.day, 7, 0, tzinfo=IST)
    return datetime_from_jd(jd, IST)


def sunset(day: date) -> datetime:
    jd_sr = sunrise_jd(day)
    jd = julian_day(datetime(day.year, day.month, day.day, 0, 30)) - IST_OFFSET_DAYS + 0.25
    for _ in range(3):
        decl, eq_time = _sun_declination_and_eot(jd)
        cos_ha = (
            math.cos(math.radians(90.833))
            - _sin(LATITUDE) * _sin(decl)
        ) / (_cos(LATITUDE) * _cos(decl))
        if cos_ha < -1.0 or cos_ha > 1.0:
            break
        hour_angle = math.degrees(math.acos(cos_ha))
        solar_noon = 720.0 - 4.0 * LONGITUDE - eq_time
        jd = (
            julian_day(datetime(day.year, day.month, day.day))
            + (solar_noon + 4.0 * hour_angle) / 1440.0
        )
    return datetime_from_jd(jd, IST)


# --------------------------------------------------------------------------
# Tithi
# --------------------------------------------------------------------------
def tithi_index(elong: float) -> int:
    return int(math.floor(_norm_deg(elong) / TITHI_ARC)) + 1


def tithi_name(index: int) -> str:
    return TITHI_NAMES[max(1, min(30, index)) - 1]


def paksha_of(index: int) -> str:
    return "Shukla" if index <= 15 else "Krishna"


NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni",
    "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha",
    "Jyeshtha", "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana",
    "Dhanishta", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada",
    "Revati",
]
# Dhanishta through Revati — the five in which Panchak is observed.
PANCHAK_FROM = 23


NAKSHATRA_ARC = 360.0 / 27.0


def sidereal_moon_longitude(jd_ut: float) -> float:
    jd_tt = _jd_tt(jd_ut)
    return _norm_deg(moon_longitude(jd_tt) - ayanamsa(jd_tt))


def nakshatra_of(jd_ut: float) -> int:
    """Nakshatra number, 1 … 27, from the sidereal Moon."""
    return int(sidereal_moon_longitude(jd_ut) // NAKSHATRA_ARC) + 1


def _solve_nakshatra(target_deg: float, jd_guess: float) -> float:
    """Solve sidereal Moon longitude = target, along its mean 13.176°/day."""
    jd = jd_guess
    for _ in range(10):
        diff = (target_deg - sidereal_moon_longitude(jd) + 180.0) % 360.0 - 180.0
        jd += diff / 13.176
        if abs(diff) < 1e-4:
            break
    return jd


def nakshatra_window(jd_ut: float) -> tuple[float, float, int]:
    """Start, end and index of the nakshatra in force at jd_ut."""
    index = nakshatra_of(jd_ut)
    start = _solve_nakshatra((index - 1) * NAKSHATRA_ARC % 360.0, jd_ut - 0.5)
    end = _solve_nakshatra(index * NAKSHATRA_ARC % 360.0, jd_ut + 0.5)
    return start, end, index


def _solve_elongation(target_deg: float, jd_guess: float) -> float:
    """Newton solve EL(jd) = target, along the moon's ~12.19°/day gain."""
    jd = jd_guess
    for _ in range(12):
        current = elongation(jd)
        diff = (target_deg - current + 180.0) % 360.0 - 180.0
        jd += diff / 12.19075
        if abs(diff) < 1e-4:
            break
    return jd


def tithi_window(jd_ut: float) -> tuple[float, float, int]:
    """Start, end and index of the tithi in force at jd_ut (Julian Days, UT)."""
    index = tithi_index(elongation(jd_ut))
    start_target = (index - 1) * TITHI_ARC % 360.0
    end_target = (index * TITHI_ARC) % 360.0
    start = _solve_elongation(start_target, jd_ut - (elongation(jd_ut) % TITHI_ARC) / 12.19)
    end = _solve_elongation(end_target, jd_ut + (TITHI_ARC - elongation(jd_ut) % TITHI_ARC) / 12.19)
    return start, end, index


def new_moon_near(jd_ut: float) -> float:
    """The true new moon nearest to jd_ut (elongation 0)."""
    guess = jd_ut - (elongation(jd_ut) % 360.0) / 12.19075
    # The modulo above always walks back; correct for the far side of the cycle.
    if (elongation(jd_ut) % 360.0) > 180.0:
        guess += SYNODIC_MONTH
    return _solve_elongation(0.0, guess)


def full_moon_near(jd_ut: float) -> float:
    guess = jd_ut + (180.0 - elongation(jd_ut) % 360.0) / 12.19075
    return _solve_elongation(180.0, guess)


# --------------------------------------------------------------------------
# Lunar months
# --------------------------------------------------------------------------
def _ingress_info(start_jd: float, end_jd: float) -> tuple[int, int | None]:
    """How many sankrantis fall inside a lunation, and the first sign entered.

    The count is taken modulo twelve because the sidereal Sun wraps at 360°:
    the Mesha sankranti (the one that opens Chaitra) is a 359° → 1° crossing,
    and a plain `after > before` test misses it and turns Chaitra into a
    phantom Adhik month.
    """
    before_sign = int(sidereal_sun_longitude(start_jd) // 30) % 12
    after_sign = int(sidereal_sun_longitude(end_jd) // 30) % 12
    crossed = (after_sign - before_sign) % 12
    if crossed == 0:
        return 0, None
    return crossed, (before_sign + 1) % 12


def _lunation_ingress(lunation_start: float) -> tuple[int, int | None]:
    end = new_moon_near(lunation_start + SYNODIC_MONTH + 1.0)
    return _ingress_info(lunation_start, end)


@lru_cache(maxsize=16)
def _named_months_for_year(year: int) -> tuple[dict, ...]:
    """Every lunation touching a calendar year, named once.

    Naming a lunation needs seven new-moon solves, so it is done once per year
    rather than once per day: a five-year observance sweep would otherwise
    solve the same lunations a thousand times.
    """
    jan1 = julian_day(datetime(year, 1, 1))
    start = new_moon_near(jan1)
    if start > jan1:
        start = new_moon_near(jan1 - SYNODIC_MONTH)
    # Two lunations before the year and two after, so every day inside the
    # year can find both its own lunation and the one that follows.
    starts = [start]
    for _ in range(2):
        starts.insert(0, new_moon_near(starts[0] - SYNODIC_MONTH))
    while starts[-1] < jan1 + 400:
        starts.append(new_moon_near(starts[-1] + SYNODIC_MONTH + 1.0))

    ingresses = [_lunation_ingress(s) for s in starts]
    months = []
    for i, s in enumerate(starts):
        end = new_moon_near(s + SYNODIC_MONTH + 1.0)
        crossed, rashi = ingresses[i]
        name = None
        if rashi is not None:
            name = MONTH_SPELLINGS.get(RASHI_MONTHS[rashi], RASHI_MONTHS[rashi])
        months.append({
            "start": s,
            "end": end,
            "rashi": rashi,
            "crossed": crossed,
            "name": name,
            "adhik": False,
            "kshaya": False,
        })

    # A lunation with no sankranti is Adhik: it borrows the following name.
    for i, month in enumerate(months):
        if month["name"] is None:
            following = next(
                (m["name"] for m in months[i + 1:] if m["name"]), None
            )
            month["name"] = following
            month["adhik"] = following is not None
    # Two sankrantis in one lunation is a kshaya (lost) month, which happens
    # roughly every 19 years; keep the first name and mark it instead of
    # silently dropping the second.
    for month in months:
        if month["crossed"] > 1:
            month["kshaya"] = True
    return tuple(months)


def _named_months_around(day: date, span: int = 4) -> list[dict]:
    """Lunations around a date, each with its amanta name and flags."""
    return list(_named_months_for_year(day.year))


@lru_cache(maxsize=8192)
def lunar_month(day: date, jd: float | None = None) -> dict:
    """Purnimanta month, with the amanta name and an Adhik marker.

    `jd` should be the sunrise of the day: the month and the tithi printed
    together must both describe the same instant, or a Purnima sunrise gets
    the name of the month it only reaches at noon.
    """
    if jd is None:
        jd = sunrise_jd(day)
    if jd is None:
        jd = julian_day(datetime(day.year, day.month, day.day, 12))
    months = list(_named_months_for_year(day.year))
    current = None
    for month in months:
        if month["start"] <= jd < month["end"]:
            current = month
            break
    if current is None:
        return {"amanta": None, "name": None, "adhik": False, "kshaya": False}

    index = months.index(current)
    _, _, tithi = tithi_window(jd)
    following = months[index + 1] if index + 1 < len(months) else None

    # Purnimanta: the waxing fortnight keeps the amanta name and the waning
    # fortnight already belongs to the month that follows. Two exceptions come
    # from the fact that an Adhik month is inserted whole:
    #   * the fortnight before an Adhik month stays in the old month, because
    #     the intercalary month has not begun yet;
    #   * the Adhik month itself keeps its name through both fortnights, so it
    #     reads Adhik through its own Purnima instead of flipping at it.
    if current["adhik"]:
        name = current["name"]
        adhik = True
        kshaya = current["kshaya"]
    elif tithi <= 15:
        name = current["name"]
        adhik = False
        kshaya = current["kshaya"]
    else:
        # The waning fortnight belongs to the month that follows. When that
        # month is Adhik, this fortnight is the *regular* (nija) month of the
        # same name: an Adhik Maas is inserted between the nija month's Krishna
        # and Shukla pakshas and is always bounded Amanta-style, Pratipada to
        # Amavasya. So 2-16 May 2026 is regular Jyeshtha Krishna, 17 May - 15
        # June is Adhik Jyeshtha (both fortnights), and 16-30 June is regular
        # Jyeshtha Shukla.
        name = following["name"] if following else current["name"]
        adhik = False
        kshaya = following["kshaya"] if following else False

    return {
        "amanta": current["name"],
        "name": name,
        "adhik": bool(adhik),
        "kshaya": bool(kshaya),
        # The name the amanta month will take after the coming new moon.
        "next": following["name"] if following else None,
    }


# --------------------------------------------------------------------------
# The day's panchang
# --------------------------------------------------------------------------
@lru_cache(maxsize=8192)
def panchang(day: date) -> dict:
    """Everything the archive prints for one Srinagar day.

    Cached because a five-year observance sweep evaluates every date once and
    the grid then asks for the same days again. Treat the result as read-only.
    """
    jd_sr = sunrise_jd(day)
    if jd_sr is None:
        jd_sr = julian_day(datetime(day.year, day.month, day.day, 1, 30))

    start, end, index = tithi_window(jd_sr)
    month = lunar_month(day, jd_sr)

    # A kshaya tithi begins after this sunrise and ends before the next one.
    # The comparison must use the next actual sunrise, not +24 hours: in
    # December the two differ by an hour, which is enough to invent skips.
    tomorrow = day + timedelta(days=1)
    jd_next = sunrise_jd(tomorrow)
    next_index = tithi_index(elongation(jd_next if jd_next is not None else jd_sr + 1.0))
    kshaya = False
    kshaya_index = None
    expected = (index % 30) + 1
    if next_index != index and next_index != expected:
        # The tithi changed but not to the next one: the tithi in between never
        # saw a sunrise (kshaya). A tithi that merely lasts two sunrises
        # (vriddhi) is not a skip and must not be reported as one.
        kshaya_index = expected
        kshaya = True

    # Purnima and Amavasya can be "current" during the day without owning the
    # sunrise — that is what the observance rules care about.
    purnima_through_day = False
    amavasya_through_day = False
    day_start = jd_sr
    day_end = jd_sr + 1.0
    for edge in (15, 30):
        target = (edge - 1) * TITHI_ARC % 360.0
        moment = _solve_elongation(target, day_start + 1.0)
        if day_start <= moment < day_end:
            if edge == 15:
                purnima_through_day = True
            else:
                amavasya_through_day = True
    if index == 15:
        purnima_through_day = True
    if index == 30:
        amavasya_through_day = True

    # Which tithis begin between this sunrise and the next: the day owns a
    # kshaya tithi even though no sunrise ever sees it.
    starts_today = []
    cursor = index
    for _ in range(3):
        moment = _solve_elongation((cursor % 30) * TITHI_ARC % 360.0, day_end - 0.5)
        if day_start <= moment < day_end:
            starts_today.append((cursor % 30) + 1)
        cursor += 1
        if moment >= day_end:
            break

    # Midnight (00:00 IST) on the night that begins this civil day.
    midnight_jd = julian_day(datetime(day.year, day.month, day.day)) - IST_OFFSET_DAYS
    midnight_index = tithi_index(elongation(midnight_jd))
    nak_start, nak_end, nakshatra = nakshatra_window(jd_sr)
    # Panchak is the last five nakshatras, Dhanishta through Revati. A day
    # counts when Panchak holds at sunrise, or when the Moon enters Dhanishta
    # before the next sunrise: the five-day window, not four.
    panchak_through_day = nakshatra >= PANCHAK_FROM
    if not panchak_through_day and nakshatra == PANCHAK_FROM - 1:
        # Panchak begins when the Moon enters Dhanishta: count the day it
        # begins if that is after this sunrise but before the next one.
        panchak_through_day = jd_sr <= nak_end < jd_sr + 1.0
    # The tithi in force at the midnight that closes this civil day: Diwali is
    # kept at nishita, which is that instant and not the sunrise.
    nishita_index = tithi_index(elongation(midnight_jd + 1.0))

    return {
        "date": day.isoformat(),
        "sunrise": datetime_from_jd(jd_sr, IST),
        "sunset": sunset(day),
        "tithi_index": index,
        "tithi_name": tithi_name(index),
        "paksha": paksha_of(index),
        "tithi_start": datetime_from_jd(start, IST),
        "tithi_end": datetime_from_jd(end, IST),
        "lunar_day": tithi_name(index),
        "month": month["name"],
        "amanta_month": month["amanta"],
        "adhik": month["adhik"],
        "month_kshaya": month["kshaya"],
        "tithi_kshaya": kshaya,
        "kshaya_tithi": tithi_name(kshaya_index) if kshaya_index else None,
        "tithi_vriddhi": next_index == index,
        "tithi_starts_today": starts_today,
        "nakshatra_index": nakshatra,
        "nakshatra": NAKSHATRAS[nakshatra - 1],
        "nakshatra_end": datetime_from_jd(nak_end, IST),
        "panchak": panchak_through_day,
        "purnima_today": purnima_through_day,
        "amavasya_today": amavasya_through_day,
        "midnight_tithi_index": midnight_index,
        "midnight_tithi_name": tithi_name(midnight_index),
        "nishita_tithi_index": nishita_index,
    }


def label(day: date) -> str:
    """The line a panchang prints: month, paksha, tithi."""
    info = panchang(day)
    month = info["month"] or ""
    if info["adhik"] and month:
        month = f"{month} (Adhik)"
    return " ".join(part for part in (month, info["paksha"], info["tithi_name"]) if part)
