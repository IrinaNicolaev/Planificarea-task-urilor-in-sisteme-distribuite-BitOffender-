"""Analiza finală: Simulator ideal vs. Simulator + overhead calibrat vs. real (K8s default / Kueue),
cu repetări și intervale de încredere 95%.   Rulare:  python analyze_final.py
"""

import json
import math
import re
from dataclasses import replace
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import schedulers
from schedulers import load_tasks_csv, simulate

if not hasattr(schedulers, "LAST_DETAILS"):
    raise SystemExit("schedulers.py nu are patch-ul (LAST_DETAILS). Rulează întâi patch_v2.py.")

TASKS = load_tasks_csv("tasks_final.csv")
BY_ID = {t.task_id: t for t in TASKS}
CPU, MEM = 4.0, 4096.0
METRICS = ["avg_waiting_time", "wait_p1", "wait_p5", "deadline_miss_rate_pct", "makespan"]
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262}

# braț -> (algoritm, strict în simulator, tip overhead, etichetă)
ARMS = {
    "k8s_fifo": ("FIFO", False, "default", "K8s default\nFIFO"),
    "k8s_priority": ("Priority", False, "default", "K8s default\nPriority"),
    "kueue_fifo_best": ("FIFO", False, "kueue", "Kueue BestEffort\nFIFO"),
    "kueue_fifo_strict": ("FIFO", True, "kueue", "Kueue Strict\nFIFO"),
    "kueue_priority_best": ("Priority", False, "kueue", "Kueue BestEffort\nPriority"),
    "kueue_priority_strict": ("Priority", True, "kueue", "Kueue Strict\nPriority"),
}
C_SIM, C_SIMD, C_REAL = "#7FD8BE", "#B08DF8", "#F294AE"
C_P1, C_P5 = "#7FA8F8", "#F294AE"


def ci95(x) -> float:
    x = np.asarray(x, dtype=float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return 0.0
    return T975.get(len(x) - 1, 1.96) * x.std(ddof=1) / math.sqrt(len(x))


_cache: dict = {}


def sim_metrics(algo: str, strict: bool, delta: float = 0.0) -> dict:
    """Simulatorul pe tasks_final.csv; delta = overhead (s) adăugat la fiecare task (ține resursele ocupate).
    Așteptarea e calculată față de burst-ul ORIGINAL, ca în măsurătorile reale (include și delta)."""
    key = (algo, strict, round(delta, 4))
    if key in _cache:
        return _cache[key]
    tasks = [replace(t, burst_time=round(t.burst_time + delta, 4)) for t in TASKS]
    res = simulate(tasks, algo, total_cpu=CPU, total_mem=MEM, strict_order=strict)
    fin = schedulers.LAST_DETAILS["finish"]
    wait = {i: fin[i] - t.arrival_time - t.burst_time for i, t in BY_ID.items()}
    out = {
        "avg_waiting_time": float(np.mean(list(wait.values()))),
        "deadline_miss_rate_pct": 100.0 * float(np.mean([fin[i] > t.deadline + 1e-9 for i, t in BY_ID.items()])),
        "makespan": float(res["makespan"]),
    }
    for p in (1, 5):
        out[f"wait_p{p}"] = float(np.mean([wait[i] for i, t in BY_ID.items() if t.priority == p]))
    _cache[key] = out
    return out


def load_runs() -> pd.DataFrame:
    rows = []
    for f in sorted(Path("final_runs").glob("*.csv")):
        m = re.match(r"(.+)_r(\d+)$", f.stem)
        if not m or m.group(1) not in ARMS:
            continue
        df = pd.read_csv(f)
        if df.empty:
            continue
        r = df.iloc[0]
        rows.append({"arm": m.group(1), "rep": int(m.group(2)), **{k: float(r[k]) for k in METRICS}})
    return pd.DataFrame(rows)


def load_overhead() -> dict:
    p = Path("overhead.json")
    data = json.loads(p.read_text()) if p.exists() else {}
    out = {"none": 0.0}
    for k in ("default", "kueue"):
        if k in data:
            out[k] = float(data[k]["median"])
        else:
            print(f"! lipsește overhead-ul '{k}' (rulează calibrate_overhead.py); folosesc 0")
            out[k] = 0.0
    return out


def main() -> None:
    runs = load_runs()
    if runs.empty:
        raise SystemExit("Nu există rulări în final_runs/.")
    OH = load_overhead()
    present = [a for a in ARMS if a in set(runs["arm"])]
    print(f"Overhead calibrat (s): default={OH['default']:.2f}, kueue={OH['kueue']:.2f}")
    print("Repetări per braț:", runs.groupby("arm").size().to_dict())

    # ---- tabel rezumat ----
    rows = []
    for a in present:
        algo, strict, oh, label = ARMS[a]
        sub = runs[runs["arm"] == a]
        row = {"arm": a, "n_reps": len(sub)}
        for m in METRICS:
            row[f"{m}__real"] = sub[m].mean()
            row[f"{m}__ci95"] = ci95(sub[m])
            row[f"{m}__sim"] = sim_metrics(algo, strict, 0.0)[m]
            row[f"{m}__sim_oh"] = sim_metrics(algo, strict, OH[oh])[m]
        rows.append(row)
    summary = pd.DataFrame(rows)
    summary.to_csv("results_final_summary.csv", index=False)
    show = ["arm", "n_reps"]
    for m in ("avg_waiting_time", "wait_p1", "wait_p5", "deadline_miss_rate_pct"):
        show += [f"{m}__sim", f"{m}__sim_oh", f"{m}__real", f"{m}__ci95"]
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 40)
    print("\n" + summary[show].round(2).to_string(index=False))

    # ---- grafic 1: absolut ----
    Path("plots").mkdir(exist_ok=True)
    fig, axes = plt.subplots(2, 2, figsize=(15, 9))
    panels = [
        ("avg_waiting_time", "Timp mediu de așteptare"),
        ("deadline_miss_rate_pct", "Deadline-uri ratate (%)"),
        ("wait_p1", "Așteptare, prioritatea 1 (maximă)"),
        ("wait_p5", "Așteptare, prioritatea 5 (minimă)"),
    ]
    x = np.arange(len(present))
    w = 0.26
    for ax, (m, title) in zip(axes.flat, panels):
        ax.bar(x - w, summary[f"{m}__sim"], w, label="Simulator (ideal)", color=C_SIM, edgecolor="white")
        ax.bar(x, summary[f"{m}__sim_oh"], w, label="Simulator + overhead calibrat", color=C_SIMD, edgecolor="white")
        ax.bar(x + w, summary[f"{m}__real"], w, yerr=summary[f"{m}__ci95"], capsize=3,
               label="Real (medie ± IC 95%)", color=C_REAL, edgecolor="white")
        ax.set_xticks(x)
        ax.set_xticklabels([ARMS[a][3] for a in present], fontsize=7.5)
        ax.set_title(title, fontsize=11)
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0, 0].legend(fontsize=8)
    fig.suptitle(f"Nivelul 3: Simulator vs. Kubernetes vs. Kueue ({len(TASKS)} task-uri, 4 CPU / 4096 MiB)", fontsize=13)
    fig.tight_layout()
    fig.savefig("plots/final_waiting.png", dpi=150)
    plt.close(fig)

    # ---- grafic 2: efectul politicii (Priority - FIFO) ----
    def rep_series(arm, m):
        return runs[runs["arm"] == arm].set_index("rep")[m]

    def effect(kind, m):
        if kind[0] == "sim":
            _, strict, ohk = kind
            d = OH[ohk]
            return sim_metrics("Priority", strict, d)[m] - sim_metrics("FIFO", strict, d)[m], 0.0
        _, parm, farm = kind
        if parm not in present or farm not in present:
            return np.nan, 0.0
        diff = (rep_series(parm, m) - rep_series(farm, m)).dropna()
        return (diff.mean(), ci95(diff)) if len(diff) else (np.nan, 0.0)

    groups = {
        "Backfill / BestEffort": [
            ("Sim\nideal", ("sim", False, "none")),
            ("Sim+overhead\n(default)", ("sim", False, "default")),
            ("K8s\ndefault", ("real", "k8s_priority", "k8s_fifo")),
            ("Sim+overhead\n(Kueue)", ("sim", False, "kueue")),
            ("Kueue\nBestEffort", ("real", "kueue_priority_best", "kueue_fifo_best")),
        ],
        "Strict": [
            ("Sim\nideal", ("sim", True, "none")),
            ("Sim+overhead\n(Kueue)", ("sim", True, "kueue")),
            ("Kueue\nStrict", ("real", "kueue_priority_strict", "kueue_fifo_strict")),
        ],
    }
    fig, axes = plt.subplots(1, 2, figsize=(15, 5.2), gridspec_kw={"width_ratios": [5, 3]})
    eff_rows = []
    for ax, (gname, entries) in zip(axes, groups.items()):
        xs = np.arange(len(entries))
        for off, m, col, lab in ((-0.18, "wait_p1", C_P1, "Δ așteptare P1"), (0.18, "wait_p5", C_P5, "Δ așteptare P5")):
            vals = [effect(k, m) for _, k in entries]
            ax.bar(xs + off, [v[0] for v in vals], 0.34, yerr=[v[1] for v in vals], capsize=3,
                   color=col, edgecolor="white", label=lab)
            for (name, _), v in zip(entries, vals):
                eff_rows.append({"grup": gname, "sursa": name.replace("\n", " "), "metrica": m, "delta": v[0], "ci95": v[1]})
        ax.axhline(0, color="#4A5568", lw=0.9)
        ax.set_xticks(xs)
        ax.set_xticklabels([n for n, _ in entries], fontsize=8.5)
        ax.set_title(f"Efectul Priority − FIFO ({gname})", fontsize=11)
        ax.grid(True, axis="y", linestyle="--", alpha=0.4)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].legend(fontsize=8)
    axes[0].set_ylabel("Δ timp de așteptare (negativ = Priority ajută)")
    fig.tight_layout()
    fig.savefig("plots/final_effects.png", dpi=150)
    plt.close(fig)
    pd.DataFrame(eff_rows).to_csv("results_final_effects.csv", index=False)
    print("\nEfectul Priority - FIFO:")
    print(pd.DataFrame(eff_rows).round(2).to_string(index=False))
    print("\nSalvat: results_final_summary.csv, results_final_effects.csv, plots/final_waiting.png, plots/final_effects.png")


if __name__ == "__main__":
    main()
