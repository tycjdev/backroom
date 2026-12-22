import * as Popover from "@radix-ui/react-popover";
import { CaretUpDown, Check } from "@phosphor-icons/react";
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { useEffect, useState, type ReactNode } from "react";
import { get, type Page, type Schemas } from "../api/client";
import { TYPE_LABEL } from "../lib/labels";
import { Avatar } from "./index";

interface Option {
  id: number;
  label: string;
  sub?: string;
  icon?: ReactNode;
}

export function useDebounced<T>(value: T, ms = 200): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}

function AsyncPicker({
  value,
  onChange,
  placeholder,
  search,
  queryKey,
  id,
}: {
  value: Option | null;
  onChange: (o: Option | null) => void;
  placeholder: string;
  search: (q: string) => Promise<Option[]>;
  queryKey: string;
  id?: string;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const dq = useDebounced(q);
  const results = useQuery({ queryKey: [queryKey, dq], queryFn: () => search(dq), enabled: open });
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild>
        <button id={id} type="button" className="input picker">
          {value ? (
            <span className="row" style={{ minWidth: 0 }}>
              {value.icon}
              <span className="picker__value">{value.label}</span>
            </span>
          ) : (
            <span className="faint">{placeholder}</span>
          )}
          <CaretUpDown size={14} className="faint" style={{ marginLeft: "auto", flex: "none" }} />
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content className="menu picker__pop" align="start" sideOffset={4}>
          <Command shouldFilter={false} loop>
            <Command.Input className="picker__search" value={q} onValueChange={setQ} placeholder="Type to search" autoFocus />
            <Command.List className="picker__list">
              {results.isLoading ? <div className="picker__note">Searching…</div> : null}
              {results.data && results.data.length === 0 ? <div className="picker__note">No matches</div> : null}
              {value ? (
                <Command.Item
                  className="menu__item"
                  value="__clear"
                  onSelect={() => {
                    onChange(null);
                    setOpen(false);
                  }}
                >
                  <span className="muted">Clear</span>
                </Command.Item>
              ) : null}
              {results.data?.map((o) => (
                <Command.Item
                  key={o.id}
                  className="menu__item"
                  value={String(o.id)}
                  onSelect={() => {
                    onChange(o);
                    setOpen(false);
                  }}
                >
                  {o.icon}
                  <span style={{ minWidth: 0, flex: 1 }}>
                    <span className="picker__label">{o.label}</span>
                    {o.sub ? <span className="picker__sub">{o.sub}</span> : null}
                  </span>
                  {value?.id === o.id ? <Check size={14} /> : null}
                </Command.Item>
              ))}
            </Command.List>
          </Command>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

export type PersonOption = Option;

export function PersonPicker(props: { value: Option | null; onChange: (o: Option | null) => void; id?: string; placeholder?: string }) {
  return (
    <AsyncPicker
      {...props}
      placeholder={props.placeholder ?? "Choose a person"}
      queryKey="people-search"
      search={async (q) => {
        const rows = q ? await get<Schemas["UserRef"][]>("/people/search", { q }) : [];
        return rows.map((u) => ({ id: u.id, label: u.name, sub: u.email, icon: <Avatar name={u.name} size="sm" /> }));
      }}
    />
  );
}

export function ItemPicker(props: {
  value: Option | null;
  onChange: (o: Option | null) => void;
  id?: string;
  kind?: "hardware" | "service";
  placeholder?: string;
  excludeId?: number;
}) {
  return (
    <AsyncPicker
      {...props}
      placeholder={props.placeholder ?? "Choose an item"}
      queryKey={`item-search-${props.kind ?? "all"}`}
      search={async (q) => {
        const page = await get<Page<Schemas["CIOut"]>>("/items", { q, kind: props.kind, limit: 12 });
        return page.items
          .filter((i) => i.id !== props.excludeId)
          .map((i) => ({ id: i.id, label: i.name, sub: [i.tag, TYPE_LABEL[i.ci_type]].filter(Boolean).join(" · ") }));
      }}
    />
  );
}
