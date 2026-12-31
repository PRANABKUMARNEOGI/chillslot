# Methodology & Thermal Model Assumptions

ChillSlot deliberately avoids opaque machine learning weights. Every number shown in the interface comes from an explicit, inspectable equation that nursing staff or clinic engineers can read, challenge, and adjust.

## 1. Outdoor Cold & Dampness (`chillslot/weather.py`)

Standard dry-bulb air temperature misstates winter vascular stress across open parking lots and coastal or lake-effect plazas. ChillSlot computes:

1. **NWS / Environment Canada Wind Chill Index** (for $T \le 10^\circ\text{C}$, $V \ge 4.8\,\text{km/h}$):

   $$T_{wc} = 13.12 + 0.6215T - 11.37V^{0.16} + 0.3965TV^{0.16}$$

2. **Dew Point** via the Magnus–Tetens approximation.

3. **Damp-Cold Apparent Temperature**: combines wind chill with Steadman's vapor-pressure apparent temperature. When air temperature is $\le 6^\circ\text{C}$ and relative humidity is $\ge 72\%$, an additional conductive chill penalty (capped at $-2.6^\circ\text{C}$) reflects how damp winter air increases convective/conductive heat loss from exposed hands and wrists.

4. **Black-Ice Risk (`low | moderate | high`)**: flags near-freezing wet or dew-point-convergent surfaces, weighted higher after sunset and before sunrise.

5. **Dusk Cliff**: locates the first hour from 13:00–20:00 where apparent temperature falls by at least $1.4^\circ\text{C}/\text{hr}$, bounded no later than `sunset + 15 min`.

## 2. Thermal Buffer Hold (`chillslot/physiology.py`)

Instead of measuring skin temperature continuously, ChillSlot estimates how deeply a short commute transition cools peripheral vasculature:

1. **Doorway thermal shock**: $\Delta T = \max(0, T_{\text{cabin}} - T_{\text{apparent}})$.
2. **Cold load index** (0–100): scales $\Delta T$ by effective outdoor exposure duration (adjusted for wind exposure factor), access type multiplier (`port_chest`, `picc`, `piv_fragile`, `piv_standard`), damp-cold flag ($\times 1.12$), Raynaud's history ($\times 1.24$), and oxaliplatin cold dysesthesia ($\times 1.16$).
3. **Exponential rewarming inside a warm hold alcove ($22^\circ\text{C}$)**:

   $$R(t) = 1 - (1 - R_0)\,e^{-t / \tau}$$

   The recommended base hold solves for the first minute $t$ where normalized readiness $R(t) \ge 0.86$, plus a 1-minute settle margin for coat/glove removal.
4. **Per-patient calibration offset**: added to the base hold and clamped to `[4, 28]` minutes total.

## 3. Door-Strain & Corridor Cost (`chillslot/routing.py`)

Campus edges encode real architectural winter frictions:
- `outdoor_sec`: unenclosed exposure seconds.
- `wind_exposure`: `0.0` (sealed heated corridor) to `1.0` (open lot or breezeway wind tunnel).
- `ambient_offset_c`: negative offset for enclosed-but-drafty glass skybridges.
- `door_type` & `pull_force_n`: Newtons of shoulder pull force (`auto_slide`: 0 N, `revolving`: 12–15 N, `vestibule_double`: 22–32 N, `heavy_pull`: 58–68 N).
- `step_free` & `iced_surface_risk`.

Four deterministic Dijkstra profiles trade off walk distance against exposure, mechanical door strain on chest ports/PICC lines, and step-free access.

## 4. Transparent Buffer Calibration (`chillslot/calibration.py`)

After line access, nursing staff may record a 4-field observation (`predicted_hold_min`, `observed_warmup_min`, `first_stick_success`, `blanching_seen`, `door_tug_reported`). The patient's offset updates via a bounded exponential moving average:

```text
residual = (obs - pred) + (3.0 if missed_first_stick else 0) + (2.0 if blanching else 0)
effective_residual = residual * (1.0 if apparent_c <= 2.0 else 0.65)
new_offset = clamp(prev + 0.35 * (effective_residual - prev), -4.0, +15.0)
```

Every update writes an immutable audit row to SQLite with the exact rationale string.

## Limitations

- Campus layouts, door pull forces (N), and January offline weather baselines are illustrative reference configurations meant to be replaced with facility measurements during deployment.
- Live weather relies on Open-Meteo point forecasts, which do not resolve micro-scale rooftop downwash between hospital wings.
- Individual cold tolerance varies widely; nursing judgment always supersedes the scheduled buffer hold.
