import * as Menu from "@radix-ui/react-dropdown-menu";
import { List, MagnifyingGlass, Moon, SignOut, Sun, UserCircle } from "@phosphor-icons/react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { get, post, type Page, type Schemas } from "../api/client";
import { primaryRole } from "../lib/format";
import { TYPE_LABEL } from "../lib/labels";
import { Avatar, Kbd } from "../ui";
import { Mark } from "./Brand";
import { useQueueCounts } from "../pages/desk/Queue";
import { useMyApprovals } from "../pages/itil/Approvals";
import { allowed, NAV } from "./nav";
import { NotificationBell } from "./Notifications";
import { useSession } from "./session";
import { getTheme, setTheme } from "./theme";

function useSignOut() {
  const qc = useQueryClient();
  return async () => {
    try {
      await post("/auth/logout");
    } finally {
      qc.clear();
      window.location.assign("/");
    }
  };
}

type Hit = { key: string; to: string; ref: string; title: string; note?: string };

/** Looks through real records as you type: tickets, devices and services, problems, changes, people and articles. */
function useRecordSearch(term: string) {
  const { can } = useSession();
  const [q, setQ] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setQ(term.trim()), 180);
    return () => clearTimeout(t);
  }, [term]);
  const staff = can("agent", "approver", "auditor");
  const desk = can("agent", "auditor");
  const admin = can("admin");
  return useQuery({
    queryKey: ["jump", q, staff, desk, admin],
    enabled: q.length > 1,
    placeholderData: keepPreviousData,
    staleTime: 15_000,
    queryFn: async () => {
      const find = async <T,>(on: boolean, path: string, params: Record<string, unknown>, map: (x: T) => Hit): Promise<Hit[]> => {
        if (!on) return [];
        // One kind of record failing shouldn't empty the whole list.
        const r = await get<Page<T>>(path, { q, limit: 4, ...params } as never).catch(() => null);
        return r ? r.items.map(map) : [];
      };
      const [tickets, items, problems, changes, people, articles] = await Promise.all([
        find<Schemas["TicketRow"]>(desk, "/tickets", { view: "all" }, (t) => ({ key: `t${t.id}`, to: `/desk/${t.number}`, ref: t.ref, title: t.title, note: t.requester.name })),
        find<Schemas["CIOut"]>(staff, "/items", {}, (c) => ({ key: `i${c.id}`, to: `/items/${c.id}`, ref: c.tag ?? TYPE_LABEL[c.ci_type], title: c.name, note: c.owner?.name })),
        find<Schemas["ProblemRow"]>(staff, "/problems", { state: "all" }, (p) => ({ key: `p${p.id}`, to: `/problems/${p.number}`, ref: p.ref, title: p.title })),
        find<Schemas["ChangeRow"]>(staff, "/changes", { state: "all" }, (c) => ({ key: `c${c.id}`, to: `/changes/${c.number}`, ref: c.ref, title: c.title })),
        find<Schemas["UserOut"]>(admin, "/users", {}, (u) => ({ key: `u${u.id}`, to: `/admin/people?q=${encodeURIComponent(u.name)}`, ref: "Person", title: u.name, note: u.email })),
        find<Schemas["ArticleRow"]>(true, "/kb", {}, (a) => ({ key: `a${a.id}`, to: `/kb/${a.id}`, ref: "Article", title: a.title })),
      ]);
      return { q, hits: [...tickets, ...items, ...problems, ...changes, ...people, ...articles] };
    },
  });
}

function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav = useNavigate();
  const { can } = useSession();
  const signOut = useSignOut();
  const [term, setTerm] = useState("");
  const found = useRecordSearch(open ? term : "");
  useEffect(() => {
    if (!open) setTerm("");
  }, [open]);
  const go = (to: string) => {
    onOpenChange(false);
    nav(to);
  };
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={() => onOpenChange(false)} />
      <Command className="cmdk" label="Search or jump to" loop filter={(value, search) => (value.toLowerCase().includes(search.trim().toLowerCase()) ? 1 : 0)} onKeyDown={(e) => e.key === "Escape" && onOpenChange(false)}>
        <Command.Input autoFocus value={term} onValueChange={setTerm} placeholder="Search tickets, devices, people and pages" />
        <Command.List>
          {found.data?.hits.length && term.trim().length > 1 ? null : <Command.Empty>{found.isFetching ? "Searching…" : "Nothing matches that."}</Command.Empty>}
          {term.trim().length > 1 && found.data?.hits.length ? (
            <Command.Group heading="Records" forceMount>
              {found.data.hits.map((h) => (
                <Command.Item key={h.key} value={`record ${h.key}`} forceMount onSelect={() => go(h.to)}>
                  <span className="cmdk__ref">{h.ref}</span>
                  <span className="cmdk__title">{h.title}</span>
                  {h.note ? <span className="cmdk__hint">{h.note}</span> : null}
                </Command.Item>
              ))}
            </Command.Group>
          ) : null}
          <Command.Group heading="Go to">
            {NAV.flatMap((s) => s.items)
              .filter((i) => allowed(i, can))
              .map((i) => (
                <Command.Item key={i.to} value={`${i.label} ${i.keywords ?? ""}`} onSelect={() => go(i.to)}>
                  <i.icon size={16} /> {i.label}
                </Command.Item>
              ))}
            <Command.Item value="my profile account password" onSelect={() => go("/me")}>
              <UserCircle size={16} /> My profile
            </Command.Item>
          </Command.Group>
          <Command.Group heading="Commands">
            <Command.Item
              value="toggle theme dark light mode"
              onSelect={() => {
                setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
                onOpenChange(false);
              }}
            >
              <Moon size={16} /> Switch light or dark
            </Command.Item>
            <Command.Item value="sign out log out" onSelect={signOut}>
              <SignOut size={16} /> Sign out
            </Command.Item>
          </Command.Group>
        </Command.List>
      </Command>
    </>
  );
}

export function Shell() {
  const { pathname } = useLocation();
  const { me, status, can, isStaff } = useSession();
  const [palette, setPalette] = useState(false);
  const [menu, setMenu] = useState(false);
  const [theme, setThemeState] = useState(getTheme());
  const signOut = useSignOut();
  const isMac = navigator.platform.toLowerCase().includes("mac");
  const queue = useQueueCounts(can("agent", "auditor"));
  const approvals = useMyApprovals(can("approver"));
  const counts = { data: { ...(queue.data ?? {}), approvals: approvals.data?.length ?? 0 } as Record<string, number> };

  // On a phone the menu is a drawer. Going anywhere closes it.
  useEffect(() => setMenu(false), [pathname]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenu(false);
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPalette((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="shell">
      {menu ? <div className="scrim drawer-scrim" onClick={() => setMenu(false)} /> : null}
      <aside className={`sidebar ${menu ? "is-open" : ""}`} id="main-menu">
        <div className="brand">
          <Mark />
          <div style={{ minWidth: 0 }}>
            <div className="brand__name">Backroom</div>
            <div className="brand__org">{status.org_name}</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {NAV.map((section, i) => {
            // Employees already land on Get help, so a second link to it would only confuse.
            const items = section.items.filter((it) => allowed(it, can) && (isStaff || it.to !== "/portal"));
            if (!items.length) return null;
            return (
              <div key={i} className={section.heading ? "nav__section" : undefined}>
                {section.heading ? <div className="nav__heading">{section.heading}</div> : null}
                {items.map((it) => (
                  <NavLink key={it.to} to={it.to} end={it.to === "/" || it.to === "/portal"} className={({ isActive }) => `nav__item ${isActive && !(it.to === "/desk" && pathname.startsWith("/desk/reports")) ? "active" : ""}`}>
                    <it.icon size={17} />
                    {it.label}
                    {it.count && counts.data?.[it.count] ? <span className="nav__count num">{counts.data[it.count]}</span> : null}
                  </NavLink>
                ))}
              </div>
            );
          })}
        </nav>
        <div className="sidebar__foot">
          <Menu.Root>
            <Menu.Trigger asChild>
              <button className="me" aria-label="Your account">
                <Avatar name={me.name} />
                <span style={{ minWidth: 0 }}>
                  <div className="me__name">{me.name}</div>
                  <div className="me__role">{primaryRole(me.roles)}</div>
                </span>
              </button>
            </Menu.Trigger>
            <Menu.Portal>
              <Menu.Content className="menu" side="top" align="start" sideOffset={6}>
                <div className="menu__label">{me.email}</div>
                <Menu.Item className="menu__item" asChild>
                  <NavLink to="/me">
                    <UserCircle size={16} /> My profile
                  </NavLink>
                </Menu.Item>
                <Menu.Item
                  className="menu__item"
                  onSelect={() => {
                    const next = theme === "dark" ? "light" : theme === "light" ? "system" : "dark";
                    setTheme(next);
                    setThemeState(next);
                  }}
                >
                  {theme === "dark" ? <Moon size={16} /> : <Sun size={16} />} Theme: {theme}
                </Menu.Item>
                <div className="menu__sep" />
                <Menu.Item className="menu__item" onSelect={signOut}>
                  <SignOut size={16} /> Sign out
                </Menu.Item>
              </Menu.Content>
            </Menu.Portal>
          </Menu.Root>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <button className="burger" aria-label="Open the menu" aria-expanded={menu} aria-controls="main-menu" onClick={() => setMenu(true)}>
            <List size={20} />
          </button>
          <button className="jump" onClick={() => setPalette(true)}>
            <MagnifyingGlass size={15} />
            <span>Search or jump to…</span>
            <Kbd>{isMac ? "⌘" : "Ctrl"}</Kbd>
            <Kbd>K</Kbd>
          </button>
          <div className="spacer" />
          {status.demo_mode ? <span className="badge badge--amber">Demo data</span> : null}
          <NotificationBell />
        </header>
        <Outlet />
      </div>
      <Palette open={palette} onOpenChange={setPalette} />
    </div>
  );
}
