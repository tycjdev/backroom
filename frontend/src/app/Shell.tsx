import * as Menu from "@radix-ui/react-dropdown-menu";
import { MagnifyingGlass, Moon, SignOut, Sun, UserCircle } from "@phosphor-icons/react";
import { useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { post } from "../api/client";
import { primaryRole } from "../lib/format";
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

function Palette({ open, onOpenChange }: { open: boolean; onOpenChange: (v: boolean) => void }) {
  const nav = useNavigate();
  const { can } = useSession();
  const signOut = useSignOut();
  const go = (to: string) => {
    onOpenChange(false);
    nav(to);
  };
  if (!open) return null;
  return (
    <>
      <div className="scrim" onClick={() => onOpenChange(false)} />
      <Command className="cmdk" label="Jump to" loop onKeyDown={(e) => e.key === "Escape" && onOpenChange(false)}>
        <Command.Input autoFocus placeholder="Jump to a page or run a command" />
        <Command.List>
          <Command.Empty>Nothing matches that.</Command.Empty>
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
  const { me, status, can } = useSession();
  const [palette, setPalette] = useState(false);
  const [theme, setThemeState] = useState(getTheme());
  const signOut = useSignOut();
  const isMac = navigator.platform.toLowerCase().includes("mac");
  const queue = useQueueCounts(can("agent", "auditor"));
  const approvals = useMyApprovals(can("approver"));
  const counts = { data: { ...(queue.data ?? {}), approvals: approvals.data?.length ?? 0 } as Record<string, number> };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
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
      <aside className="sidebar">
        <div className="brand">
          <Mark />
          <div style={{ minWidth: 0 }}>
            <div className="brand__name">Backroom</div>
            <div className="brand__org">{status.org_name}</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {NAV.map((section, i) => {
            const items = section.items.filter((it) => allowed(it, can));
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
          <button className="jump" onClick={() => setPalette(true)}>
            <MagnifyingGlass size={15} />
            <span>Jump to…</span>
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
