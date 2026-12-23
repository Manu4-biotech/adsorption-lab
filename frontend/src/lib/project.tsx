"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";

export type Project = { id: string; code: string; title: string; role: "owner" | "editor" | "viewer"; status: string; [k: string]: any };
export type User = { id: string; name: string; email: string; is_admin: boolean };
type Ctx = { user: User; projects: Project[]; project: Project | null; select: (id: string) => void; refresh: () => Promise<void>; setUser: (u: User) => void };
const C = createContext<Ctx | null>(null);
const KEY = "adslab.project";

export function ProjectProvider({ user: u0, children }: { user: User; children: React.ReactNode }) {
  const [user, setUser] = useState(u0), [projects, setProjects] = useState<Project[] | null>(null), [id, setId] = useState<string | null>(null), [error, setError] = useState("");
  const refresh = useCallback(async () => {
    try { const p = await api<Project[]>("/projects"); setProjects(p); setError(""); setId(c => p.some(x => x.id === c) ? c : p[0]?.id ?? null); } catch (e: any) { setError(e.message); }
  }, []);
  useEffect(() => { try { setId(localStorage.getItem(KEY)); } catch {} refresh(); }, [refresh]);
  const select = useCallback((x: string) => { setId(x); try { localStorage.setItem(KEY, x); } catch {} }, []);
  const v = useMemo(() => ({ user, setUser, projects: projects ?? [], project: projects?.find(p => p.id === id) ?? null, select, refresh }), [user, projects, id, select, refresh]);
  if (error && !projects) return <p role="alert" className="p-8 text-danger">{error}</p>;
  if (!projects) return <p className="p-8 text-muted">Loading your projects…</p>;
  return <C.Provider value={v}>{children}</C.Provider>;
}
export function useApp() { const c = useContext(C); if (!c) throw new Error("useApp outside ProjectProvider"); return c; }
/** API base for the current project, and whether this person may change it. */
export function useProject() { const { project } = useApp(); return { project: project!, base: `/projects/${project!.id}`, canEdit: project!.role !== "viewer", isOwner: project!.role === "owner" }; }

export function useApi<T = any>(path: string | null, every?: number) {
  const [data, setData] = useState<T | null>(null), [error, setError] = useState(""), [loading, setLoading] = useState(!!path);
  const latest = useRef(path);
  latest.current = path;
  const reload = useCallback(async () => {
    if (!path) { setData(null); setLoading(false); return; }
    setLoading(true);
    try { const d = await api<T>(path); if (latest.current === path) { setData(d); setError(""); } } catch (e: any) { if (latest.current === path) setError(e.message); } finally { if (latest.current === path) setLoading(false); }
  }, [path]);
  useEffect(() => { setData(null); reload(); }, [reload]);
  useEffect(() => { if (!every) return; const t = setInterval(reload, every); return () => clearInterval(t); }, [every, reload]);
  return { data, error, loading, reload, setData };
}
