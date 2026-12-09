// When no deployment-specific URL is supplied, keep API requests on the same
// host as the frontend. This works for localhost development and for a LAN
// preview, instead of making a remote browser try to reach its own localhost.
const defaultApiOrigin = typeof window === "undefined"
  ? "http://localhost:5000"
  : `${window.location.protocol}//${window.location.hostname}:5000`;
const API_BASE_URL = (import.meta.env?.VITE_API_URL || defaultApiOrigin).replace(/\/+$/, "");
const DEFAULT_TIMEOUT_MS = 20_000;

export class ApiError extends Error {
  constructor(message, { status = null, code = "API_ERROR", data = null, cause } = {}) {
    super(message, { cause });
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.data = data;
  }
}

async function readResponse(response) {
  if (response.status === 204) return null;
  const text = await response.text();
  if (!text) return null;

  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("json")) {
    try { return JSON.parse(text); }
    catch (cause) {
      if (response.ok) throw new ApiError("The server returned an unreadable response.", { status: response.status, code: "INVALID_RESPONSE", cause });
    }
  }
  return text;
}

function responseErrorMessage(data, status) {
  if (typeof data === "string" && data.trim()) return data;
  return data?.message || data?.error || data?.detail || `Request failed (${status}).`;
}

/** Shared fetch wrapper. Existing service paths and payloads are left to their service modules. */
export async function api(path, options = {}) {
  const {
    timeoutMs = DEFAULT_TIMEOUT_MS,
    invalidateSessionOnUnauthorized = true,
    headers: callerHeaders,
    signal: callerSignal,
    ...requestOptions
  } = options;
  const headers = new Headers(callerHeaders || {});
  const isFormData = typeof FormData !== "undefined" && requestOptions.body instanceof FormData;

  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (requestOptions.body != null && !isFormData && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const controller = new AbortController();
  let timedOut = false;
  const abortFromCaller = () => controller.abort(callerSignal?.reason);
  if (callerSignal?.aborted) abortFromCaller();
  else callerSignal?.addEventListener("abort", abortFromCaller, { once: true });
  const timeoutId = timeoutMs > 0 ? setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs) : null;

  try {
    const response = await fetch(`${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`, {
      ...requestOptions,
      headers,
      signal: controller.signal,
      credentials: "include",
    });
    const data = await readResponse(response);
    if (!response.ok) {
      if (response.status === 401 && invalidateSessionOnUnauthorized) {
        if (typeof window !== "undefined") window.dispatchEvent(new Event("trendvastra:session-invalid"));
      }
      throw new ApiError(responseErrorMessage(data, response.status), {
        status: response.status,
        code: "HTTP_ERROR",
        data,
      });
    }
    return data;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    if (timedOut) throw new ApiError("The request timed out. Please try again.", { code: "TIMEOUT", cause: error });
    if (callerSignal?.aborted) throw new ApiError("The request was cancelled.", { code: "ABORTED", cause: error });
    throw new ApiError("Unable to connect to the service. Check your connection and try again.", { code: "NETWORK_ERROR", cause: error });
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
    callerSignal?.removeEventListener("abort", abortFromCaller);
  }
}

export const apiConfig = Object.freeze({ baseUrl: API_BASE_URL, defaultTimeoutMs: DEFAULT_TIMEOUT_MS });
