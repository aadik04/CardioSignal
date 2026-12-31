import { AlertTriangle, CircleAlert, Info, LoaderCircle, X } from "lucide-react";
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import type { ApiError } from "../services/api";

export function PageHeader({ title, lead, actions }: { title: string; lead: ReactNode; actions?: ReactNode }) {
  useEffect(() => {
    document.title = `${title} · CardioSignal`.replace(/^CardioSignal · /, "");
  }, [title]);
  return (
    <header className="mb-5 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div>
        <h1 className="text-[22px] leading-tight font-semibold tracking-tight">{title}</h1>
        <p className="mt-1 max-w-[72ch] text-ink-2">{lead}</p>
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({
  title,
  aside,
  children,
  flush = false,
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  flush?: boolean;
}) {
  return (
    <section className="min-w-0 rounded-md border border-line bg-panel">
      {title && (
        <div className="flex min-h-10 flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line px-4 py-2">
          <h2 className="text-[13px] font-semibold">{title}</h2>
          {aside && <div className="flex flex-wrap items-center gap-3 text-xs text-ink-2">{aside}</div>}
        </div>
      )}
      <div className={flush ? "" : "p-4"}>{children}</div>
    </section>
  );
}

const BUTTON = {
  primary: "bg-accent text-accent-ink border-transparent hover:brightness-110",
  secondary: "bg-raised text-ink border-line-strong hover:border-ink-3",
  quiet: "bg-transparent text-ink-2 border-transparent hover:text-ink hover:bg-raised",
  danger: "bg-transparent text-bad border-line-strong hover:border-bad",
};

const buttonClass = (variant: keyof typeof BUTTON) =>
  `inline-flex min-h-8 items-center justify-center gap-1.5 rounded border px-3 py-1 text-[13px] font-medium whitespace-nowrap transition-colors disabled:opacity-50 ${BUTTON[variant]}`;

export function Button({
  variant = "secondary",
  busy = false,
  children,
  className = "",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof BUTTON; busy?: boolean }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} className={`${buttonClass(variant)} ${className}`}>
      {busy && <LoaderCircle size={14} className="animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function DownloadLink({ href, children, variant = "secondary", title }: { href: string; children: ReactNode; variant?: keyof typeof BUTTON; title?: string }) {
  return (
    <a href={href} download title={title} className={buttonClass(variant)}>
      {children}
    </a>
  );
}

export function IconButton({ label, children, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className="inline-flex size-8 shrink-0 items-center justify-center rounded text-ink-2 transition-colors hover:bg-raised hover:text-ink disabled:opacity-40"
    >
      {children}
    </button>
  );
}

const NOTICE = {
  info: { style: "border-line bg-raised text-ink-2", icon: Info, colour: "text-ink-3" },
  warning: { style: "border-warn/40 bg-warn-soft text-ink", icon: AlertTriangle, colour: "text-warn" },
  error: { style: "border-bad/40 bg-bad-soft text-ink", icon: CircleAlert, colour: "text-bad" },
};

export function Notice({ kind = "info", children }: { kind?: keyof typeof NOTICE; children: ReactNode }) {
  const { style, icon: Icon, colour } = NOTICE[kind];
  return (
    <div role={kind === "error" ? "alert" : undefined} className={`flex gap-2.5 rounded border px-3 py-2 text-[13px] ${style}`}>
      <Icon size={16} className={`mt-0.5 shrink-0 ${colour}`} aria-hidden />
      <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">{children}</div>
    </div>
  );
}

export function ErrorNotice({ error }: { error: ApiError | null }) {
  return error ? <Notice kind="error">{error.message}</Notice> : null;
}

/** Warnings as one block; identical texts from several steps appear once. */
export function Warnings({ items }: { items: string[] }) {
  const unique = [...new Set(items)];
  if (unique.length === 0) return null;
  return (
    <Notice kind="warning">
      {unique.length === 1 ? (
        unique[0]
      ) : (
        <ul className="space-y-1">
          {unique.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
    </Notice>
  );
}

export function Empty({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-3 px-1 py-6">
      <div>
        <p className="font-medium">{title}</p>
        <p className="mt-1 max-w-[60ch] text-ink-2">{children}</p>
      </div>
      {action}
    </div>
  );
}

export function Loading({ children = "Loading" }: { children?: ReactNode }) {
  return (
    <p className="flex items-center gap-2 py-6 text-ink-2" role="status">
      <LoaderCircle size={16} className="animate-spin" aria-hidden />
      {children}
    </p>
  );
}

const TAG = {
  neutral: "border-line-strong text-ink-2",
  accent: "border-accent/50 text-accent",
  warning: "border-warn/50 text-warn",
  bad: "border-bad/50 text-bad",
};

export function Tag({ tone = "neutral", title, children }: { tone?: keyof typeof TAG; title?: string; children: ReactNode }) {
  return (
    <span title={title} className={`inline-flex items-center rounded-sm border px-1.5 text-xs leading-5 whitespace-nowrap ${TAG[tone]}`}>
      {children}
    </span>
  );
}

export function Field({
  label,
  unit,
  help,
  error,
  children,
}: {
  label: string;
  unit?: string;
  help?: ReactNode;
  error?: string | null;
  children: (ids: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}) {
  const id = useId();
  const describedBy = error || help ? `${id}-help` : undefined;
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 flex items-baseline justify-between gap-2 text-xs text-ink-2">
        <span>{label}</span>
        {unit && <span className="text-ink-3">{unit}</span>}
      </label>
      {children({ id, "aria-describedby": describedBy, "aria-invalid": error ? true : undefined })}
      {(error || help) && (
        <p id={describedBy} className={`mt-1 text-xs ${error ? "text-bad" : "text-ink-3"}`}>
          {error || help}
        </p>
      )}
    </div>
  );
}

export function Select<T extends string>({
  label,
  value,
  options,
  onChange,
  help,
  disabled,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
  help?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <Field label={label} help={help}>
      {(ids) => (
        <select {...ids} className="field" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value as T)}>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      )}
    </Field>
  );
}

export function TextField({
  label,
  value,
  onChange,
  help,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  help?: ReactNode;
  placeholder?: string;
}) {
  return (
    <Field label={label} help={help}>
      {(ids) => (
        <input {...ids} type="text" className="field" value={value} placeholder={placeholder} onChange={(event) => onChange(event.target.value)} />
      )}
    </Field>
  );
}

export function Checkbox({
  label,
  checked,
  onChange,
  help,
  disabled = false,
}: {
  label: ReactNode;
  checked: boolean;
  onChange: (checked: boolean) => void;
  help?: ReactNode;
  disabled?: boolean;
}) {
  return (
    <label className={`flex items-start gap-2 text-[13px] ${disabled ? "cursor-not-allowed text-ink-3" : "cursor-pointer"}`}>
      <input type="checkbox" className="mt-[3px] size-4 shrink-0 accent-(--accent)" disabled={disabled} checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>
        {label}
        {help && <span className="block text-xs text-ink-3">{help}</span>}
      </span>
    </label>
  );
}

export function Tabs<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="inline-flex flex-wrap rounded border border-line-strong p-0.5">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className={`min-h-7 rounded-sm px-2.5 text-[13px] transition-colors ${
            option.value === value ? "bg-accent-soft font-medium text-accent" : "text-ink-2 hover:text-ink"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Details({ summary, children, open }: { summary: ReactNode; children: ReactNode; open?: boolean }) {
  return (
    <details open={open} className="group">
      <summary className="text-[13px] text-ink-2 select-none hover:text-ink">{summary}</summary>
      <div className="mt-3">{children}</div>
    </details>
  );
}

/** Two-column list of facts. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-5 gap-y-1.5 text-[13px]">
      {items.map(([term, value], index) => (
        <div key={index} className="contents">
          <dt className="text-ink-3">{term}</dt>
          <dd className="[overflow-wrap:anywhere]">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Dialog({ title, open, onClose, children }: { title: string; open: boolean; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-label={title}
      className="m-auto w-[min(640px,calc(100vw-32px))] rounded-md border border-line-strong bg-panel p-0 text-ink backdrop:bg-black/60"
    >
      <div className="flex items-center justify-between border-b border-line py-2 pr-2 pl-4">
        <h2 className="font-semibold">{title}</h2>
        <IconButton label="Close" onClick={onClose}>
          <X size={16} aria-hidden />
        </IconButton>
      </div>
      {open && <div className="max-h-[75vh] overflow-y-auto p-4">{children}</div>}
    </dialog>
  );
}
