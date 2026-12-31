/* Unit conversion, escaping, and clock formatting helpers */

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

export function fmtTemp(tempC, unit = "C", signed = true) {
  if (tempC === null || tempC === undefined || Number.isNaN(Number(tempC))) return "—";
  const val = unit === "F" ? (Number(tempC) * 9) / 5 + 32 : Number(tempC);
  const rounded = val.toFixed(1);
  const prefix = signed && val > 0 ? "+" : "";
  return `${prefix}${rounded}°${unit}`;
}

export function fmtTempDelta(deltaC, unit = "C") {
  const val = unit === "F" ? Number(deltaC) * 1.8 : Number(deltaC);
  return `${val.toFixed(1)}°${unit}`;
}

export function fmtWind(kmh, unit = "C") {
  if (unit === "F") {
    return `${Math.round(Number(kmh) * 0.621371)} mph`;
  }
  return `${Math.round(Number(kmh))} km/h`;
}

export function fmtHhmm(min) {
  const clamped = Math.max(0, Math.min(23 * 60 + 59, Math.round(Number(min))));
  const h = String(Math.floor(clamped / 60)).padStart(2, "0");
  const m = String(clamped % 60).padStart(2, "0");
  return `${h}:${m}`;
}

export function fmtDuration(sec) {
  const s = Math.max(0, Math.round(Number(sec)));
  const m = Math.floor(s / 60);
  const r = s % 60;
  if (m === 0) return `${r}s`;
  return `${m}m ${String(r).padStart(2, "0")}s`;
}

export function fmtDoorType(doorType) {
  switch (doorType) {
    case "auto_slide":
      return "Auto-sliding";
    case "revolving":
      return "Revolving drum";
    case "vestibule_double":
      return "Double vestibule";
    case "heavy_pull":
      return "Heavy manual pull";
    default:
      return "Open / none";
  }
}

export function statusLabel(status) {
  const map = {
    scheduled: "Scheduled",
    in_transit: "In Transit",
    warm_hold: "Warm Hold",
    ready_for_access: "Cleared for Access",
    infusing: "Infusing",
    discharge_watch: "Discharge Watch",
    departed: "Departed",
  };
  return map[status] || status;
}

export function statusTagClass(status) {
  const map = {
    scheduled: "tag-neutral",
    in_transit: "tag-blue",
    warm_hold: "tag-warn",
    ready_for_access: "tag-ok",
    infusing: "tag-ok",
    discharge_watch: "tag-warn",
    departed: "tag-neutral",
  };
  return map[status] || "tag-neutral";
}

export function accessShort(id) {
  const map = {
    port_chest: "Chest Port",
    picc: "PICC",
    piv_fragile: "Fragile PIV",
    piv_standard: "Standard IV",
  };
  return map[id] || id;
}

export function gradeTagClass(grade) {
  if (grade === "Preferred") return "tag-preferred";
  if (grade === "Viable") return "tag-viable";
  return "tag-caution";
}

export function scenarioLabel(scenario) {
  const map = {
    baseline: "Baseline Forecast",
    front_early_90: "Front 90m Early",
    gust_spike: "Gust Spike (+15 km/h)",
    damp_drizzle: "Damp Mist / Icing",
  };
  return map[scenario] || scenario;
}

export function localizeTempText(text, unit = "C") {
  if (unit !== "F") return String(text);
  return String(text).replace(/(-?\d+(?:\.\d+)?)°C/g, (_, raw) => {
    const f = Math.round((Number(raw) * 9) / 5 + 32);
    return `${f}°F`;
  });
}
