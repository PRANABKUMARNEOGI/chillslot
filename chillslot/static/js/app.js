/* ChillSlot frontend orchestrator */

import { api } from "./api.js";
import { escapeHtml, fmtDuration, fmtHhmm, fmtTemp, fmtWind } from "./format.js";
import { renderClinicBoard } from "./views/clinicBoard.js";
import { renderCorridorView } from "./views/corridor.js";
import { renderSlotFinder } from "./views/slotFinder.js";
import { renderCalibrationView } from "./views/visitLog.js";

const state = {
  view: "slots",
  unit: "C",
  bootstrap: null,
  campus: null,
  scenario: "baseline",
  form: {
    date: "",
    commute_min: 25,
    patient_code: "",
    protocol: "folfox",
    access_type: "port_chest",
    origin: "orig_garage",
    route_profile: "lowest_exposure",
    raynauds: false,
    oxaliplatin: true,
    mobility_assist: false,
    include_pharmacy: true,
    weather_mode: "offline",
  },
  scheduleData: null,
  selectedSlotRank: 1,
  routeParams: {
    origin: "orig_surface",
    destination: "infusion_wing",
    minute: 9 * 60 + 30,
    step_free: false,
    activeProfile: "lowest_exposure",
  },
  routeData: null,
  boardData: null,
  timers: {}, // apptId -> { remainingSec, running, interval }
  obsData: null,
  calPrefill: {},
  lastCalResult: null,
};

let toastTimer = null;
function showToast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 3200);
}

function showBanner(msg = "") {
  const el = document.getElementById("status-banner");
  if (!el) return;
  if (!msg) {
    el.hidden = true;
    el.textContent = "";
    return;
  }
  el.hidden = false;
  el.textContent = msg;
}

function setActiveView(viewName) {
  state.view = viewName;
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    const act = tab.dataset.view === viewName;
    tab.classList.toggle("is-active", act);
    tab.setAttribute("aria-selected", act ? "true" : "false");
  });
  ["slots", "corridor", "board", "calibration"].forEach((v) => {
    const el = document.getElementById(`view-${v}`);
    if (!el) return;
    const act = v === viewName;
    el.hidden = !act;
    el.classList.toggle("is-active", act);
  });
  if (viewName === "corridor" && !state.routeData) loadRoute();
  if (viewName === "board") loadBoard();
  if (viewName === "calibration") loadObservations();
  renderCurrentView();
}

function renderCurrentView() {
  if (state.view === "slots") {
    renderSlotFinder(document.getElementById("view-slots"), state, handlers);
  } else if (state.view === "corridor") {
    renderCorridorView(document.getElementById("view-corridor"), state, handlers);
  } else if (state.view === "board") {
    renderClinicBoard(document.getElementById("view-board"), state, handlers);
  } else if (state.view === "calibration") {
    renderCalibrationView(document.getElementById("view-calibration"), state, handlers);
  }
  const srcEl = document.getElementById("weather-source-footer");
  if (srcEl) {
    const lbl = state.scheduleData?.forecast?.source_label || state.boardData?.forecast?.source_label || "Offline Baseline";
    srcEl.textContent = `Source: ${lbl}`;
  }
}

async function loadSchedule() {
  showBanner("");
  try {
    const data = await api.schedule({
      campus: state.campus.id,
      date: state.form.date,
      scenario: state.scenario,
      weather_mode: state.form.weather_mode,
      protocol: state.form.protocol,
      origin: state.form.origin,
      access_type: state.form.access_type,
      route_profile: state.form.route_profile,
      commute_min: state.form.commute_min,
      patient_code: state.form.patient_code,
      raynauds: state.form.raynauds ? "1" : "0",
      oxaliplatin: state.form.oxaliplatin ? "1" : "0",
      mobility_assist: state.form.mobility_assist ? "1" : "0",
      include_pharmacy: state.form.include_pharmacy ? "1" : "0",
    });
    state.scheduleData = data;
    state.selectedSlotRank = 1;
    renderCurrentView();
  } catch (err) {
    showBanner(`Could not compute schedule: ${err.message}`);
  }
}

async function loadRoute() {
  try {
    const data = await api.route({
      campus: state.campus.id,
      origin: state.routeParams.origin,
      destination: state.routeParams.destination,
      date: state.form.date,
      scenario: state.scenario,
      weather_mode: state.form.weather_mode,
      minute: state.routeParams.minute,
      step_free: state.routeParams.step_free ? "1" : "0",
    });
    state.routeData = data;
    if (
      data.routes.length &&
      !data.routes.some((r) => r.profile === state.routeParams.activeProfile)
    ) {
      state.routeParams.activeProfile = data.routes[0].profile;
    }
    if (state.view === "corridor") renderCurrentView();
  } catch (err) {
    showBanner(`Could not load route: ${err.message}`);
  }
}

async function loadBoard() {
  try {
    const data = await api.appointments({
      campus: state.campus.id,
      date: state.form.date,
      scenario: state.scenario,
      weather_mode: state.form.weather_mode,
    });
    state.boardData = data;
    // Sync timer defaults without clobbering active running timers
    for (const a of data.appointments || []) {
      if (a.status === "warm_hold" && !state.timers[a.id]) {
        state.timers[a.id] = { remainingSec: a.hold_min * 60, running: false, interval: null };
      }
    }
    if (state.view === "board") renderCurrentView();
  } catch (err) {
    showBanner(`Could not load clinic board: ${err.message}`);
  }
}

async function loadObservations() {
  try {
    const data = await api.observations();
    state.obsData = data;
    // Keep bootstrap patient offset list fresh
    if (state.bootstrap) state.bootstrap.patients = data.patients;
    if (state.view === "calibration") renderCurrentView();
  } catch (err) {
    showBanner(`Could not load observations: ${err.message}`);
  }
}

function buildPrintSheet(slot) {
  const campus = state.campus;
  const proto = state.scheduleData.protocol;
  const fc = state.scheduleData.forecast;
  const bp = slot.buffer_plan;
  const nodeMap = Object.fromEntries((campus.nodes || []).map((n) => [n.id, n]));
  const origLabel = nodeMap[state.form.origin]?.label || state.form.origin;
  const ptObj = state.bootstrap.patients.find((p) => p.patient_code === state.form.patient_code);
  const patientName = ptObj ? `${ptObj.patient_code} · ${ptObj.display_label}` : "Clinic Visit Plan";

  const sheet = document.getElementById("print-sheet");
  sheet.innerHTML = `
    <div class="print-header">
      <div>
        <h1 style="margin:0; font-size:20px;">ChillSlot Winter Visit Sheet</h1>
        <div style="font-size:12.5px; color:#444;">${escapeHtml(campus.name)} — ${escapeHtml(campus.city)}, ${escapeHtml(campus.region)}</div>
      </div>
      <div style="text-align:right; font-family:IBM Plex Mono, monospace; font-size:12px;">
        <div><strong>${escapeHtml(state.form.date)}</strong></div>
        <div>${escapeHtml(patientName)}</div>
      </div>
    </div>

    <div class="print-grid">
      <div class="print-box">
        <h3>Visit Summary</h3>
        <div><strong>Protocol:</strong> ${escapeHtml(proto.name)}</div>
        <div><strong>Entry Point:</strong> ${escapeHtml(origLabel)}</div>
        <div><strong>Warm Hold Spot:</strong> ${escapeHtml(campus.hold_alcove_name)}</div>
      </div>
      <div class="print-box">
        <h3>Weather Context</h3>
        <div><strong>Arrival Feels:</strong> ${fmtTemp(slot.arrival_apparent_c, state.unit)} (wind ${fmtWind(slot.arrival_wind_kmh, state.unit)})</div>
        <div><strong>Exit Feels:</strong> ${fmtTemp(slot.exit_apparent_c, state.unit)} (ice risk: ${escapeHtml(slot.exit_black_ice)})</div>
        <div><strong>Dusk Cliff:</strong> ${fmtHhmm(fc.dusk_cliff_min)} (${slot.dusk_margin_min >= 0 ? "+" : ""}${slot.dusk_margin_min}m margin)</div>
      </div>
    </div>

    <table class="print-steps">
      <thead>
        <tr><th>Clock</th><th>Step</th><th>Details</th></tr>
      </thead>
      <tbody>
        <tr><td class="mono"><strong>${slot.leave_home_hhmm}</strong></td><td>Leave Home</td><td>Pre-warm car cabin and mittens 10 minutes before stepping outside.</td></tr>
        <tr><td class="mono"><strong>${slot.arrive_origin_hhmm}</strong></td><td>Arrive at ${escapeHtml(origLabel)}</td><td>Inbound walk ${fmtDuration(slot.inbound_route.total_walk_sec)} (${fmtDuration(slot.inbound_route.outdoor_sec)} outdoors).</td></tr>
        <tr><td class="mono"><strong>${slot.alcove_start_hhmm}–${slot.lab_start_hhmm}</strong></td><td>Thermal Buffer Hold (${slot.hold_min} min)</td><td>Sit indoors at ${escapeHtml(campus.hold_alcove_name)} with gloves/coat off before line access.</td></tr>
        <tr><td class="mono"><strong>${slot.lab_start_hhmm}</strong></td><td>Lab Check-In</td><td>Oncology phlebotomy / port check.</td></tr>
        <tr><td class="mono"><strong>${slot.access_start_hhmm}</strong></td><td>Needle Access / Chair</td><td>Infusion runs ${slot.infusion_start_hhmm}–${slot.infusion_end_hhmm}.</td></tr>
        <tr><td class="mono"><strong>${slot.exit_building_hhmm}</strong></td><td>Target Exit</td><td>Bundle scarf &amp; mittens inside warm lobby before crossing exterior doors.</td></tr>
      </tbody>
    </table>

    <div class="print-box" style="margin-top:12px;">
      <h3>Transit Checklist</h3>
      <ul style="margin:4px 0 0; padding-left:18px; font-size:12.5px;">
        ${bp.prep_steps.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}
      </ul>
    </div>
    <p style="font-size:10.5px; color:#555; margin-top:14px;">Generated by ChillSlot v${escapeHtml(state.bootstrap.version)}. Timing aid only — follow your oncology nursing team's direct instructions.</p>
  `;
}

const handlers = {
  updateForm: (key, val) => {
    state.form[key] = val;
    if (key === "patient_code" && val) {
      const pt = state.bootstrap.patients.find((p) => p.patient_code === val);
      if (pt) {
        state.form.access_type = pt.access_type;
        state.form.raynauds = pt.raynauds;
        state.form.oxaliplatin = pt.oxaliplatin;
        state.form.mobility_assist = pt.mobility_assist;
        if ((state.campus.origins || []).some((o) => o.id === pt.default_origin)) {
          state.form.origin = pt.default_origin;
        }
      }
    }
    if (key === "protocol") {
      const proto = state.bootstrap.protocols.find((p) => p.id === val);
      if (proto) state.form.oxaliplatin = Boolean(proto.default_oxaliplatin);
    }
    loadSchedule();
    if (key === "date" || key === "weather_mode") {
      loadRoute();
      loadBoard();
    }
  },
  selectSlotRank: (rank) => {
    state.selectedSlotRank = rank;
    renderCurrentView();
  },
  holdSlotOnBoard: async (slot) => {
    try {
      const bayNum = ((state.boardData?.appointments?.length || 0) % 8) + 1;
      const bayPrefix = state.campus.id === "northwood_msp" ? "C-0" : state.campus.id === "harbourview_yyz" ? "E-0" : "2B-";
      const ptCode = state.form.patient_code || `CS-${Math.floor(460 + Math.random() * 400)}`;
      const pt = state.bootstrap.patients.find((p) => p.patient_code === ptCode);
      await api.createAppointment({
        clinic_date: state.form.date,
        campus_id: state.campus.id,
        bay: `${bayPrefix}${bayNum}`,
        patient_code: ptCode,
        patient_label: pt ? pt.display_label : "Walk-in / Scheduled",
        protocol_id: state.form.protocol,
        access_type: state.form.access_type,
        origin_node: state.form.origin,
        arrive_min: slot.arrive_origin_min,
        hold_min: slot.hold_min,
        access_min: slot.access_start_min,
        exit_min: slot.exit_building_min,
        status: "scheduled",
        raynauds: state.form.raynauds,
        oxaliplatin: state.form.oxaliplatin,
        mobility_assist: state.form.mobility_assist,
        notes: `Held from Slot Finder (${slot.grade}, score ${slot.score.toFixed(0)}).`,
      });
      await loadBoard();
      await loadObservations();
      showToast(`Slot held on Clinic Board (${ptCode}, arrive ${slot.arrive_origin_hhmm}).`);
      setActiveView("board");
    } catch (err) {
      showToast(`Failed to hold slot: ${err.message}`);
    }
  },
  exportIcs: async (slot) => {
    try {
      const pt = state.bootstrap.patients.find((p) => p.patient_code === state.form.patient_code);
      await api.downloadIcs({
        campus_id: state.campus.id,
        date: state.form.date,
        origin_node: state.form.origin,
        protocol_name: state.scheduleData.protocol.name,
        patient_label: pt ? `${pt.patient_code} ${pt.display_label}` : "Infusion Patient",
        slot,
      });
      showToast(`Downloaded chillslot-${state.form.date}.ics calendar reminders.`);
    } catch (err) {
      showToast(`ICS export failed: ${err.message}`);
    }
  },
  printVisitCard: (slot) => {
    buildPrintSheet(slot);
    window.print();
  },
  jumpToCorridor: (minute, origin) => {
    state.routeParams.minute = Math.max(450, Math.min(1050, minute));
    state.routeParams.origin = origin;
    state.routeParams.destination = "infusion_wing";
    state.routeParams.step_free = state.form.mobility_assist;
    setActiveView("corridor");
    loadRoute();
  },
  updateRouteParam: (key, val) => {
    state.routeParams[key] = val;
    loadRoute();
  },
  selectRouteProfile: (profile) => {
    state.routeParams.activeProfile = profile;
    renderCurrentView();
  },
  applyAdvisories: async (advisories) => {
    try {
      const res = await api.applyAdvisories(advisories);
      await loadBoard();
      showToast(`Updated ${res.count} bay schedule(s) for active weather scenario.`);
    } catch (err) {
      showToast(`Update failed: ${err.message}`);
    }
  },
  updateApptStatus: async (id, nextStatus) => {
    try {
      await api.updateAppointment(id, { status: nextStatus });
      if (nextStatus !== "warm_hold" && state.timers[id]?.interval) {
        clearInterval(state.timers[id].interval);
        state.timers[id].running = false;
      }
      await loadBoard();
      showToast(`Bay status updated.`);
    } catch (err) {
      showToast(`Status update failed: ${err.message}`);
    }
  },
  shiftAppt: async (id, deltaMin) => {
    try {
      await api.shiftAppointment(id, deltaMin);
      await loadBoard();
      showToast(`Shifted appointment by ${deltaMin} min.`);
    } catch (err) {
      showToast(`Shift failed: ${err.message}`);
    }
  },
  deleteAppt: async (id) => {
    try {
      if (state.timers[id]?.interval) clearInterval(state.timers[id].interval);
      delete state.timers[id];
      await api.deleteAppointment(id);
      await loadBoard();
      showToast("Appointment removed from board.");
    } catch (err) {
      showToast(`Remove failed: ${err.message}`);
    }
  },
  toggleHoldTimer: (id) => {
    const t = state.timers[id];
    if (!t) return;
    if (t.running) {
      clearInterval(t.interval);
      t.running = false;
      t.interval = null;
      renderCurrentView();
      return;
    }
    t.running = true;
    t.interval = setInterval(() => {
      if (t.remainingSec > 0) {
        t.remainingSec -= 1;
        const readout = document.querySelector(`[data-timer-id="${id}"]`);
        if (readout) {
          const mm = String(Math.floor(t.remainingSec / 60)).padStart(2, "0");
          const ss = String(t.remainingSec % 60).padStart(2, "0");
          readout.textContent = `${mm}:${ss}`;
        }
      } else {
        clearInterval(t.interval);
        t.running = false;
        showToast("Warm buffer hold complete — ready for line access.");
        renderCurrentView();
      }
    }, 1000);
    renderCurrentView();
  },
  bumpHoldMin: async (id, newHoldMin) => {
    try {
      await api.shiftAppointment(id, 0, newHoldMin);
      if (state.timers[id]) state.timers[id].remainingSec += 120;
      await loadBoard();
      showToast(`Extended warm hold to ${newHoldMin} min.`);
    } catch (err) {
      showToast(`Failed to extend hold: ${err.message}`);
    }
  },
  jumpToCalibration: (patientCode, holdMin) => {
    state.calPrefill = {
      patient_code: patientCode,
      predicted_hold_min: holdMin,
      observed_warmup_min: holdMin + 2,
      outdoor_apparent_c: -9.0,
    };
    setActiveView("calibration");
  },
  submitObservation: async (payload) => {
    try {
      const res = await api.recordObservation({
        ...payload,
        campus_id: state.campus.id,
        observed_date: state.form.date,
      });
      state.lastCalResult = res;
      await loadObservations();
      await loadSchedule();
      showToast(`Saved observation; offset updated to ${res.calibration.new_offset_min >= 0 ? "+" : ""}${res.calibration.new_offset_min.toFixed(1)}m.`);
    } catch (err) {
      showToast(`Observation failed: ${err.message}`);
    }
  },
};

function bindGlobalControls() {
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => setActiveView(tab.dataset.view));
  });

  document.getElementById("global-campus").addEventListener("change", (e) => {
    const next = state.bootstrap.campuses.find((c) => c.id === e.target.value);
    if (!next) return;
    state.campus = next;
    state.form.origin = next.default_origin;
    state.routeParams.origin = next.default_origin;
    state.routeParams.destination = next.default_destination;
    state.routeData = null;
    loadSchedule();
    loadBoard();
    if (state.view === "corridor") loadRoute();
  });

  document.getElementById("global-scenario").addEventListener("change", (e) => {
    state.scenario = e.target.value;
    loadSchedule();
    loadBoard();
    if (state.routeData) loadRoute();
  });

  document.getElementById("unit-toggle").addEventListener("click", (e) => {
    state.unit = state.unit === "C" ? "F" : "C";
    e.target.textContent = `°${state.unit}`;
    renderCurrentView();
  });
}

async function init() {
  try {
    const boot = await api.bootstrap();
    state.bootstrap = boot;
    state.campus = boot.campuses.find((c) => c.id === boot.default_campus_id) || boot.campuses[0];
    state.form.date = boot.today;
    state.form.origin = state.campus.default_origin;
    state.routeParams.origin = state.campus.default_origin;
    state.routeParams.destination = state.campus.default_destination;

    const campusSelect = document.getElementById("global-campus");
    campusSelect.innerHTML = boot.campuses
      .map((c) => `<option value="${escapeHtml(c.id)}" ${c.id === state.campus.id ? "selected" : ""}>${escapeHtml(c.short_name)}</option>`)
      .join("");

    bindGlobalControls();
    await Promise.all([loadSchedule(), loadBoard()]);
  } catch (err) {
    showBanner(`Startup failed: ${err.message}`);
  }
}

init();
