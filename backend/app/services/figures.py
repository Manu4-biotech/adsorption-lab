"""Print-quality figures drawn only from stored results."""
import io

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = ["#0b6e69", "#c2571a", "#4b5fa8", "#8a6d1f", "#8d3b72", "#4f6b3a"]
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False, "axes.linewidth": .8,
                     "legend.frameon": False, "savefig.bbox": "tight", "pdf.fonttype": 42, "svg.fonttype": "none"})


def _save(fig, fmt):
    b = io.BytesIO()
    fig.savefig(b, format=fmt, dpi=300)
    plt.close(fig)
    return b.getvalue()


def calculation(c, fmt="png") -> bytes | None:
    o = c.outputs
    fig, ax = plt.subplots(figsize=(5.2, 3.5))
    if c.kind in ("isotherm", "kinetics"):
        good = [f for f in o["fits"] if f.get("ok")]
        if not good:
            plt.close(fig)
            return None
        big = max(good, key=lambda f: len(f["x"]))
        ax.plot(big["x"], big["y"], "o", color="#1b2523", ms=5, label=f"{c.label.capitalize()} data", zorder=5)
        for i, f in enumerate(good):
            ax.plot(f["curve"]["x"], f["curve"]["y"], color=COLORS[i % 6], lw=1.5, ls=["-", "--", "-.", ":"][i % 4], label=f"{f['name']} (fitted)")
        ax.set_xlabel("$C_e$ (mg/L)" if c.kind == "isotherm" else "Time (min)")
        ax.set_ylabel("$q_e$ (mg/g)" if c.kind == "isotherm" else "$q_t$ (mg/g)")
        ax.legend(fontsize=8)
    elif c.kind == "thermodynamics":
        p = o["plot"]
        ax.plot(p["x"], p["y"], "o", color="#1b2523")
        ax.plot(p["fit_x"], p["fit_y"], color=COLORS[0])
        ax.set_xlabel("1000/T (K$^{-1}$)"), ax.set_ylabel("ln K°")
    elif c.kind == "statistics" and o.get("groups"):
        g = o["groups"]
        ax.errorbar(range(len(g)), [x["mean"] for x in g], yerr=[x["mean"] - x["ci"][0] for x in g], fmt="o", color=COLORS[0], capsize=4)
        ax.set_xticks(range(len(g)), [x["name"] for x in g], rotation=30 if len(g) > 4 else 0, ha="right" if len(g) > 4 else "center")
        ax.set_ylabel(f"{c.inputs.get('response', 'Value')}\n(mean, 95% CI)"), ax.set_xlim(-.5, len(g) - .5)
    elif c.kind == "cost":
        t = o["sensitivity"][:8][::-1]
        ax.barh([x["input"] for x in t], [x["high"] - x["low"] for x in t], left=[x["low"] for x in t], color=COLORS[0])
        ax.axvline(o["per_gram_removed"], color="#1b2523", lw=.8)
        ax.set_xlabel(f"Cost per g removed, inputs ±{o['swing_pct']:g}%")
    else:
        plt.close(fig)
        return None
    return _save(fig, fmt)


def model(m, fmt="png") -> bytes:
    d = m.diagnostics
    fig, ax = plt.subplots(figsize=(4, 3.8))
    ax.plot(d["train_actual"], d["train_predicted"], "o", mfc="none", color="#8b9794", ms=4, label="Training")
    ax.plot(d["test_actual"], d["test_predicted"], "o", color=COLORS[1], ms=5, label="Test")
    v = d["train_actual"] + d["test_actual"] + d["test_predicted"]
    ax.plot([min(v), max(v)], [min(v), max(v)], color="#1b2523", lw=.8)
    ax.set_xlabel(f"Measured {m.target}"), ax.set_ylabel(f"Predicted {m.target}"), ax.legend(fontsize=8)
    return _save(fig, fmt)
