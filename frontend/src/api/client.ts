import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

/** Typed client for the FastAPI backend. Types come from `npm run gen:api`. */
export const api = createClient<paths>({ baseUrl: "/api" });

type S = components["schemas"];
export type Person = S["PersonOut"];
export type Search = S["SearchOut"];
export type SearchDetail = S["SearchDetail"];
export type Job = S["JobOut"];
export type Draft = S["DraftOut"];
export type DraftCreate = S["DraftCreate"];
export type SearchCreate = S["SearchCreate"];
export type Profile = S["ProfileOut"];
export type GmailStatus = S["GmailStatus"];

/** Full-page navigation (not fetch): the backend redirects the browser on to Google's consent screen. */
export const GMAIL_CONNECT_URL = "/api/auth/google/start";

/** /usage is a free-form dict on the backend, so it is typed by hand here. */
export interface ToolUsage {
  used: number;
  limit: number;
  remaining: number;
}
export interface Usage {
  day_start_utc: string;
  resets_at_utc: string;
  tools: Record<"description_search" | "linkedin_search" | "email_lookup", ToolUsage>;
  shared: { used: number; limit: number };
  note: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public code?: string,
  ) {
    super(message);
  }
}

/** Unwraps an openapi-fetch result: returns data or throws an ApiError with a readable message. */
export function unwrap<T>(res: { data?: T; error?: unknown; response: Response }): T {
  if (res.error !== undefined || !res.response.ok) {
    const detail = (res.error as { detail?: unknown } | undefined)?.detail;
    let message = `Request failed (HTTP ${res.response.status})`;
    let code: string | undefined;
    if (typeof detail === "string") message = detail;
    else if (Array.isArray(detail)) message = detail.map((d: { msg?: string }) => d.msg).join("; ");
    else if (detail && typeof detail === "object") {
      const d = detail as { message?: string; code?: string };
      message = d.message ?? message;
      code = d.code;
    }
    throw new ApiError(message, res.response.status, code);
  }
  return res.data as T;
}
