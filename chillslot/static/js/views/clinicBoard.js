/* View 3: Charge Nurse Thermal Readiness Board */

import {
  accessShort,
  escapeHtml,
  fmtHhmm,
  fmtTemp,
  scenarioLabel,
  statusLabel,
  statusTagClass,
} from "../format.js";

function nextStatus(cur) {
  const chain = [
    ["scheduled", "in_transit", "Mark En Route"],
    ["in_transit", "warm_hold", "Start Warm Hold"],
    ["warm_hold", "ready_for_access", "Clear for Access"],
    ["ready_for_access", "infusing", "Seat & Infuse"],
    ["infusing", "discharge_watch", "Prep Discharge"],
    ["discharge_watch", "departed", "Mark Departed"],
  ];
  const hit = chain.find(([s]) => s === cur);
  return hit ? { status: hit[1], label: hit[2] } : null;
}

export function renderClinicBoard(container, state, handlers) {
  const { boardData, campus, unit, timers } = state;
  if (!boardData || !campus) {
    container.innerHTML = `<div class="panel panel-pad"><p>Loading clinic operations board…</p></div>`;
    return;
  }

  const appts = boardData.appointments || [];
  const advisories = boardData.advisories || [];
  const fc = boardData.forecast;
  const nodeMap = Object.fromEntries((campus.nodes || []).map((n) => [n.id, n]));

  const advisoryHtml = advisories.length
    ? `
      <div class="advisory-bar" role="region" aria-label="Weather front advisories">
        <div>
          <div class="advisory-title">${advisories.length} active bay(s) flagged under "${escapeHtml(scenarioLabel(fc.scenario))}" (dusk cliff ${fmtHhmm(fc.dusk_cliff_min)})</div>
          <ul class="advisory-list">
            ${advisories
              .map(
                (a) =>
                  `<li><strong>${escapeHtml(a.bay)} (${escapeHtml(a.patient_code)}):</strong> ${escapeHtml(a.issues.join(" "))}</li>`
              )
              .join("")}
          </ul>
        </div>
        <button type="button" class="btn btn-primary" id="btn-apply-adv">Apply Recommended Adjustments</button>
      </div>
    `
    : `
      <div class="panel panel-pad" style="margin-bottom:16px; border-color:var(--pine-border); background:var(--pine-tint); color:var(--pine); font-size:12.5px;">
        All active appointments at ${escapeHtml(campus.short_name)} meet thermal buffer and dusk-exit thresholds under the current forecast (${escapeHtml(fc.scenario)}).
      </div>
    `;

  const rowsHtml = appts.length
    ? appts
        .map((a) => {
          const duskMargin = fc.dusk_cliff_min - a.exit_min;
          const duskTag =
            duskMargin >= 40 ? "tag-ok" : duskMargin >= 15 ? "tag-warn" : "tag-risk";
          const adv = advisories.find((x) => x.appointment_id === a.id);
          const next = nextStatus(a.status);
          const origName = nodeMap[a.origin_node]?.short_label || a.origin_node;

          const flags = [];
          if (a.raynauds) flags.push("Raynaud");
          if (a.oxaliplatin) flags.push("Oxali");
          if (a.mobility_assist) flags.push("Step-free");

          // Live countdown widget if in warm_hold
          let holdCell = `<span class="mono">${a.hold_min}m</span>`;
          if (a.status === "warm_hold") {
            const t = timers[a.id];
            const sec = t ? t.remainingSec : a.hold_min * 60;
            const mm = String(Math.floor(sec / 60)).padStart(2, "0");
            const ss = String(sec % 60).padStart(2, "0");
            holdCell = `
              <div class="hold-timer">
                <span class="timer-readout" data-timer-id="${a.id}">${mm}:${ss}</span>
                <button type="button" class="btn btn-sm" data-timer-toggle="${a.id}">${t?.running ? "Pause" : "Start"}</button>
                <button type="button" class="btn btn-sm" data-hold-bump="${a.id}" data-cur-hold="${a.hold_min}">+2m</button>
              </div>
            `;
          }

          return `
            <tr style="${adv ? "background:#fdf6f5;" : ""}">
              <td class="mono nowrap"><strong>${escapeHtml(a.bay)}</strong></td>
              <td>
                <strong>${escapeHtml(a.patient_code)}</strong>
                <div style="font-size:11.5px; color:var(--ink-muted);">${escapeHtml(a.patient_label || "")} · ${escapeHtml(a.protocol_id.toUpperCase())}</div>
              </td>
              <td>
                ${escapeHtml(accessShort(a.access_type))}
                ${flags.length ? `<div style="margin-top:2px; display:flex; gap:4px; flex-wrap:wrap;">${flags.map((f) => `<span class="tag tag-neutral">${escapeHtml(f)}</span>`).join("")}</div>` : ""}
              </td>
              <td>${escapeHtml(origName)}</td>
              <td class="mono nowrap">${a.arrive_hhmm}</td>
              <td>${holdCell}</td>
              <td class="mono nowrap">${a.access_hhmm}</td>
              <td class="mono nowrap">${a.exit_hhmm}</td>
              <td><span class="tag ${duskTag} mono">${duskMargin >= 0 ? "+" : ""}${duskMargin}m</span></td>
              <td><span class="tag ${statusTagClass(a.status)}">${escapeHtml(statusLabel(a.status))}</span></td>
              <td>
                <div style="display:flex; gap:5px; flex-wrap:nowrap; align-items:center;">
                  ${next ? `<button type="button" class="btn btn-sm btn-primary" data-status-id="${a.id}" data-next-status="${next.status}">${escapeHtml(next.label)}</button>` : ""}
                  ${duskMargin < 20 && a.status === "scheduled" ? `<button type="button" class="btn btn-sm" data-shift-id="${a.id}" data-shift-min="-30">-30m</button>` : ""}
                  <button type="button" class="btn btn-sm" data-log-code="${escapeHtml(a.patient_code)}" data-log-hold="${a.hold_min}">Log</button>
                  <button type="button" class="btn btn-sm btn-danger" data-del-id="${a.id}" title="Remove slot">×</button>
                </div>
              </td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="11" style="padding:20px; color:var(--ink-muted);">No appointments scheduled for ${escapeHtml(boardData.date)} at this campus. Use "Hold on Clinic Board" in Slot Finder to add one.</td></tr>`;

  const counts = appts.reduce((acc, a) => {
    acc[a.status] = (acc[a.status] || 0) + 1;
    return acc;
  }, {});

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Clinic Thermal Readiness Board</h1>
        <p>${escapeHtml(campus.name)} · ${escapeHtml(boardData.date)} · Peak afternoon wind-chill ${fmtTemp(Math.min(...fc.hourly.slice(12, 18).map((h) => h.apparent_temp_c)), unit)} · Dusk cliff ${fmtHhmm(fc.dusk_cliff_min)}</p>
      </div>
      <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
        <span class="tag tag-neutral mono">${appts.length} bays</span>
        <span class="tag tag-warn mono">${counts.warm_hold || 0} in hold</span>
        <span class="tag tag-ok mono">${(counts.ready_for_access || 0) + (counts.infusing || 0)} cleared / infusing</span>
        <a class="btn btn-sm" href="/api/appointments/export.csv?campus=${encodeURIComponent(campus.id)}&date=${encodeURIComponent(boardData.date)}">Export CSV</a>
      </div>
    </div>

    ${advisoryHtml}

    <div class="panel">
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Bay</th>
              <th>Patient</th>
              <th>Access / Flags</th>
              <th>Entry</th>
              <th>Arrive</th>
              <th>Warm Hold</th>
              <th>Access</th>
              <th>Exit</th>
              <th>Dusk</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    </div>
  `;

  container.querySelector("#btn-apply-adv")?.addEventListener("click", () => handlers.applyAdvisories(advisories));
  container.querySelectorAll("[data-status-id]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.updateApptStatus(Number(btn.dataset.statusId), btn.dataset.nextStatus));
  });
  container.querySelectorAll("[data-shift-id]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.shiftAppt(Number(btn.dataset.shiftId), Number(btn.dataset.shiftMin)));
  });
  container.querySelectorAll("[data-del-id]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.deleteAppt(Number(btn.dataset.delId)));
  });
  container.querySelectorAll("[data-timer-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.toggleHoldTimer(Number(btn.dataset.timerToggle)));
  });
  container.querySelectorAll("[data-hold-bump]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.bumpHoldMin(Number(btn.dataset.holdBump), Number(btn.dataset.curHold) + 2));
  });
  container.querySelectorAll("[data-log-code]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.jumpToCalibration(btn.dataset.logCode, Number(btn.dataset.logHold)));
  });
}
