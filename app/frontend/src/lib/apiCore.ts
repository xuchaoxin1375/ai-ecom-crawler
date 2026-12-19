import type { ProxyHealthInfo } from "./apiTypes";

export const PROXY_UNHEALTHY_EVENT = "ecom:proxy-unhealthy";

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    options: { code?: string; details?: Record<string, unknown> } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = options.code ?? "";
    this.details = options.details ?? {};
  }
}

export function query(
  params: Record<string, string | number | boolean | undefined>,
): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "" || value === false) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export function notifyProxyUnhealthy(details: Record<string, unknown>): void {
  if (typeof window === "undefined") return;
  const proxy = details.proxy;
  if (typeof proxy !== "object" || proxy === null) return;
  window.dispatchEvent(
    new CustomEvent<ProxyHealthInfo>(PROXY_UNHEALTHY_EVENT, {
      detail: proxy as ProxyHealthInfo,
    }),
  );
}

export async function apiError(response: Response): Promise<ApiError> {
  let message = `请求失败 (${response.status})`;
  let code = "";
  let details: Record<string, unknown> = {};
  try {
    const body = (await response.json()) as {
      detail?: unknown;
      error?: { code?: unknown; message?: unknown; details?: unknown };
    };
    if (typeof body.error?.message === "string") {
      message = body.error.message;
    } else if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail)) {
      message = body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item),
        )
        .join("；");
    } else if (typeof body.detail === "object" && body.detail !== null) {
      const detail = body.detail as {
        code?: unknown;
        message?: unknown;
        details?: unknown;
      };
      if (typeof detail.message === "string") message = detail.message;
      if (typeof detail.code === "string") code = detail.code;
      if (typeof detail.details === "object" && detail.details !== null) {
        details = detail.details as Record<string, unknown>;
      }
    }
    if (typeof body.error?.code === "string") code = body.error.code;
    if (typeof body.error?.details === "object" && body.error.details !== null) {
      details = body.error.details as Record<string, unknown>;
    }
  } catch {
    // Fall through to the status text.
  }
  if (code === "PROXY_UNHEALTHY") notifyProxyUnhealthy(details);
  return new ApiError(message, response.status, { code, details });
}

export function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const current = `${window.location.pathname}${window.location.search}`;
  if (current.startsWith("/login")) return;
  window.location.assign(`/login?next=${encodeURIComponent(current)}`);
}

export async function getJson<T>(
  url: string,
  signal?: AbortSignal,
  cache: RequestCache = "no-store",
): Promise<T> {
  const response = await fetch(url, {
    credentials: "same-origin",
    cache,
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      redirectToLogin();
    }
    throw await apiError(response);
  }
  return (await response.json()) as T;
}

export async function sendJson<T>(
  url: string,
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  body?: unknown,
): Promise<T> {
  const response = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-Requested-With": "XMLHttpRequest",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      redirectToLogin();
    }
    throw await apiError(response);
  }
  return (await response.json()) as T;
}
