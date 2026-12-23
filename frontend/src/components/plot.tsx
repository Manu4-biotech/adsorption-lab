"use client";
import { useEffect, useRef, useState } from "react";

const PALETTE = ["#0b6e69", "#b34d14", "#4b5fa8", "#8a6d1f", "#8d3b72", "#4f6b3a"];
export const color = (i: number) => PALETTE[i % PALETTE.length];
export const dash = (i: number) => (["solid", "dash", "dashdot", "dot", "longdash", "longdashdot"] as const)[i % 6];
export const LABEL_COLOR: Record<string, string> = { experimental: "#0b6e69", literature: "#4b5fa8", simulated: "#6b7573", prediction: "#b34d14" };
export const LABEL_SYMBOL: Record<string, string> = { experimental: "circle", literature: "square", simulated: "circle-open", prediction: "triangle-up" };

export function Plot({ data, x, y, height = 380, layout = {}, name = "figure", alt }: { data: any[]; x?: string; y?: string; height?: number; layout?: any; name?: string; alt: string }) {
  const ref = useRef<HTMLDivElement>(null), [err, setErr] = useState(false);
  useEffect(() => {
    let gone = false; const el = ref.current!;
    const axis = { gridcolor: "#e6ecea", linecolor: "#566461", ticks: "outside", tickcolor: "#566461", zeroline: false, automargin: true };
    import("plotly.js-dist-min").then(({ default: P }: any) => {
      if (gone) return;
      P.react(el, data, { height, margin: { l: 60, r: 16, t: 16, b: 50 }, font: { family: "IBM Plex Sans, sans-serif", size: 13, color: "#1b2523" }, paper_bgcolor: "#fff", plot_bgcolor: "#fff", hoverlabel: { font: { family: "IBM Plex Sans, sans-serif" } },
        legend: { orientation: "h", y: 1.02, yanchor: "bottom", x: 0 }, ...layout, xaxis: { ...axis, title: { text: x }, ...layout.xaxis }, yaxis: { ...axis, title: { text: y }, ...layout.yaxis } },
        { responsive: true, displaylogo: false, modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"], modeBarButtonsToAdd: [{ name: "Download SVG", icon: P.Icons.disk, click: (g: any) => P.downloadImage(g, { format: "svg", filename: name }) }], toImageButtonOptions: { format: "png", scale: 4, filename: name } });
    }).catch(() => setErr(true));
    return () => { gone = true; };
  });
  useEffect(() => { const el = ref.current; return () => { import("plotly.js-dist-min").then(({ default: P }: any) => el && P.purge(el)).catch(() => {}); }; }, []);
  return <figure className="min-w-0"><div ref={ref} role="img" aria-label={alt} style={{ minHeight: height }} />{err && <p className="text-danger">The chart could not be drawn. The numbers are in the table.</p>}</figure>;
}
