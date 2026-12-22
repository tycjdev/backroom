import type { Tone } from "../ui";

export const TYPE_LABEL: Record<string, string> = {
  laptop: "Laptop",
  desktop: "Desktop",
  server: "Server",
  virtual_machine: "Virtual machine",
  network: "Network",
  printer: "Printer",
  phone: "Phone or tablet",
  monitor: "Monitor",
  peripheral: "Peripheral",
  application: "Application",
  business_service: "Business service",
  database: "Database",
};

export const TYPE_PLURAL: Record<string, string> = {
  laptop: "Laptops",
  desktop: "Desktops",
  server: "Servers",
  virtual_machine: "Virtual machines",
  network: "Network",
  printer: "Printers",
  phone: "Phones",
  monitor: "Monitors",
  peripheral: "Peripherals",
  application: "Applications",
  business_service: "Business services",
  database: "Databases",
};

export const HARDWARE = ["laptop", "desktop", "server", "virtual_machine", "network", "printer", "phone", "monitor", "peripheral"];
export const SERVICES = ["application", "business_service", "database"];

export const STATUS: Record<string, { label: string; tone: Tone }> = {
  planned: { label: "Planned", tone: "violet" },
  in_stock: { label: "In stock", tone: "blue" },
  in_use: { label: "In use", tone: "green" },
  in_repair: { label: "In repair", tone: "amber" },
  retired: { label: "Retired", tone: "neutral" },
  disposed: { label: "Disposed", tone: "neutral" },
};

export const CRITICALITY: Record<string, { label: string; tone: Tone }> = {
  low: { label: "Low", tone: "neutral" },
  medium: { label: "Medium", tone: "blue" },
  high: { label: "High", tone: "amber" },
  critical: { label: "Critical", tone: "red" },
};

export const REL_LABEL: Record<string, { out: string; in: string }> = {
  depends_on: { out: "Depends on", in: "Needed by" },
  runs_on: { out: "Runs on", in: "Hosts" },
  connects_to: { out: "Connects to", in: "Connected from" },
};

export const LICENCE_TYPE: Record<string, string> = { per_user: "Per person", per_device: "Per device", site: "Site-wide" };
export const BILLING: Record<string, string> = { one_time: "One-time", monthly: "Monthly", annual: "Yearly" };
export const LOCATION_KIND: Record<string, string> = {
  office: "Office",
  datacentre: "Data centre",
  warehouse: "Warehouse",
  plant: "Plant",
  remote: "Remote",
};
export const ALERT_KIND: Record<string, { label: string; tone: Tone }> = {
  warranty: { label: "Warranty", tone: "amber" },
  renewal: { label: "Renewal", tone: "blue" },
  refresh: { label: "Refresh", tone: "violet" },
  over_allocated: { label: "Over-allocated", tone: "red" },
};

/** Days from today to an ISO date (negative when past). */
export function daysUntil(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  const t = new Date();
  t.setHours(0, 0, 0, 0);
  return Math.round((d.getTime() - t.getTime()) / 86400000);
}
