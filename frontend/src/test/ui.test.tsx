import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Form, fromForm, schemaFor, type F } from "@/components/form";
import { NAV } from "@/components/shell";
import { DataLabel, Load, Notice, Sym, Table, Tabs } from "@/components/ui";
import { api, fmt, numbers, pval, toCsv } from "@/lib/api";

vi.mock("next/navigation", () => ({ usePathname: () => "/", useRouter: () => ({ push: vi.fn() }) }));
afterEach(() => vi.unstubAllGlobals());

describe("numbers", () => {
  it("keeps missing values visibly missing", () => { expect(fmt(null)).toBe("–"); expect(fmt(NaN)).toBe("–"); expect(fmt(0)).toBe("0"); });
  it("formats without false precision", () => { expect(fmt(52.12345)).toBe("52.12"); expect(fmt(0.000012345, 3)).toBe("1.2 × 10^−5"); expect(fmt(-3.5)).toBe("−3.5"); });
  it("never prints p = 0", () => expect(pval(1e-9)).toBe("< 0.001"));
  it("parses pasted columns", () => expect(numbers("1, 2\n3\t4;5")).toEqual([1, 2, 3, 4, 5]));
  it("neutralises formulas in CSV but keeps negative numbers", () => { const c = toCsv(["a"], [["=1+1"], [-2], ["-2"], ['x,"y"']]); expect(c).toContain("'=1+1"); expect(c).toContain("\n-2\n-2\n"); expect(c).toContain('"x,""y"""'); });
});

const FIELDS: F[] = [{ key: "name", label: "Name", required: true }, { key: "ph", label: "pH", type: "number", min: 0, max: 14 }, { key: "dose", label: "Dose", type: "number", above: 0 }, { key: "n", label: "Replicates", type: "number", int: true }];
describe("forms", () => {
  it("rejects out-of-range and non-numeric values", () => {
    const e = schemaFor(FIELDS).safeParse({ name: " ", ph: "15", dose: "0", n: "2.5" });
    expect(e.success).toBe(false);
    expect(e.error!.issues.map(i => i.path[0]).sort()).toEqual(["dose", "n", "name", "ph"]);
    expect(schemaFor(FIELDS).safeParse({ name: "x", ph: "abc", dose: "", n: "" }).success).toBe(false);
  });
  it("sends blanks as null, not zero", () => expect(fromForm(FIELDS, { name: " a ", ph: "", dose: "2", n: "" })).toEqual({ name: "a", ph: null, dose: 2, n: null }));
  it("shows errors next to fields and does not submit", async () => {
    const submit = vi.fn(); render(<Form fields={FIELDS} submit={submit} />);
    await userEvent.type(screen.getByLabelText("pH"), "20"); await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Must be 14 or less.")).toBeInTheDocument(); expect(screen.getByLabelText("Name *")).toHaveAttribute("aria-invalid", "true"); expect(submit).not.toHaveBeenCalled();
  });
  it("shows a server error and keeps what was typed", async () => {
    render(<Form fields={FIELDS} submit={async () => { throw new Error("Name is taken."); }} />);
    await userEvent.type(screen.getByLabelText("Name *"), "Biochar"); await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Name is taken."); expect(screen.getByLabelText("Name *")).toHaveValue("Biochar");
  });
});

describe("components", () => {
  it("sorts numerically with blanks last, and filters", async () => {
    render(<Table caption="t" cols={[{ key: "v", label: "V" }]} rows={[10, 9, null, 100, 2, 7].map((v, id) => ({ id, v }))} />);
    await userEvent.click(screen.getByRole("button", { name: "V" }));
    expect(screen.getAllByRole("cell").map(c => c.textContent)).toEqual(["2", "7", "9", "10", "100", "–"]);
    await userEvent.type(screen.getByLabelText("Filter t"), "10"); expect(screen.getAllByRole("cell")).toHaveLength(2);
  });
  it("moves between tabs with the arrow keys", async () => { const f = vi.fn(); render(<Tabs label="x" value="a" onChange={f} tabs={[["a", "A"], ["b", "B"]]} />); screen.getByRole("tab", { name: "A" }).focus(); await userEvent.keyboard("{ArrowRight}"); expect(f).toHaveBeenCalledWith("b"); });
  it("offers a retry when loading fails", async () => { const reload = vi.fn(); render(<Load q={{ data: null, error: "Offline.", loading: false, reload }}>x</Load>); await userEvent.click(screen.getByRole("button", { name: "Try again" })); expect(reload).toHaveBeenCalled(); });
  it("names the data type in words", () => { render(<DataLabel label="prediction" />); expect(screen.getByText("Prediction")).toBeInTheDocument(); });
  it("renders nothing for an empty warning list", () => { const { container } = render(<Notice items={[]} />); expect(container).toBeEmptyDOMElement(); });
  it("sets subscripts and superscripts", () => { const { container } = render(<Sym>q_m Cₑ^(1/n)</Sym>); expect(container.innerHTML).toBe("q<sub>m</sub> Cₑ<sup>1/n</sup>"); });
});

it("links all 23 modules, each once", () => { const l = NAV.flatMap(g => g[1].map(i => i[0])); expect(l).toHaveLength(23); expect(new Set(l).size).toBe(23); });

describe("api", () => {
  it("passes on the server's explanation", async () => { vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Adsorbent mass must be greater than zero." }), { status: 422 }))); await expect(api("/x")).rejects.toThrow("Adsorbent mass must be greater than zero."); });
  it("explains a lost connection", async () => { vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError(); })); await waitFor(() => expect(api("/x")).rejects.toThrow("could not be reached")); });
});
