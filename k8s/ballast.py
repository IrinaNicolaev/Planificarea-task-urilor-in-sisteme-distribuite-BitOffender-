"""Rezervă (printr-un 'ballast pod') tot ce depășește CPU/MEM-ul țintă din nod,
ca schedulerul default să vadă aceeași capacitate ca simulatorul și ca Kueue (4 CPU / 4096 MiB).

    python k8s/ballast.py            # creează ballast-ul
    python k8s/ballast.py --remove   # îl șterge
"""

import argparse
import json
import sys
import time

from run_experiment import free_capacity, kubectl


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cpu", type=float, default=4.0)
    ap.add_argument("--mem", type=float, default=4096.0)
    ap.add_argument("--remove", action="store_true")
    args = ap.parse_args()

    kubectl("delete", "pod", "ballast", "--ignore-not-found", "--wait=true", check=False)
    if args.remove:
        print("Ballast șters.")
        return

    cpu_free, mem_free = free_capacity()
    print(f"Liber fără ballast: {cpu_free:.2f} CPU, {mem_free:.0f} MiB")
    b_cpu_m = int((cpu_free - args.cpu) * 1000)
    b_mem = int(mem_free - args.mem)
    if b_cpu_m <= 0 or b_mem <= 0:
        sys.exit("Nodul nu are mai mult decât capacitatea țintă; nu e nevoie de ballast.")

    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {"name": "ballast", "labels": {"app": "ballast"}},
        "spec": {
            "containers": [{
                "name": "ballast",
                "image": "task-worker:v2",
                "imagePullPolicy": "Never",
                "env": [{"name": "TASK_ID", "value": "0"}, {"name": "DURATION", "value": "1000000000"}],
                "resources": {"requests": {"cpu": f"{b_cpu_m}m", "memory": f"{b_mem}Mi"}},
            }],
        },
    }
    kubectl("create", "-f", "-", input_text=json.dumps(pod))
    for _ in range(60):
        phase = json.loads(kubectl("get", "pod", "ballast", "-o", "json"))["status"].get("phase")
        if phase == "Running":
            break
        time.sleep(2)
    else:
        sys.exit("Ballast-ul nu a pornit (vezi: kubectl describe pod ballast).")

    cpu_now, mem_now = free_capacity()
    print(f"Liber cu ballast:   {cpu_now:.2f} CPU, {mem_now:.0f} MiB  (ținta: {args.cpu} / {args.mem:.0f})")


if __name__ == "__main__":
    main()
