import type { ComponentType } from "react";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router";
import { LoginPage, SetupPage } from "./app/AuthPages";
import { SessionProvider, useMeQuery, useSetupStatus } from "./app/session";
import { Shell } from "./app/Shell";
import Home from "./pages/Home";
import { ErrorNote } from "./ui";

// Screens take different props, and page() passes them through untyped.
type Page = { default: ComponentType<any> };
/** Each screen loads on first visit, so the first paint only carries the shell. */
function page(load: () => Promise<Page>, props: Record<string, unknown> = {}, key?: string) {
  return {
    lazy: async () => {
      const { default: C } = await load();
      return { element: <C key={key} {...props} /> };
    },
  };
}

function NotFound() {
  return (
    <div className="page">
      <h1>Page not found</h1>
      <p className="muted" style={{ marginTop: 8 }}>
        The link may be old. Use the menu or press Ctrl K to jump somewhere.
      </p>
    </div>
  );
}

const router = createBrowserRouter([
  {
    path: "/",
    element: <Shell />,
    children: [
      { index: true, element: <Home /> },
      { path: "me", ...page(() => import("./pages/Me")) },
      { path: "my/devices", ...page(() => import("./pages/cmdb/MyDevices")) },
      { path: "devices", ...page(() => import("./pages/cmdb/Items"), { kind: "hardware" }, "hw") },
      { path: "devices/import", ...page(() => import("./pages/cmdb/Import")) },
      { path: "services", ...page(() => import("./pages/cmdb/Items"), { kind: "service" }, "svc") },
      { path: "items/:id", ...page(() => import("./pages/cmdb/ItemDetail")) },
      { path: "licences", ...page(() => import("./pages/cmdb/Licences")) },
      { path: "licences/:id", ...page(() => import("./pages/cmdb/LicenceDetail")) },
      { path: "alerts", ...page(() => import("./pages/cmdb/Alerts")) },
      { path: "software", ...page(() => import("./pages/cmdb/Software")) },
      { path: "agents", ...page(() => import("./pages/cmdb/Agents")) },
      { path: "money", ...page(() => import("./pages/cmdb/Money")) },
      { path: "admin/automation", ...page(() => import("./pages/admin/Automation")) },
      { path: "lists", ...page(() => import("./pages/cmdb/Lists")) },
      { path: "desk", ...page(() => import("./pages/desk/Queue")) },
      { path: "desk/reports", ...page(() => import("./pages/desk/Reports")) },
      { path: "desk/:number", ...page(() => import("./pages/desk/TicketPage")) },
      { path: "problems", ...page(() => import("./pages/itil/Problems")) },
      { path: "problems/:number", ...page(() => import("./pages/itil/ProblemPage")) },
      { path: "changes", ...page(() => import("./pages/itil/Changes")) },
      { path: "changes/new", ...page(() => import("./pages/itil/ChangeEdit"), {}, "new") },
      { path: "changes/:number", ...page(() => import("./pages/itil/ChangePage")) },
      { path: "changes/:number/edit", ...page(() => import("./pages/itil/ChangeEdit")) },
      { path: "approvals", ...page(() => import("./pages/itil/Approvals")) },
      { path: "portal", ...page(() => import("./pages/portal/Portal")) },
      { path: "portal/report", ...page(() => import("./pages/portal/Report")) },
      { path: "portal/request/:id", ...page(() => import("./pages/portal/RequestItem")) },
      { path: "portal/tickets", ...page(() => import("./pages/portal/MyTickets")) },
      { path: "portal/tickets/:number", ...page(() => import("./pages/portal/PortalTicket")) },
      { path: "kb", ...page(() => import("./pages/kb/Kb")) },
      { path: "kb/new", ...page(() => import("./pages/kb/ArticleEdit"), {}, "new") },
      { path: "kb/:id", ...page(() => import("./pages/kb/Article")) },
      { path: "kb/:id/edit", ...page(() => import("./pages/kb/ArticleEdit")) },
      { path: "admin/desk", ...page(() => import("./pages/admin/DeskSettings")) },
      { path: "admin/catalogue", ...page(() => import("./pages/admin/Catalogue")) },
      { path: "admin/outbox", ...page(() => import("./pages/admin/Outbox")) },
      { path: "admin/people", ...page(() => import("./pages/admin/People")) },
      { path: "admin/groups", ...page(() => import("./pages/admin/Groups")) },
      { path: "admin/departments", ...page(() => import("./pages/admin/Departments")) },
      { path: "admin/audit", ...page(() => import("./pages/admin/Audit")) },
      { path: "admin/api-keys", ...page(() => import("./pages/admin/ApiKeys")) },
      { path: "admin/settings", ...page(() => import("./pages/admin/Settings")) },
      { path: "login", element: <Navigate to="/" replace /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

export default function App() {
  const status = useSetupStatus();
  const me = useMeQuery();
  if (status.error || me.error) return <ErrorNote error={status.error || me.error} />;
  if (!status.data || me.isLoading) return <div className="boot" aria-busy />;
  if (status.data.needs_setup) return <SetupPage />;
  if (!me.data) return <LoginPage org={status.data.org_name} />;
  return (
    <SessionProvider me={me.data} status={status.data}>
      <RouterProvider router={router} />
    </SessionProvider>
  );
}
