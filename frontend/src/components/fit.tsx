"use client";
import { useState } from "react";
import { api, fmt, numbers } from "@/lib/api";
import { useApi, useProject } from "@/lib/project";
import { Downloads, Past, PickExperiments, PickType } from "./calc";
import { color, dash, LABEL_COLOR, LABEL_SYMBOL, Plot } from "./plot";
import { Area, Button, Empty, Input, Load, Notice, Page, Panel, Provenance, Table, Tabs, Tag, Sym } from "./ui";

const NICE: Record<string, string> = { highest_coverage: "highest coverage reached (q/q_m)", separation_factor_RL: "separation factor R_L", "time_to_95pct_of_qe (min)": "time to 95% of q_e (min)", "initial_rate_h (mg/g·min)": "initial rate h (mg/(g·min))" };
export function FitPage({ kind }: { kind: "isotherm" | "kinetics" }) {
  const iso = kind === "isotherm", { base, canEdit } = useProject(), specs = useApi<any>("/science/models");
  const [models, setModels] = useState<string[]>(iso ? ["langmuir", "freundlich", "temkin"] : ["pfo", "pso", "elovich"]);
  const [src, setSrc] = useState("stored"), [ids, setIds] = useState<string[]>([]), [label, setLabel] = useState("experimental"), [text, setText] = useState(""), [title, setTitle] = useState(""), [temp, setTemp] = useState(""), [qinf, setQinf] = useState("");
  const [calc, setCalc] = useState<any>(null), [err, setErr] = useState(""), [busy, setBusy] = useState(false), [view, setView] = useState("curve");
  const X = iso ? "Cₑ (mg/L)" : "Time (min)", Y = iso ? "qₑ (mg/g)" : "qₜ (mg/g)";
  async function run() {
    setErr(""); setBusy(true);
    try {
      let x: number[] | null = null, y: number[] | null = null;
      if (src === "typed") {
        const rows = text.trim().split("\n").filter(Boolean).map(numbers);
        const bad = rows.findIndex(r => r.length !== 2 || r.some(n => !Number.isFinite(n)));
        if (!rows.length || bad >= 0) throw new Error(rows.length ? `Line ${bad + 1} needs exactly two numbers.` : "Type or paste the data first.");
        x = rows.map(r => r[0]); y = rows.map(r => r[1]);
      }
      setCalc(await api(`${base}/analysis/${kind}`, { body: { title, label, experiment_ids: src === "stored" ? ids : [], models, x, y, temperature_c: iso && temp ? Number(temp) : null, q_inf: !iso && qinf ? Number(qinf) : null } }));
    } catch (e: any) { setErr(e.message); }
    setBusy(false);
  }
  const good = calc?.outputs.fits.filter((f: any) => f.ok) ?? [], failed = calc?.outputs.fits.filter((f: any) => !f.ok) ?? [], cmp = calc?.outputs.comparison, boyd = calc?.outputs.boyd;
  const ref = good.reduce((a: any, f: any) => !a || f.x.length > a.x.length ? f : a, null);
  const points = ref && { x: ref.x, y: ref.y, mode: "markers", type: "scatter", name: `${calc.label[0].toUpperCase() + calc.label.slice(1)} data`, marker: { color: LABEL_COLOR[calc.label], symbol: LABEL_SYMBOL[calc.label], size: 9, line: { color: "#fff", width: 1 } } };
  return <Page title={iso ? "Adsorption isotherms" : "Adsorption kinetics"} intro={iso ? "Fit equilibrium models to stored or typed data by nonlinear regression, and compare them on information criteria." : "Fit rate models to uptake over time. A good fit describes the data; it does not prove a mechanism."}>
    <div className="grid items-start gap-6 lg:grid-cols-[340px_minmax(0,1fr)]">
      <Panel title="Data and models"><div className="flex flex-col gap-4">
        <Tabs label="Data source" value={src} onChange={setSrc} tabs={[["stored", "Stored data"], ["typed", "Type data"]]} />
        {src === "stored" ? <PickExperiments value={ids} onChange={setIds} /> : <Area label={`${X}, ${Y}`} mono rows={8} value={text} onChange={setText} hint="One pair per line. You can paste two spreadsheet columns." />}
        <PickType value={label} onChange={setLabel} />
        <fieldset><legend className="mb-1 text-sm font-medium">Models</legend><Load q={specs} rows={4}>{specs.data?.[kind].map((m: any) => <label key={m.id} className="flex items-start gap-2.5 py-1"><input type="checkbox" className="mt-1 size-4 accent-accent" checked={models.includes(m.id)} onChange={e => setModels(e.target.checked ? [...models, m.id] : models.filter(i => i !== m.id))} /><span>{m.name}<span className="block text-[.83rem] text-muted"><Sym>{m.equation}</Sym></span></span></label>)}</Load></fieldset>
        {iso ? <Input label="Temperature (°C)" type="number" value={temp} onChange={setTemp} hint="Optional. Taken from the measurements when left blank." /> : models.includes("boyd") && <Input label="q∞ for Boyd (mg/g)" type="number" value={qinf} onChange={setQinf} hint="Optional. The last time point is used when left blank." />}
        <Input label="Title" value={title} onChange={setTitle} placeholder={iso ? "Isotherm" : "Kinetics"} />
        {err && <Notice tone="error">{err}</Notice>}
        <Button kind="primary" busy={busy} disabled={!canEdit || !models.length || (src === "stored" && !ids.length)} onClick={run}>Fit {models.length} model{models.length === 1 ? "" : "s"}</Button>
        <Past kind={kind} current={calc?.id} onOpen={setCalc} version={calc?.id} />
      </div></Panel>
      {!calc ? <Empty title="Results appear here">{iso ? "Choose experiments whose points are marked as equilibrium. Six or more concentrations that reach the plateau give usable parameters." : "Choose a contact-time experiment. Several points before half the uptake make the rate constants reliable."}</Empty> : <div className="flex min-w-0 flex-col gap-6">
        <Panel title={calc.title} actions={<Downloads calc={calc} />}>
          <Tabs label="Chart" value={view} onChange={setView} tabs={[["curve", "Data and fits"], ["residual", "Residuals"], ...(boyd ? [["boyd", "Boyd plot"] as [string, string]] : [])]} />
          <div className="mt-3">{view === "curve" && ref ? <Plot name={kind} alt={`${calc.title}: data with ${good.map((g: any) => g.name).join(", ")} curves`} x={X} y={Y} data={[points, ...good.map((f: any, i: number) => ({ x: f.curve.x, y: f.curve.y, mode: "lines", name: `${f.name} (fitted)`, line: { color: color(i), width: 2, dash: dash(i) } }))]} layout={{ xaxis: { rangemode: "tozero" }, yaxis: { rangemode: "tozero" } }} />
            : view === "residual" && ref ? <Plot name={`${kind}-residuals`} alt="Residuals by model" x={X} y="Measured − fitted (mg/g)" data={good.map((f: any, i: number) => ({ x: f.x, y: f.residuals, mode: "markers", name: f.name, marker: { color: color(i), size: 9, symbol: ["circle", "square", "diamond", "triangle-up", "cross", "x"][i % 6] } }))} layout={{ shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: "#1b2523", width: 1 } }] }} />
            : view === "boyd" && boyd?.ok ? <><Plot name="boyd" alt="Boyd plot" x="Time (min)" y="Bt" data={[{ x: boyd.x, y: boyd.y, mode: "markers", name: "Bt", marker: { color: LABEL_COLOR[calc.label], size: 9 } }, { ...boyd.curve, mode: "lines", name: "Linear fit", line: { color: color(1) } }]} /><p className="text-muted">Intercept {fmt(boyd.intercept, 3)} (95% CI {fmt(boyd.intercept_ci[0], 3)} to {fmt(boyd.intercept_ci[1], 3)}), q∞ = {fmt(boyd.q_inf)} mg/g. {boyd.through_origin ? "The interval includes zero, which is compatible with particle diffusion control." : "The interval excludes zero, so film diffusion probably contributes."}</p></>
            : <Notice tone="warn">{boyd?.error ?? "No model could be fitted, so there is nothing to draw."}</Notice>}</div>
          {!iso && <p className="mt-3 text-muted">{calc.outputs.equilibrium.plateau_from_min != null ? <>Uptake is level from <strong className="text-ink">{fmt(calc.outputs.equilibrium.plateau_from_min)} min</strong> ({calc.outputs.equilibrium.rule}).</> : "No plateau was reached in these data, so equilibrium time cannot be estimated."}</p>}
        </Panel>
        <Notice tone="warn" items={calc.warnings} />
        {failed.map((f: any) => <Notice key={f.id} tone="error">{f.error}</Notice>)}
        {good.length > 0 && <Panel title="Parameters" note="Fitted estimates with 95% confidence intervals."><Table caption="Fitted parameters" name={`${kind}-parameters`} search={false} rows={good.flatMap((f: any) => f.estimates.map((e: any) => ({ ...e, id: f.id + e.symbol, model: f.name })))} cols={[{ key: "model", label: "Model" }, { key: "symbol", label: "Parameter", render: (r: any) => <span title={r.meaning}><Sym>{r.symbol}</Sym> {r.at_bound && <Tag tone="warn">at limit</Tag>}</span> }, { key: "value", label: "Estimate", num: true, render: (r: any) => fmt(r.value) }, { key: "se", label: "Std. error", num: true, render: (r: any) => fmt(r.se, 3) }, { key: "ci", label: "95% CI", num: true, value: (r: any) => `${r.ci[0]} to ${r.ci[1]}`, render: (r: any) => r.ci[0] == null ? "–" : `${fmt(r.ci[0], 3)} to ${fmt(r.ci[1], 3)}` }, { key: "unit", label: "Unit", render: (r: any) => <Sym>{r.unit}</Sym> }]} />
          {good.some((f: any) => Object.keys(f.derived).length > 0) && <dl className="mt-4 grid gap-x-6 gap-y-1 text-[.92rem] sm:grid-cols-2">{good.flatMap((f: any) => Object.entries(f.derived).filter(([, v]) => v != null).map(([k, v]: any) => <div key={f.id + k} className="flex justify-between gap-3 border-b border-line py-1"><dt className="text-muted">{f.name}: <Sym>{NICE[k] ?? k.replace(/_/g, " ").replace("b T", "b_T")}</Sym></dt><dd className="num">{Array.isArray(v) ? v.map((x: number) => fmt(x, 3)).join(" to ") : fmt(v, 3)}</dd></div>))}</dl>}</Panel>}
        {cmp?.rows.length > 0 && <Panel title="Model comparison" note={cmp.criterion ? `Ranked by ${cmp.criterion}. R² is shown but not used for ranking, because it always rewards extra parameters.` : "These fits are not ranked."}><Table caption="Model comparison" name={`${kind}-comparison`} search={false} rows={cmp.rows} cols={[{ key: "name", label: "Model" }, { key: "delta", label: `Δ${cmp.criterion ?? ""}`, num: true, render: (r: any) => fmt(r.delta, 3) }, { key: "weight", label: "Weight", num: true, render: (r: any) => r.weight == null ? "–" : r.weight.toFixed(2) }, { key: "aic", label: "AIC", num: true, render: (r: any) => fmt(r.aic) }, { key: "rmse", label: "RMSE", num: true, render: (r: any) => fmt(r.rmse, 3) }, { key: "mae", label: "MAE", num: true, render: (r: any) => fmt(r.mae, 3) }, { key: "r2", label: "R²", num: true, render: (r: any) => r.r2?.toFixed(4) ?? "–" }, { key: "adj_r2", label: "Adj. R²", num: true, render: (r: any) => r.adj_r2?.toFixed(4) ?? "–" }, { key: "n", label: "n", num: true }]} /><ul className="mt-3 flex list-disc flex-col gap-1 pl-5 text-[.92rem] text-muted">{cmp.notes.map((n: string) => <li key={n}>{n}</li>)}</ul></Panel>}
        <Panel title="What each model assumes"><div className="flex flex-col gap-3">{calc.outputs.fits.map((f: any) => <div key={f.id}><p className="font-medium">{f.name} <span className="font-normal text-muted"><Sym>{f.equation}</Sym></span></p><ul className="list-disc pl-5 text-[.92rem] text-muted">{f.assumptions.map((a: string) => <li key={a}>{a}</li>)}</ul></div>)}<Provenance calc={calc} /></div></Panel>
      </div>}
    </div></Page>;
}
