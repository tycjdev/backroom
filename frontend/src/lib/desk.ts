import type { Tone } from "../ui";

export const TICKET_STATUS: Record<string, { label: string; tone: Tone; short?: string }> = {
  new: { label: "New", tone: "blue" },
  open: { label: "Open", tone: "accent" },
  waiting_on_requester: { label: "Waiting on requester", tone: "amber", short: "Waiting on you" },
  waiting_on_vendor: { label: "Waiting on vendor", tone: "violet", short: "Waiting on a supplier" },
  resolved: { label: "Resolved", tone: "green" },
  closed: { label: "Closed", tone: "neutral" },
};

export const PRIORITY: Record<string, { label: string; long: string }> = {
  p1: { label: "P1", long: "Critical" },
  p2: { label: "P2", long: "High" },
  p3: { label: "P3", long: "Medium" },
  p4: { label: "P4", long: "Low" },
};

export const LEVEL: Record<number, string> = { 1: "High", 2: "Medium", 3: "Low" };
export const IMPACT_HINT: Record<number, string> = {
  1: "A team, a site or a business service",
  2: "A few people",
  3: "One person",
};
export const URGENCY_HINT: Record<number, string> = {
  1: "Work has stopped",
  2: "Work is slowed down",
  3: "It can wait",
};

export const RESOLUTION: Record<string, string> = {
  fixed: "Fixed",
  workaround: "Workaround given",
  fulfilled: "Request fulfilled",
  no_fault_found: "No fault found",
  duplicate: "Duplicate",
  cancelled: "Cancelled",
};

export const QUEUE_VIEWS: { key: string; label: string; hint: string }[] = [
  { key: "mine", label: "Assigned to me", hint: "Open tickets you own" },
  { key: "unassigned", label: "Unassigned", hint: "In your groups with no owner" },
  { key: "groups", label: "My groups", hint: "Everything open in your groups" },
  { key: "breaching", label: "At risk", hint: "Past or within 4 hours of the resolve target" },
  { key: "waiting", label: "Waiting", hint: "On the requester or a supplier" },
  { key: "open", label: "All open", hint: "Every open ticket" },
  { key: "resolved", label: "Resolved", hint: "Resolved and closed" },
];

function span(minutes: number): string {
  const m = Math.round(Math.abs(minutes));
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return m % 60 && h < 10 ? `${h}h ${m % 60}m` : `${h}h`;
  return `${Math.round(h / 24)}d`;
}

export type SlaState = { text: string; tone: "ok" | "soon" | "late" | "paused" | "done" | "none" };

/** How a ticket stands against its resolve target, in words. */
export function slaState(t: {
  status: string;
  resolve_due_at?: string | null;
  sla_paused_at?: string | null;
  resolve_breached?: boolean;
  resolved_at?: string | null;
}): SlaState {
  if (!t.resolve_due_at) return { text: "No target", tone: "none" };
  if (t.status === "resolved" || t.status === "closed") {
    const late = t.resolve_breached;
    return { text: late ? "Missed target" : "Met target", tone: late ? "late" : "done" };
  }
  if (t.sla_paused_at) return { text: "Paused", tone: "paused" };
  const mins = (new Date(t.resolve_due_at).getTime() - Date.now()) / 60000;
  if (mins < 0) return { text: `${span(mins)} over`, tone: "late" };
  if (t.resolve_breached) return { text: "Missed target", tone: "late" };
  return { text: `${span(mins)} left`, tone: mins <= 240 ? "soon" : "ok" };
}
