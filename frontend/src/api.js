const API_BASE = "http://localhost:8000";

async function apiFetch(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, options);

  const text = await res.text();
  let data = null;

  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }

  if (!res.ok) {
    const msg = data?.detail || `HTTP ${res.status}`;
    throw new Error(msg);
  }

  return data;
}

export async function listSessions() {
  return apiFetch("/sessions");
}

export async function createSession(body) {
  return apiFetch("/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function renameSession(sessionId, title) {
  return apiFetch(`/sessions/${sessionId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
}

export async function deleteSession(sessionId) {
  return apiFetch(`/sessions/${sessionId}`, { method: "DELETE" });
}

export async function getSessionMessages(sessionId) {
  return apiFetch(`/sessions/${sessionId}/messages`);
}

export async function pipelineText(body) {
  return apiFetch("/pipeline/text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function pipelineFile(file, sessionId) {
  const form = new FormData();
  form.append("file", file);
  if (sessionId != null) form.append("session_id", String(sessionId));

  return apiFetch("/pipeline/file", {
    method: "POST",
    body: form,
  });
}

export async function pipelineEdit(body) {
  return apiFetch("/pipeline/edit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

/**
 * ✅ NEW: Export backlog as XLSX (downloads file)
 * Backend endpoint: GET /sessions/{session_id}/export/xlsx
 */
export async function exportBacklogXlsx(sessionId) {
  const res = await fetch(`${API_BASE}/sessions/${sessionId}/export/xlsx`, {
    method: "GET",
  });

  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const t = await res.text();
      msg = t || msg;
    } catch {}
    throw new Error(msg);
  }

  const blob = await res.blob();

  // Try filename from Content-Disposition
  const cd = res.headers.get("content-disposition") || "";
  const match = cd.match(/filename="(.+?)"/);
  const filename = match ? match[1] : `backlog_${sessionId}.xlsx`;

  const url = window.URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.URL.revokeObjectURL(url);

  return { ok: true, filename };
}
