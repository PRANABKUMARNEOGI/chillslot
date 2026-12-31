/* Minimal fetch wrapper for ChillSlot REST endpoints */

async function request(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data && data.error) msg = data.error;
    } catch (_) {
      // ignore non-json body
    }
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) return res.json();
  return res.text();
}

export const api = {
  bootstrap: () => request("/api/bootstrap"),
  schedule: (params) => request(`/api/schedule?${new URLSearchParams(params)}`),
  route: (params) => request(`/api/route?${new URLSearchParams(params)}`),
  appointments: (params) => request(`/api/appointments?${new URLSearchParams(params)}`),
  createAppointment: (body) => request("/api/appointments", { method: "POST", body: JSON.stringify(body) }),
  updateAppointment: (id, body) => request(`/api/appointments/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteAppointment: (id) => request(`/api/appointments/${id}`, { method: "DELETE" }),
  shiftAppointment: (id, deltaMin, newHoldMin = null) =>
    request(`/api/appointments/${id}/shift`, {
      method: "POST",
      body: JSON.stringify({ delta_min: deltaMin, new_hold_min: newHoldMin }),
    }),
  applyAdvisories: (advisories) =>
    request("/api/appointments/apply-advisories", {
      method: "POST",
      body: JSON.stringify({ advisories }),
    }),
  observations: (patientCode = "") =>
    request(patientCode ? `/api/observations?patient_code=${encodeURIComponent(patientCode)}` : "/api/observations"),
  recordObservation: (body) =>
    request("/api/observations", { method: "POST", body: JSON.stringify(body) }),
  downloadIcs: async (body) => {
    const res = await fetch("/api/export/ics", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error("Failed to export calendar file.");
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `chillslot-${body.date}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
