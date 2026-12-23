"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Form, type F } from "@/components/form";

const EMAIL: F = { key: "email", label: "Email", autoComplete: "email", required: true, wide: true, pattern: [/^\S+@\S+\.\S+$/, "Enter a valid email address."] };
export default function Login() {
  const [mode, setMode] = useState<"in" | "new">("in"), [coded, setCoded] = useState(false);
  useEffect(() => { api("/auth/config").then(c => setCoded(c.signup_code_required)).catch(() => {}); }, []);
  const fields: F[] = mode === "in" ? [EMAIL, { key: "password", label: "Password", type: "password", required: true, wide: true, autoComplete: "current-password" }] : [{ key: "name", label: "Full name", required: true, wide: true, autoComplete: "name" }, EMAIL, { key: "organization", label: "Institution", wide: true }, { key: "password", label: "Password", type: "password", required: true, wide: true, minLength: 10, hint: "At least 10 characters.", autoComplete: "new-password" }, ...(coded ? [{ key: "signup_code", label: "Sign-up code", required: true, wide: true, hint: "From the person who runs this site." }] : [])];
  return <main className="grid min-h-dvh lg:grid-cols-[1fr_1.1fr]">
    <section className="flex flex-col justify-center px-6 py-12 sm:px-16"><div className="w-full max-w-sm">
      <h1 className="text-3xl font-semibold tracking-tight">Adsorption Lab</h1><p className="mt-2 mb-8 text-muted">{mode === "in" ? "Sign in to your research projects." : "Create an account to start a research project."}</p>
      <Form key={mode + coded} fields={fields} label={mode === "in" ? "Sign in" : "Create account"} submit={async v => { await api(mode === "in" ? "/auth/login" : "/auth/register", { body: v }); location.assign("/"); }} />
      <button className="mt-6 font-medium text-accent hover:underline" onClick={() => { setMode(mode === "in" ? "new" : "in"); }}>{mode === "in" ? "Create an account" : "I already have an account"}</button></div></section>
    <section aria-hidden className="hidden items-center justify-center bg-accent-deep lg:flex"><Curve /></section></main>;
}
/** A Langmuir isotherm drawn from its own equation. */
function Curve() {
  const q = (c: number) => 330 * 0.03 * c / (1 + 0.03 * c), P = (c: number) => `${60 + c * 2.1},${400 - q(c)}`;
  return <svg viewBox="0 0 520 460" className="w-[78%] max-w-xl"><g stroke="#9cc7c3" strokeWidth="1.2" fill="none"><path d="M60 40V400H490" /><path d="M60 70H490" strokeDasharray="3 6" /></g><path d={"M" + Array.from({ length: 101 }, (_, i) => P(i * 2)).join("L")} fill="none" stroke="#fff" strokeWidth="3" /><g fill="#f2b48c">{[4, 11, 24, 45, 80, 125, 180].map((c, i) => { const [x, y] = P(c).split(",").map(Number); return <circle key={c} cx={x} cy={y + [5, -6, 7, -5, 4, -6, 3][i]} r="7" />; })}</g><g fill="#cfe5e3" fontSize="17" fontFamily="IBM Plex Sans"><text x="452" y="428">Cₑ</text><text x="26" y="52">qₑ</text><text x="446" y="60">qₘ</text></g></svg>;
}
