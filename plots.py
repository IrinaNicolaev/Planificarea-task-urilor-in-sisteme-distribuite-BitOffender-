

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

OUT_DIR = Path("plots")
OUT_DIR.mkdir(exist_ok=True)

COLORS = {"FIFO": "#7FA8F8", "Priority": "#B695F8", "RoundRobin": "#F598C5"}
DEFAULT_COLOR = "#E879F9"


def make_label(row: pd.Series) -> str:
    name = f"RR (q={row['quantum']:g})" if row["algorithm"] == "RoundRobin" else row["algorithm"]
    mode = "strict" if row["strict_order"] else "backfill"
    return f"{name}\n{mode}"


def draw_bars(ax, df: pd.DataFrame, column: str, title: str, fmt: str = "%.1f") -> None:
    bars = ax.bar(
        df["label"],
        df[column],
        color=[COLORS.get(a, DEFAULT_COLOR) for a in df["algorithm"]],
        edgecolor="white",
    )
    for bar, strict in zip(bars, df["strict_order"]):
        if strict:
            bar.set_hatch("//")
    ax.margins(y=0.12)
    ax.bar_label(bars, fmt=fmt, fontsize=8, padding=2)
    ax.set_title(title, fontsize=11)
    ax.tick_params(axis="x", labelsize=8)
    ax.spines[["top", "right"]].set_visible(False)


def plot_metrics(df: pd.DataFrame) -> None:
    metrics = [
        ("avg_waiting_time", "Timp mediu de asteptare", "%.1f"),
        ("avg_turnaround_time", "Timp mediu total (turnaround)", "%.1f"),
        ("deadline_miss_rate_pct", "Deadline-uri ratate (%)", "%.1f"),
        ("avg_cpu_util_pct", "Utilizare medie CPU (%)", "%.1f"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(12, 8))
    for ax, (col, title, fmt) in zip(axes.flat, metrics):
        draw_bars(ax, df, col, title, fmt=fmt)
    fig.suptitle("Comparatie politici de planificare (hasura = strict)", fontsize=13)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "metrics_comparison.png", dpi=150)
    plt.close(fig)


def plot_wait_by_priority(df: pd.DataFrame) -> None:
    wait_cols = [f"wait_p{p}" for p in range(1, 6)]
    x = np.arange(len(wait_cols))
    width = 0.8 / len(df)

    fig, ax = plt.subplots(figsize=(11, 5.5))
    for i, (_, row) in enumerate(df.iterrows()):
        ax.bar(
            x - 0.4 + width * (i + 0.5),
            [row[c] for c in wait_cols],
            width,
            label=row["label"].replace("\n", " "),
            color=COLORS.get(row["algorithm"], DEFAULT_COLOR),
            edgecolor="white",
            hatch="//" if row["strict_order"] else None,
        )
    ax.margins(y=0.12)
    ax.set_xticks(x)
    ax.set_xticklabels([f"Prioritate {p}" for p in range(1, 6)])
    ax.set_ylabel("Timp mediu de asteptare")
    ax.set_title("Asteptarea pe nivel de prioritate (1 = maxima, 5 = minima)")
    ax.legend(fontsize=8, ncol=2, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "wait_by_priority.png", dpi=150)
    plt.close(fig)


def plot_resources_and_throughput(df: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))

    x = np.arange(len(df))
    w = 0.36
    b_cpu = axes[0].bar(x - w / 2, df["avg_cpu_util_pct"], width=w, label="CPU (%)", color="#7FA8F8")
    b_mem = axes[0].bar(x + w / 2, df["avg_mem_util_pct"], width=w, label="Memorie (%)", color="#F598C5")
    axes[0].margins(y=0.12)
    axes[0].bar_label(b_cpu, fmt="%.1f", fontsize=7.5, padding=2)
    axes[0].bar_label(b_mem, fmt="%.1f", fontsize=7.5, padding=2)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(df["label"], fontsize=8)
    axes[0].set_ylabel("Utilizare medie (%)")
    axes[0].set_title("CPU vs. Memorie")
    axes[0].legend(frameon=False, fontsize=8)
    axes[0].spines[["top", "right"]].set_visible(False)

    draw_bars(axes[1], df, "throughput", "Throughput (task-uri / unitate de timp)", fmt="%.3f")

    fig.suptitle("Utilizarea resurselor si debitul sistemului", fontsize=13)
    fig.tight_layout()
    fig.savefig(OUT_DIR / "resources_and_throughput.png", dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    results = pd.read_csv("results.csv")
    results["label"] = results.apply(make_label, axis=1)
    plot_metrics(results)
    plot_wait_by_priority(results)
    plot_resources_and_throughput(results)
    print(
        "Salvat in plots/: metrics_comparison.png, wait_by_priority.png, "
        "resources_and_throughput.png"
    )
