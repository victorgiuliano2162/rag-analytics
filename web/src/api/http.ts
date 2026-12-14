export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorizedCallback: (() => void) | null = null;

export function setOnUnauthorized(cb: () => void): void {
  onUnauthorizedCallback = cb;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers ?? {});
  if (method !== "GET" && method !== "HEAD") {
    headers.set("X-Requested-With", "fetch");
    if (options.body && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
  }

  const resp = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "include",
  });

  if (!resp.ok) {
    if (resp.status === 401 && onUnauthorizedCallback && !path.includes("/auth/login")) {
      onUnauthorizedCallback();
    }
    let detail = `Erro HTTP ${resp.status}`;
    try {
      const body = (await resp.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // ignora corpo não-JSON
    }
    throw new ApiError(resp.status, detail);
  }

  return (await resp.json()) as T;
}
