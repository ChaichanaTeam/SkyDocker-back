"""Charts of flights.js runs, one run or several versions side by side (v1 vs v2 ...).

Each version is a folder with the k6 CSV of a flights run: <dir>/flights.csv.gz
(k6 run --out csv=<dir>/flights.csv.gz flights.js).

    uv run --no-project --with matplotlib --with numpy python tests/load/k6/report/flights_charts.py \
        v1=output/k6/flights/v1 [v2=output/k6/flights/v2] --out output/k6/flights/charts-v1-v2

Writes PNG charts and metrics.json (the numbers behind them) into --out.
"""
import argparse, csv, gzip, json, os
from collections import defaultdict
from urllib.parse import parse_qsl

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

# fixed order: a version keeps its colour in every chart
COLORS = ["#257de0", "#f47230", "#00b894", "#6a4ce2"]
TEXT, TEXT2 = "#191919", "#666666"
ZOOMS = ["local", "city", "region", "country"]
FLIGHT_CALLS = ["POST check-in/preview", "POST check-in/", "GET pilots/me/check-ins/active", "POST check-in/end"]
# v2 map: versions, zone taps and package downloads, merged over zooms (a v1 run has none of them)
V2_CALLS = [("map v2: versions", "GET v2 geo-zone/"), ("map v2: zone tap", "GET v2 geo-zone/{id}"),
            ("package: geometry", "GET package geometry"), ("package: activity", "GET package activity")]
plt.rcParams.update({
    "font.family": ["Arial", "DejaVu Sans"], "font.size": 9.5, "text.color": TEXT, "axes.labelcolor": TEXT2,
    "xtick.color": TEXT2, "ytick.color": TEXT2, "axes.edgecolor": "#bdbdbd", "axes.grid": True,
    "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False,
    "axes.titleweight": "bold", "axes.titlesize": 11.5, "axes.titlelocation": "left", "legend.frameon": False,
    "figure.facecolor": "white",
})


def load(folder):
    run = {"dur": defaultdict(list), "minute": defaultdict(list), "active": defaultdict(list),
           "kb": defaultdict(list), "features": defaultdict(list), "failed": [0, 0]}
    rows, t0 = [], None
    with gzip.open(os.path.join(folder, "flights.csv.gz"), "rt", newline="") as f:
        for r in csv.DictReader(f):
            rows.append(r)
            if r["metric_name"] == "http_req_duration":
                t = int(r["timestamp"])
                t0 = t if t0 is None else min(t0, t)
    for r in rows:
        t, mn, v = int(r["timestamp"]) - t0, r["metric_name"], float(r["metric_value"])
        tags = dict(parse_qsl(r.get("extra_tags") or ""))
        if mn == "http_req_duration":
            if (r.get("name") or "").startswith("http"):
                continue  # setup() calls
            group, name = r.get("group"), r.get("name")
            if group == "observer":
                continue
            run["minute"][t // 60].append(v)
            run["dur"][(name, tags.get("zoom", ""))].append(v)
        elif mn == "http_req_failed" and r.get("group") != "observer":
            run["failed"][0] += v; run["failed"][1] += 1
        elif mn == "active_checkins_seen":
            run["active"][t // 60].append(v)
        elif mn == "map_kb":
            run["kb"][(tags.get("layer"), tags.get("zoom"))].append(v)
        elif mn == "map_features":
            run["features"][tags.get("zoom")].append(v)
    return run


def p(v, q):
    return float(np.percentile(v, q)) if len(v) else float("nan")


def steady(run):
    """Minutes where the live check-ins are at least 95% of the run's peak."""
    peak = max((max(v) for v in run["active"].values()), default=0)
    return {m for m, v in run["active"].items() if v and max(v) >= 0.95 * peak}, peak


def summarize(run):
    minutes, peak = steady(run)
    all_steady = [x for m in minutes for x in run["minute"][m]]
    out = {
        "peak_active_checkins": peak,
        "steady_minutes": len(minutes),
        "requests": sum(len(v) for v in run["minute"].values()),
        "error_rate": run["failed"][0] / max(run["failed"][1], 1),
        "steady_rps": len(all_steady) / max(len(minutes) * 60, 1),
        "steady_p50_ms": p(all_steady, 50), "steady_p95_ms": p(all_steady, 95), "steady_p99_ms": p(all_steady, 99),
        "map_mb": sum(sum(v) for v in run["kb"].values()) / 1024,
        "endpoints": {}, "map_traffic_mb": {}, "map_avg_kb": {},
    }
    for (name, zoom), v in sorted(run["dur"].items()):
        out["endpoints"][f"{name} [{zoom}]" if zoom else name] = {"n": len(v), "p50": p(v, 50), "p95": p(v, 95), "p99": p(v, 99)}
    for (layer, zoom), v in sorted(run["kb"].items()):
        out["map_traffic_mb"][f"{layer}/{zoom}"] = sum(v) / 1024
        out["map_avg_kb"][f"{layer}/{zoom}"] = float(np.mean(v))
    return out


def label_bars(ax, bars, fmt="{:,.0f}"):
    for b in bars:
        w = b.get_width()
        if w == w and w > 0:
            ax.text(w * 1.04, b.get_y() + b.get_height() / 2, fmt.format(w), va="center", fontsize=7.5)


def grouped_barh(ax, labels, series, names, fmt="{:,.0f}"):
    y = np.arange(len(labels))[::-1]
    h = 0.8 / len(series)
    for i, (vals, name) in enumerate(zip(series, names)):
        bars = ax.barh(y + (len(series) - 1) * h / 2 - i * h, vals, height=h * 0.92, color=COLORS[i], label=name, zorder=2)
        label_bars(ax, bars, fmt)
    ax.set_yticks(y); ax.set_yticklabels(labels)
    ax.grid(axis="y", visible=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", help="name=folder, e.g. v1=output/k6/flights/v1")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    names, runs = [], []
    for spec in args.runs:
        name, folder = spec.split("=", 1)
        names.append(name); runs.append(load(folder))
    title_tail = " vs ".join(names)
    sums = {n: summarize(r) for n, r in zip(names, runs)}

    # 1. live check-ins and p95 per minute
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(9, 6), dpi=150, sharex=True)
    for i, (name, run) in enumerate(zip(names, runs)):
        ms = sorted(run["active"])
        a1.plot([m + 0.5 for m in ms], [max(run["active"][m]) for m in ms], color=COLORS[i], lw=2.2, label=name)
        ms = sorted(run["minute"])
        a2.plot([m + 0.5 for m in ms], [p(run["minute"][m], 95) for m in ms], color=COLORS[i], lw=2.2, marker="o", ms=3.5, label=name)
    a1.axhline(500, color=TEXT2, lw=1, ls=(0, (4, 3))); a1.text(0.2, 510, "500 target", fontsize=8, color=TEXT2)
    a1.set_title(f"Live check-ins ({title_tail})"); a1.set_ylim(bottom=0); a1.legend(loc="lower right")
    a2.axhline(300, color=TEXT2, lw=1, ls=(0, (4, 3))); a2.text(0.2, 330, "300 ms", fontsize=8, color=TEXT2)
    a2.set_yscale("log"); a2.set_yticks([10, 30, 100, 300, 1000, 3000, 10000])
    a2.set_yticklabels(["10", "30", "100", "300", "1,000", "3,000", "10,000"])
    a2.set_title("p95 of all requests per minute"); a2.set_xlabel("test minute"); a2.set_ylabel("ms (log)")
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "1-live-checkins-and-p95.png")); plt.close(fig)

    # 2. p95 of the flight calls and the map by zoom, in the steady phase... over the whole run per call
    labels = FLIGHT_CALLS + [f"map: check-ins [{z}]" for z in ZOOMS] + [f"map: zones [{z}]" for z in ZOOMS]
    keys = [(c, "") for c in FLIGHT_CALLS] + [("GET check-in/", z) for z in ZOOMS] + [("GET geo-zone/", z) for z in ZOOMS]
    labels += [label for label, _ in V2_CALLS]
    merged = lambda r, name: [v for (n, _), vs in r["dur"].items() if n == name for v in vs]
    series = [[p(r["dur"].get(k, []), 95) for k in keys] + [p(merged(r, name), 95) for _, name in V2_CALLS] for r in runs]
    fig, ax = plt.subplots(figsize=(9, 0.9 + 0.42 * len(labels) * max(1, len(runs) * 0.6)), dpi=150)
    grouped_barh(ax, labels, series, names)
    # from 1 ms: small v2 packages download in a few milliseconds
    ax.set_xscale("log"); ax.set_xlim(1, 60000)
    ax.set_xticks([1, 10, 100, 1000, 10000]); ax.set_xticklabels(["1", "10", "100", "1,000", "10,000"])
    ax.axvline(300, color=TEXT2, lw=1, ls=(0, (4, 3)))
    ax.set_xlabel("p95, ms (log; dashed — 300 ms)"); ax.set_title(f"p95 per request ({title_tail})")
    ax.legend(loc="lower right")
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "2-p95-per-request.png")); plt.close(fig)

    # 3. map traffic by layer and zoom
    layers = [(l, z) for l in ("zones", "check-ins") for z in ZOOMS] + [("zones", "package")]
    labels = [f"{l} [{z}]" for l, z in layers]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 4.2), dpi=150, sharey=True)
    avg = lambda r, k: float(np.mean(r["kb"][k])) if r["kb"].get(k) and np.mean(r["kb"][k]) > 0.05 else np.nan
    grouped_barh(a1, labels, [[avg(r, k) for k in layers] for r in runs], names)
    a1.set_xscale("log"); a1.set_xlim(0.5, 60000); a1.set_title("Average response, KB (log; empty = no data)")
    a1.set_xticks([1, 10, 100, 1000, 10000]); a1.set_xticklabels(["1", "10", "100", "1,000", "10,000"])
    grouped_barh(a2, labels, [[sum(r["kb"].get(k, [])) / 1024 for k in layers] for r in runs], names)
    a2.set_title("Total transferred, MB"); a2.set_xlim(0, max(max(sum(r["kb"].get(k, [])) / 1024 for k in layers) for r in runs) * 1.25)
    a2.legend(loc="lower right")
    fig.suptitle(f"Map traffic by layer and zoom ({title_tail})", x=0.01, ha="left", fontweight="bold", fontsize=11.5)
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "3-map-traffic.png")); plt.close(fig)

    # 4. headline numbers
    rows = [("Peak live check-ins", "peak_active_checkins", "{:,.0f}"), ("Requests per second (steady)", "steady_rps", "{:,.1f}"),
            ("p50, steady, ms", "steady_p50_ms", "{:,.0f}"), ("p95, steady, ms", "steady_p95_ms", "{:,.0f}"),
            ("p99, steady, ms", "steady_p99_ms", "{:,.0f}"), ("Map data, MB", "map_mb", "{:,.0f}"),
            ("Errors, %", "error_rate", "{:.2%}")]
    fig, ax = plt.subplots(figsize=(9, 0.3 + 0.36 * len(rows)), dpi=150)
    ax.axis("off")
    cell = [[r[0]] + [r[2].format(sums[n][r[1]]) for n in names] for r in rows]
    t = ax.table(cellText=cell, colLabels=["Steady phase (≥95% of peak check-ins)"] + names, loc="center", cellLoc="right",
                 colLoc="right", colWidths=[0.55] + [0.45 / len(names)] * len(names), bbox=[0, 0, 1, 1])
    t.auto_set_font_size(False); t.set_fontsize(9.5); t.scale(1, 1.45)
    for (r, c), cl in t.get_celld().items():
        cl.set_edgecolor("#dddddd")
        if c == 0: cl.get_text().set_horizontalalignment("left"); cl.PAD = 0.03
        if r == 0: cl.set_text_props(weight="bold"); cl.set_facecolor("#f3f3f3")
    fig.tight_layout(); fig.savefig(os.path.join(args.out, "4-headline.png")); plt.close(fig)

    with open(os.path.join(args.out, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump(sums, f, indent=2, ensure_ascii=False)
    print("charts in", args.out)


if __name__ == "__main__":
    main()
