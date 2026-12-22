import {
  ArrowRight,
  BookOpenText,
  Briefcase,
  Desktop,
  Headset,
  Key,
  Laptop,
  MagnifyingGlass,
  Package,
  ShieldCheck,
  Wrench,
  type Icon,
} from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { get, type Page, type Schemas } from "../../api/client";
import { useSession } from "../../app/session";
import { ago } from "../../lib/format";
import { useDebounced } from "../../ui/pickers";
import { TicketStatus, type TicketRow } from "../desk/parts";

export const CATALOGUE_ICONS: Record<string, Icon> = {
  laptop: Laptop,
  desktop: Desktop,
  key: Key,
  package: Package,
  briefcase: Briefcase,
  shield: ShieldCheck,
  headset: Headset,
  wrench: Wrench,
};

export function catalogueIcon(name: string | null | undefined): Icon {
  return (name && CATALOGUE_ICONS[name]) || Package;
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export function PortalSearch({ autoFocus }: { autoFocus?: boolean }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 200);
  const hits = useQuery({
    queryKey: ["kb", "portal", dq],
    queryFn: () => get<Page<Schemas["ArticleRow"]>>("/kb", { q: dq, limit: 5 }),
    enabled: dq.trim().length > 1,
  });
  return (
    <div className="hero-search">
      <MagnifyingGlass size={18} className="hero-search__icon" />
      <input
        className="hero-search__input"
        placeholder="Search for answers, like “reset my VPN token”"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        autoFocus={autoFocus}
        aria-label="Search the knowledge base"
      />
      {dq.trim().length > 1 && hits.data ? (
        <div className="hero-search__results">
          {hits.data.items.length ? (
            hits.data.items.map((a) => (
              <Link key={a.id} to={`/kb/${a.id}`} className="hero-search__hit">
                <BookOpenText size={16} />
                <span style={{ minWidth: 0 }}>
                  <span className="hero-search__title">{a.title}</span>
                  <span className="hero-search__excerpt">{a.excerpt}</span>
                </span>
              </Link>
            ))
          ) : (
            <div className="hero-search__none">
              No articles match. <Link to={`/portal/report?title=${encodeURIComponent(q)}`}>Tell IT about it</Link>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}

export default function Portal() {
  const { me } = useSession();
  const catalogue = useQuery({ queryKey: ["catalogue"], queryFn: () => get<Schemas["CatalogueOut"][]>("/catalogue") });
  const mine = useQuery({ queryKey: ["tickets", "me", "open"], queryFn: () => get<Page<TicketRow>>("/me/tickets", { state: "open", limit: 6 }) });
  const popular = useQuery({ queryKey: ["kb", "popular"], queryFn: () => get<Page<Schemas["ArticleRow"]>>("/kb", { limit: 4, sort: "popular" }) });

  return (
    <div className="page portal">
      <section className="portal__hero">
        <div className="portal__eyebrow">{greeting()}, {me.name.split(" ")[0]}</div>
        <h1 className="portal__title">How can IT help?</h1>
        <PortalSearch />
      </section>

      <div className="portal__grid">
        <div className="stack" style={{ gap: 28 }}>
          <section>
            <h2 className="portal__h2">Get help</h2>
            <div className="ask-grid">
              <Link to="/portal/report" className="ask ask--primary">
                <span className="ask__icon">
                  <Wrench size={20} />
                </span>
                <span className="ask__body">
                  <span className="ask__title">Something isn't working</span>
                  <span className="ask__sub">Report a problem with a device, app or access</span>
                </span>
                <ArrowRight size={16} className="ask__go" />
              </Link>
              {catalogue.data?.map((c) => {
                const I = catalogueIcon(c.icon);
                return (
                  <Link key={c.id} to={`/portal/request/${c.id}`} className="ask">
                    <span className="ask__icon">
                      <I size={20} />
                    </span>
                    <span className="ask__body">
                      <span className="ask__title">{c.name}</span>
                      {c.summary ? <span className="ask__sub">{c.summary}</span> : null}
                    </span>
                    <ArrowRight size={16} className="ask__go" />
                  </Link>
                );
              })}
            </div>
          </section>
        </div>

        <aside className="stack" style={{ gap: 28 }}>
          <section>
            <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
              <h2 className="portal__h2" style={{ margin: 0 }}>
                Your requests
              </h2>
              <Link to="/portal/tickets" className="muted" style={{ fontSize: "var(--text-sm)" }}>
                All of them
              </Link>
            </div>
            {mine.data?.items.length ? (
              <ul className="my-tickets">
                {mine.data.items.map((t) => (
                  <li key={t.id}>
                    <Link to={`/portal/tickets/${t.number}`}>
                      <span className="my-tickets__title">{t.title}</span>
                      <span className="my-tickets__meta">
                        <TicketStatus status={t.status} forRequester />
                        <span className="faint">
                          {t.ref} · {ago(t.updated_at)}
                        </span>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <div className="quiet-box">Nothing open. When you ask IT for something, you can follow it here.</div>
            )}
          </section>
          {popular.data?.items.length ? (
            <section>
              <h2 className="portal__h2">Popular answers</h2>
              <ul className="kb-list">
                {popular.data.items.map((a) => (
                  <li key={a.id}>
                    <Link to={`/kb/${a.id}`}>
                      <BookOpenText size={15} />
                      {a.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ) : null}
        </aside>
      </div>
    </div>
  );
}
