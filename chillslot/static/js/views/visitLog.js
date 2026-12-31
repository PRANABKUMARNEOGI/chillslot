/* View 4: Post-Visit Line-Access Calibration Log (Transparent Deterministic EMA) */

import { accessShort, escapeHtml, fmtTemp } from "../format.js";

export function renderCalibrationView(container, state, handlers) {
  const { obsData, calPrefill, unit, lastCalResult } = state;
  if (!obsData) {
    container.innerHTML = `<div class="panel panel-pad"><p>Loading calibration history…</p></div>`;
    return;
  }

  const patients = obsData.patients || [];
  const observations = obsData.observations || [];
  const prePatient = calPrefill.patient_code || (patients[0]?.patient_code ?? "");

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Line-Access Calibration Log</h1>
        <p>Record quick post-access observations to adjust a patient's future thermal buffer hold using an inspectable EMA rule.</p>
      </div>
    </div>

    <div class="cal-grid">
      <article class="panel panel-pad">
        <h3 class="panel-title" style="margin-bottom:10px;">Record Post-Access Observation</h3>
        <form id="cal-form" class="form-stack">
          <div class="field">
            <label for="cal-patient">Patient Chart Code</label>
            <select id="cal-patient" class="field-select">
              ${patients
                .map(
                  (p) =>
                    `<option value="${escapeHtml(p.patient_code)}" ${prePatient === p.patient_code ? "selected" : ""}>${escapeHtml(p.patient_code)} · ${escapeHtml(p.display_label)} (offset ${p.calibrated_offset_min >= 0 ? "+" : ""}${p.calibrated_offset_min.toFixed(1)}m)</option>`
                )
                .join("")}
            </select>
          </div>

          <div class="field-row">
            <div class="field">
              <label for="cal-pred">Predicted Hold (m)</label>
              <input id="cal-pred" type="number" min="4" max="30" class="field-input mono" value="${escapeHtml(calPrefill.predicted_hold_min ?? 12)}" required />
            </div>
            <div class="field">
              <label for="cal-obs">Actual Warm-Up (m)</label>
              <input id="cal-obs" type="number" min="0" max="45" class="field-input mono" value="${escapeHtml(calPrefill.observed_warmup_min ?? 14)}" required />
            </div>
          </div>

          <div class="field">
            <label for="cal-temp">Outdoor Apparent Temp (°C)</label>
            <input id="cal-temp" type="number" step="0.5" class="field-input mono" value="${escapeHtml(calPrefill.outdoor_apparent_c ?? -9.5)}" required />
          </div>

          <div class="check-list">
            <label class="check-item"><input type="checkbox" id="cal-stick" checked /> First-stick line access succeeded</label>
            <label class="check-item"><input type="checkbox" id="cal-blanch" /> Visible finger / peripheral blanching (+2.0m)</label>
            <label class="check-item"><input type="checkbox" id="cal-tug" /> Door pull tug felt across port / PICC</label>
          </div>

          <div class="field">
            <label for="cal-note">Brief Nursing Note (optional)</label>
            <input id="cal-note" type="text" class="field-input" placeholder="e.g., Came from north lot; switched to Tunnel T1" />
          </div>

          <button type="submit" class="btn btn-primary">Save &amp; Update Buffer Offset</button>

          <div class="formula-box">
            <strong>Rule:</strong> new_offset = prev + 0.35 × (effective_residual − prev)<br/>
            effective_residual = (obs − pred + miss_stick(3) + blanch(2)) × w_temp<br/>
            Clamped safely between −4.0m and +15.0m. No black-box weights.
          </div>

          ${lastCalResult
            ? `<div class="panel-pad" style="background:var(--pine-tint); border:1px solid var(--pine-border); border-radius:4px; font-size:12px; color:var(--pine);">
                <strong>Updated ${escapeHtml(lastCalResult.observation.patient_code)}:</strong> ${escapeHtml(lastCalResult.calibration.rationale)}
              </div>`
            : ""}
        </form>
      </article>

      <div class="main-stack">
        <article class="panel">
          <div class="panel-head">
            <h3 class="panel-title">Current Patient Thermal Offsets</h3>
            <span class="panel-sub">Automatically applied inside Slot Finder when linked</span>
          </div>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Patient</th>
                  <th>Access</th>
                  <th>Flags</th>
                  <th>Calibrated Offset</th>
                </tr>
              </thead>
              <tbody>
                ${patients
                  .map(
                    (p) => `
                    <tr>
                      <td class="mono"><strong>${escapeHtml(p.patient_code)}</strong></td>
                      <td>${escapeHtml(p.display_label)}</td>
                      <td>${escapeHtml(accessShort(p.access_type))}</td>
                      <td>
                        ${p.raynauds ? `<span class="tag tag-warn">Raynaud</span> ` : ""}
                        ${p.oxaliplatin ? `<span class="tag tag-blue">Oxali</span> ` : ""}
                        ${p.mobility_assist ? `<span class="tag tag-neutral">Step-free</span>` : ""}
                      </td>
                      <td class="mono"><strong>${p.calibrated_offset_min >= 0 ? "+" : ""}${p.calibrated_offset_min.toFixed(1)} min</strong></td>
                    </tr>
                  `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </article>

        <article class="panel">
          <div class="panel-head">
            <h3 class="panel-title">Audit Trail (Recent Observations)</h3>
            <span class="panel-sub">${observations.length} logged event(s)</span>
          </div>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Patient</th>
                  <th>Feels</th>
                  <th>Pred → Obs</th>
                  <th>Outcome</th>
                  <th>Offset Change</th>
                  <th>Note</th>
                </tr>
              </thead>
              <tbody>
                ${observations
                  .map(
                    (o) => `
                    <tr>
                      <td class="mono nowrap">${escapeHtml(o.observed_date)}</td>
                      <td class="mono nowrap"><strong>${escapeHtml(o.patient_code)}</strong></td>
                      <td class="mono">${fmtTemp(o.outdoor_apparent_c, unit)}</td>
                      <td class="mono">${o.predicted_hold_min}m → ${o.observed_warmup_min}m</td>
                      <td>
                        <span class="tag ${o.first_stick_success ? "tag-ok" : "tag-risk"}">${o.first_stick_success ? "1st stick" : "Missed 1st"}</span>
                        ${o.blanching_seen ? `<span class="tag tag-warn">Blanch</span>` : ""}
                        ${o.door_tug_reported ? `<span class="tag tag-risk">Door tug</span>` : ""}
                      </td>
                      <td class="mono">${o.previous_offset_min >= 0 ? "+" : ""}${o.previous_offset_min.toFixed(1)} → <strong>${o.new_offset_min >= 0 ? "+" : ""}${o.new_offset_min.toFixed(1)}m</strong></td>
                      <td style="font-size:12px; color:var(--ink-secondary);">${escapeHtml(o.note || "—")}</td>
                    </tr>
                  `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </article>
      </div>
    </div>
  `;

  container.querySelector("#cal-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    handlers.submitObservation({
      patient_code: container.querySelector("#cal-patient").value,
      predicted_hold_min: Number(container.querySelector("#cal-pred").value),
      observed_warmup_min: Number(container.querySelector("#cal-obs").value),
      outdoor_apparent_c: Number(container.querySelector("#cal-temp").value),
      first_stick_success: Boolean(container.querySelector("#cal-stick").checked),
      blanching_seen: Boolean(container.querySelector("#cal-blanch").checked),
      door_tug_reported: Boolean(container.querySelector("#cal-tug").checked),
      note: container.querySelector("#cal-note").value.trim(),
    });
  });
}
