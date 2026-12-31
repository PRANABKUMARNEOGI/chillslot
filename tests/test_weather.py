from chillslot.weather import (
    apparent_temp_c,
    apply_scenario,
    classify_black_ice,
    get_offline_forecast,
    wind_chill_c,
)


def test_wind_chill_matches_standard_values():
    # At -10°C and 20 km/h wind, NWS/EC wind chill is approximately -17.9°C
    wc = wind_chill_c(-10.0, 20.0)
    assert -18.3 <= wc <= -17.5


def test_wind_chill_passthrough_above_threshold():
    assert wind_chill_c(14.0, 25.0) == 14.0
    assert wind_chill_c(-5.0, 3.0) == -5.0


def test_damp_cold_feels_colder_than_dry_cold():
    dry = apparent_temp_c(1.0, 24.0, 40.0)
    damp = apparent_temp_c(1.0, 24.0, 92.0)
    assert damp < dry


def test_black_ice_risk_classification():
    assert classify_black_ice(6.0, 2.0, 0.5, True) == "low"
    assert classify_black_ice(-0.5, -1.0, 0.4, True) == "high"
    assert classify_black_ice(1.0, -2.0, 0.0, True) == "moderate"


def test_scenario_perturbs_forecast_deterministically():
    base = get_offline_forecast("northwood_msp", "2026-01-15")
    front = apply_scenario(base, "front_early_90")
    gust = apply_scenario(base, "gust_spike")
    assert front.hourly[15].apparent_temp_c < base.hourly[15].apparent_temp_c
    assert gust.hourly[10].wind_kmh == base.hourly[10].wind_kmh + 15.0
