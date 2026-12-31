/* Primary View: Slot Finder & Transit-to-Chair Timing Sheet */

import { renderRewarmingCurveSvg, renderThermalTimelineSvg } from "../charts.js";
import {
  escapeHtml,
  fmtDuration,
  fmtHhmm,
  fmtTemp,
  fmtTempDelta,
  fmtWind,
  gradeTagClass,
  localizeTempText,
  scenarioLabel,
} from "../format.js";

export function renderSlotFinder(container, state, handlers) {
  const { bootstrap, campus, scheduleData, selectedSlotRank, unit, form } = state;
  if (!bootstrap || !campus) return;

  const slots = scheduleData?.slots || [];
  const activeSlot = slots.find((s) => s.rank === selectedSlotRank) || slots[0] || null;
  const forecast = scheduleData?.forecast || null;
  const proto = scheduleData?.protocol || null;
  const originOptions = campus.origins || [];

  const railHtml = `
    <aside class="panel panel-pad rail" aria-label="Scheduling parameters">
      <div class="form-stack">
        <div class="field-row">
          <div class="field">
            <label for="sf-date">Clinic Date</label>
            <input id="sf-date" type="date" class="field-input mono" value="${escapeHtml(form.date)}" />
          </div>
          <div class="field">
            <label for="sf-commute">Drive (min)</label>
            <input id="sf-commute" type="number" min="5" max="120" step="5" class="field-input mono" value="${escapeHtml(form.commute_min)}" />
          </div>
        </div>

        <div class="field">
          <label for="sf-patient">Patient Profile (Optional)</label>
          <select id="sf-patient" class="field-select">
            <option value="">Unlinked / New Visit (0.0m offset)</option>
            ${bootstrap.patients
              .map(
                (p) =>
                  `<option value="${escapeHtml(p.patient_code)}" ${form.patient_code === p.patient_code ? "selected" : ""}>${escapeHtml(p.patient_code)} · ${escapeHtml(p.display_label)} (${p.calibrated_offset_min >= 0 ? "+" : ""}${p.calibrated_offset_min.toFixed(1)}m)</option>`
              )
              .join("")}
          </select>
        </div>

        <div class="field">
          <label for="sf-protocol">Infusion Protocol</label>
          <select id="sf-protocol" class="field-select">
            ${bootstrap.protocols
              .map(
                (p) =>
                  `<option value="${escapeHtml(p.id)}" ${form.protocol === p.id ? "selected" : ""}>${escapeHtml(p.code)} — ${p.chair_min}m chair</option>`
              )
              .join("")}
          </select>
        </div>

        <div class="field">
          <label for="sf-access">Vascular Access Type</label>
          <select id="sf-access" class="field-select">
            ${bootstrap.access_profiles
              .map(
                (a) =>
                  `<option value="${escapeHtml(a.id)}" ${form.access_type === a.id ? "selected" : ""}>${escapeHtml(a.label)}</option>`
              )
              .join("")}
          </select>
        </div>

        <div class="field">
          <label for="sf-origin">Arrival Entry Point</label>
          <select id="sf-origin" class="field-select">
            ${originOptions
              .map(
                (o) =>
                  `<option value="${escapeHtml(o.id)}" ${form.origin === o.id ? "selected" : ""}>${escapeHtml(o.label)}</option>`
              )
              .join("")}
          </select>
        </div>

        <div class="field">
          <label for="sf-route">Corridor Priority</label>
          <select id="sf-route" class="field-select">
            ${bootstrap.route_profiles
              .map(
                (r) =>
                  `<option value="${escapeHtml(r.id)}" ${form.route_profile === r.id ? "selected" : ""}>${escapeHtml(r.label)}</option>`
              )
              .join("")}
          </select>
        </div>

        <div class="check-list">
          <label class="check-item"><input type="checkbox" id="sf-raynauds" ${form.raynauds ? "checked" : ""} /> Raynaud's / digit vasospasm</label>
          <label class="check-item"><input type="checkbox" id="sf-oxali" ${form.oxaliplatin ? "checked" : ""} /> Oxaliplatin cold dysesthesia</label>
          <label class="check-item"><input type="checkbox" id="sf-mobility" ${form.mobility_assist ? "checked" : ""} /> Step-free / mobility assist</label>
          <label class="check-item"><input type="checkbox" id="sf-pharm" ${form.include_pharmacy ? "checked" : ""} /> Include discharge pharmacy</label>
        </div>

        <div class="field">
          <label for="sf-wx-mode">Weather Data Source</label>
          <select id="sf-wx-mode" class="field-select">
            <option value="offline" ${form.weather_mode === "offline" ? "selected" : ""}>Offline Jan Climatology (reproducible)</option>
            <option value="auto" ${form.weather_mode === "auto" ? "selected" : ""}>Live Open-Meteo (fallback offline)</option>
          </select>
        </div>

        <div class="divider"></div>
        <p class="rail-note">
          ${proto ? `<strong>${escapeHtml(proto.code)}:</strong> ${escapeHtml(proto.notes)}` : ""}
        </p>
      </div>
    </aside>
  `;

  if (!activeSlot || !forecast) {
    container.innerHTML = `
      <div class="page-header">
        <div>
          <h1>Infusion Window Planner</h1>
          <p>${escapeHtml(campus.name)} · ${escapeHtml(campus.city)}, ${escapeHtml(campus.region)}</p>
        </div>
      </div>
      <div class="planner-grid">
        ${railHtml}
        <div class="panel panel-pad"><p>No valid chair windows fit inside operating hours for these settings.</p></div>
      </div>
    `;
    bindFormEvents(container, state, handlers);
    return;
  }

  const bp = activeSlot.buffer_plan;
  const duskTagClass =
    activeSlot.dusk_margin_min >= 45 ? "tag-ok" : activeSlot.dusk_margin_min >= 15 ? "tag-warn" : "tag-risk";
  const tugTagClass =
    activeSlot.door_tug_score >= 5.5 ? "tag-risk" : activeSlot.door_tug_score >= 3.0 ? "tag-warn" : "tag-ok";

  const mainHtml = `
    <div class="main-stack">
      <!-- Selected Slot Summary Strip -->
      <article class="panel summary-strip">
        <div class="summary-top">
          <div class="summary-headline">
            <div class="summary-kicker">
              <span class="tag ${gradeTagClass(activeSlot.grade)}">Rank #${activeSlot.rank} · ${escapeHtml(activeSlot.grade)}</span>
              <span class="mono">Score ${activeSlot.score.toFixed(1)}/100</span>
              <span class="tag ${duskTagClass}">Dusk margin ${activeSlot.dusk_margin_min >= 0 ? "+" : ""}${activeSlot.dusk_margin_min}m</span>
            </div>
            <h2 class="summary-title">${activeSlot.arrive_origin_hhmm} arrival → ${activeSlot.exit_building_hhmm} exit</h2>
          </div>

          <div class="summary-actions">
            <button type="button" class="btn btn-primary" id="btn-hold-slot">Hold on Clinic Board</button>
            <button type="button" class="btn" id="btn-export-ics">Download .ics</button>
            <button type="button" class="btn" id="btn-print-card">Print Visit Card</button>
          </div>
        </div>

        <div class="journey-bar">
          <div class="journey-step">
            <span class="journey-label">Leave Home</span>
            <span class="journey-time">${activeSlot.leave_home_hhmm}</span>
            <span class="journey-detail">Pre-warm cabin / mitts</span>
          </div>
          <div class="journey-step">
            <span class="journey-label">Reach Curb / Lot</span>
            <span class="journey-time">${activeSlot.arrive_origin_hhmm}</span>
            <span class="journey-detail">Feels ${fmtTemp(activeSlot.arrival_apparent_c, unit)} · ${fmtDuration(activeSlot.inbound_route.outdoor_sec)} out</span>
          </div>
          <div class="journey-step is-hold">
            <span class="journey-label">Warm Buffer Hold</span>
            <span class="journey-time">${activeSlot.alcove_start_hhmm}–${activeSlot.lab_start_hhmm}</span>
            <span class="journey-detail">${activeSlot.hold_min} min (${escapeHtml(campus.hold_alcove_name)})</span>
          </div>
          <div class="journey-step">
            <span class="journey-label">Access / Chair</span>
            <span class="journey-time">${activeSlot.access_start_hhmm}</span>
            <span class="journey-detail">Chair ${activeSlot.infusion_start_hhmm}–${activeSlot.infusion_end_hhmm}</span>
          </div>
          <div class="journey-step">
            <span class="journey-label">Target Exit</span>
            <span class="journey-time">${activeSlot.exit_building_hhmm}</span>
            <span class="journey-detail">Feels ${fmtTemp(activeSlot.exit_apparent_c, unit)} · ice: ${escapeHtml(activeSlot.exit_black_ice)}</span>
          </div>
        </div>

        <div class="metrics-inline">
          <span class="metric-pair">Doorway drop <strong>${fmtTempDelta(bp.raw_drop_c, unit)}</strong></span>
          <span class="metric-pair">Cold load <strong>${bp.cold_load_index.toFixed(0)}/100</strong></span>
          <span class="metric-pair">Door-tug strain <strong class="${tugTagClass === "tag-risk" ? "" : ""}">${activeSlot.door_tug_score.toFixed(1)}/10</strong></span>
          <span class="metric-pair">Arrival wind <strong>${fmtWind(activeSlot.arrival_wind_kmh, unit)}</strong></span>
          <span class="metric-pair">RH <strong>${Math.round(activeSlot.arrival_rh_pct)}%</strong></span>
          <span class="metric-pair">Calibration offset <strong>${bp.calibrated_offset_min >= 0 ? "+" : ""}${bp.calibrated_offset_min.toFixed(1)}m</strong></span>
        </div>

        ${activeSlot.route_warnings.length
          ? `<div class="warning-strip">${activeSlot.route_warnings.map((w) => `<div>• ${escapeHtml(w)}</div>`).join("")}</div>`
          : ""}
      </article>

      <!-- 24h Thermal Timeline -->
      <article class="panel">
        <div class="panel-head">
          <div>
            <h3 class="panel-title">Daytime Thermal Curve &amp; Selected Visit Window</h3>
            <span class="panel-sub">${escapeHtml(forecast.notes)}</span>
          </div>
          <div class="chart-legend">
            <span class="legend-swatch"><span class="swatch-line" style="background:#2f5a7b"></span>Air temp</span>
            <span class="legend-swatch"><span class="swatch-line" style="background:#1a4d4f"></span>Damp apparent</span>
            <span class="legend-swatch"><span class="swatch-box" style="background:#c67b21"></span>Warm hold</span>
            <span class="legend-swatch"><span class="swatch-box" style="background:#1a4d4f"></span>Infusion</span>
            <span class="legend-swatch"><span class="swatch-line" style="background:#9b2f26"></span>Dusk cliff</span>
          </div>
        </div>
        <div class="chart-wrap">
          ${renderThermalTimelineSvg(forecast, activeSlot, unit)}
        </div>
      </article>

      <!-- Split Row: Rewarming Curve + Ranked Slots Table -->
      <div class="split-two">
        <article class="panel">
          <div class="panel-head">
            <div>
              <h3 class="panel-title">Peripheral Rewarming Model</h3>
              <span class="panel-sub">Base ${bp.base_hold_min}m ${bp.calibrated_offset_min !== 0 ? `${bp.calibrated_offset_min >= 0 ? "+" : ""}${bp.calibrated_offset_min.toFixed(1)}m cal ` : ""}→ <strong>${bp.recommended_hold_min}m hold</strong></span>
            </div>
            <span class="tag tag-${bp.risk_band}">${escapeHtml(bp.risk_band)} load</span>
          </div>
          <div class="chart-wrap">
            ${renderRewarmingCurveSvg(bp, campus.hold_alcove_name)}
          </div>
        </article>

        <article class="panel">
          <div class="panel-head">
            <div>
              <h3 class="panel-title">Ranked Infusion Windows</h3>
              <span class="panel-sub">${scheduleData.total_candidates_evaluated} slots evaluated · click a row to inspect</span>
            </div>
            <span class="tag tag-neutral">${forecast.source === "live_open_meteo" ? "Live" : "Baseline"}</span>
          </div>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Arrive</th>
                  <th>Hold</th>
                  <th>Access</th>
                  <th>Exit</th>
                  <th>Dusk</th>
                  <th>Score</th>
                </tr>
              </thead>
              <tbody>
                ${slots
                  .slice(0, 8)
                  .map(
                    (s) => `
                    <tr class="is-clickable ${s.rank === activeSlot.rank ? "is-selected" : ""}" data-slot-rank="${s.rank}">
                      <td class="mono">${s.rank}</td>
                      <td class="mono"><strong>${s.arrive_origin_hhmm}</strong></td>
                      <td class="mono">${s.hold_min}m</td>
                      <td class="mono">${s.access_start_hhmm}</td>
                      <td class="mono">${s.exit_building_hhmm}</td>
                      <td class="mono">${s.dusk_margin_min >= 0 ? "+" : ""}${s.dusk_margin_min}m</td>
                      <td><span class="tag ${gradeTagClass(s.grade)} mono">${s.score.toFixed(0)}</span></td>
                    </tr>
                  `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </article>
      </div>

      <!-- Practical Transit Prep Checklist + Route Summary -->
      <article class="panel panel-pad">
        <div style="display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; margin-bottom:10px;">
          <div>
            <h3 class="panel-title">Transit-to-Chair Preparation</h3>
            <span class="panel-sub">
              Inbound path: ${activeSlot.inbound_route.segments.map((s) => escapeHtml(s.dst_label)).join(" → ")}
              (${fmtDuration(activeSlot.inbound_route.total_walk_sec)} walk, ${fmtDuration(activeSlot.inbound_route.outdoor_sec)} outdoors)
            </span>
          </div>
          <button type="button" class="btn btn-sm" id="btn-open-corridor">Inspect on Corridor Map</button>
        </div>
        <ul class="checklist">
          ${bp.prep_steps.map((step) => `<li>${escapeHtml(localizeTempText(step, unit))}</li>`).join("")}
        </ul>
      </article>
    </div>
  `;

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Infusion Window Planner</h1>
        <p>${escapeHtml(campus.name)} · ${escapeHtml(campus.city)}, ${escapeHtml(campus.region)} · Sunrise ${fmtHhmm(forecast.sunrise_min)}, Sunset ${fmtHhmm(forecast.sunset_min)}, Dusk cliff ${fmtHhmm(forecast.dusk_cliff_min)}</p>
      </div>
      <div class="weather-source-bar">
        <span class="tag ${forecast.source === "live_open_meteo" ? "tag-ok" : "tag-neutral"}">${escapeHtml(forecast.source_label)}</span>
        ${forecast.scenario !== "baseline" ? `<span class="tag tag-warn">Scenario: ${escapeHtml(scenarioLabel(forecast.scenario))}</span>` : ""}
      </div>
    </div>
    <div class="planner-grid">
      ${railHtml}
      ${mainHtml}
    </div>
  `;

  bindFormEvents(container, state, handlers);

  container.querySelectorAll("[data-slot-rank]").forEach((row) => {
    row.addEventListener("click", () => {
      handlers.selectSlotRank(Number(row.dataset.slotRank));
    });
  });

  container.querySelector("#btn-hold-slot")?.addEventListener("click", () => handlers.holdSlotOnBoard(activeSlot));
  container.querySelector("#btn-export-ics")?.addEventListener("click", () => handlers.exportIcs(activeSlot));
  container.querySelector("#btn-print-card")?.addEventListener("click", () => handlers.printVisitCard(activeSlot));
  container.querySelector("#btn-open-corridor")?.addEventListener("click", () => {
    handlers.jumpToCorridor(activeSlot.arrive_origin_min, form.origin);
  });
}

function bindFormEvents(container, state, handlers) {
  const mapIds = [
    ["sf-date", "date", "value"],
    ["sf-commute", "commute_min", "value"],
    ["sf-patient", "patient_code", "value"],
    ["sf-protocol", "protocol", "value"],
    ["sf-access", "access_type", "value"],
    ["sf-origin", "origin", "value"],
    ["sf-route", "route_profile", "value"],
    ["sf-wx-mode", "weather_mode", "value"],
    ["sf-raynauds", "raynauds", "checked"],
    ["sf-oxali", "oxaliplatin", "checked"],
    ["sf-mobility", "mobility_assist", "checked"],
    ["sf-pharm", "include_pharmacy", "checked"],
  ];

  for (const [id, key, prop] of mapIds) {
    const el = container.querySelector(`#${id}`);
    if (!el) continue;
    el.addEventListener("change", () => {
      const next = prop === "checked" ? Boolean(el.checked) : el.value;
      handlers.updateForm(key, next);
    });
  }
}
