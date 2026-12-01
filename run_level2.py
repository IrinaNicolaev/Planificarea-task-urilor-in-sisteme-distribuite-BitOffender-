"""Nivelul 2 (refăcut): evaluare în regim staționar, cu încărcarea ρ pe axa x.

Necesită patch-ul `patch_v2.py` aplicat o dată pe schedulers.py.
Rulare:  python run_level2.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import schedulers
from schedulers import simulate
from tasks import generate_tasks

if not hasattr(schedulers, "LAST_DETAILS"):
    raise SystemExit("Rulează întâi:  python patch_v2.py")

RHOS = [0.3, 0.5, 0.7, 0.8, 0.9, 0.95]   # încărcarea nominală (CPU)
SEEDS = list(range(42, 52))              # 10 seed-uri
N_TASKS = 2000
WARMUP, COOLDOWN = 0.10, 0.10            # fracțiunea de task-uri ignorată la început / sfârșit
CPU, MEM = 4.0, 4096.0
MEAN_WORK = 9.0                          # E[burst] * E[cpu_req] = 8.0 * 1.125

CONFIGS = [  # (etichetă, algoritm, strict_order)
    ("FIFO (backfill)", "FIFO", False),
    ("FIFO (strict)", "FIFO", True),
    ("Priority (backfill)", "Priority", False),
    ("Priority (strict)", "Priority", True),
    ("RoundRobin q=2", "RoundRobin", False),
]
COLORS = {"FIFO": "#4C78A8", "Priority": "#F58518", "RoundRobin": "#54A24B"}


def run_all() -> pd.DataFrame:
    rows = []
    for rho in RHOS:
        # sosiri uniforme pe [0, T] cu n fix = proces Poisson condiționat de n; T aleasă ca să obținem ρ
        horizon = MEAN_WORK * N_TASKS / (CPU * rho)
        for seed in SEEDS:
            tasks = generate_tasks(n_tasks=N_TASKS, seed=seed, max_arrival=horizon)
            rho_real = sum(t.burst_time * t.cpu_req for t in tasks) / (CPU * horizon)
            lo, hi = int(WARMUP * N_TASKS), int((1 - COOLDOWN) * N_TASKS)
            window = tasks[lo:hi]  # task-urile sunt sortate după sosire
            for label, algo, strict in CONFIGS:
                res = simulate(tasks, algorithm=algo, total_cpu=CPU, total_mem=MEM,
                               quantum=2.0, strict_order=strict)
                d = schedulers.LAST_DETAILS
                waits = np.array([d["waiting"][t.task_id] for t in window])
                missed = np.array([d["finish"][t.task_id] > t.deadline + 1e-9 for t in window])
                prios = np.array([t.priority for t in window])
                rows.append({
                    "config": label, "algorithm": algo, "strict_order": strict,
                    "rho_target": rho, "rho_real": round(rho_real, 3), "seed": seed,
                    "n_tasks": N_TASKS,
                    "avg_waiting_time": waits.mean(),
                    "p95_waiting_time": np.percentile(waits, 95),
                    "deadline_miss_rate_pct": 100.0 * missed.mean(),
                    "wait_p1": waits[prios == 1].mean(),
                    "wait_p5": waits[prios == 5].mean(),
                    "avg_cpu_util_pct": res["avg_cpu_util_pct"],
                })
    return pd.DataFrame(rows)


def draw(ax, df, col, title, logy=False):
    for label, algo, strict in CONFIGS:
        sub = df[df["config"] == label].groupby("rho_target")[col].agg(["mean", "std"]).reset_index()
        ax.plot(sub["rho_target"], sub["mean"], marker="o", ms=4, color=COLORS[algo],
                linestyle="--" if strict else "-", label=label)
        lower = (sub["mean"] - sub["std"]).clip(lower=1e-3 if logy else None)
        ax.fill_between(sub["rho_target"], lower, sub["mean"] + sub["std"],
                        color=COLORS[algo], alpha=0.12)
    if logy:
        ax.set_yscale("log")
    ax.set_title(title, fontsize=11)
    ax.set_xlabel("Încărcarea ρ")
    ax.grid(True, linestyle="--", alpha=0.4)


def main() -> None:
    df = run_all()
    df.to_csv("results_level2.csv", index=False)
    print(f"Salvat results_level2.csv ({len(df)} rulări)")

    out = Path("plots_level2")
    out.mkdir(exist_ok=True)

    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    draw(axes[0, 0], df, "avg_waiting_time", "Timp mediu de așteptare (scară log)", logy=True)
    draw(axes[0, 1], df, "p95_waiting_time", "Așteptare percentila 95 (scară log)", logy=True)
    draw(axes[1, 0], df, "deadline_miss_rate_pct", "Deadline-uri ratate (%)")
    draw(axes[1, 1], df, "avg_cpu_util_pct", "Utilizare medie CPU (%)")
    axes[0, 0].legend(fontsize=8)
    fig.suptitle(f"Nivelul 2: regim staționar, {len(SEEDS)} seed-uri, {N_TASKS} task-uri "
                 f"(medie ± abatere standard)", fontsize=13)
    fig.tight_layout()
    fig.savefig(out / "level2_overview.png", dpi=150)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    draw(axes[0], df, "wait_p1", "Așteptare, prioritatea 1 (maximă)", logy=True)
    draw(axes[1], df, "wait_p5", "Așteptare, prioritatea 5 (minimă) - starvation", logy=True)
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out / "level2_priorities.png", dpi=150)
    plt.close(fig)

    pd.set_option("display.width", 200)
    for col in ("avg_waiting_time", "deadline_miss_rate_pct", "wait_p5"):
        print(f"\n{col} (medie peste seed-uri):")
        print(df.pivot_table(index="rho_target", columns="config", values=col).round(2).to_string())


if __name__ == "__main__":
    main()
