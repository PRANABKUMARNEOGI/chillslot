/* Hand-crafted crisp SVG charts for 24h thermal transition timeline and rewarming buffer curve */

import { fmtHhmm, fmtTemp } from "./format.js";

function toDisplayTemp(c, unit) {
  return unit === "F" ? (c * 9) / 5 + 32 : c;
}

export function renderThermalTimelineSvg(forecast, slot, unit = "C") {
  const W = 820;
  const H = 262;
  const padL = 52;
  const padR = 24;
  const padT = 40;
  const padB = 48;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const startHour = 6;
  const endHour = 20;
  const startMin = startHour * 60;
  const endMin = endHour * 60;

  const hours = forecast.hourly.filter((h) => h.hour >= startHour && h.hour <= endHour);
  const allVals = hours.flatMap((h) => [toDisplayTemp(h.temp_c, unit), toDisplayTemp(h.apparent_temp_c, unit)]);
  const minVal = Math.floor(Math.min(...allVals) - (unit === "F" ? 5 : 3));
  const maxVal = Math.ceil(Math.max(...allVals) + (unit === "F" ? 5 : 3));
  const span = Math.max(4, maxVal - minVal);

  const xOf = (min) => padL + ((Math.max(startMin, Math.min(endMin, min)) - startMin) / (endMin - startMin)) * plotW;
  const yOf = (tempC) => padT + (1 - (toDisplayTemp(tempC, unit) - minVal) / span) * plotH;

  // Grid ticks
  const tickCount = 5;
  let yGrid = "";
  for (let i = 0; i <= tickCount; i++) {
    const val = minVal + (span * i) / tickCount;
    const y = padT + (1 - i / tickCount) * plotH;
    yGrid += `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#e3ddd0" stroke-width="1"/>
      <text x="${padL - 9}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="10.5" fill="#707b81">${Math.round(val)}°</text>
    `;
  }

  let xGrid = "";
  for (let h = startHour; h <= endHour; h += 2) {
    const x = xOf(h * 60);
    const anchor = h === startHour ? "start" : h === endHour ? "end" : "middle";
    xGrid += `
      <line x1="${x.toFixed(1)}" y1="${padT}" x2="${x.toFixed(1)}" y2="${H - padB}" stroke="#ece7dc" stroke-width="1"/>
      <text x="${x.toFixed(1)}" y="${H - padB + 17}" text-anchor="${anchor}" font-family="IBM Plex Mono, monospace" font-size="10.5" fill="#707b81">${String(h).padStart(2, "0")}:00</text>
    `;
  }

  // Freezing line if visible
  let freezeLine = "";
  const freezeDisp = unit === "F" ? 32 : 0;
  if (freezeDisp >= minVal && freezeDisp <= maxVal) {
    const yf = yOf(0);
    freezeLine = `
      <line x1="${padL}" y1="${yf.toFixed(1)}" x2="${W - padR}" y2="${yf.toFixed(1)}" stroke="#b8c4ce" stroke-width="1" stroke-dasharray="3,4"/>
      <text x="${W - padR - 4}" y="${(yf - 4).toFixed(1)}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="9.5" fill="#6b7e8e">0°C / 32°F freeze</text>
    `;
  }

  // Shift handoff band 14:45 - 15:15
  const handX1 = xOf(14 * 60 + 45);
  const handX2 = xOf(15 * 60 + 15);
  const handBand = `
    <rect x="${handX1.toFixed(1)}" y="${padT}" width="${(handX2 - handX1).toFixed(1)}" height="${plotH}" fill="#9c5d18" fill-opacity="0.09"/>
    <text x="${((handX1 + handX2) / 2).toFixed(1)}" y="${padT + 12}" text-anchor="middle" font-family="IBM Plex Sans, sans-serif" font-size="9.5" fill="#8b5519">Handoff</text>
  `;

  // Post-dusk cold cliff shading (label sits cleanly on upper tier y=padT-22, anchored right if room)
  const cliffX = xOf(forecast.dusk_cliff_min);
  const cliffAnchor = cliffX > W - 140 ? "end" : "start";
  const cliffTextX = cliffAnchor === "start" ? cliffX + 5 : cliffX - 5;
  const duskShade = `
    <rect x="${cliffX.toFixed(1)}" y="${padT}" width="${Math.max(0, W - padR - cliffX).toFixed(1)}" height="${plotH}" fill="#2f5a7b" fill-opacity="0.07"/>
    <line x1="${cliffX.toFixed(1)}" y1="${padT - 14}" x2="${cliffX.toFixed(1)}" y2="${H - padB}" stroke="#9b2f26" stroke-width="1.4" stroke-dasharray="4,3"/>
    <text x="${cliffTextX.toFixed(1)}" y="${padT - 20}" text-anchor="${cliffAnchor}" font-family="IBM Plex Sans, sans-serif" font-size="10" font-weight="600" fill="#9b2f26">Dusk cliff ${fmtHhmm(forecast.dusk_cliff_min)}</text>
  `;

  // Curves + wind chill gap area
  const airPts = hours.map((h) => [xOf(h.hour * 60), yOf(h.temp_c)]);
  const appPts = hours.map((h) => [xOf(h.hour * 60), yOf(h.apparent_temp_c)]);
  const poly = (pts) => pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const gapPath =
    `M ${airPts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" L ")} ` +
    `L ${[...appPts].reverse().map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" L ")} Z`;

  // Selected visit slot horizontal band at bottom of plot
  let slotBand = "";
  if (slot) {
    const barY = H - padB + 26;
    const barH = 12;
    const segs = [
      { a: slot.arrive_origin_min, b: slot.alcove_start_min, fill: "#9b2f26", label: "Walk" },
      { a: slot.alcove_start_min, b: slot.lab_start_min, fill: "#c67b21", label: `Hold ${slot.hold_min}m` },
      { a: slot.lab_start_min, b: slot.infusion_start_min, fill: "#2f5a7b", label: "Lab/Prep" },
      { a: slot.infusion_start_min, b: slot.infusion_end_min, fill: "#1a4d4f", label: "Infusion" },
      { a: slot.infusion_end_min, b: slot.reach_vehicle_min, fill: "#9b2f26", label: "Exit" },
    ];
    for (const seg of segs) {
      const sx1 = xOf(seg.a);
      const sx2 = Math.max(sx1 + 3, xOf(seg.b));
      slotBand += `<rect x="${sx1.toFixed(1)}" y="${barY}" width="${(sx2 - sx1).toFixed(1)}" height="${barH}" rx="2" fill="${seg.fill}"/>`;
    }
    const arrX = xOf(slot.arrive_origin_min);
    const exitX = xOf(slot.exit_building_min);
    const exitAnchor = Math.abs(exitX - cliffX) < 70 && exitX < cliffX ? "end" : "middle";
    slotBand += `
      <line x1="${arrX.toFixed(1)}" y1="${padT}" x2="${arrX.toFixed(1)}" y2="${barY}" stroke="#1a4d4f" stroke-width="1" stroke-opacity="0.45"/>
      <line x1="${exitX.toFixed(1)}" y1="${padT}" x2="${exitX.toFixed(1)}" y2="${barY}" stroke="#1a4d4f" stroke-width="1" stroke-opacity="0.45"/>
      <text x="${arrX.toFixed(1)}" y="${padT - 6}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="10" font-weight="600" fill="#1a4d4f">Arr ${slot.arrive_origin_hhmm}</text>
      <text x="${exitX.toFixed(1)}" y="${padT - 6}" text-anchor="${exitAnchor}" font-family="IBM Plex Mono, monospace" font-size="10" font-weight="600" fill="#1a4d4f">Exit ${slot.exit_building_hhmm}</text>
    `;
  }

  // Hover dots (light data points on apparent curve)
  const dots = hours
    .map((h) => {
      const x = xOf(h.hour * 60);
      const y = yOf(h.apparent_temp_c);
      return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="3.2" fill="#1a4d4f" stroke="#fffdf9" stroke-width="1.2">
        <title>${String(h.hour).padStart(2, "0")}:00 · Air ${fmtTemp(h.temp_c, unit)} · Feels ${fmtTemp(h.apparent_temp_c, unit)} · Wind ${Math.round(h.wind_kmh)} km/h · RH ${Math.round(h.rh_pct)}%</title>
      </circle>`;
    })
    .join("");

  return `
    <svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Daytime air temperature and damp-cold apparent temperature chart">
      ${yGrid}
      ${xGrid}
      ${freezeLine}
      ${handBand}
      ${duskShade}
      <path d="${gapPath}" fill="#2f5a7b" fill-opacity="0.11"/>
      <polyline points="${poly(airPts)}" fill="none" stroke="#2f5a7b" stroke-width="2" stroke-linejoin="round"/>
      <polyline points="${poly(appPts)}" fill="none" stroke="#1a4d4f" stroke-width="2.4" stroke-linejoin="round"/>
      ${slotBand}
      ${dots}
    </svg>
  `;
}

export function renderRewarmingCurveSvg(bufferPlan, alcoveName = "Warm Hold Alcove") {
  if (!bufferPlan || !bufferPlan.curve || !bufferPlan.curve.length) {
    return `<p class="panel-sub">Select a slot to inspect the peripheral rewarming curve.</p>`;
  }
  const W = 400;
  const H = 224;
  const padL = 42;
  const padR = 16;
  const padT = 20;
  const padB = 38;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const curve = bufferPlan.curve;
  const maxMin = Math.max(20, curve[curve.length - 1].minute);
  const threshold = curve[0].threshold || 0.86;
  const holdMin = bufferPlan.recommended_hold_min;

  const xOf = (m) => padL + (m / maxMin) * plotW;
  const yOf = (r) => padT + (1 - Math.max(0.2, Math.min(1.0, r)) / 1.0) * plotH;

  let grid = "";
  for (const pct of [0.25, 0.5, 0.75, 1.0]) {
    const y = yOf(pct);
    grid += `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#e3ddd0" stroke-width="1"/>
      <text x="${padL - 6}" y="${(y + 3.5).toFixed(1)}" text-anchor="end" font-family="IBM Plex Mono, monospace" font-size="10" fill="#707b81">${Math.round(pct * 100)}%</text>
    `;
  }
  for (let m = 0; m <= maxMin; m += 5) {
    const x = xOf(m);
    grid += `
      <text x="${x.toFixed(1)}" y="${H - padB + 15}" text-anchor="middle" font-family="IBM Plex Mono, monospace" font-size="10" fill="#707b81">${m}m</text>
    `;
  }

  const pts = curve.map((c) => `${xOf(c.minute).toFixed(1)},${yOf(c.readiness).toFixed(1)}`).join(" ");
  const yThr = yOf(threshold);
  const xHold = xOf(Math.min(maxMin, holdMin));
  const yHold = yOf(
    curve.find((c) => Math.round(c.minute) === Math.min(Math.round(maxMin), holdMin))?.readiness ?? threshold
  );

  // Shaded hold zone
  const areaHold = `
    <rect x="${padL}" y="${padT}" width="${Math.max(0, xHold - padL).toFixed(1)}" height="${plotH}" fill="#c67b21" fill-opacity="0.08"/>
  `;

  return `
    <svg class="chart-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Peripheral rewarming recovery curve inside warm hold alcove">
      ${grid}
      ${areaHold}
      <line x1="${padL}" y1="${yThr.toFixed(1)}" x2="${W - padR}" y2="${yThr.toFixed(1)}" stroke="#1a4d4f" stroke-width="1.2" stroke-dasharray="4,3"/>
      <text x="${padL + 6}" y="${(yThr - 6).toFixed(1)}" text-anchor="start" font-family="IBM Plex Sans, sans-serif" font-size="9.5" font-weight="600" fill="#1a4d4f">Access-ready (${Math.round(threshold * 100)}%)</text>
      <polyline points="${pts}" fill="none" stroke="#1a4d4f" stroke-width="2.4" stroke-linejoin="round"/>
      <line x1="${xHold.toFixed(1)}" y1="${padT}" x2="${xHold.toFixed(1)}" y2="${H - padB}" stroke="#9c5d18" stroke-width="1.3" stroke-dasharray="3,2"/>
      <circle cx="${xHold.toFixed(1)}" cy="${yHold.toFixed(1)}" r="4.5" fill="#9c5d18" stroke="#fffdf9" stroke-width="1.5"/>
      <text x="${Math.min(W - 60, xHold + 6).toFixed(1)}" y="${padT + 12}" font-family="IBM Plex Mono, monospace" font-size="10.5" font-weight="600" fill="#9c5d18">Hold ${holdMin} min</text>
      <text x="${padL}" y="${H - 6}" font-family="IBM Plex Sans, sans-serif" font-size="10" fill="#707b81">Minutes seated in ${alcoveName} (τ = ${bufferPlan.rewarm_tau_min}m)</text>
    </svg>
  `;
}
