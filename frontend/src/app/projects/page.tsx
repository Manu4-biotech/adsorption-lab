"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, day } from "@/lib/api";
import { useApi, useApp } from "@/lib/project";
import { Form, type F } from "@/components/form";
import { Button, Empty, Input, Load, Modal, Notice, Page, Panel, Select, Table, Tag } from "@/components/ui";

const FIELDS: F[] = [{ key: "title", label: "Project title", required: true, wide: true }, { key: "code", label: "Short code", hint: "Used in experiment IDs, such as CRB-2026-0001. Fixed after creation." }, { key: "status", label: "Status", type: "select", required: true, initial: "active", options: [["planning", "Planning"], ["active", "Active"], ["paused", "Paused"], ["complete", "Complete"], ["archived", "Archived"]] },
  { key: "objective", label: "Research objective", type: "area" }, { key: "hypothesis", label: "Hypothesis", type: "area" }, { key: "background", label: "Background", type: "area" }, { key: "methodology", label: "Methodology", type: "area" },
  { key: "domain", label: "Research domain" }, { key: "principal_investigator", label: "Principal investigator" }, { key: "start_date", label: "Start date", type: "date" }, { key: "target_date", label: "Target completion", type: "date" }, { key: "conclusions", label: "Results and conclusions", type: "area" }];
export default function Projects() {
  const { projects, project, select, refresh } = useApp(), router = useRouter(), [edit, setEdit] = useState<any>(null);
  useEffect(() => { if (new URLSearchParams(location.search).has("new")) setEdit({}); }, []);
  return <Page title="Research projects" intro="Each project keeps its own experiments, papers, datasets and models." actions={<Button kind="primary" onClick={() => setEdit({})}>New project</Button>}>
    {projects.length ? <Panel><Table caption="projects" rows={projects} cols={[{ key: "title", label: "Project", render: p => <><button className="text-left font-medium text-accent hover:underline" onClick={() => { select(p.id); router.push("/"); }}>{p.title}</button><span className="block font-mono text-[.85rem] text-muted">{p.code}</span></> }, { key: "status", label: "Status", render: p => <Tag tone={p.status === "active" ? "good" : "plain"}>{p.status}</Tag> }, { key: "role", label: "Your role" }, { key: "principal_investigator", label: "Investigator" }, { key: "target_date", label: "Target", render: p => day(p.target_date) }, { key: "_", label: "", render: p => p.role !== "viewer" && <Button kind="quiet" onClick={() => setEdit(p)}>Edit</Button> }]} /></Panel>
      : <Empty title="No projects yet" action={<Button kind="primary" onClick={() => setEdit({})}>Create a project</Button>}>A title is enough to begin. You can fill in the rest later.</Empty>}
    {project && <Team key={project.id} />}
    {edit && <Modal wide title={edit.id ? "Edit project" : "New project"} onClose={() => setEdit(null)}><Form fields={edit.id ? FIELDS.filter(f => f.key !== "code") : FIELDS.filter(f => f.key !== "conclusions")} value={edit} label={edit.id ? "Save changes" : "Create project"} onCancel={() => setEdit(null)} submit={async v => { const p = await api(edit.id ? `/projects/${edit.id}` : "/projects", { method: edit.id ? "PATCH" : "POST", body: v }); await refresh(); if (!edit.id) { select(p.id); router.push("/"); } }} onDone={() => setEdit(null)} /></Modal>}</Page>;
}
function Team() {
  const { project } = useApp(), base = `/projects/${project!.id}`, q = useApi<any[]>(`${base}/members`), own = project!.role === "owner", [email, setEmail] = useState(""), [role, setRole] = useState("viewer"), [err, setErr] = useState("");
  const act = async (f: () => Promise<any>) => { setErr(""); try { await f(); q.reload(); } catch (e: any) { setErr(e.message); } };
  return <Panel title={`Team for ${project!.title}`} note="Owners manage people and approve datasets. Editors add and change data. Viewers read."><Load q={q}><Table caption="members" rows={q.data ?? []} cols={[{ key: "name", label: "Name" }, { key: "email", label: "Email" }, { key: "role", label: "Role" }, { key: "_", label: "", render: m => own && <Button kind="quiet" onClick={() => act(() => api(`${base}/members/${m.id}`, { method: "DELETE" }))}>Remove</Button> }]} /></Load>
    {own && <form className="mt-5 flex flex-wrap items-end gap-3" onSubmit={e => { e.preventDefault(); act(async () => { await api(`${base}/members`, { body: { email, role } }); setEmail(""); }); }}><Input className="min-w-60 flex-1" label="Email of a registered user" type="email" value={email} onChange={setEmail} /><Select label="Role" value={role} onChange={setRole} options={[["viewer", "Viewer"], ["editor", "Editor"], ["owner", "Owner"]]} /><Button type="submit" disabled={!email}>Add or change role</Button></form>}{err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}</Panel>;
}
