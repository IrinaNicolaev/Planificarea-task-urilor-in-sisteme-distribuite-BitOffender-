"""Măsoară overhead-ul de pornire (creare Job -> start container) pe un cluster gol.

    python k8s/calibrate_overhead.py                                  # scheduler default
    python k8s/calibrate_overhead.py --kueue --queue lq-best-effort   # prin Kueue

Scrie mediana în overhead.json (chei: "default" / "kueue"), folosită de analyze_final.py.
"""

import argparse
import json
import statistics
import time
from types import SimpleNamespace

from run_experiment import LABEL, ROOT, collect_times, job_manifest, kubectl, wait_for_completion


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kueue", action="store_true")
    ap.add_argument("--queue", default=None)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--burst", type=float, default=1.0)
    args = ap.parse_args()
    key = "kueue" if args.kueue else "default"

    kubectl("delete", "jobs", "-l", LABEL, "--wait=true", check=False)
    created = {}
    for i in range(1, args.n + 1):
        t = SimpleNamespace(task_id=900 + i, burst_time=args.burst, cpu_req=0.25, mem_req=128.0, priority=3)
        before = time.time()
        kubectl("create", "-f", "-", input_text=json.dumps(job_manifest(t, "fifo", 1.0, args.kueue, args.queue)))
        created[t.task_id] = (before + time.time()) / 2
        wait_for_completion(i, 120)
        time.sleep(1.0)

    times = collect_times()
    lat = [times[tid]["start"] - c for tid, c in created.items()]
    med = statistics.median(lat)
    print(f"[{key}] latență creare->start (s): " + ", ".join(f"{x:.2f}" for x in lat))
    print(f"[{key}] mediana = {med:.2f} s | media = {statistics.mean(lat):.2f} s")

    path = ROOT / "overhead.json"
    data = json.loads(path.read_text()) if path.exists() else {}
    data[key] = {"median": round(med, 3), "mean": round(statistics.mean(lat), 3), "values": [round(x, 3) for x in lat]}
    path.write_text(json.dumps(data, indent=2))
    kubectl("delete", "jobs", "-l", LABEL, "--wait=true", check=False)
    print(f"Salvat în {path.name}")


if __name__ == "__main__":
    main()
