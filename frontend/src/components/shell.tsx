"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Bell, ChevronsLeft, ChevronsRight, Menu, Search, X, LayoutDashboard, FolderKanban, BookOpen, FlaskConical, Database, NotebookPen, Calculator, Spline, Timer, Thermometer, Sigma, BrainCircuit, Crosshair, ClipboardCheck, Microscope, Scale, Droplets, Coins, MessageSquareText, FileText, TestTubes, CalendarDays, Settings } from "lucide-react";
import { api, when } from "@/lib/api";
import { ProjectProvider, useApi, useApp, type User } from "@/lib/project";
import { ButtonLink, cx, Empty, Page } from "./ui";

export const NAV: [string, [string, string, any][]][] = [
  ["", [["/", "Dashboard", LayoutDashboard], ["/projects", "Research projects", FolderKanban]]],
  ["Plan", [["/literature", "Literature library", BookOpen], ["/experiments", "Experiment designer", FlaskConical], ["/calendar", "Research calendar", CalendarDays], ["/inventory", "Chemical inventory", TestTubes]]],
  ["Record", [["/data", "Experimental database", Database], ["/notebook", "Lab notebook", NotebookPen], ["/characterization", "Characterization", Microscope]]],
  ["Analyse", [["/calculator", "Adsorption calculator", Calculator], ["/isotherms", "Isotherms", Spline], ["/kinetics", "Kinetics", Timer], ["/thermodynamics", "Thermodynamics", Thermometer], ["/statistics", "Statistics", Sigma]]],
  ["Model", [["/ml-studio", "Machine learning studio", BrainCircuit], ["/prediction", "Prediction", Crosshair], ["/validation", "Experimental validation", ClipboardCheck]]],
  ["Apply", [["/materials", "Material comparison", Scale], ["/treatment", "Water treatment", Droplets], ["/cost", "Cost and sustainability", Coins]]],
  ["Write", [["/assistant", "Research assistant", MessageSquareText], ["/reports", "Reports and thesis", FileText]]],
  ["", [["/settings", "Settings", Settings]]],
];

function Nav({ slim, onGo }: { slim?: boolean; onGo?: () => void }) {
  const path = usePathname();
  return <nav aria-label="Modules" className="flex flex-col gap-4 px-3 py-4">{NAV.map(([g, items], i) => <div key={i}>{g && !slim && <p className="mb-1 px-2.5 text-[.83rem] text-muted">{g}</p>}<ul>{items.map(([h, l, I]) => { const on = h === "/" ? path === "/" : path.startsWith(h);
    return <li key={h}><Link href={h} onClick={onGo} title={slim ? l : undefined} aria-label={slim ? l : undefined} aria-current={on ? "page" : undefined} className={cx("flex items-center gap-2.5 rounded-md px-2.5 py-[.42rem]", on ? "bg-accent-soft font-semibold text-accent-deep" : "hover:bg-canvas", slim && "justify-center")}><I size={18} aria-hidden strokeWidth={1.75} className="shrink-0" />{!slim && l}</Link></li>; })}</ul></div>)}</nav>;
}

function GlobalSearch() {
  const { project } = useApp(), router = useRouter(), [q, setQ] = useState(""), [hits, setHits] = useState<any[] | null>(null), box = useRef<HTMLDivElement>(null);
  useEffect(() => { if (!project || q.trim().length < 2) { setHits(null); return; } const t = setTimeout(() => api(`/projects/${project.id}/search?q=${encodeURIComponent(q)}`).then(setHits).catch(() => setHits([])), 250); return () => clearTimeout(t); }, [q, project]);
  useEffect(() => { const f = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setHits(null); }; document.addEventListener("mousedown", f); return () => document.removeEventListener("mousedown", f); }, []);
  if (!project) return <div className="flex-1" />;
  return <div ref={box} className="relative min-w-0 flex-1 sm:max-w-sm" onKeyDown={e => e.key === "Escape" && setHits(null)}><Search size={16} aria-hidden className="absolute left-3 top-1/2 -translate-y-1/2 text-muted" /><input aria-label="Search this project" placeholder="Search project" className="field !pl-9" value={q} onChange={e => setQ(e.target.value)} />
    {hits && <ul className="absolute left-0 right-0 top-full z-40 mt-1 max-h-80 min-w-64 overflow-y-auto rounded-md border border-line bg-surface py-1 shadow-lg">{hits.length ? hits.map(h => <li key={h.kind + h.id}><button className="block w-full px-3 py-2 text-left hover:bg-canvas" onClick={() => { router.push(h.href); setHits(null); setQ(""); }}><span className="line-clamp-1">{h.label}</span><span className="text-[.83rem] text-muted">{h.kind}</span></button></li>) : <li className="px-3 py-2 text-muted">Nothing found.</li>}</ul>}</div>;
}

function Bells() {
  const q = useApi<any[]>("/notifications", 30000), [open, setOpen] = useState(false), n = q.data?.filter(x => !x.read).length ?? 0;
  return <div className="relative" onKeyDown={e => e.key === "Escape" && setOpen(false)}><button aria-label={n ? `Notifications, ${n} unread` : "Notifications"} aria-expanded={open} className="relative rounded-md p-2 hover:bg-canvas" onClick={() => { setOpen(!open); if (!open && n) api("/notifications/read", { method: "POST" }).then(() => setTimeout(q.reload, 1500)); }}><Bell size={19} />{n > 0 && <span aria-hidden className="absolute right-1 top-1 size-2.5 rounded-full bg-prediction ring-2 ring-surface" />}</button>
    {open && <div className="absolute right-0 top-full z-40 mt-1 w-80 max-w-[calc(100vw-2rem)] rounded-md border border-line bg-surface py-1 shadow-lg">{q.data?.length ? q.data.slice(0, 8).map(x => <Link key={x.id} href={x.href || "/"} onClick={() => setOpen(false)} className="block px-4 py-2.5 hover:bg-canvas">{x.message}<span className="block text-[.83rem] text-muted">{when(x.created_at)}</span></Link>) : <p className="px-4 py-3 text-muted">No notifications.</p>}</div>}</div>;
}

function Frame({ children }: { children: React.ReactNode }) {
  const { user, projects, project, select } = useApp(), path = usePathname(), [slim, setSlim] = useState(false), [menu, setMenu] = useState(false), drawer = useRef<HTMLDialogElement>(null);
  useEffect(() => { try { setSlim(localStorage.getItem("adslab.slim") === "1"); } catch {} }, []);
  useEffect(() => { const d = drawer.current; if (!d) return; if (menu) d.showModal?.(); else if (d.open) d.close(); }, [menu]);
  const free = path.startsWith("/projects") || path.startsWith("/settings");
  return <div className="flex min-h-dvh"><a href="#main" className="sr-only z-50 bg-surface p-3 focus:not-sr-only focus:fixed">Skip to content</a>
    <aside className={cx("no-print sticky top-0 hidden h-dvh shrink-0 flex-col border-r border-line bg-surface lg:flex", slim ? "w-16" : "w-[248px]")}>
      <div className={cx("flex h-14 items-center border-b border-line", slim ? "justify-center" : "px-5")}><Link href="/" className="flex items-center gap-2.5 font-semibold tracking-tight">{/* eslint-disable-next-line @next/next/no-img-element */}<img src="/icon.svg" alt="" width={24} height={24} />{!slim && "Adsorption Lab"}</Link></div>
      <div className="min-h-0 flex-1 overflow-y-auto"><Nav slim={slim} /></div>
      <button className="flex items-center justify-center gap-2 border-t border-line py-2.5 text-muted hover:text-ink" aria-label={slim ? "Expand sidebar" : "Collapse sidebar"} onClick={() => { setSlim(!slim); try { localStorage.setItem("adslab.slim", slim ? "0" : "1"); } catch {} }}>{slim ? <ChevronsRight size={18} /> : <ChevronsLeft size={18} />}</button></aside>
    <dialog ref={drawer} onClose={() => setMenu(false)} aria-label="Modules" className="m-0 h-dvh max-h-none w-72 bg-surface p-0 text-ink backdrop:bg-ink/40"><div className="flex h-14 items-center justify-between border-b border-line px-5 font-semibold">Adsorption Lab<button aria-label="Close menu" className="p-1.5" onClick={() => setMenu(false)}><X size={20} /></button></div><Nav onGo={() => setMenu(false)} /></dialog>
    <div className="flex min-w-0 flex-1 flex-col"><header className="no-print sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-3 sm:px-6"><button className="rounded-md p-2 hover:bg-canvas lg:hidden" aria-label="Open menu" onClick={() => setMenu(true)}><Menu size={20} /></button>
      {projects.length > 0 && <select aria-label="Current project" className="field !w-auto min-w-0 max-w-[36vw] truncate font-medium sm:max-w-xs" value={project?.id} onChange={e => select(e.target.value)}>{projects.map(p => <option key={p.id} value={p.id}>{p.code} · {p.title}</option>)}</select>}
      <GlobalSearch /><div className="ml-auto flex items-center gap-1"><Bells /><Link href="/settings" title={user.name} aria-label={`Profile: ${user.name}`} className="grid size-8 place-items-center rounded-full bg-accent-soft text-sm font-semibold text-accent-deep">{user.name.split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase()}</Link></div></header>
      <main id="main" className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">{project || free ? <div key={free ? "free" : project!.id}>{children}</div> : <Page title="Adsorption Lab"><Empty title="Start with a research project" action={<ButtonLink href="/projects?new=1" kind="primary">Create a project</ButtonLink>}>Experiments, papers, data and models all belong to a project, and stay separate from your other projects.</Empty></Page>}</main></div></div>;
}

export function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname(), [user, setUser] = useState<User | null>(null), [err, setErr] = useState(""), open = path.startsWith("/login");
  useEffect(() => { if (!open && !user) api<User>("/auth/me").then(setUser).catch(e => { if (e.status !== 401) setErr(e.message); }); }, [open, user]);
  if (open) return <>{children}</>;
  if (err) return <p role="alert" className="p-8 text-danger">{err}</p>;
  if (!user) return <p className="p-8 text-muted">Loading…</p>;
  return <ProjectProvider user={user}><Frame>{children}</Frame></ProjectProvider>;
}
