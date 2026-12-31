/* View 2: Interactive Campus Indoor Corridor & Door-Strain Route Planner */

import { renderCampusMapSvg } from "../map.js";
import {
  escapeHtml,
  fmtDoorType,
  fmtDuration,
  fmtHhmm,
  fmtTemp,
  fmtWind,
} from "../format.js";

export function renderCorridorView(container, state, handlers) {
  const { routeData, routeParams, unit } = state;
  if (!routeData) {
    container.innerHTML = `<div class="panel panel-pad"><p>Loading campus corridor map…</p></div>`;
    return;
  }

  const campus = routeData.campus;
  const routes = routeData.routes || [];
  const activeRoute =
    routes.find((r) => r.profile === routeParams.activeProfile) || routes[0] || null;
  const wx = routeData.weather_at_walk;
  const nodes = campus.nodes || [];

  const tabsHtml = routes
    .map((r) => {
      const isAct = activeRoute && r.profile === activeRoute.profile;
      const outdoorBadge =
        r.outdoor_sec === 0
          ? `<span class="tag tag-ok">0s out</span>`
          : r.outdoor_sec >= 75
            ? `<span class="tag tag-risk">${Math.round(r.outdoor_sec)}s out</span>`
            : `<span class="tag tag-warn">${Math.round(r.outdoor_sec)}s out</span>`;
      return `
        <button type="button" class="route-tab ${isAct ? "is-active" : ""}" data-route-profile="${escapeHtml(r.profile)}">
          <div class="route-tab-title">
            <span>${escapeHtml(r.profile_label)}</span>
            ${outdoorBadge}
          </div>
          <div class="route-tab-meta">${fmtDuration(r.total_walk_sec)} · ${Math.round(r.total_distance_m)}m · door ${r.door_pull_strain.toFixed(1)}/10</div>
        </button>
      `;
    })
    .join("");

  const segRows = activeRoute
    ? activeRoute.segments
        .map((s) => {
          const doorTag =
            s.door_type === "heavy_pull"
              ? `<span class="tag tag-risk">${escapeHtml(fmtDoorType(s.door_type))} · ${Math.round(s.pull_force_n)}N</span>`
              : s.pull_force_n > 0
                ? `<span class="tag tag-warn">${escapeHtml(fmtDoorType(s.door_type))} · ${Math.round(s.pull_force_n)}N</span>`
                : `<span class="tag tag-ok">${escapeHtml(fmtDoorType(s.door_type))}</span>`;
          return `
            <tr>
              <td><strong>${escapeHtml(s.src_label)}</strong> → ${escapeHtml(s.dst_label)}</td>
              <td class="mono">${escapeHtml(s.level_change)}</td>
              <td class="mono">${Math.round(s.distance_m)}m / ${fmtDuration(s.walk_sec)}</td>
              <td class="mono">${s.outdoor_sec > 0 ? `<span class="tag tag-risk">${Math.round(s.outdoor_sec)}s</span>` : "0s"}</td>
              <td>${doorTag}</td>
              <td class="mono">${fmtTemp(s.estimated_temp_c, unit)}</td>
              <td>${escapeHtml(s.note)}${!s.step_free ? ` <span class="tag tag-warn">Stairs</span>` : ""}${s.iced_surface_risk && wx.black_ice_risk !== "low" ? ` <span class="tag tag-risk">Ice</span>` : ""}</td>
            </tr>
          `;
        })
        .join("")
    : "";

  container.innerHTML = `
    <div class="page-header">
      <div>
        <h1>Indoor Corridor &amp; Door-Strain Map</h1>
        <p>${escapeHtml(campus.name)} · Compare fastest cut vs heated underground tunnels vs port-safe automatic doors.</p>
      </div>
      <div class="weather-source-bar">
        <span class="tag tag-neutral mono">${fmtHhmm(routeParams.minute)} · Feels ${fmtTemp(wx.apparent_temp_c, unit)} · Wind ${fmtWind(wx.wind_kmh, unit)} · Ice: ${escapeHtml(wx.black_ice_risk)}</span>
      </div>
    </div>

    <div class="panel">
      <div class="corridor-toolbar">
        <div class="field" style="min-width:210px;">
          <label for="cr-origin">Start Node</label>
          <select id="cr-origin" class="field-select">
            ${nodes
              .filter((n) => n.kind === "origin" || n.kind === "pharmacy" || n.kind === "infusion")
              .map((n) => `<option value="${escapeHtml(n.id)}" ${routeParams.origin === n.id ? "selected" : ""}>${escapeHtml(n.label)}</option>`)
              .join("")}
          </select>
        </div>
        <div class="field" style="min-width:210px;">
          <label for="cr-dest">Destination Node</label>
          <select id="cr-dest" class="field-select">
            ${nodes
              .filter((n) => n.kind !== "origin")
              .map((n) => `<option value="${escapeHtml(n.id)}" ${routeParams.destination === n.id ? "selected" : ""}>${escapeHtml(n.label)}</option>`)
              .join("")}
          </select>
        </div>
        <div class="field" style="min-width:190px;">
          <label for="cr-minute">Walk Time: <span class="mono" id="cr-minute-val">${fmtHhmm(routeParams.minute)}</span></label>
          <input id="cr-minute" type="range" min="450" max="1050" step="15" value="${routeParams.minute}" style="accent-color:#1a4d4f; height:32px;" />
        </div>
        <label class="check-item" style="height:34px; padding:0 10px; background:#fffdf9; border:1px solid var(--border); border-radius:4px;">
          <input type="checkbox" id="cr-stepfree" ${routeParams.step_free ? "checked" : ""} /> Step-free only
        </label>
      </div>

      <div class="corridor-tabs">${tabsHtml}</div>

      <div class="panel-pad">
        ${renderCampusMapSvg(campus, activeRoute, routeParams.origin, routeParams.destination)}
        <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-top:10px; font-size:11.5px; color:var(--ink-secondary);">
          <div class="chart-legend">
            <span class="legend-swatch"><span class="swatch-line" style="background:#1a4d4f; height:3px;"></span>Heated corridor</span>
            <span class="legend-swatch"><span class="swatch-line" style="background:#9c5d18; height:3px;"></span>Outdoor exposure</span>
            <span class="legend-swatch"><span class="swatch-line" style="background:#9b2f26; height:3px;"></span>Heavy pull door (port tug risk)</span>
            <span class="legend-swatch"><span class="swatch-box" style="background:#f8efe0; border:1px solid #9c5d18;"></span>Warm Hold Alcove</span>
          </div>
          <span>Tip: click any arrival/building node on the diagram to update origin or destination.</span>
        </div>

        ${activeRoute && activeRoute.warnings.length
          ? `<div class="warning-strip" style="margin-top:12px;">${activeRoute.warnings.map((w) => `<div>• ${escapeHtml(w)}</div>`).join("")}</div>`
          : ""}
      </div>

      <div class="panel-head" style="border-top:1px solid var(--border);">
        <h3 class="panel-title">Segment-by-Segment Transition Ledger</h3>
        <span class="panel-sub mono">
          Total ${Math.round(activeRoute?.total_distance_m || 0)}m · Walk ${fmtDuration(activeRoute?.total_walk_sec || 0)} · Max door ${Math.round(activeRoute?.max_door_force_n || 0)} N · Step-free: ${activeRoute?.step_free ? "Yes" : "No"}
        </span>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>Segment</th>
              <th>Level</th>
              <th>Dist / Time</th>
              <th>Outdoor</th>
              <th>Door Mechanism</th>
              <th>Est. Temp</th>
              <th>Operational Note</th>
            </tr>
          </thead>
          <tbody>${segRows}</tbody>
        </table>
      </div>
    </div>
  `;

  container.querySelector("#cr-origin")?.addEventListener("change", (e) => handlers.updateRouteParam("origin", e.target.value));
  container.querySelector("#cr-dest")?.addEventListener("change", (e) => handlers.updateRouteParam("destination", e.target.value));
  container.querySelector("#cr-stepfree")?.addEventListener("change", (e) => handlers.updateRouteParam("step_free", e.target.checked));
  const slider = container.querySelector("#cr-minute");
  slider?.addEventListener("input", (e) => {
    const lbl = container.querySelector("#cr-minute-val");
    if (lbl) lbl.textContent = fmtHhmm(e.target.value);
  });
  slider?.addEventListener("change", (e) => handlers.updateRouteParam("minute", Number(e.target.value)));

  container.querySelectorAll("[data-route-profile]").forEach((btn) => {
    btn.addEventListener("click", () => handlers.selectRouteProfile(btn.dataset.routeProfile));
  });

  container.querySelectorAll(".map-node").forEach((node) => {
    node.addEventListener("click", () => {
      const id = node.dataset.nodeId;
      const kind = node.dataset.nodeKind;
      if (kind === "origin") {
        handlers.updateRouteParam("origin", id);
      } else {
        handlers.updateRouteParam("destination", id);
      }
    });
  });
}
