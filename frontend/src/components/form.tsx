"use client";
import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api } from "@/lib/api";
import { useApi, useProject } from "@/lib/project";
import { Button, Confirm, cx, Empty, Field, Load, Modal, Notice, Page, Panel, Table, type Col } from "./ui";

export type F = { key: string; label: string; type?: "text" | "area" | "number" | "date" | "select" | "check" | "ref" | "file" | "password"; required?: boolean; min?: number; max?: number; above?: number; int?: boolean; minLength?: number; autoComplete?: string; options?: (string | [string, string])[]; from?: string; show?: (r: any) => string; hint?: string; wide?: boolean; pattern?: [RegExp, string]; initial?: string | boolean; section?: string };

export function schemaFor(fields: F[]) {
  return z.object(Object.fromEntries(fields.map(f => {
    if (f.type === "check") return [f.key, z.boolean()];
    return [f.key, z.string().superRefine((v, c) => {
      const bad = (message: string) => c.addIssue({ code: "custom", message });
      const s = v.trim();
      if (!s) { if (f.required) bad(`${f.label} is required.`); return; }
      if (f.type === "number") {
        const n = Number(s);
        if (!Number.isFinite(n)) return bad("Enter a number.");
        if (f.int && !Number.isInteger(n)) bad("Enter a whole number.");
        if (f.above !== undefined && n <= f.above) bad(`Must be greater than ${f.above}.`);
        if (f.min !== undefined && n < f.min) bad(`Must be ${f.min} or more.`);
        if (f.max !== undefined && n > f.max) bad(`Must be ${f.max} or less.`);
      }
      if (f.minLength && v.length < f.minLength) bad(`Use at least ${f.minLength} characters.`);
      if (f.pattern && !f.pattern[0].test(s)) bad(f.pattern[1]);
    })];
  })));
}
export const toForm = (fields: F[], r?: any) => Object.fromEntries(fields.map(f => [f.key, f.type === "check" ? Boolean(r?.[f.key] ?? f.initial ?? false) : String(r?.[f.key] ?? f.initial ?? "")]));
export const fromForm = (fields: F[], v: any) => Object.fromEntries(fields.map(f => { const x = v[f.key]; return [f.key, f.type === "check" ? x : f.type === "number" ? x.trim() ? Number(x) : null : ["date", "ref", "file"].includes(f.type ?? "") ? x || null : f.type === "password" ? x : x.trim()]; }));

function RefSelect({ f, p }: { f: F; p: any }) {
  const { base } = useProject(), q = useApi<any[]>(`${base}/${f.from}`);
  return <select {...p} className="field"><option value="">{q.loading && !q.data ? "Loading…" : f.required ? "Choose…" : "None"}</option>{q.data?.map(r => <option key={r.id} value={r.id}>{f.show ? f.show(r) : r.name ?? r.label ?? r.title}</option>)}</select>;
}
function FilePick({ id, value, set, ...p }: any) {
  const { base } = useProject(), [busy, setBusy] = useState(false), [msg, setMsg] = useState(value ? "A file is attached." : "");
  return <div><input id={id} {...p} type="file" className="field" disabled={busy} onChange={async e => { const f = e.target.files?.[0]; if (!f) return; setBusy(true); setMsg("Uploading…"); const d = new FormData(); d.append("file", f); try { const r = await api(`${base}/files`, { form: d }); set(r.id); setMsg(`${r.filename} is attached.`); } catch (x: any) { setMsg(x.message); } setBusy(false); }} />{msg && <p role="status" className="mt-1 text-[.83rem] text-muted">{msg}</p>}</div>;
}

export function Form({ fields, value, submit, onDone, label = "Save", onCancel, cols = 2 }: { fields: F[]; value?: any; submit: (v: any) => Promise<void>; onDone?: () => void; label?: string; onCancel?: () => void; cols?: 2 | 3 }) {
  const [err, setErr] = useState("");
  const { register, handleSubmit, setValue, watch, formState: { errors, isSubmitting } } = useForm<any>({ resolver: zodResolver(schemaFor(fields) as any), defaultValues: toForm(fields, value) });
  let last = "";
  return <form noValidate onSubmit={handleSubmit(async v => { setErr(""); try { await submit(fromForm(fields, v)); onDone?.(); } catch (e: any) { setErr(e.message); } })} className="flex flex-col gap-5">
    <div className={cx("grid gap-x-5 gap-y-4 sm:grid-cols-2", cols === 3 && "lg:grid-cols-3")}>{fields.map(f => {
      const head = f.section && f.section !== last ? (last = f.section) : null;
      const span = f.wide || f.type === "area" ? "col-span-full" : "";
      return [head && <h3 key={head} className="col-span-full mt-2 font-semibold first:mt-0">{head}</h3>, f.type === "check"
        ? <label key={f.key} className={cx("flex items-start gap-2.5 self-end pb-2", span)}><input type="checkbox" className="mt-1 size-4 accent-accent" {...register(f.key)} /><span>{f.label}{f.hint && <span className="block text-[.83rem] text-muted">{f.hint}</span>}</span></label>
        : <Field key={f.key} label={f.label + (f.required ? " *" : "")} hint={f.hint} error={errors[f.key]?.message as string} className={span}>{a => {
          const p = { ...a, ...register(f.key) };
          if (f.type === "area") return <textarea {...p} rows={3} className="field" />;
          if (f.type === "select") return <select {...p} className="field">{!f.required && !f.initial && <option value="">Not set</option>}{f.options!.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o]; return <option key={v} value={v}>{l}</option>; })}</select>;
          if (f.type === "ref") return <RefSelect f={f} p={p} />;
          if (f.type === "file") return <FilePick {...a} value={watch(f.key)} set={(v: string) => setValue(f.key, v)} />;
          return <input {...p} className="field" type={f.type === "date" || f.type === "password" ? f.type : "text"} autoComplete={f.autoComplete} inputMode={f.type === "number" ? "decimal" : undefined} />;
        }}</Field>];
    })}</div>
    {err && <Notice tone="error">{err}</Notice>}
    <div className="flex justify-end gap-2">{onCancel && <Button onClick={onCancel}>Cancel</Button>}<Button kind="primary" type="submit" busy={isSubmitting}>{label}</Button></div></form>;
}

/** List, add, edit and delete for one record type. */
export function Records({ path, one, many, fields, cols, empty, extra, transform }: { path: string; one: string; many: string; fields: F[]; cols: Col<any>[]; empty: string; extra?: (r: any, reload: () => void) => React.ReactNode; transform?: (r: any) => any }) {
  const { base, canEdit } = useProject(), q = useApi<any[]>(`${base}/${path}`);
  const [edit, setEdit] = useState<any | null>(null), [del, setDel] = useState<any | null>(null);
  const add = canEdit && <Button kind="primary" onClick={() => setEdit({})}>Add {one}</Button>;
  return <><Load q={q}>{q.data?.length ? <div className="flex flex-col gap-4"><div className="flex justify-end">{add}</div>
    <Table caption={many} name={many.replace(/\s/g, "-")} rows={transform ? q.data.map(transform) : q.data} cols={[...cols, { key: "_", label: "", render: r => <div className="flex justify-end gap-1">{extra?.(r, q.reload)}{canEdit && <><button className="rounded px-2 py-1 font-medium text-accent hover:bg-accent-soft" onClick={() => setEdit(r)}>Edit</button><button className="rounded px-2 py-1 text-danger hover:bg-danger-soft" onClick={() => setDel(r)}>Delete</button></>}</div> }]} /></div>
    : <Empty title={`No ${many} yet`} action={add}>{empty}</Empty>}</Load>
    {edit && <Modal title={edit.id ? `Edit ${one}` : `Add ${one}`} onClose={() => setEdit(null)}><Form fields={fields} value={edit} onCancel={() => setEdit(null)} label={edit.id ? "Save changes" : `Add ${one}`} submit={async v => { await api(`${base}/${path}${edit.id ? "/" + edit.id : ""}`, { method: edit.id ? "PATCH" : "POST", body: v }); }} onDone={() => { setEdit(null); q.reload(); }} /></Modal>}
    {del && <Confirm title={`Delete ${one}`} action="Delete" onClose={() => setDel(null)} onYes={async () => { await api(`${base}/${path}/${del.id}`, { method: "DELETE" }); q.reload(); }}>This removes “{del.name ?? del.title ?? del.label ?? del.technique}”. The deletion is written to the audit log.</Confirm>}</>;
}
