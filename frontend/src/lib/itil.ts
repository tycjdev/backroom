import type { Tone } from "../ui";

export const PROBLEM_STATUS: Record<string, { label: string; tone: Tone }> = {
  new: { label: "New", tone: "blue" },
  investigating: { label: "Investigating", tone: "accent" },
  known_error: { label: "Known error", tone: "amber" },
  resolved: { label: "Resolved", tone: "green" },
  closed: { label: "Closed", tone: "neutral" },
};

export const CHANGE_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  awaiting_approval: { label: "Awaiting approval", tone: "amber" },
  approved: { label: "Approved", tone: "accent" },
  rejected: { label: "Rejected", tone: "red" },
  in_progress: { label: "In progress", tone: "blue" },
  completed: { label: "Completed", tone: "green" },
  failed: { label: "Failed", tone: "red" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const CHANGE_TYPE: Record<string, { label: string; hint: string }> = {
  standard: { label: "Standard", hint: "Routine and low risk. Approved in advance." },
  normal: { label: "Normal", hint: "Needs every approver to say yes." },
  emergency: { label: "Emergency", hint: "Something is broken now. One approval is enough." },
};

export const RISK: Record<string, { label: string; tone: Tone }> = {
  low: { label: "Low risk", tone: "green" },
  medium: { label: "Medium risk", tone: "amber" },
  high: { label: "High risk", tone: "red" },
};

/** "Tue, Dec 29, 9:00 PM to 11:00 PM" — one date when the window stays within a day. */
export function windowText(start?: string | null, end?: string | null): string {
  if (!start) return "Not scheduled";
  const s = new Date(start);
  const day = s.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
  const t = (d: Date) => d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (!end) return `${day}, ${t(s)}`;
  const e = new Date(end);
  if (s.toDateString() === e.toDateString()) return `${day}, ${t(s)} to ${t(e)}`;
  return `${day}, ${t(s)} to ${e.toLocaleDateString(undefined, { month: "short", day: "numeric" })}, ${t(e)}`;
}

/** Value for <input type="datetime-local"> from an ISO time, in the browser's zone. */
export function toLocalInput(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function fromLocalInput(v: string): string | null {
  return v ? new Date(v).toISOString() : null;
}
