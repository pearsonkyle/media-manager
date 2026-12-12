import { AlertTriangle, Loader2 } from "lucide-react";
import { cx } from "../lib";

export function Segmented({ value, onChange, options, size = "md" }) {
  return (
    <div className="inline-flex shrink-0 rounded-xl bg-zinc-900 p-1 ring-1 ring-white/5">
      {options.map(([k, label, Icon, name]) => (
        <button key={k} onClick={() => onChange(k)} aria-pressed={value === k} aria-label={name || undefined} title={name || undefined}
          className={cx("flex min-w-8 items-center justify-center gap-1.5 rounded-lg font-medium transition whitespace-nowrap",
            size === "sm" ? "min-h-8 px-2.5 py-1 text-xs" : "min-h-9 px-3 py-1.5 text-sm sm:min-h-0",
            value === k ? "bg-zinc-700/80 text-white shadow" : "text-zinc-400 hover:text-zinc-200")}>
          {Icon && <Icon size={14} />}{label}
        </button>
      ))}
    </div>
  );
}

export function Button({ children, variant = "default", className, icon: Icon, ...p }) {
  return (
    <button {...p} className={cx("inline-flex items-center justify-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-medium transition disabled:opacity-50",
      variant === "primary" ? "bg-accent text-zinc-950 hover:bg-amber-400"
        : variant === "danger" ? "bg-red-500/10 text-red-400 ring-1 ring-red-500/30 hover:bg-red-500/20"
        : variant === "ghost" ? "text-zinc-300 hover:bg-white/5"
        : "bg-zinc-800/80 text-zinc-100 ring-1 ring-white/10 hover:bg-zinc-700", className)}>
      {Icon && <Icon size={16} />}{children}
    </button>
  );
}

export function Chip({ children, tone = "default", className, ...p }) {
  const t = {
    default: "bg-zinc-800/80 text-zinc-300 ring-white/10",
    ok: "bg-emerald-500/10 text-emerald-400 ring-emerald-500/30",
    bad: "bg-red-500/10 text-red-400 ring-red-500/30",
    warn: "bg-amber-500/10 text-amber-400 ring-amber-500/30",
    blue: "bg-sky-500/10 text-sky-400 ring-sky-500/30",
    on: "bg-accent text-zinc-950 ring-accent",
  }[tone];
  return <span {...p} className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1", t, className)}>{children}</span>;
}

export function ToggleChip({ on, onClick, children, icon: Icon }) {
  return (
    <button onClick={onClick} className={cx("inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium ring-1 transition whitespace-nowrap sm:min-h-0",
      on ? "bg-accent/15 text-accent ring-accent/50" : "bg-zinc-900 text-zinc-400 ring-white/10 hover:text-zinc-200")}>
      {Icon && <Icon size={13} />}{children}
    </button>
  );
}

export function Select({ value, onChange, options, className, label, name }) {
  return (
    <label className={cx("inline-flex min-h-9 shrink-0 items-stretch gap-1.5 rounded-xl bg-zinc-900 pl-3 text-sm ring-1 ring-white/10 focus-within:ring-accent/60", className)}>
      {label && <span className="self-center text-zinc-500 text-xs">{label}</span>}
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-label={name || label || undefined} className="cursor-pointer bg-transparent pr-3 text-zinc-200 outline-none [&>option]:bg-zinc-900">
        {options.map((o) => Array.isArray(o) ? <option key={o[0]} value={o[0]}>{o[1]}</option> : <option key={o} value={o}>{o}</option>)}
      </select>
    </label>
  );
}

export function Input({ className, icon: Icon, ...p }) {
  return (
    <div className={cx("flex items-center gap-2 rounded-xl bg-zinc-900 px-3 ring-1 ring-white/10 focus-within:ring-accent/60", className)}>
      {Icon && <Icon size={16} className="text-zinc-500" />}
      <input {...p} className="w-full bg-transparent py-2 text-base outline-none placeholder:text-zinc-600 sm:text-sm" />
    </div>
  );
}

export const Spinner = ({ className }) => <Loader2 className={cx("animate-spin", className)} size={16} />;

export function ErrorBox({ error, children }) {
  if (error?.localOnly) {
    return <div className="rounded-xl bg-zinc-900/60 p-4 text-sm text-zinc-400 ring-1 ring-white/5">{error.message}</div>;
  }
  return (
    <div className="flex items-start gap-2 rounded-xl bg-red-500/10 p-3 text-sm text-red-300 ring-1 ring-red-500/30">
      <AlertTriangle size={16} className="mt-0.5 shrink-0" /><div>{error?.message || error}{children}</div>
    </div>
  );
}

export function Note({ children, tone = "warn" }) {
  return (
    <div className={cx("rounded-xl p-3 text-sm ring-1", tone === "warn" ? "bg-amber-500/10 text-amber-200 ring-amber-500/30" : "bg-sky-500/10 text-sky-200 ring-sky-500/30")}>
      {children}
    </div>
  );
}

export function Progress({ value, className }) {
  const v = Math.max(0, Math.min(100, value || 0));
  return (
    <div className={cx("h-1.5 overflow-hidden rounded-full bg-zinc-800", className)}>
      <div className={cx("h-full rounded-full", v >= 100 ? "bg-emerald-500" : v >= 60 ? "bg-amber-500" : "bg-red-500")} style={{ width: `${v}%` }} />
    </div>
  );
}

export function SkeletonGrid({ n = 18 }) {
  return (
    <div className="grid grid-cols-3 gap-3 sm:grid-cols-4 sm:gap-4 md:grid-cols-5 lg:grid-cols-6 xl:grid-cols-7 2xl:grid-cols-8">
      {Array.from({ length: n }, (_, i) => (
        <div key={i}><div className="shimmer aspect-[2/3] rounded-xl" /><div className="shimmer mt-2 h-3 w-4/5 rounded" /><div className="shimmer mt-1.5 h-2.5 w-1/2 rounded" /></div>
      ))}
    </div>
  );
}

export const SkeletonRows = ({ n = 8 }) => (
  <div className="space-y-2">{Array.from({ length: n }, (_, i) => <div key={i} className="shimmer h-14 rounded-xl" />)}</div>
);

export const Empty = ({ children }) => <div className="py-16 text-center text-sm text-zinc-500">{children}</div>;

export function PageHeader({ title, children, sub }) {
  return (
    <div className="mb-4 flex flex-wrap items-end gap-3">
      <div className="mr-auto">
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {sub && <p className="mt-0.5 text-sm text-zinc-500">{sub}</p>}
      </div>
      {children}
    </div>
  );
}

/** Horizontal scrolling filter row (works on phones). */
export const FilterRow = ({ children, className }) => (
  <div className={cx("-mx-4 mb-4 flex items-center gap-2 overflow-x-auto px-4 pb-1 scrollbar-none sm:mx-0 sm:flex-wrap sm:px-0", className)}>{children}</div>
);
