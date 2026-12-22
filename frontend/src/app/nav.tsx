import {
  Bell,
  ChartLineUp,
  Lightning,
  BookOpenText,
  Package,
  ShieldCheck,
  Bug,
  CalendarCheck,
  Stamp,
  EnvelopeSimple,
  Headset,
  Lifebuoy,
  SlidersHorizontal,
  Storefront,
  Tray,
  Buildings,
  Certificate,
  CurrencyCircleDollar,
  Desktop,
  Laptop,
  ListBullets,
  TreeStructure,
  ClockCounterClockwise,
  Gear,
  House,
  Key,
  UsersThree,
  UserCircle,
  type Icon,
} from "@phosphor-icons/react";

export interface NavItem {
  to: string;
  label: string;
  icon: Icon;
  roles?: string[]; // any of; admin always allowed
  keywords?: string;
  count?: string; // key into the queue counts
}

export interface NavSection {
  heading?: string;
  items: NavItem[];
}

export const NAV: NavSection[] = [
  {
    items: [
      { to: "/", label: "Home", icon: House },
      { to: "/portal", label: "Get help", icon: Lifebuoy, keywords: "portal report problem request ask it" },
      { to: "/portal/tickets", label: "My requests", icon: Tray, keywords: "my tickets status" },
      { to: "/my/devices", label: "My devices", icon: Laptop, keywords: "laptop phone mine" },
      { to: "/kb", label: "Knowledge", icon: BookOpenText, keywords: "articles how to answers kb" },
    ],
  },
  {
    heading: "Service desk",
    items: [
      { to: "/desk", label: "Tickets", icon: Headset, roles: ["agent", "auditor"], keywords: "queue incidents requests desk", count: "mine" },
      { to: "/problems", label: "Problems", icon: Bug, roles: ["agent", "approver", "auditor"], keywords: "known errors root cause workaround" },
      { to: "/changes", label: "Changes", icon: CalendarCheck, roles: ["agent", "approver", "auditor"], keywords: "change calendar cab freeze release" },
      { to: "/desk/reports", label: "Desk reports", icon: ChartLineUp, roles: ["agent", "auditor"], keywords: "sla volume backlog mttr metrics reports" },
      { to: "/approvals", label: "Approvals", icon: Stamp, roles: ["approver"], keywords: "approve cab changes pending", count: "approvals" },
    ],
  },
  {
    heading: "Assets",
    items: [
      { to: "/devices", label: "Devices", icon: Desktop, roles: ["agent", "approver", "auditor"], keywords: "hardware laptops servers assets cmdb" },
      { to: "/services", label: "Services", icon: TreeStructure, roles: ["agent", "approver", "auditor"], keywords: "applications cmdb business services" },
      { to: "/licences", label: "Licences", icon: Certificate, roles: ["agent", "approver", "auditor"], keywords: "software seats subscriptions" },
      { to: "/software", label: "Software", icon: Package, roles: ["agent", "approver", "auditor"], keywords: "installed apps compliance licence check" },
      { to: "/agents", label: "Agents", icon: ShieldCheck, roles: ["agent", "auditor"], keywords: "inventory install enrol discovery" },
      { to: "/alerts", label: "Alerts", icon: Bell, roles: ["agent", "approver", "auditor"], keywords: "warranty renewal refresh" },
      { to: "/money", label: "Money", icon: CurrencyCircleDollar, roles: ["agent", "approver", "auditor"], keywords: "cost budget spend forecast" },
      { to: "/lists", label: "Lists", icon: ListBullets, roles: ["agent", "auditor"], keywords: "locations models vendors products" },
    ],
  },
  {
    heading: "Admin",
    items: [
      { to: "/admin/people", label: "People", icon: UsersThree, roles: ["admin"], keywords: "users invite roles" },
      { to: "/admin/groups", label: "Groups", icon: UserCircle, roles: ["admin"], keywords: "teams assignment" },
      { to: "/admin/departments", label: "Departments", icon: Buildings, roles: ["admin"], keywords: "cost centre" },
      { to: "/admin/desk", label: "Desk settings", icon: SlidersHorizontal, roles: ["admin"], keywords: "sla targets business hours holidays categories" },
      { to: "/admin/catalogue", label: "Request catalogue", icon: Storefront, roles: ["admin"], keywords: "catalogue forms requests portal" },
      { to: "/admin/automation", label: "Automation", icon: Lightning, roles: ["admin"], keywords: "rules routing webhooks slack teams integration" },
      { to: "/admin/outbox", label: "Email outbox", icon: EnvelopeSimple, roles: ["admin"], keywords: "mail smtp sent" },
      { to: "/admin/audit", label: "Audit log", icon: ClockCounterClockwise, roles: ["agent", "auditor"], keywords: "history changes" },
      { to: "/admin/api-keys", label: "API keys", icon: Key, roles: ["agent", "auditor"], keywords: "tokens integration" },
      { to: "/admin/settings", label: "Settings", icon: Gear, roles: ["admin"], keywords: "organisation currency time zone" },
    ],
  },
];

export function allowed(item: NavItem, can: (...r: string[]) => boolean) {
  return !item.roles || can(...item.roles);
}
