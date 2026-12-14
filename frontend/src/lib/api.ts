/** Fetch JSON from the Argus API, raising the server's own message on failure. */
export async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const raw = await res.text();
  let parsed: unknown = {};
  try {
    parsed = raw ? JSON.parse(raw) : {};
  } catch {
    parsed = { detail: raw };
  }
  if (!res.ok) {
    const detail = (parsed as { detail?: string })?.detail || `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return parsed as T;
}
