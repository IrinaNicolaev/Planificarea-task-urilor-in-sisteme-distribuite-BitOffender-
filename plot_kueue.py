from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt

df = pd.read_csv("results_kueue.csv")
metric = "avg_waiting_time"

queues = ["lq-best-effort", "lq-strict"]
x = np.arange(len(queues))
w = 0.19

configs = [
    ("Kueue — Priority", ["Kueue-Priority-BestEffortFIFO", "Kueue-Priority-StrictFIFO"], "#7FA8F8"),
    ("Simulator — Priority", ["Sim-Priority-Backfill", "Sim-Priority-Strict"], "#F294AE"),
    ("Kueue — FIFO", ["Kueue-FIFO-BestEffortFIFO", "Kueue-FIFO-StrictFIFO"], "#B08DF8"),
    ("Simulator — FIFO", ["Sim-FIFO-Backfill", "Sim-FIFO-Strict"], "#7FD8BE"),
]

fig, ax = plt.subplots(figsize=(10.5, 5.2))
fig.patch.set_facecolor("white")

offsets = [-1.5 * w, -0.5 * w, 0.5 * w, 1.5 * w]
max_top = 0.0

for idx, (label, algs, color) in enumerate(configs):
    means, stds = [], []
    for q, alg in zip(queues, algs):
        vals = df[(df["queue"] == q) & (df["algorithm"] == alg)][metric].dropna()
        if len(vals) > 0:
            means.append(vals.mean())
            stds.append(vals.std(ddof=1) if len(vals) > 1 else 0.0)
        else:
            means.append(np.nan)
            stds.append(0.0)

    means_arr = np.array(means, dtype=float)
    stds_arr = np.array(stds, dtype=float)

    bars = ax.bar(
        x + offsets[idx], means_arr, width=w, yerr=stds_arr, capsize=3.5,
        label=label, color=color, edgecolor="#4A5568", linewidth=0.8
    )

    for bar, m, s in zip(bars, means_arr, stds_arr):
        if not np.isnan(m):
            top = m + s
            max_top = max(max_top, top)
            ax.text(
                bar.get_x() + bar.get_width() / 2, top + 0.5,
                f"{m:.2f}s", ha="center", va="bottom", fontsize=8.5, fontweight="bold"
            )

ax.set_title("Timpul mediu de așteptare: Kueue (Minikube) vs. Simulator Python", fontsize=11.5, pad=14)
ax.set_xticks(x)
ax.set_xticklabels(["lq-best-effort\n(BestEffortFIFO)", "lq-strict\n(StrictFIFO)"], fontsize=10)
ax.set_ylabel("Timp mediu de așteptare (secunde)", fontsize=10)
ax.set_ylim(0, max_top * 1.18 if max_top > 0 else 28)
ax.grid(axis="y", linestyle="--", alpha=0.35)
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.legend(frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=9)

Path("plots").mkdir(exist_ok=True)
out_file = Path("plots/compare_kueue_sim.png")
plt.tight_layout()
plt.savefig(out_file, dpi=220)
print(f"Salvat: {out_file.resolve()}")
