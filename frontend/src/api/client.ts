import type { components } from "./schema";

export type Schemas = components["schemas"];

export interface ProblemBody {
  title: string;
  status: number;
  detail: string;
  code?: string;
  request_id?: string;
  errors?: { field: string; message: string }[];
}

export class ApiError extends Error {
  status: number;
  code?: string;
  requestId?: string;
  fieldErrors: Record<string, string>;

  constructor(body: ProblemBody) {
    super(body.detail || body.title);
    this.status = body.status;
    this.code = body.code;
    this.requestId = body.request_id;
    this.fieldErrors = Object.fromEntries((body.errors ?? []).map((e) => [e.field, e.message]));
  }
}

function csrfToken(): string | undefined {
  return document.cookie
    .split("; ")
    .find((c) => c.startsWith("backroom_csrf="))
    ?.split("=")[1];
}

type Query = Record<string, string | number | boolean | null | undefined>;

function withQuery(path: string, query?: Query): string {
  if (!query) return path;
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const qs = params.toString();
  return qs ? `${path}?${qs}` : path;
}

export async function api<T>(
  method: "GET" | "POST" | "PATCH" | "PUT" | "DELETE",
  path: string,
  options: { body?: unknown; query?: Query } = {},
): Promise<T> {
  const headers: Record<string, string> = { accept: "application/json" };
  if (options.body !== undefined) headers["content-type"] = "application/json";
  if (method !== "GET") {
    const token = csrfToken();
    if (token) headers["x-csrf-token"] = token;
  }
  let res: Response;
  try {
    res = await fetch(withQuery(`/api/v1${path}`, options.query), {
      method,
      headers,
      credentials: "same-origin",
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
  } catch {
    throw new ApiError({ title: "Offline", status: 0, detail: "Backroom can't be reached. Check your connection." });
  }
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) {
    throw new ApiError(
      data && typeof data === "object" && "status" in data
        ? (data as ProblemBody)
        : { title: res.statusText, status: res.status, detail: res.statusText },
    );
  }
  return data as T;
}

export const get = <T,>(path: string, query?: Query) => api<T>("GET", path, { query });
export const post = <T,>(path: string, body?: unknown) => api<T>("POST", path, { body });
export const patch = <T,>(path: string, body?: unknown) => api<T>("PATCH", path, { body });
export const put = <T,>(path: string, body?: unknown) => api<T>("PUT", path, { body });
export const del = <T,>(path: string) => api<T>("DELETE", path);

export interface Page<T> {
  items: T[];
  total: number;
  next_cursor: string | null;
}

/** Multipart upload with the CSRF header. */
export async function upload<T>(path: string, file: File, fields: Record<string, string> = {}): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  for (const [k, v] of Object.entries(fields)) body.append(k, v);
  const headers: Record<string, string> = { accept: "application/json" };
  const token = csrfToken();
  if (token) headers["x-csrf-token"] = token;
  const res = await fetch(`/api/v1${path}`, { method: "POST", body, headers, credentials: "same-origin" });
  const text = await res.text();
  const data = text ? JSON.parse(text) : undefined;
  if (!res.ok) {
    throw new ApiError(
      data && typeof data === "object" && "status" in data
        ? (data as ProblemBody)
        : { title: res.statusText, status: res.status, detail: res.statusText },
    );
  }
  return data as T;
}
