import * as RDialog from "@radix-ui/react-dialog";
import * as RTooltip from "@radix-ui/react-tooltip";
import { CircleNotch, WarningCircle, X } from "@phosphor-icons/react";
import {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useId,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { initials } from "../lib/format";

type BtnVariant = "primary" | "secondary" | "ghost" | "danger";

export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & {
    variant?: BtnVariant;
    size?: "sm" | "md" | "lg";
    icon?: boolean;
    block?: boolean;
    busy?: boolean;
  }
>(function Button({ variant = "secondary", size = "md", icon, block, busy, className, children, disabled, ...rest }, ref) {
  const cls = [
    "btn",
    variant !== "secondary" && `btn--${variant}`,
    size !== "md" && `btn--${size}`,
    icon && "btn--icon",
    block && "btn--block",
    className,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <button ref={ref} className={cls} disabled={disabled || busy} aria-busy={busy || undefined} type="button" {...rest}>
      {busy ? <CircleNotch size={14} className="spin" /> : null}
      {children}
    </button>
  );
});

export function Field({
  label,
  hint,
  error,
  children,
  className,
}: {
  label?: ReactNode;
  hint?: ReactNode;
  error?: string;
  children: (id: string) => ReactNode;
  className?: string;
}) {
  const id = useId();
  return (
    <div className={`field ${className ?? ""}`}>
      {label ? (
        <label className="field__label" htmlFor={id}>
          {label}
        </label>
      ) : null}
      {children(id)}
      {error ? (
        <span className="field__error" role="alert">
          {error}
        </span>
      ) : hint ? (
        <span className="field__hint">{hint}</span>
      ) : null}
    </div>
  );
}

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean; big?: boolean }>(
  function Input({ invalid, big, className, ...rest }, ref) {
    return (
      <input
        ref={ref}
        className={`input ${big ? "input--lg" : ""} ${className ?? ""}`}
        aria-invalid={invalid || undefined}
        {...rest}
      />
    );
  },
);

export function Textarea({ invalid, className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }) {
  return <textarea className={`textarea ${className ?? ""}`} aria-invalid={invalid || undefined} {...rest} />;
}

export function Select({ className, children, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={`select ${className ?? ""}`} {...rest}>
      {children}
    </select>
  );
}

export type Tone = "neutral" | "accent" | "red" | "amber" | "green" | "blue" | "violet";

export function Badge({ tone = "neutral", dot, children, outline }: { tone?: Tone; dot?: boolean; children: ReactNode; outline?: boolean }) {
  return (
    <span className={`badge ${tone !== "neutral" ? `badge--${tone}` : ""} ${outline ? "badge--outline" : ""}`}>
      {dot ? <span className="badge__dot" /> : null}
      {children}
    </span>
  );
}

// Muted, evenly spaced hues so avatars read as people, not decoration.
const AV = [
  ["#e3ece8", "#245c50"],
  ["#ece6f2", "#5a3f82"],
  ["#f2e7dc", "#80512a"],
  ["#e2e9f3", "#2f5486"],
  ["#efe3e3", "#86383a"],
  ["#e7ecdf", "#4d6830"],
  ["#ece9df", "#6b5a2d"],
  ["#e1eced", "#2d6469"],
];

function hue(seed: string): string[] {
  let h = 0;
  for (const ch of seed) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return AV[h % AV.length];
}

export function Avatar({ name, size }: { name: string; size?: "sm" | "lg" }) {
  const [bg, ink] = hue(name);
  return (
    <span
      className={`avatar ${size ? `avatar--${size}` : ""}`}
      style={{ ["--av-bg" as string]: bg, ["--av-ink" as string]: ink }}
      aria-hidden
    >
      {initials(name)}
    </span>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return <kbd className="kbd">{children}</kbd>;
}

export function Tip({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <RTooltip.Root delayDuration={300}>
      <RTooltip.Trigger asChild>{children}</RTooltip.Trigger>
      <RTooltip.Portal>
        <RTooltip.Content className="tooltip" sideOffset={6}>
          {label}
        </RTooltip.Content>
      </RTooltip.Portal>
    </RTooltip.Root>
  );
}

export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  footer,
  wide,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  return (
    <RDialog.Root open={open} onOpenChange={onOpenChange}>
      <RDialog.Portal>
        <RDialog.Overlay className="scrim" />
        <RDialog.Content className={`dialog ${wide ? "dialog--wide" : ""}`} aria-describedby={description ? undefined : undefined}>
          <div className="dialog__head row">
            <div style={{ flex: 1 }}>
              <RDialog.Title className="dialog__title">{title}</RDialog.Title>
              {description ? <RDialog.Description className="dialog__desc">{description}</RDialog.Description> : null}
            </div>
            <RDialog.Close asChild>
              <Button variant="ghost" icon size="sm" aria-label="Close">
                <X size={14} />
              </Button>
            </RDialog.Close>
          </div>
          <div className="dialog__body">{children}</div>
          {footer ? <div className="dialog__foot">{footer}</div> : null}
        </RDialog.Content>
      </RDialog.Portal>
    </RDialog.Root>
  );
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      {icon ? <div className="empty__icon">{icon}</div> : null}
      <div className="empty__title">{title}</div>
      {children ? <div style={{ maxWidth: 420 }}>{children}</div> : null}
      {action ? <div style={{ marginTop: 10 }}>{action}</div> : null}
    </div>
  );
}

export function SkeletonRows({ rows = 6, cols = 4 }: { rows?: number; cols?: number }) {
  return (
    <tbody aria-busy>
      {Array.from({ length: rows }).map((_, r) => (
        <tr key={r}>
          {Array.from({ length: cols }).map((__, c) => (
            <td key={c}>
              <div className="skeleton" style={{ width: `${40 + ((r * 7 + c * 13) % 50)}%` }} />
            </td>
          ))}
        </tr>
      ))}
    </tbody>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div className="row" style={{ color: "var(--red)", padding: "12px 16px" }} role="alert">
      <WarningCircle size={16} /> {msg}
    </div>
  );
}

export function PageHead({
  title,
  sub,
  eyebrow,
  actions,
}: {
  title: ReactNode;
  sub?: ReactNode;
  eyebrow?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="page-head">
      <div className="page-head__text">
        {eyebrow ? <div className="page-head__eyebrow">{eyebrow}</div> : null}
        <h1>{title}</h1>
        {sub ? <p className="page-head__sub">{sub}</p> : null}
      </div>
      {actions ? <div className="row">{actions}</div> : null}
    </header>
  );
}

/* ---------- toasts ---------- */
type ToastItem = { id: number; text: ReactNode; tone: "info" | "error" };
const ToastCtx = createContext<(text: ReactNode, tone?: "info" | "error") => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((text: ReactNode, tone: "info" | "error" = "info") => {
    const id = Date.now() + Math.random();
    setItems((xs) => [...xs, { id, text, tone }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), tone === "error" ? 7000 : 3800);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.tone === "error" ? "toast--error" : ""}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export const useToast = () => useContext(ToastCtx);
