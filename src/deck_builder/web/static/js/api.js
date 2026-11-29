/** REST API client for the FastAPI tabletop backend. */

async function request(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const err = await res.json();
      if (err && err.detail) detail = err.detail;
    } catch {
      // ignore non-JSON errors
    }
    throw new Error(detail);
  }
  return res.json();
}

export function fetchCatalog() {
  return request("/api/catalog");
}

export function createMatch(payload) {
  return request("/api/matches", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function postAction(matchId, payload) {
  return request(`/api/matches/${matchId}/action`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function stepAiTurn(matchId) {
  return request(`/api/matches/${matchId}/step-ai`, {
    method: "POST",
  });
}

export function undoMatch(matchId) {
  return request(`/api/matches/${matchId}/undo`, {
    method: "POST",
  });
}

export function restartMatch(matchId) {
  return request(`/api/matches/${matchId}/restart`, {
    method: "POST",
  });
}
