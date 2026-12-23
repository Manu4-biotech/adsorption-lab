export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
}

export async function api<T = any>(path: string, opt: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const headers: Record<string, string> = { "X-Requested-With": "adsorption-lab" };
  if (opt.body !== undefined) headers["Content-Type"] = "application/json";
  let r: Response;
  try {
    r = await fetch("/api" + path, { method: opt.method ?? (opt.body !== undefined || opt.form ? "POST" : "GET"), headers, body: opt.form ?? (opt.body !== undefined ? JSON.stringify(opt.body) : undefined) });
  } catch {
    throw new ApiError("The server could not be reached. Check your connection and try again.", 0);
  }
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 401 && typeof window !== "undefined" && !location.pathname.startsWith("/login")) location.assign("/login");
    throw new ApiError(typeof data?.detail === "string" ? data.detail : `The request failed (status ${r.status}).`, r.status);
  }
  return data as T;
}

/** Numbers at a readable precision; missing values stay visibly missing. */
export function fmt(v: unknown, digits = 4): string {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v !== "number") return String(v);
  if (!Number.isFinite(v)) return "–";
  const a = Math.abs(v);
  if (a !== 0 && (a >= 1e6 || a < 1e-3)) return v.toExponential(Math.max(0, digits - 2)).replace("e+", " × 10^").replace("e-", " × 10^−").replace("-", "−");
  return Number(v.toPrecision(digits)).toLocaleString("en-US", { maximumFractionDigits: 6 }).replace("-", "−");
}

export const pval = (p: number | null | undefined) => p == null ? "–" : p < 0.001 ? "< 0.001" : p.toFixed(3);
export const day = (d?: string | null) => d ? new Date(d.length === 10 ? d + "T00:00" : d).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "–";
export const when = (d: string) => new Date(d).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
export const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
/** Accepts "1, 2, 3", one per line, or tab separated. */
export const numbers = (s: string): number[] => s.split(/[\s,;]+/).filter(Boolean).map(Number);

export function toCsv(cols: string[], rows: unknown[][]): string {
  const cell = (v: unknown) => { let s = v == null ? "" : String(v); if (typeof v === "string" && /^[=+\-@\t]/.test(s) && Number.isNaN(Number(s))) s = "'" + s; return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  return "\ufeff" + [cols, ...rows].map(r => r.map(cell).join(",")).join("\n");
}
export function save(name: string, text: string, type = "text/csv") {
  const u = URL.createObjectURL(new Blob([text], { type })), a = document.createElement("a");
  a.href = u; a.download = name; a.click(); URL.revokeObjectURL(u);
}
