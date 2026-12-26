import { QueryClient, useQuery } from "@tanstack/react-query";
import type { User } from "./types";
export const cache = new QueryClient({
  defaultOptions: {
    queries: { retry: false, staleTime: 10000, refetchOnWindowFocus: true },
    mutations: { retry: false },
  },
});
let access = "",
  generation = 0,
  renewal: Promise<void> | undefined;
const slot = "resolve-tab";
export const randomId = () => crypto.randomUUID().replaceAll("-", "");
export const D = "/v1/dashboard";
export class HttpError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}
export function clearSession() {
  generation++;
  access = "";
  renewal = undefined;
  sessionStorage.removeItem(slot);
  cache.clear();
  window.dispatchEvent(new Event("signed-out"));
}
type Frame = { stage?: string; delta?: string };
type Progress = (frame: Frame) => void;

async function streamed<T>(
  res: Response,
  version: number,
  onFrame?: Progress,
): Promise<T> {
  const reader = res.body?.pipeThrough(new TextDecoderStream()).getReader();
  if (!reader) throw new Error("No response stream");
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (version !== generation) throw new Error("Session changed");
      if (done) break;
      buffer += value;
      let pos: number;
      while ((pos = buffer.indexOf("\n")) >= 0) {
        const frame = JSON.parse(buffer.slice(0, pos));
        buffer = buffer.slice(pos + 1);
        if (frame.error) throw new HttpError(frame.error, frame.status);
        if (frame.result) return frame.result as T;
        onFrame?.(frame);
      }
    }
    throw new Error(
      "Response interrupted. Retry to recover the original request.",
    );
  } finally {
    reader.releaseLock();
  }
}

async function send<T>(
  url: string,
  body?: unknown,
  method = "GET",
  signal?: AbortSignal,
  key?: string,
  onFrame?: Progress,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (access) headers.Authorization = "Bearer " + access;
  if (key) headers["Idempotency-Key"] = key;
  if (url.startsWith("/v1/browser/"))
    headers["X-Resolve-Tab"] = sessionStorage.getItem(slot) || "";
  const end = AbortSignal.timeout(url.startsWith("/chat") ? 180000 : 40000);
  const version = generation;
  let res: Response;
  try {
    res = await fetch("/api" + url, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: signal ? AbortSignal.any([signal, end]) : end,
      credentials: "same-origin",
      redirect: "error",
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new HttpError("Unable to reach the ResolveAI server.", 0);
  }
  if (
    res.ok &&
    res.headers.get("content-type")?.startsWith("application/x-ndjson")
  )
    return streamed<T>(res, version, onFrame);
  const result =
    res.ok && res.headers.get("content-type")?.startsWith("image/jpeg")
      ? await res.blob()
      : await res.json().catch(() => null);
  if (version !== generation) throw new Error("Session changed");
  if (!res.ok)
    throw new HttpError(
      result?.error?.message || "Request unavailable. Please try again.",
      res.status,
    );
  return result;
}
function renew() {
  if (!renewal)
    renewal = send<{ access_token: string }>("/v1/browser/refresh", {}, "POST")
      .then((r) => {
        access = r.access_token;
      })
      .catch((e) => {
        if (e instanceof HttpError && [401, 403].includes(e.status))
          clearSession();
        throw e;
      })
      .finally(() => {
        renewal = undefined;
      });
  return renewal;
}
export async function api<T>(
  url: string,
  body?: unknown,
  method = body === undefined ? "GET" : "POST",
  signal?: AbortSignal,
  key?: string,
  onFrame?: Progress,
): Promise<T> {
  const before = access;
  try {
    return await send<T>(url, body, method, signal, key, onFrame);
  } catch (e) {
    if (
      !(e instanceof HttpError) ||
      e.status !== 401 ||
      !sessionStorage.getItem(slot)
    )
      throw e;
    if (before === access) await renew();
    return send<T>(url, body, method, signal, key, onFrame);
  }
}
export async function restore() {
  if (!sessionStorage.getItem(slot)) return null;
  await renew();
  return api<User>("/v1/auth/me");
}
export async function login(body: unknown) {
  cache.clear();
  const attempt = randomId();
  sessionStorage.setItem(slot, attempt);
  try {
    const data = await send<{ access_token: string }>(
      "/v1/browser/login",
      body,
      "POST",
    );
    access = data.access_token;
    return await api<User>("/v1/auth/me");
  } catch (error) {
    if (sessionStorage.getItem(slot) === attempt) clearSession();
    throw error;
  }
}
export async function logout(all = false) {
  try {
    await api("/v1/browser/logout?everywhere=" + all, {}, "POST");
  } finally {
    clearSession();
  }
}
export function useData<T>(path: string, interval?: number) {
  return useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => api<T>(path, undefined, "GET", signal),
    enabled: !!path,
    refetchInterval: interval,
  });
}
export function refresh() {
  return cache.invalidateQueries();
}
export function params(data: Record<string, number | string | undefined>) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(data))
    if (v !== undefined && v !== "") p.set(k, String(v));
  return "?" + p.toString();
}
