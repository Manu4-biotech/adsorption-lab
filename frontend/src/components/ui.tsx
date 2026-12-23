"use client";
import { useEffect, useId, useMemo, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowDown, ArrowUp, Download, Info, X } from "lucide-react";
import { save, toCsv } from "@/lib/api";

export const cx = (...a: (string | false | null | undefined)[]) => a.filter(Boolean).join(" ");

type Kind = "primary" | "plain" | "quiet" | "danger";
/** A real link that looks like a button. Plain <a> for downloads, client navigation otherwise. */
export function ButtonLink({ kind = "plain", href, children }: { kind?: Kind; href: string; children: ReactNode }) {
  const c = cx("inline-flex min-h-9 items-center justify-center gap-2 whitespace-nowrap rounded-md border px-3.5 py-1.5 font-medium transition-colors", kind === "primary" ? "border-transparent bg-accent text-white hover:bg-accent-deep" : "border-line bg-surface hover:border-muted");
  return href.startsWith("/api") ? <a href={href} className={c}>{children}</a> : <Link href={href} className={c}>{children}</Link>;
}
export function Button({ kind = "plain", busy, className, children, ...p }: ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind; busy?: boolean }) {
  const k = { primary: "bg-accent text-white hover:bg-accent-deep border-transparent", plain: "bg-surface text-ink border-line hover:border-muted", quiet: "bg-transparent border-transparent text-accent hover:bg-accent-soft", danger: "bg-surface text-danger border-line hover:border-danger" }[kind];
  return <button type="button" {...p} disabled={p.disabled || busy} className={cx("inline-flex min-h-9 items-center justify-center gap-2 whitespace-nowrap rounded-md border px-3.5 py-1.5 font-medium transition-colors disabled:opacity-50", k, className)}>{busy ? "Working…" : children}</button>;
}

export function Page({ title, intro, actions, children }: { title: string; intro?: string; actions?: ReactNode; children: ReactNode }) {
  return <div className="mx-auto flex max-w-[1240px] flex-col gap-6">
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="max-w-[68ch]"><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{intro && <p className="mt-1 text-muted">{intro}</p>}</div>
      {actions && <div className="no-print flex flex-wrap gap-2">{actions}</div>}
    </header>{children}</div>;
}

export function Panel({ title, note, actions, children, className }: { title?: string; note?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={cx("min-w-0 rounded-lg border border-line bg-surface p-5", className)}>
    {(title || actions) && <div className="mb-4 flex flex-wrap items-start justify-between gap-3"><div>{title && <h2 className="text-[1.07rem] font-semibold">{title}</h2>}{note && <p className="mt-0.5 max-w-[70ch] text-sm text-muted">{note}</p>}</div>{actions && <div className="flex flex-wrap gap-2">{actions}</div>}</div>}
    {children}</section>;
}

export function Notice({ tone = "info", items, children }: { tone?: "info" | "warn" | "error"; items?: string[]; children?: ReactNode }) {
  if (items && !items.length) return null;
  const s = { info: "bg-accent-soft text-ink", warn: "bg-warn-soft text-warn", error: "bg-danger-soft text-danger" }[tone];
  const I = tone === "info" ? Info : AlertTriangle;
  return <div role={tone === "error" ? "alert" : undefined} className={cx("flex gap-3 rounded-md px-4 py-3 text-[.94rem]", s)}><I size={18} aria-hidden className="mt-0.5 shrink-0" />
    <div className="min-w-0">{items ? items.length === 1 ? items[0] : <ul className="flex flex-col gap-1.5">{items.map((x, i) => <li key={i}>{x}</li>)}</ul> : children}</div></div>;
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="rounded-lg border border-dashed border-line px-6 py-10 text-center"><p className="font-semibold">{title}</p>{children && <p className="mx-auto mt-1 max-w-[56ch] text-muted">{children}</p>}{action && <div className="mt-4">{action}</div>}</div>;
}

/** Loading, failure or content. */
export function Load({ q, children, rows = 3 }: { q: { data: any; error: string; loading: boolean; reload: () => void }; children: ReactNode; rows?: number }) {
  if (q.error) return <Notice tone="error">{q.error} <button className="font-medium underline" onClick={q.reload}>Try again</button></Notice>;
  if (q.data == null) return <div role="status" aria-label="Loading" className="flex flex-col gap-3">{Array.from({ length: rows }, (_, i) => <div key={i} className="h-9 animate-pulse rounded-md bg-line/60" />)}</div>;
  return <>{children}</>;
}

const LABELS: Record<string, string> = { experimental: "text-experimental", literature: "text-literature", simulated: "text-simulated", prediction: "text-prediction" };
/** Data-type tag: shape and word as well as colour, so it reads without colour vision. */
export function DataLabel({ label }: { label: string }) {
  const mark = { experimental: "●", literature: "■", simulated: "○", prediction: "▲" }[label] ?? "·";
  return <span className={cx("inline-flex items-center gap-1.5 whitespace-nowrap text-sm font-medium", LABELS[label])}><span aria-hidden>{mark}</span>{label[0]?.toUpperCase() + label.slice(1)}</span>;
}
export function Tag({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "good" | "warn" | "bad" }) {
  return <span className={cx("inline-block whitespace-nowrap rounded px-2 py-0.5 text-[.83rem] font-medium", { plain: "bg-canvas text-muted", good: "bg-accent-soft text-accent-deep", warn: "bg-warn-soft text-warn", bad: "bg-danger-soft text-danger" }[tone])}>{children}</span>;
}

export function Field({ label, hint, error, children, className }: { label: string; hint?: string; error?: string; className?: string; children: (p: { id: string; "aria-invalid"?: boolean; "aria-describedby"?: string }) => ReactNode }) {
  const id = useId(), d = error || hint ? id + "d" : undefined;
  return <div className={cx("min-w-0", className)}><label htmlFor={id} className="mb-1 block text-sm font-medium">{label}</label>{children({ id, "aria-invalid": error ? true : undefined, "aria-describedby": d })}{(error || hint) && <p id={d} className={cx("mt-1 text-[.83rem]", error ? "text-danger" : "text-muted")}>{error || hint}</p>}</div>;
}
export function Select({ label, value, onChange, options, hint, className }: { label: string; value: string; onChange: (v: string) => void; options: (string | [string, string])[]; hint?: string; className?: string }) {
  return <Field label={label} hint={hint} className={className}>{p => <select {...p} className="field" value={value} onChange={e => onChange(e.target.value)}>{options.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return <option key={v} value={v}>{l}</option>; })}</select>}</Field>;
}
export function Input({ label, value, onChange, hint, type = "text", className, placeholder }: { label: string; value: string; onChange: (v: string) => void; hint?: string; type?: string; className?: string; placeholder?: string }) {
  return <Field label={label} hint={hint} className={className}>{p => <input {...p} className="field" type={type === "number" ? "text" : type} inputMode={type === "number" ? "decimal" : undefined} placeholder={placeholder} value={value} onChange={e => onChange(e.target.value)} />}</Field>;
}
export function Area({ label, value, onChange, hint, rows = 4, className, mono }: { label: string; value: string; onChange: (v: string) => void; hint?: string; rows?: number; className?: string; mono?: boolean }) {
  return <Field label={label} hint={hint} className={className}>{p => <textarea {...p} rows={rows} className={cx("field", mono && "font-mono text-sm")} value={value} onChange={e => onChange(e.target.value)} />}</Field>;
}
export function Check({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return <label className="flex min-h-8 items-start gap-2.5"><input type="checkbox" className="mt-1 size-4 accent-accent" checked={checked} onChange={e => onChange(e.target.checked)} /><span>{label}{hint && <span className="block text-[.83rem] text-muted">{hint}</span>}</span></label>;
}

export function Tabs({ tabs, value, onChange, label }: { tabs: [string, string][]; value: string; onChange: (v: string) => void; label: string }) {
  return <div role="tablist" aria-label={label} className="no-print flex gap-5 overflow-x-auto border-b border-line" onKeyDown={e => {
    const i = tabs.findIndex(t => t[0] === value), n = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -9;
    if (n > -9) { const t = tabs[(n + tabs.length) % tabs.length]; onChange(t[0]); (e.currentTarget.children[tabs.indexOf(t)] as HTMLElement).focus(); } }}>
    {tabs.map(([k, l]) => <button key={k} role="tab" aria-selected={k === value} tabIndex={k === value ? 0 : -1} onClick={() => onChange(k)} className={cx("-mb-px whitespace-nowrap border-b-2 px-0.5 py-2.5 font-medium", k === value ? "border-accent text-ink" : "border-transparent text-muted hover:text-ink")}>{l}</button>)}</div>;
}

export function Modal({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const ref = useRef<HTMLDialogElement>(null), id = useId();
  useEffect(() => { const d = ref.current!; if (d.showModal && !d.open) d.showModal(); else d.setAttribute("open", ""); return () => { if (d.open && d.close) d.close(); }; }, []);
  return <dialog ref={ref} aria-labelledby={id} onCancel={e => { e.preventDefault(); onClose(); }} className={cx("m-auto max-h-[92dvh] w-[calc(100vw-1.5rem)] overflow-y-auto rounded-lg bg-surface p-0 text-ink backdrop:bg-ink/40", wide ? "max-w-5xl" : "max-w-2xl")}>
    <div className="sticky top-0 z-10 flex items-center justify-between border-b border-line bg-surface px-5 py-3"><h2 id={id} className="text-lg font-semibold">{title}</h2><button aria-label="Close" onClick={onClose} className="rounded p-1.5 hover:bg-canvas"><X size={20} /></button></div>
    <div className="p-5">{children}</div></dialog>;
}
export function Confirm({ title, children, action, onYes, onClose }: { title: string; children: ReactNode; action: string; onYes: () => Promise<void>; onClose: () => void }) {
  const [busy, setBusy] = useState(false), [err, setErr] = useState("");
  return <Modal title={title} onClose={onClose}><div className="flex flex-col gap-4"><div>{children}</div>{err && <Notice tone="error">{err}</Notice>}<div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button kind="danger" busy={busy} onClick={async () => { setBusy(true); try { await onYes(); onClose(); } catch (e: any) { setErr(e.message); setBusy(false); } }}>{action}</Button></div></div></Modal>;
}

export type Col<T> = { key: string; label: string; num?: boolean; render?: (r: T) => ReactNode; value?: (r: T) => unknown };
export function Table<T extends Record<string, any>>({ rows, cols, search = true, name, onRow, empty, max = 100, caption }: { rows: T[]; cols: Col<T>[]; search?: boolean; name?: string; onRow?: (r: T) => void; empty?: ReactNode; max?: number; caption: string }) {
  const [q, setQ] = useState(""), [sort, setSort] = useState<[string, 1 | -1] | null>(null), [n, setN] = useState(max);
  const val = (c: Col<T>, r: T) => c.value ? c.value(r) : r[c.key];
  const view = useMemo(() => {
    const t = q.trim().toLowerCase();
    let v = t ? rows.filter(r => cols.some(c => String(val(c, r) ?? "").toLowerCase().includes(t))) : rows;
    if (sort) { const c = cols.find(x => x.key === sort[0]); if (c) v = [...v].sort((a, b) => { const x = val(c, a) as any, y = val(c, b) as any; return x == null ? 1 : y == null ? -1 : (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * sort[1]; }); }
    return v;
  }, [rows, q, sort, cols]);
  if (!rows.length && empty) return <>{empty}</>;
  return <div className="min-w-0">{(search && rows.length > 5 || name) && <div className="no-print mb-3 flex flex-wrap items-center justify-between gap-2">
    {search && rows.length > 5 ? <input aria-label={`Filter ${caption}`} placeholder="Filter this table" className="field max-w-64" value={q} onChange={e => setQ(e.target.value)} /> : <span />}
    {name && rows.length > 0 && <Button kind="quiet" onClick={() => save(name + ".csv", toCsv(cols.filter(c => c.label).map(c => c.label), view.map(r => cols.filter(c => c.label).map(c => val(c, r)))))}><Download size={16} aria-hidden />CSV</Button>}</div>}
    <div className="overflow-x-auto"><table className="w-full border-collapse text-[.93rem]"><caption className="sr-only">{caption}</caption>
      <thead><tr className="border-b border-ink/60">{cols.map(c => <th key={c.key} scope="col" aria-sort={sort?.[0] === c.key ? sort[1] === 1 ? "ascending" : "descending" : undefined} className={cx("whitespace-nowrap px-2.5 pb-2 align-bottom font-semibold first:pl-0", c.num ? "text-right" : "text-left")}>{c.label && <button className="inline-flex items-center gap-1 hover:text-accent" onClick={() => setSort(s => s?.[0] === c.key ? s[1] === 1 ? [c.key, -1] : null : [c.key, 1])}>{c.label}{sort?.[0] === c.key && (sort[1] === 1 ? <ArrowUp size={13} aria-hidden /> : <ArrowDown size={13} aria-hidden />)}</button>}</th>)}</tr></thead>
      <tbody>{view.slice(0, n).map((r, i) => <tr key={r.id ?? i} onClick={onRow ? () => onRow(r) : undefined} className={cx("border-b border-line last:border-0", onRow && "cursor-pointer hover:bg-canvas")}>{cols.map(c => <td key={c.key} className={cx("px-2.5 py-2 align-top first:pl-0", c.num && "num whitespace-nowrap text-right")}>{c.render ? c.render(r) : (val(c, r) as ReactNode) ?? "–"}</td>)}</tr>)}</tbody></table></div>
    {!view.length && <p className="py-6 text-center text-muted">No rows match.</p>}
    {view.length > n && <div className="mt-3 text-center"><Button kind="quiet" onClick={() => setN(n + 200)}>Show more ({view.length - n} left)</Button></div>}</div>;
}
/** Assumptions, warnings and provenance shown under every stored result. */
export function Provenance({ calc }: { calc: any }) {
  return <details className="text-[.92rem]"><summary className="cursor-pointer font-medium text-accent">How this was calculated</summary><div className="mt-3 flex flex-col gap-3 text-muted">
    {calc.assumptions?.length > 0 && <ul className="flex list-disc flex-col gap-1 pl-5">{calc.assumptions.map((a: string, i: number) => <li key={i}>{a}</li>)}</ul>}
    <p className="num break-all">Algorithm {calc.algorithm_version}. Run {new Date(calc.created_at).toLocaleString("en-GB")}.{calc.dataset_version && ` Dataset ${calc.dataset_version}, ${calc.measurement_ids.length} measurements.`} Record {calc.id}.</p></div></details>;
}

/** Shows q_m, K_L, e^(−k₁t) and mg/(g·min^0.5) with real subscripts and superscripts. */
export function Sym({ children }: { children: string }) {
  return <>{children.split(/(_[A-Za-z0-9]+|\^\([^)]*\)|\^[A-Za-z0-9.]+)/).map((t, i) => t.startsWith("_") ? <sub key={i}>{t.slice(1)}</sub> : t.startsWith("^") ? <sup key={i}>{t.slice(1).replace(/^\((.*)\)$/, "$1")}</sup> : t)}</>;
}
