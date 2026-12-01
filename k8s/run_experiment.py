"""Rulează task-urile din tasks.csv ca Job-uri Kubernetes, la momentele lor de sosire,
și măsoară așteptarea / turnaround-ul din timestamp-uri reale.
Suportă opțional cozile Kueue (BestEffortFIFO / StrictFIFO + WorkloadPriorityClass)
și rulări repetate (--repeat).

Exemple (din ~/task-scheduling-sim, cu clusterul pornit):
    python k8s/run_experiment.py --policy fifo --n 20 --repeat 2 --kueue --queue lq-best-effort --out results_kueue.csv
    python k8s/run_experiment.py --policy fifo --n 20 --repeat 2 --kueue --queue lq-strict --out results_kueue.csv
    python k8s/run_experiment.py --policy priority --n 20 --repeat 2 --kueue --queue lq-best-effort --out results_kueue.csv
    python k8s/run_experiment.py --policy priority --n 20 --repeat 2 --kueue --queue lq-strict --out results_kueue.csv
"""

import argparse
import csv
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from schedulers import load_tasks_csv, simulate  # noqa: E402

LABEL = "app=task-sim"
IMAGE = "task-worker:v2"

SUMMARY_FIELDS = [
    "run_idx", "backend", "queue", "algorithm", "strict_order", "quantum", "n_tasks",
    "total_cpu", "total_mem", "makespan", "avg_waiting_time", "avg_turnaround_time",
    "deadline_miss_rate_pct", "throughput", "avg_cpu_util_pct", "avg_mem_util_pct",
    "wait_p1", "wait_p2", "wait_p3", "wait_p4", "wait_p5",
]


def kubectl(*args: str, input_text: str | None = None, check: bool = True) -> str:
    res = subprocess.run(["kubectl", *args], input=input_text, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args)} a eșuat:\n{res.stderr}")
    return res.stdout


def parse_cpu(q) -> float:
    q = str(q)
    return float(q[:-1]) / 1000.0 if q.endswith("m") else float(q)


_MEM_FACTORS = {  # -> MiB
    "Ki": 1 / 1024, "Mi": 1.0, "Gi": 1024.0, "Ti": 1024.0 * 1024,
    "k": 1000 / 1024 / 1024, "M": 1e6 / 1024 / 1024, "G": 1e9 / 1024 / 1024,
}


def parse_mem_mi(q) -> float:
    q = str(q)
    for suffix, factor in _MEM_FACTORS.items():
        if q.endswith(suffix):
            return float(q[: -len(suffix)]) * factor
    return float(q) / 1024 / 1024  # octeți


def free_capacity():
    """Capacitatea alocabilă a nodurilor minus requests-urile pod-urilor existente (kube-system etc.)."""
    nodes = json.loads(kubectl("get", "nodes", "-o", "json"))["items"]
    cpu = sum(parse_cpu(n["status"]["allocatable"]["cpu"]) for n in nodes)
    mem = sum(parse_mem_mi(n["status"]["allocatable"]["memory"]) for n in nodes)
    pods = json.loads(kubectl("get", "pods", "-A", "-o", "json"))["items"]
    for p in pods:
        if p["status"].get("phase") in ("Succeeded", "Failed"):
            continue
        if p["metadata"].get("labels", {}).get("app") == "task-sim":
            continue
        for c in p["spec"]["containers"]:
            req = c.get("resources", {}).get("requests", {})
            cpu -= parse_cpu(req.get("cpu", 0))
            mem -= parse_mem_mi(req.get("memory", 0))
    return cpu, mem


def priority_class_manifest() -> str:
    docs = []
    for p in range(1, 6):
        docs.append(
            f"""apiVersion: scheduling.k8s.io/v1
kind: PriorityClass
metadata:
  name: sim-prio-{p}
value: {(6 - p) * 1000}
preemptionPolicy: Never
globalDefault: false
description: "Prioritate simulator {p} (1 = maxima)"
"""
        )
    return "---\n".join(docs)


def job_manifest(t, policy: str, scale: float, use_kueue: bool, queue_name: str | None) -> dict:
    pod_spec = {
        "restartPolicy": "Never",
        "containers": [{
            "name": "worker",
            "image": IMAGE,
            "imagePullPolicy": "Never",
            "env": [
                {"name": "TASK_ID", "value": str(t.task_id)},
                {"name": "DURATION", "value": str(round(t.burst_time * scale, 3))},
            ],
            "resources": {"requests": {
                "cpu": f"{max(10, int(round(t.cpu_req * 1000)))}m",
                "memory": f"{max(16, int(round(t.mem_req)))}Mi",
            }},
        }],
    }
    job_labels = {"app": "task-sim"}
    if use_kueue:
        if not queue_name:
            raise ValueError("Trebuie specificat --queue când folosești --kueue.")
        job_labels["kueue.x-k8s.io/queue-name"] = queue_name
        if policy == "priority":
            job_labels["kueue.x-k8s.io/priority-class"] = f"kueue-prio-{t.priority}"
    elif policy == "priority":
        pod_spec["priorityClassName"] = f"sim-prio-{t.priority}"

    return {
        "apiVersion": "batch/v1",
        "kind": "Job",
        "metadata": {"name": f"sim-task-{t.task_id:03d}", "labels": job_labels},
        "spec": {
            "backoffLimit": 0,
            "template": {
                "metadata": {"labels": {
                    "app": "task-sim", "task-id": str(t.task_id), "priority": str(t.priority)}},
                "spec": pod_spec,
            },
        },
    }


def wait_for_completion(n: int, timeout: float) -> None:
    end = time.time() + timeout
    while time.time() < end:
        jobs = json.loads(kubectl("get", "jobs", "-l", LABEL, "-o", "json"))["items"]
        done = sum(1 for j in jobs if j["status"].get("succeeded", 0) >= 1)
        failed = sum(1 for j in jobs if j["status"].get("failed", 0) >= 1)
        if failed:
            raise RuntimeError(f"{failed} Job-uri au eșuat (vezi: kubectl get pods -l {LABEL})")
        if done >= n:
            return
        time.sleep(2)
    raise TimeoutError("Job-urile nu s-au terminat la timp (mărește --timeout).")


def collect_times() -> Dict[int, Dict[str, float]]:
    out = kubectl("logs", "-l", LABEL, "--tail=-1", "--max-log-requests=200")
    times: Dict[int, Dict[str, float]] = {}
    for line in out.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        times.setdefault(int(rec["task_id"]), {})[rec["event"]] = float(rec["t"])
    return times


def build_rows(tasks, created, times, t0, scale) -> List[dict]:
    """Toate timpurile sunt convertite în unități de simulare (secunde reale / scale)."""
    rows = []
    for t in tasks:
        tm = times.get(t.task_id, {})
        if "start" not in tm or "end" not in tm:
            raise RuntimeError(f"Lipsesc timestamp-uri pentru task {t.task_id}")
        arrival = (created[t.task_id] - t0) / scale
        start = (tm["start"] - t0) / scale
        finish = (tm["end"] - t0) / scale
        turnaround = finish - arrival
        rows.append({
            "task_id": t.task_id, "priority": t.priority,
            "arrival": round(arrival, 3), "burst": t.burst_time,
            "start": round(start, 3), "finish": round(finish, 3),
            "response": round(start - arrival, 3),
            "waiting": round(max(0.0, turnaround - t.burst_time), 3),
            "turnaround": round(turnaround, 3),
            "missed": finish > t.deadline,
        })
    return rows


def summarize(rows, tasks, label, cpu_total, mem_total, run_idx: int, backend: str, queue: str) -> dict:
    by_id = {t.task_id: t for t in tasks}
    n = len(rows)
    makespan = max(1e-9, max(r["finish"] for r in rows) - min(r["arrival"] for r in rows))
    cpu_area = sum(by_id[r["task_id"]].cpu_req * (r["finish"] - r["start"]) for r in rows)
    mem_area = sum(by_id[r["task_id"]].mem_req * (r["finish"] - r["start"]) for r in rows)
    out = {
        "run_idx": run_idx, "backend": backend, "queue": queue,
        "algorithm": label, "strict_order": "", "quantum": 0.0, "n_tasks": n,
        "total_cpu": round(cpu_total, 2), "total_mem": round(mem_total, 1),
        "makespan": round(makespan, 2),
        "avg_waiting_time": round(sum(r["waiting"] for r in rows) / n, 2),
        "avg_turnaround_time": round(sum(r["turnaround"] for r in rows) / n, 2),
        "deadline_miss_rate_pct": round(100.0 * sum(r["missed"] for r in rows) / n, 2),
        "throughput": round(n / makespan, 4),
        "avg_cpu_util_pct": round(100.0 * cpu_area / (cpu_total * makespan), 2),
        "avg_mem_util_pct": round(100.0 * mem_area / (mem_total * makespan), 2),
    }
    for p in range(1, 6):
        w = [r["waiting"] for r in rows if r["priority"] == p]
        out[f"wait_p{p}"] = round(sum(w) / len(w), 2) if w else 0.0
    return out


def append_summary(path: Path, row: dict) -> None:
    new_file = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_FIELDS, extrasaction="ignore", restval="")
        if new_file:
            w.writeheader()
        w.writerow(row)


def run_once(args, tasks, run_idx: int, cpu_cap: float, mem_cap: float):
    base_label = {"fifo": "FIFO", "priority": "Priority"}[args.policy]
    if args.kueue:
        q_short = "BestEffortFIFO" if "best-effort" in args.queue else ("StrictFIFO" if "strict" in args.queue else args.queue)
        algo_label = f"Kueue-{base_label}-{q_short}"
        backend = "kueue"
        queue_val = args.queue
    else:
        algo_label = f"K8s-{base_label}"
        backend = "k8s-scheduler"
        queue_val = ""

    kubectl("delete", "jobs", "-l", LABEL, "--wait=true", check=False)
    if not args.kueue:
        kubectl("apply", "-f", "-", input_text=priority_class_manifest())

    print(f"\n[Rularea {run_idx}] {algo_label} | capacitate: {cpu_cap:.2f} CPU, {mem_cap:.0f} MiB")

    t0 = time.time() + 3.0
    created: Dict[int, float] = {}
    for t in tasks:
        delay = t0 + t.arrival_time * args.scale - time.time()
        if delay > 0:
            time.sleep(delay)
        before = time.time()
        manifest = job_manifest(t, args.policy, args.scale, args.kueue, args.queue)
        kubectl("create", "-f", "-", input_text=json.dumps(manifest))
        created[t.task_id] = (before + time.time()) / 2
    print(f"Toate cele {len(tasks)} Job-uri au fost create; aștept finalizarea...")

    wait_for_completion(len(tasks), args.timeout)
    rows = build_rows(tasks, created, collect_times(), t0, args.scale)

    safe_tag = f"{backend}_{args.policy}_{args.queue or 'default'}_r{run_idx}"
    per_task = ROOT / f"k8s_tasks_{safe_tag}.csv"
    with open(per_task, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    out_path = ROOT / args.out
    k8s_row = summarize(rows, tasks, algo_label, cpu_cap, mem_cap, run_idx, backend, queue_val)
    append_summary(out_path, k8s_row)
    results = [k8s_row]

    if args.simulate:
        strict_flag = "strict" in (args.queue or "")
        sim_row = simulate(
            tasks, base_label,
            total_cpu=round(cpu_cap, 2), total_mem=round(mem_cap, 1),
            strict_order=strict_flag,
        )
        sim_row = {
            **sim_row,
            "run_idx": run_idx,
            "backend": "simulator",
            "queue": queue_val,
            "algorithm": f"Sim-{base_label}-{'Strict' if strict_flag else 'Backfill'}",
        }
        append_summary(out_path, sim_row)
        results.append(sim_row)

    cols = ["algorithm", "makespan", "avg_waiting_time", "avg_turnaround_time",
            "deadline_miss_rate_pct", "wait_p1", "wait_p5"]
    print("\n" + " | ".join(f"{c:>24}" for c in cols))
    for r in results:
        print(" | ".join(f"{str(r.get(c, '')):>24}" for c in cols))
    print(f"Salvat: {out_path.name}, {per_task.name}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", choices=["fifo", "priority"], required=True)
    ap.add_argument("--tasks", default="tasks.csv")
    ap.add_argument("--n", type=int, default=None, help="folosește doar primele N task-uri")
    ap.add_argument("--scale", type=float, default=1.0, help="secunde reale per unitate de simulare")
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--repeat", type=int, default=1, help="de câte ori se repetă experimentul")
    ap.add_argument("--kueue", action="store_true", help="trimite Job-urile prin cozile Kueue")
    ap.add_argument("--queue", default=None, help="numele LocalQueue Kueue (ex. lq-best-effort, lq-strict)")
    ap.add_argument("--simulate", action="store_true", help="rulează și simulatorul cu aceeași capacitate")
    ap.add_argument("--out", default="results_compare.csv")
    args = ap.parse_args()

    tasks = load_tasks_csv(args.tasks)
    if args.n:
        tasks = tasks[: args.n]

    if args.kueue:
        cpu_cap, mem_cap = 4.0, 4096.0
    else:
        cpu_cap, mem_cap = free_capacity()

    for r in range(1, args.repeat + 1):
        run_once(args, tasks, r, cpu_cap, mem_cap)


if __name__ == "__main__":
    main()
