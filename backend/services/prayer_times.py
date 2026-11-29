"""STUDY OS — Astronomical Prayer Times Engine (Zero Hardcoded Times).

Uses standard NOAA / PrayTimes solar position equations for any latitude,
longitude, timezone, date, and calculation method (Kuwait, Egyptian, UmmAlQura,
MWL, ISNA, Karachi). Optionally syncs with AlAdhan API when PRAYER_ONLINE_SYNC=true.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from backend.config import settings

# Calculation methods: (fajr_angle, isha_angle_or_none, isha_minutes_after_maghrib_or_none, label_ar)
CALCULATION_METHODS: dict[str, dict[str, Any]] = {
    "Kuwait": {
        "fajr": 18.0,
        "isha_angle": 17.5,
        "isha_minutes": None,
        "label_ar": "دولة الكويت (وزارة الأوقاف)",
        "aladhan_id": 9,
    },
    "Egyptian": {
        "fajr": 19.5,
        "isha_angle": 17.5,
        "isha_minutes": None,
        "label_ar": "الهيئة المصرية العامة للمساحة",
        "aladhan_id": 5,
    },
    "UmmAlQura": {
        "fajr": 18.5,
        "isha_angle": None,
        "isha_minutes": 90,
        "label_ar": "أم القرى (مكة المكرمة)",
        "aladhan_id": 4,
    },
    "MWL": {
        "fajr": 18.0,
        "isha_angle": 17.0,
        "isha_minutes": None,
        "label_ar": "رابطة العالم الإسلامي",
        "aladhan_id": 3,
    },
    "ISNA": {
        "fajr": 15.0,
        "isha_angle": 15.0,
        "isha_minutes": None,
        "label_ar": "الجمعية الإسلامية لأمريكا الشمالية",
        "aladhan_id": 2,
    },
    "Karachi": {
        "fajr": 18.0,
        "isha_angle": 18.0,
        "isha_minutes": None,
        "label_ar": "جامعة العلوم الإسلامية بكراتشي",
        "aladhan_id": 1,
    },
}

PRESET_CITIES: list[dict[str, Any]] = [
    {"country": "Kuwait", "city": "Kuwait City", "label_ar": "الكويت — مدينة الكويت", "lat": 29.3759, "lng": 47.9774, "tz": "Asia/Kuwait", "method": "Kuwait"},
    {"country": "Egypt", "city": "Cairo", "label_ar": "مصر — القاهرة", "lat": 30.0444, "lng": 31.2357, "tz": "Africa/Cairo", "method": "Egyptian"},
    {"country": "Egypt", "city": "Alexandria", "label_ar": "مصر — الإسكندرية", "lat": 31.2001, "lng": 29.9187, "tz": "Africa/Cairo", "method": "Egyptian"},
    {"country": "Saudi Arabia", "city": "Riyadh", "label_ar": "السعودية — الرياض", "lat": 24.7136, "lng": 46.6753, "tz": "Asia/Riyadh", "method": "UmmAlQura"},
    {"country": "Saudi Arabia", "city": "Makkah", "label_ar": "السعودية — مكة المكرمة", "lat": 21.3891, "lng": 39.8579, "tz": "Asia/Riyadh", "method": "UmmAlQura"},
    {"country": "UAE", "city": "Dubai", "label_ar": "الإمارات — دبي", "lat": 25.2048, "lng": 55.2708, "tz": "Asia/Dubai", "method": "MWL"},
]

PRAYER_NAMES_AR = {
    "Fajr": "الفجر",
    "Sunrise": "الشروق",
    "Dhuhr": "الظهر",
    "Asr": "العصر",
    "Maghrib": "المغرب",
    "Isha": "العشاء",
}


def _dtr(deg: float) -> float:
    return math.radians(deg)


def _rtd(rad: float) -> float:
    return math.degrees(rad)


def _fix_angle(a: float) -> float:
    return a - 360.0 * math.floor(a / 360.0)


def _fix_hour(h: float) -> float:
    return h - 24.0 * math.floor(h / 24.0)


def _julian_date(year: int, month: int, day: int) -> float:
    if month <= 2:
        year -= 1
        month += 12
    a = math.floor(year / 100)
    b = 2 - a + math.floor(a / 4)
    return (
        math.floor(365.25 * (year + 4716))
        + math.floor(30.6001 * (month + 1))
        + day
        + b
        - 1524.5
    )


def _sun_position(jd: float) -> tuple[float, float]:
    d = jd - 2451545.0
    g = _fix_angle(357.529 + 0.98560028 * d)
    q = _fix_angle(280.459 + 0.98564736 * d)
    l = _fix_angle(q + 1.915 * math.sin(_dtr(g)) + 0.020 * math.sin(_dtr(2 * g)))
    e = 23.439 - 0.00000036 * d
    ra = _rtd(math.atan2(math.cos(_dtr(e)) * math.sin(_dtr(l)), math.cos(_dtr(l)))) / 15.0
    decl = _rtd(math.asin(math.sin(_dtr(e)) * math.sin(_dtr(l))))
    eqt = q / 15.0 - _fix_hour(ra)
    return decl, eqt


def _sun_angle_time(angle: float, time_guess: float, lat: float, jd: float, ccw: bool) -> float:
    decl, _ = _sun_position(jd + time_guess)
    noon = _mid_day(time_guess, jd)
    num = -math.sin(_dtr(angle)) - math.sin(_dtr(decl)) * math.sin(_dtr(lat))
    den = math.cos(_dtr(decl)) * math.cos(_dtr(lat))
    cos_val = max(-1.0, min(1.0, num / den))
    t = _rtd(math.acos(cos_val)) / 15.0
    return noon + (-t if ccw else t)


def _mid_day(time_guess: float, jd: float) -> float:
    _, eqt = _sun_position(jd + time_guess)
    return _fix_hour(12.0 - eqt)


def _asr_time(factor: float, time_guess: float, lat: float, jd: float) -> float:
    decl, _ = _sun_position(jd + time_guess)
    angle = -_rtd(math.atan(1.0 / (factor + math.tan(abs(_dtr(lat - decl))))))
    return _sun_angle_time(angle, time_guess, lat, jd, ccw=False)


def _format_hhmm(hours_float: float) -> str:
    h_fixed = _fix_hour(hours_float + 0.5 / 60.0)
    hours = int(math.floor(h_fixed))
    minutes = int(math.floor((h_fixed - hours) * 60.0))
    return f"{hours:02d}:{minutes:02d}"


def _timezone_offset_hours(tz_name: str, target_date: date) -> float:
    try:
        tz = ZoneInfo(tz_name)
        dt = datetime(target_date.year, target_date.month, target_date.day, 12, 0, tzinfo=tz)
        offset = dt.utcoffset()
        if offset is not None:
            return offset.total_seconds() / 3600.0
    except Exception:
        pass
    return 3.0  # Asia/Kuwait UTC+3 fallback


def calculate_prayer_times_astronomical(
    target_date: date,
    latitude: float,
    longitude: float,
    timezone_name: str = "Asia/Kuwait",
    method: str = "Kuwait",
    asr_method: str = "Standard",
) -> dict[str, Any]:
    """Compute exact astronomical prayer times for the given date & location."""
    params = CALCULATION_METHODS.get(method, CALCULATION_METHODS["Kuwait"])
    tz_offset = _timezone_offset_hours(timezone_name, target_date)
    jd = _julian_date(target_date.year, target_date.month, target_date.day) - longitude / (15.0 * 24.0)

    # Initial fractional day guesses
    t_fajr = 5.0 / 24.0
    t_sunrise = 6.0 / 24.0
    t_dhuhr = 12.0 / 24.0
    t_asr = 13.0 / 24.0
    t_maghrib = 18.0 / 24.0
    t_isha = 18.0 / 24.0

    asr_factor = 2.0 if asr_method == "Hanafi" else 1.0

    # Two refinement passes for high precision
    for _ in range(2):
        fajr_h = _sun_angle_time(params["fajr"], t_fajr, latitude, jd, ccw=True)
        sunrise_h = _sun_angle_time(0.833, t_sunrise, latitude, jd, ccw=True)
        dhuhr_h = _mid_day(t_dhuhr, jd)
        asr_h = _asr_time(asr_factor, t_asr, latitude, jd)
        maghrib_h = _sun_angle_time(0.833, t_maghrib, latitude, jd, ccw=False)
        if params["isha_minutes"] is not None:
            isha_h = maghrib_h + (params["isha_minutes"] / 60.0)
        else:
            isha_h = _sun_angle_time(params["isha_angle"], t_isha, latitude, jd, ccw=False)
        t_fajr, t_sunrise, t_dhuhr, t_asr, t_maghrib, t_isha = (
            fajr_h / 24.0,
            sunrise_h / 24.0,
            dhuhr_h / 24.0,
            asr_h / 24.0,
            maghrib_h / 24.0,
            isha_h / 24.0,
        )

    shift = tz_offset - longitude / 15.0
    raw = {
        "Fajr": _format_hhmm(fajr_h + shift),
        "Sunrise": _format_hhmm(sunrise_h + shift),
        "Dhuhr": _format_hhmm(dhuhr_h + shift),
        "Asr": _format_hhmm(asr_h + shift),
        "Maghrib": _format_hhmm(maghrib_h + shift),
        "Isha": _format_hhmm(isha_h + shift),
    }

    return {
        "date": target_date.isoformat(),
        "timezone": timezone_name,
        "method": method,
        "method_label_ar": params["label_ar"],
        "source": "Astronomical Solar Calculation (NOAA/PrayTimes)",
        "times": raw,
        "prayers": [
            {
                "key": key,
                "name_ar": PRAYER_NAMES_AR[key],
                "time": raw[key],
                "is_fard": key != "Sunrise",
            }
            for key in ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]
        ],
    }


def get_prayer_times(
    target_date: date,
    latitude: float,
    longitude: float,
    timezone_name: str = "Asia/Kuwait",
    method: str = "Kuwait",
    asr_method: str = "Standard",
) -> dict[str, Any]:
    """Fetch prayer times via AlAdhan if online sync enabled, else astronomical engine."""
    if settings.PRAYER_ONLINE_SYNC:
        method_id = CALCULATION_METHODS.get(method, CALCULATION_METHODS["Kuwait"])["aladhan_id"]
        try:
            resp = httpx.get(
                f"https://api.aladhan.com/v1/timings/{target_date.strftime('%d-%m-%Y')}",
                params={
                    "latitude": latitude,
                    "longitude": longitude,
                    "method": method_id,
                    "school": 1 if asr_method == "Hanafi" else 0,
                },
                timeout=3.5,
            )
            if resp.status_code == 200:
                timings = resp.json()["data"]["timings"]
                raw = {
                    k: timings[k][:5]
                    for k in ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]
                }
                return {
                    "date": target_date.isoformat(),
                    "timezone": timezone_name,
                    "method": method,
                    "method_label_ar": CALCULATION_METHODS.get(method, CALCULATION_METHODS["Kuwait"])["label_ar"],
                    "source": "AlAdhan API",
                    "times": raw,
                    "prayers": [
                        {
                            "key": key,
                            "name_ar": PRAYER_NAMES_AR[key],
                            "time": raw[key],
                            "is_fard": key != "Sunrise",
                        }
                        for key in ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]
                    ],
                }
        except Exception:
            pass

    return calculate_prayer_times_astronomical(
        target_date=target_date,
        latitude=latitude,
        longitude=longitude,
        timezone_name=timezone_name,
        method=method,
        asr_method=asr_method,
    )
