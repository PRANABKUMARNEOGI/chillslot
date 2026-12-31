"""Thermal weather calculations, Open-Meteo live client, and offline winter baselines."""

from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any

from chillslot.config import BLACK_ICE_TEMP_C, DAMP_COLD_RH_THRESHOLD


@dataclass(frozen=True)
class HourlyWeather:
    hour: int                  # 0..23 local clock
    timestamp: str             # ISO local string YYYY-MM-DDTHH:00
    temp_c: float
    wind_kmh: float
    gust_kmh: float
    rh_pct: float
    precip_mm: float
    wind_chill_c: float
    apparent_temp_c: float
    dew_point_c: float
    black_ice_risk: str        # "low" | "moderate" | "high"
    damp_cold_flag: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WeatherForecast:
    campus_id: str
    target_date: str
    source: str                # "live_open_meteo" | "offline_baseline"
    source_label: str
    scenario: str              # "baseline" | "front_early_90" | "gust_spike" | "damp_drizzle"
    sunrise_min: int
    sunset_min: int
    dusk_cliff_min: int        # minute of day when apparent temp begins steep evening fall
    hourly: list[HourlyWeather]
    notes: str = ""

    def at_minute(self, minute_of_day: int) -> HourlyWeather:
        """Linearly interpolate hourly weather metrics at an arbitrary minute of day."""
        clamped = max(0, min(23 * 60 + 59, int(minute_of_day)))
        h0 = clamped // 60
        h1 = min(23, h0 + 1)
        frac = (clamped - h0 * 60) / 60.0
        a = self.hourly[h0]
        b = self.hourly[h1]

        def lerp(x: float, y: float) -> float:
            return round(x + (y - x) * frac, 1)

        temp_c = lerp(a.temp_c, b.temp_c)
        wind_kmh = lerp(a.wind_kmh, b.wind_kmh)
        gust_kmh = lerp(a.gust_kmh, b.gust_kmh)
        rh_pct = round(max(10.0, min(100.0, a.rh_pct + (b.rh_pct - a.rh_pct) * frac)), 0)
        precip_mm = round(max(0.0, a.precip_mm + (b.precip_mm - a.precip_mm) * frac), 2)
        wc = wind_chill_c(temp_c, wind_kmh)
        app = apparent_temp_c(temp_c, wind_kmh, rh_pct)
        dp = dew_point_c(temp_c, rh_pct)
        return HourlyWeather(
            hour=h0,
            timestamp=f"{self.target_date}T{h0:02d}:{clamped % 60:02d}",
            temp_c=temp_c,
            wind_kmh=wind_kmh,
            gust_kmh=gust_kmh,
            rh_pct=rh_pct,
            precip_mm=precip_mm,
            wind_chill_c=wc,
            apparent_temp_c=app,
            dew_point_c=dp,
            black_ice_risk=classify_black_ice(temp_c, dp, precip_mm, clamped >= self.sunset_min or clamped <= self.sunrise_min),
            damp_cold_flag=(rh_pct >= DAMP_COLD_RH_THRESHOLD and temp_c <= 7.0),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "campus_id": self.campus_id,
            "target_date": self.target_date,
            "source": self.source,
            "source_label": self.source_label,
            "scenario": self.scenario,
            "sunrise_min": self.sunrise_min,
            "sunset_min": self.sunset_min,
            "dusk_cliff_min": self.dusk_cliff_min,
            "notes": self.notes,
            "hourly": [h.to_dict() for h in self.hourly],
        }


def wind_chill_c(temp_c: float, wind_kmh: float) -> float:
    """Environment Canada / NWS Wind Chill Index (valid T <= 10°C, V >= 4.8 km/h)."""
    if temp_c > 10.0 or wind_kmh < 4.8:
        return round(temp_c, 1)
    v_pow = wind_kmh ** 0.16
    wc = 13.12 + 0.6215 * temp_c - 11.37 * v_pow + 0.3965 * temp_c * v_pow
    return round(wc, 1)


def dew_point_c(temp_c: float, rh_pct: float) -> float:
    """Magnus-Tetens approximation for dew point temperature (°C)."""
    rh = max(1.0, min(100.0, rh_pct))
    a, b = 17.625, 243.04
    alpha = (a * temp_c) / (b + temp_c) + math.log(rh / 100.0)
    dp = (b * alpha) / (a - alpha)
    return round(dp, 1)


def apparent_temp_c(temp_c: float, wind_kmh: float, rh_pct: float) -> float:
    """Damp-cold adjusted apparent temperature combining wind chill and conductive humidity loss.

    Standard Steadman apparent temp under-weights raw winter dampness on exposed hands/digits;
    for T <= 6°C and RH >= 72%, we apply a modest conductive chill term (max -2.6°C) derived
    from vapor-saturated air thermal conductivity differences in cool windy corridors.
    """
    wc = wind_chill_c(temp_c, wind_kmh)
    wind_ms = max(0.0, wind_kmh) / 3.6
    # Water vapor pressure (hPa)
    e = (max(0.0, min(100.0, rh_pct)) / 100.0) * 6.105 * math.exp(17.27 * temp_c / (237.7 + temp_c))
    steadman = temp_c + 0.33 * e - 0.70 * wind_ms - 4.00
    base = min(wc, steadman) if temp_c <= 5.0 else steadman
    damp_penalty = 0.0
    if temp_c <= 6.0 and rh_pct >= DAMP_COLD_RH_THRESHOLD:
        rh_excess = (rh_pct - DAMP_COLD_RH_THRESHOLD) / (100.0 - DAMP_COLD_RH_THRESHOLD)
        wind_factor = min(1.3, 0.55 + wind_kmh / 32.0)
        damp_penalty = min(2.6, 2.0 * rh_excess * wind_factor)
    return round(base - damp_penalty, 1)


def classify_black_ice(temp_c: float, dew_point: float, precip_mm: float, is_dark: bool) -> str:
    """Heuristic surface-lot black ice risk level."""
    if temp_c > BLACK_ICE_TEMP_C + 1.5:
        return "low"
    if temp_c <= BLACK_ICE_TEMP_C and (precip_mm >= 0.2 or (abs(temp_c - dew_point) <= 1.8 and is_dark)):
        return "high"
    if temp_c <= BLACK_ICE_TEMP_C + 0.8 and (precip_mm > 0.0 or is_dark or abs(temp_c - dew_point) <= 2.5):
        return "moderate"
    return "low"


def detect_dusk_cliff_min(hourly: list[HourlyWeather], sunset_min: int) -> int:
    """Find when apparent temperature begins dropping sharply toward evening (>= 1.2°C/hr drop)."""
    best = max(15 * 60, sunset_min - 45)
    for h in range(13, 21):
        drop = hourly[h].apparent_temp_c - hourly[min(23, h + 1)].apparent_temp_c
        if drop >= 1.4:
            best = h * 60
            break
    # Never place dusk cliff after sunset + 15 min
    return min(best, sunset_min + 15)


# Offline seasonal winter clinic baselines (January typical harsh-but-realistic days)
OFFLINE_BASELINES: dict[str, dict[str, Any]] = {
    "northwood_msp": {
        "sunrise_min": 7 * 60 + 48,
        "sunset_min": 16 * 60 + 49,
        "notes": "Typical dry continental cold morning with brisk northwest crosswind after 15:00.",
        "temp_c": [
            -11.8, -12.1, -12.4, -12.7, -13.0, -13.1,
            -12.5, -11.4, -9.8, -7.9, -6.1, -4.6,
            -3.5, -2.9, -2.7, -3.4, -4.9, -6.8,
            -8.4, -9.5, -10.3, -10.9, -11.4, -11.8,
        ],
        "wind_kmh": [
            14, 13, 12, 12, 11, 12,
            14, 16, 18, 20, 19, 17,
            15, 16, 18, 22, 26, 28,
            25, 22, 19, 17, 15, 14,
        ],
        "rh_pct": [
            72, 73, 74, 75, 76, 76,
            75, 73, 69, 64, 59, 55,
            53, 52, 54, 58, 64, 70,
            74, 76, 77, 78, 77, 76,
        ],
        "precip_mm": [
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
            0.0, 0.0, 0.0, 0.1, 0.2, 0.1,
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
        ],
    },
    "harbourview_yyz": {
        "sunrise_min": 7 * 60 + 50,
        "sunset_min": 16 * 60 + 56,
        "notes": "Humid lake-effect chill; high RH makes parking decks feel sharper than thermometer reads.",
        "temp_c": [
            -3.2, -3.5, -3.8, -4.0, -4.2, -4.1,
            -3.6, -2.7, -1.5, -0.4, 0.6, 1.3,
            1.8, 1.9, 1.5, 0.6, -0.8, -2.2,
            -3.1, -3.8, -4.2, -4.5, -4.7, -4.8,
        ],
        "wind_kmh": [
            19, 18, 18, 17, 16, 18,
            21, 23, 24, 22, 20, 18,
            17, 19, 23, 27, 30, 31,
            28, 25, 22, 20, 19, 18,
        ],
        "rh_pct": [
            88, 89, 90, 90, 91, 91,
            90, 88, 85, 82, 79, 76,
            74, 75, 78, 83, 88, 91,
            92, 92, 91, 90, 89, 89,
        ],
        "precip_mm": [
            0.2, 0.1, 0.0, 0.0, 0.1, 0.2,
            0.3, 0.2, 0.1, 0.0, 0.0, 0.0,
            0.0, 0.1, 0.3, 0.5, 0.4, 0.2,
            0.1, 0.1, 0.0, 0.0, 0.0, 0.0,
        ],
    },
    "merrimack_bos": {
        "sunrise_min": 7 * 60 + 11,
        "sunset_min": 16 * 60 + 27,
        "notes": "Coastal damp wind with early sunset (16:27) and harbor gusts across open courtyard.",
        "temp_c": [
            -1.4, -1.6, -1.9, -2.1, -2.2, -2.0,
            -1.2, 0.0, 1.3, 2.5, 3.4, 4.1,
            4.5, 4.2, 3.4, 2.0, 0.4, -1.0,
            -1.9, -2.5, -2.9, -3.1, -3.3, -3.4,
        ],
        "wind_kmh": [
            22, 21, 20, 19, 19, 21,
            23, 26, 25, 22, 19, 18,
            19, 21, 25, 29, 32, 30,
            27, 24, 22, 21, 20, 19,
        ],
        "rh_pct": [
            84, 85, 86, 86, 87, 86,
            85, 82, 78, 75, 72, 70,
            71, 74, 79, 85, 89, 90,
            89, 88, 87, 86, 85, 85,
        ],
        "precip_mm": [
            0.0, 0.0, 0.1, 0.1, 0.0, 0.0,
            0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
            0.0, 0.0, 0.2, 0.4, 0.5, 0.3,
            0.1, 0.0, 0.0, 0.0, 0.0, 0.0,
        ],
    },
}


def _build_hourly_rows(
    target_date: str,
    temps: list[float],
    winds: list[float],
    rhs: list[float],
    precips: list[float],
    sunrise_min: int,
    sunset_min: int,
    gusts: list[float] | None = None,
) -> list[HourlyWeather]:
    rows: list[HourlyWeather] = []
    for h in range(24):
        t = round(float(temps[h]), 1)
        w = round(max(0.0, float(winds[h])), 1)
        g = round(max(w, float(gusts[h]) if gusts else w * 1.32), 1)
        rh = round(max(10.0, min(100.0, float(rhs[h]))), 0)
        p = round(max(0.0, float(precips[h])), 2)
        wc = wind_chill_c(t, w)
        app = apparent_temp_c(t, w, rh)
        dp = dew_point_c(t, rh)
        is_dark = (h * 60 + 30) < sunrise_min or (h * 60 + 30) > sunset_min
        rows.append(
            HourlyWeather(
                hour=h,
                timestamp=f"{target_date}T{h:02d}:00",
                temp_c=t,
                wind_kmh=w,
                gust_kmh=g,
                rh_pct=rh,
                precip_mm=p,
                wind_chill_c=wc,
                apparent_temp_c=app,
                dew_point_c=dp,
                black_ice_risk=classify_black_ice(t, dp, p, is_dark),
                damp_cold_flag=(rh >= DAMP_COLD_RH_THRESHOLD and t <= 7.0),
            )
        )
    return rows


def apply_scenario(forecast: WeatherForecast, scenario: str) -> WeatherForecast:
    """Apply deterministic weather-front perturbation for clinic contingency testing."""
    if not scenario or scenario == "baseline":
        return forecast

    temps = [h.temp_c for h in forecast.hourly]
    winds = [h.wind_kmh for h in forecast.hourly]
    gusts = [h.gust_kmh for h in forecast.hourly]
    rhs = [h.rh_pct for h in forecast.hourly]
    precips = [h.precip_mm for h in forecast.hourly]
    note = forecast.notes

    if scenario == "front_early_90":
        # Shift afternoon cooling/wind wave forward by 2 hours and deepen by 2.5°C
        shifted_t = list(temps)
        shifted_w = list(winds)
        shifted_g = list(gusts)
        for h in range(11, 24):
            src = min(23, h + 2)
            shifted_t[h] = temps[src] - (2.5 if h >= 13 else 1.2)
            shifted_w[h] = winds[src] + (8.0 if h >= 12 else 3.0)
            shifted_g[h] = gusts[src] + (11.0 if h >= 12 else 4.0)
        temps, winds, gusts = shifted_t, shifted_w, shifted_g
        note = "Simulated front: afternoon drop arrives ~90 min earlier with stronger gusts."
    elif scenario == "gust_spike":
        winds = [w + 15.0 for w in winds]
        gusts = [g + 22.0 for g in gusts]
        note = "Simulated wind event: sustained winds +15 km/h (+22 km/h gusts) across open lots."
    elif scenario == "damp_drizzle":
        rhs = [min(99.0, r + 16.0) for r in rhs]
        precips = [round(p + (0.6 if 7 <= h <= 19 else 0.3), 2) for h, p in enumerate(precips)]
        note = "Simulated freezing mist: humidity elevated toward saturation; wet-cold and ice risks raised."
    else:
        return forecast

    hourly = _build_hourly_rows(
        forecast.target_date, temps, winds, rhs, precips,
        forecast.sunrise_min, forecast.sunset_min, gusts=gusts,
    )
    cliff = detect_dusk_cliff_min(hourly, forecast.sunset_min)
    return WeatherForecast(
        campus_id=forecast.campus_id,
        target_date=forecast.target_date,
        source=forecast.source,
        source_label=forecast.source_label,
        scenario=scenario,
        sunrise_min=forecast.sunrise_min,
        sunset_min=forecast.sunset_min,
        dusk_cliff_min=cliff,
        hourly=hourly,
        notes=note,
    )


def _parse_hhmm_from_iso(iso_str: str) -> int:
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.hour * 60 + dt.minute
    except ValueError:
        return 16 * 60 + 45


def fetch_open_meteo(
    campus_id: str,
    lat: float,
    lon: float,
    timezone: str,
    target_date: str,
    timeout_s: float = 3.5,
) -> WeatherForecast | None:
    """Fetch hourly forecast from Open-Meteo (free, no API key). Returns None on failure."""
    params = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}",
        "longitude": f"{lon:.4f}",
        "hourly": "temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_gusts_10m",
        "daily": "sunrise,sunset",
        "timezone": timezone,
        "start_date": target_date,
        "end_date": target_date,
    })
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "ChillSlot/0.9 (clinic-scheduler)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        hourly_data = payload["hourly"]
        temps = hourly_data["temperature_2m"][:24]
        rhs = hourly_data["relative_humidity_2m"][:24]
        precips = hourly_data["precipitation"][:24]
        winds = hourly_data["wind_speed_10m"][:24]
        gusts = hourly_data.get("wind_gusts_10m", [w * 1.3 for w in winds])[:24]
        if len(temps) < 24:
            return None
        daily = payload.get("daily", {})
        sunrise_min = _parse_hhmm_from_iso(daily["sunrise"][0]) if daily.get("sunrise") else 7 * 60 + 30
        sunset_min = _parse_hhmm_from_iso(daily["sunset"][0]) if daily.get("sunset") else 16 * 60 + 45
        hourly = _build_hourly_rows(target_date, temps, winds, rhs, precips, sunrise_min, sunset_min, gusts)
        cliff = detect_dusk_cliff_min(hourly, sunset_min)
        return WeatherForecast(
            campus_id=campus_id,
            target_date=target_date,
            source="live_open_meteo",
            source_label="Live · Open-Meteo",
            scenario="baseline",
            sunrise_min=sunrise_min,
            sunset_min=sunset_min,
            dusk_cliff_min=cliff,
            hourly=hourly,
            notes=f"Hourly surface forecast fetched for {target_date} ({timezone}).",
        )
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError, json.JSONDecodeError, OSError):
        return None


def get_offline_forecast(campus_id: str, target_date: str | None = None) -> WeatherForecast:
    """Return deterministic offline winter baseline forecast for a campus."""
    dt_str = target_date or date.today().isoformat()
    base = OFFLINE_BASELINES.get(campus_id, OFFLINE_BASELINES["northwood_msp"])
    hourly = _build_hourly_rows(
        dt_str,
        base["temp_c"],
        base["wind_kmh"],
        base["rh_pct"],
        base["precip_mm"],
        base["sunrise_min"],
        base["sunset_min"],
    )
    cliff = detect_dusk_cliff_min(hourly, base["sunset_min"])
    return WeatherForecast(
        campus_id=campus_id,
        target_date=dt_str,
        source="offline_baseline",
        source_label="Offline Baseline · Jan Climatology",
        scenario="baseline",
        sunrise_min=base["sunrise_min"],
        sunset_min=base["sunset_min"],
        dusk_cliff_min=cliff,
        hourly=hourly,
        notes=base["notes"],
    )
