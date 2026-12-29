export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly fields: Record<string, string>,
  ) {
    super(message);
  }
}

const OFFLINE = "Upkeep could not be reached. Check your connection and try again.";

async function send<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      ...init,
      headers: { "X-Upkeep-Client": "web", ...init.headers },
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch {
    throw new ApiError(OFFLINE, 0, "offline", {});
  }
  const text = await response.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    throw new ApiError(OFFLINE, response.status, "bad_response", {});
  }
  if (!response.ok) {
    const error = (data as { error?: { message: string; code: string; fields: Record<string, string> } })?.error;
    throw new ApiError(error?.message ?? OFFLINE, response.status, error?.code ?? "unknown", error?.fields ?? {});
  }
  return data as T;
}

export const get = <T>(path: string) => send<T>(path, { method: "GET" });

export const call = <T>(method: "POST" | "PUT" | "PATCH", path: string, body: unknown = {}) =>
  send<T>(path, { method, body: JSON.stringify(body), headers: { "Content-Type": "application/json" } });

export const post = <T>(path: string, body?: unknown) => call<T>("POST", path, body);

/** Send a JSON payload with files as one multipart request. */
export function upload<T>(path: string, payload: unknown, files: File[], headers: Record<string, string> = {}, extra: Record<string, string> = {}) {
  const form = new FormData();
  if (payload !== undefined) form.set("payload", JSON.stringify(payload));
  for (const [k, v] of Object.entries(extra)) form.set(k, v);
  for (const f of files) form.append("files", f);
  return send<T>(path, { method: "POST", body: form, headers });
}

/** Identifies one submission, so a retry cannot create a second record. */
export function requestKey(): string {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}
