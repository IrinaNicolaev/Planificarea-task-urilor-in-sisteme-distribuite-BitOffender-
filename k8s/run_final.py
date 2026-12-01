"""Rulează toate brațele experimentului final, cu repetări, în ordine amestecată (anti-drift).
Fiecare rulare scrie în final_runs/<braț>_r<rep>.csv; rulările deja existente sunt sărite (reluabil).

    python k8s/run_final.py --repeats 5
    python k8s/run_final.py --repeats 1 --arms k8s_fifo      # test rapid
"""

import argparse
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

ARMS = {
    "k8s_fifo": ["--policy", "fifo"],
    "k8s_priority": ["--policy", "priority"],
    "kueue_fifo_best": ["--policy", "fifo", "--kueue", "--queue", "lq-best-effort"],
    "kueue_fifo_strict": ["--policy", "fifo", "--kueue", "--queue", "lq-strict"],
    "kueue_priority_best": ["--policy", "priority", "--kueue", "--queue", "lq-best-effort"],
    "kueue_priority_strict": ["--policy", "priority", "--kueue", "--queue", "lq-strict"],
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--tasks", default="tasks_final.csv")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--arms", nargs="+", default=list(ARMS), choices=list(ARMS))
    args = ap.parse_args()

    (ROOT / "final_runs").mkdir(exist_ok=True)
    rng = random.Random(7)
    for rep in range(1, args.repeats + 1):
        order = list(args.arms)
        rng.shuffle(order)
        for arm in order:
            rel_out = f"final_runs/{arm}_r{rep}.csv"
            if (ROOT / rel_out).exists():
                print(f"[sar] {rel_out} există deja")
                continue
            cmd = [
                sys.executable, str(ROOT / "k8s" / "run_experiment.py"), *ARMS[arm],
                "--tasks", args.tasks, "--scale", str(args.scale),
                "--timeout", str(args.timeout), "--repeat", "1", "--out", rel_out,
            ]
            print(f"\n===== rep {rep}/{args.repeats} | {arm} | {time.strftime('%H:%M:%S')} =====", flush=True)
            res = subprocess.run(cmd, cwd=ROOT)
            if res.returncode != 0:
                print(f"!!! {arm} rep {rep} a eșuat (cod {res.returncode}); continui", flush=True)
            time.sleep(5)
    print("\nGata.")


if __name__ == "__main__":
    main()
