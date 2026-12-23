"use client";
import { day, fmt, today } from "@/lib/api";
import { Records } from "@/components/form";
import { Page, Panel, Tag } from "@/components/ui";

export default function Inventory() {
  const state = (r: any) => r.expires_on && r.expires_on <= today() ? "Expired" : r.reorder_level != null && r.quantity <= r.reorder_level ? "Reorder" : "In stock";
  return <Page title="Chemical inventory" intro="Track stock, lots and expiry. Follow the safety data sheet for handling and disposal."><Panel><Records path="inventory" one="chemical" many="chemicals" empty="Add the salts, acids and reagents used in this project."
    fields={[{ key: "name", label: "Name", required: true }, { key: "cas_number", label: "CAS number", pattern: [/^\d{2,7}-\d{2}-\d$/, "Use the form 7778-50-9."] }, { key: "quantity", label: "Quantity", type: "number", required: true, min: 0 }, { key: "unit", label: "Unit", type: "select", required: true, initial: "g", options: ["g", "kg", "mg", "mL", "L", "bottle", "piece"] }, { key: "reorder_level", label: "Reorder at or below", type: "number", min: 0 }, { key: "location", label: "Location" }, { key: "supplier", label: "Supplier" }, { key: "grade", label: "Grade" }, { key: "lot", label: "Lot number" }, { key: "opened_on", label: "Opened on", type: "date" }, { key: "expires_on", label: "Expires on", type: "date" }, { key: "hazards", label: "Hazards", wide: true, hint: "From the safety data sheet" }]}
    cols={[{ key: "name", label: "Chemical", render: r => <>{r.name}<span className="block font-mono text-[.85rem] text-muted">{r.cas_number}</span></> }, { key: "quantity", label: "Quantity", num: true, render: r => `${fmt(r.quantity)} ${r.unit}` }, { key: "s", label: "State", value: state, render: r => { const s = state(r); return <Tag tone={s === "Expired" ? "bad" : s === "Reorder" ? "warn" : "good"}>{s}</Tag>; } }, { key: "location", label: "Location" }, { key: "lot", label: "Lot" }, { key: "expires_on", label: "Expires", render: r => day(r.expires_on) }, { key: "hazards", label: "Hazards" }]} /></Panel></Page>;
}
