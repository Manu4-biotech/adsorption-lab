"use client";
import { api } from "@/lib/api";
import { useApi, useProject } from "@/lib/project";
import { DataLabel, Field, Select } from "./ui";

export const TYPES: [string, string][] = [["experimental", "Experimental"], ["literature", "Literature"], ["simulated", "Simulated"]];
export const KINDS: [string, string][] = [["batch", "Batch adsorption"], ["ph_optimization", "pH optimisation"], ["dosage_optimization", "Dosage optimisation"], ["contact_time", "Contact time"], ["initial_concentration", "Initial concentration"], ["temperature", "Temperature"], ["pyrolysis_temperature", "Pyrolysis temperature"], ["single_pollutant", "Single pollutant"], ["multi_pollutant", "Multiple pollutants"], ["adsorbent_comparison", "Adsorbent comparison"], ["regeneration", "Regeneration and reuse"], ["designed", "Designed experiment"], ["validation", "Model validation"]];
export const VARS: [string, string][] = [["removal_pct", "Removal (%)"], ["q_mg_g", "Uptake q (mg/g)"], ["ct_mg_l", "Final concentration (mg/L)"], ["c0_mg_l", "Initial concentration (mg/L)"], ["dosage_g_l", "Dose (g/L)"], ["ph", "pH"], ["time_min", "Time (min)"], ["temperature_c", "Temperature (°C)"], ["pyrolysis_temp_c", "Pyrolysis temperature (°C)"], ["surface_area_m2_g", "Surface area (m²/g)"], ["cycle", "Reuse cycle"]];
export const varName = (k: string) => VARS.find(v => v[0] === k)?.[1] ?? k.replace(/_/g, " ").replace(/^./, c => c.toUpperCase());

export function PickExperiments({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const { base } = useProject(), q = useApi<any[]>(`${base}/experiments`), with_ = q.data?.filter(e => e.n_measurements > 0) ?? [];
  return <fieldset><legend className="mb-1 text-sm font-medium">Experiments</legend>
    {q.error ? <p className="text-danger">{q.error}</p> : !q.data ? <p className="text-muted">Loading…</p> : !with_.length ? <p className="text-muted">No experiment has measurements yet. Add some in the experimental database, or type the data.</p>
      : <div className="max-h-52 overflow-y-auto rounded-md border border-line">{with_.map(e => <label key={e.id} className="flex items-start gap-2.5 border-b border-line px-3 py-2 last:border-0 hover:bg-canvas"><input type="checkbox" className="mt-1 size-4 accent-accent" checked={value.includes(e.id)} onChange={x => onChange(x.target.checked ? [...value, e.id] : value.filter(i => i !== e.id))} /><span className="min-w-0"><span className="font-mono text-[.87rem]">{e.code}</span> {e.title}<span className="block text-[.83rem] text-muted">{e.n_measurements} measurements</span></span></label>)}</div>}</fieldset>;
}
export function PickType({ value, onChange }: { value: string; onChange: (v: string) => void }) { return <Select label="Data type" value={value} onChange={onChange} options={TYPES} hint="Types are analysed separately, never mixed." />; }

/** Earlier results of one kind, so an analysis can be reopened exactly as it was. */
export function Past({ kind, current, onOpen, version }: { kind: string; current?: string; onOpen: (c: any) => void; version?: unknown }) {
  const { base } = useProject(), q = useApi<any[]>(`${base}/calculations?kind=${kind}&limit=30&v=${version ?? ""}`);
  if (!q.data?.length) return null;
  return <Field label="Earlier results">{p => <select {...p} className="field" value={current ?? ""} onChange={e => { const c = q.data!.find(x => x.id === e.target.value); if (c) onOpen(c); }}><option value="">Open a saved result…</option>{q.data!.map(c => <option key={c.id} value={c.id}>{c.title} · {new Date(c.created_at).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</option>)}</select>}</Field>;
}
export function Downloads({ calc }: { calc: any }) {
  const { base } = useProject();
  return <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-[.92rem]"><DataLabel label={calc.label} /><span className="text-muted">Publication figure:</span>{["png", "svg", "pdf"].map(f => <a key={f} className="font-medium text-accent underline-offset-2 hover:underline" href={`/api${base}/calculations/${calc.id}/figure?format=${f}`}>{f.toUpperCase()}</a>)}</div>;
}
export { api };
