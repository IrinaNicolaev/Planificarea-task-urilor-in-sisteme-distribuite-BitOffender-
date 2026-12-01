import csv
from pathlib import Path

N_TASKS = 10


def main() -> None:
    with open("tasks.csv", newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))[:N_TASKS]

    manifests = []
    for r in rows:
        tid = int(r["task_id"])
        cpu_m = max(50, int(round(float(r["cpu_req"]) * 1000)))
        mem_mi = max(32, int(round(float(r["mem_req"]))))
        yaml_block = f"""apiVersion: batch/v1
kind: Job
metadata:
  name: sim-task-{tid:02d}
  labels:
    app: task-sim
    task-id: "{tid}"
    priority: "{r['priority']}"
spec:
  backoffLimit: 0
  template:
    metadata:
      labels:
        app: task-sim
        task-id: "{tid}"
        priority: "{r['priority']}"
    spec:
      restartPolicy: Never
      containers:
        - name: worker
          image: task-worker:latest
          imagePullPolicy: Never
          env:
            - name: TASK_ID
              value: "{tid}"
            - name: BURST_TIME
              value: "{r['burst_time']}"
            - name: CPU_REQ
              value: "{r['cpu_req']}"
            - name: MEM_MB
              value: "{mem_mi}"
            - name: PRIORITY
              value: "{r['priority']}"
          resources:
            requests:
              cpu: "{cpu_m}m"
              memory: "{mem_mi}Mi"
            limits:
              cpu: "{cpu_m}m"
              memory: "{mem_mi}Mi"
"""
        manifests.append(yaml_block)

    Path("k8s/jobs.yaml").write_text("---\n".join(manifests), encoding="utf-8")
    print(f"Generat k8s/jobs.yaml cu {len(manifests)} Job-uri.")


if __name__ == "__main__":
    main()
