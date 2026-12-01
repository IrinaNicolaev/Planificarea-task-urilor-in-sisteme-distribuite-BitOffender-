

from collections import deque
import csv
from dataclasses import dataclass
from typing import Dict, List, Optional

from tasks import Task

# detalii per task ale ultimei simulări (folosite pentru analiza în regim staționar)
LAST_DETAILS: dict = {}


@dataclass
class RunningTask:
    task: Task
    remaining_burst: float
    end_slice_time: float


def load_tasks_csv(filepath: str = "tasks.csv") -> List[Task]:
    tasks: List[Task] = []
    with open(filepath, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            tasks.append(
                Task(
                    task_id=int(row["task_id"]),
                    arrival_time=float(row["arrival_time"]),
                    burst_time=float(row["burst_time"]),
                    priority=int(row["priority"]),
                    deadline=float(row["deadline"]),
                    cpu_req=float(row["cpu_req"]),
                    mem_req=float(row["mem_req"]),
                )
            )
    tasks.sort(key=lambda t: (t.arrival_time, t.task_id))
    return tasks


def simulate(
    tasks: List[Task],
    algorithm: str,
    total_cpu: float = 4.0,
    total_mem: float = 4096.0,
    quantum: float = 2.0,
    strict_order: bool = False,
) -> Dict[str, float | str | bool]:
    if algorithm not in {"FIFO", "Priority", "RoundRobin"}:
        raise ValueError(f"Algoritm necunoscut: {algorithm}")
    if total_cpu <= 0 or total_mem <= 0:
        raise ValueError("total_cpu si total_mem trebuie sa fie strict pozitive.")
    if algorithm == "RoundRobin" and quantum <= 0:
        raise ValueError("quantum trebuie sa fie strict pozitiv pentru RoundRobin.")

    for t in tasks:
        if t.cpu_req > total_cpu + 1e-9 or t.mem_req > total_mem + 1e-9:
            raise ValueError(
                f"Task-ul {t.task_id} cere ({t.cpu_req} CPU, {t.mem_req} MB), "
                f"peste capacitatea clusterului ({total_cpu} CPU, {total_mem} MB)."
            )

    if not tasks:
        return {
            "algorithm": algorithm,
            "strict_order": strict_order,
            "quantum": quantum if algorithm == "RoundRobin" else 0.0,
            "n_tasks": 0,
            "total_cpu": total_cpu,
            "total_mem": total_mem,
            "makespan": 0.0,
            "avg_waiting_time": 0.0,
            "avg_turnaround_time": 0.0,
            "deadline_miss_rate_pct": 0.0,
            "throughput": 0.0,
            "avg_cpu_util_pct": 0.0,
            "avg_mem_util_pct": 0.0,
            "wait_p1": 0.0,
            "wait_p2": 0.0,
            "wait_p3": 0.0,
            "wait_p4": 0.0,
            "wait_p5": 0.0,
        }

    remaining: Dict[int, float] = {t.task_id: t.burst_time for t in tasks}
    finish_times: Dict[int, float] = {}

    unarrived = deque(tasks)
    ready: List[Task] = []
    running: List[RunningTask] = []

    used_cpu = 0.0
    used_mem = 0.0

    cpu_time_area = 0.0
    mem_time_area = 0.0
    start_time = tasks[0].arrival_time
    current_time = start_time

    while unarrived or ready or running:
        while unarrived and unarrived[0].arrival_time <= current_time + 1e-9:
            ready.append(unarrived.popleft())

        if algorithm == "Priority":
            ready.sort(key=lambda t: (t.priority, t.arrival_time, t.task_id))

        scheduled_indices: List[int] = []
        for idx, t in enumerate(ready):
            if (
                used_cpu + t.cpu_req <= total_cpu + 1e-9
                and used_mem + t.mem_req <= total_mem + 1e-9
            ):
                rem = remaining[t.task_id]
                slice_dur = min(rem, quantum) if algorithm == "RoundRobin" else rem
                running.append(
                    RunningTask(
                        task=t,
                        remaining_burst=rem,
                        end_slice_time=current_time + slice_dur,
                    )
                )
                used_cpu += t.cpu_req
                used_mem += t.mem_req
                scheduled_indices.append(idx)
            elif strict_order:
                break

        for idx in reversed(scheduled_indices):
            ready.pop(idx)

        next_arrival: Optional[float] = (
            unarrived[0].arrival_time if unarrived else None
        )
        next_completion: Optional[float] = (
            min(r.end_slice_time for r in running) if running else None
        )

        if next_arrival is None and next_completion is None:
            break
        elif next_arrival is None:
            next_time = next_completion
        elif next_completion is None:
            next_time = next_arrival
        else:
            next_time = min(next_arrival, next_completion)

        dt = max(0.0, next_time - current_time)
        cpu_time_area += used_cpu * dt
        mem_time_area += used_mem * dt
        current_time = next_time

        still_running: List[RunningTask] = []
        for r in running:
            if r.end_slice_time <= current_time + 1e-9:
                used_cpu -= r.task.cpu_req
                used_mem -= r.task.mem_req

                if algorithm == "RoundRobin":
                    executed = min(r.remaining_burst, quantum)
                    new_rem = round(r.remaining_burst - executed, 6)
                else:
                    new_rem = 0.0

                remaining[r.task.task_id] = new_rem
                if new_rem <= 1e-9:
                    finish_times[r.task.task_id] = current_time
                else:
                    ready.append(r.task)
            else:
                still_running.append(r)

        running = still_running

    n = len(tasks)
    makespan = max(1e-9, current_time - start_time)

    turnaround_by_id: Dict[int, float] = {
        t.task_id: finish_times[t.task_id] - t.arrival_time for t in tasks
    }
    waiting_by_id: Dict[int, float] = {
        t.task_id: turnaround_by_id[t.task_id] - t.burst_time for t in tasks
    }
    missed_deadlines = sum(
        1 for t in tasks if finish_times[t.task_id] > t.deadline + 1e-9
    )

    LAST_DETAILS.clear()
    LAST_DETAILS.update(finish=finish_times, waiting=waiting_by_id, turnaround=turnaround_by_id)

    priority_waits: Dict[str, float] = {}
    for p in range(1, 6):
        p_waits = [waiting_by_id[t.task_id] for t in tasks if t.priority == p]
        priority_waits[f"wait_p{p}"] = round(sum(p_waits) / len(p_waits), 2) if p_waits else 0.0

    return {
        "algorithm": algorithm,
        "strict_order": strict_order,
        "quantum": quantum if algorithm == "RoundRobin" else 0.0,
        "n_tasks": n,
        "total_cpu": total_cpu,
        "total_mem": total_mem,
        "makespan": round(makespan, 2),
        "avg_waiting_time": round(sum(waiting_by_id.values()) / n, 2),
        "avg_turnaround_time": round(sum(turnaround_by_id.values()) / n, 2),
        "deadline_miss_rate_pct": round((missed_deadlines / n) * 100.0, 2),
        "throughput": round(n / makespan, 4),
        "avg_cpu_util_pct": round((cpu_time_area / (total_cpu * makespan)) * 100.0, 2),
        "avg_mem_util_pct": round((mem_time_area / (total_mem * makespan)) * 100.0, 2),
        **priority_waits,
    }


def save_results_csv(
    results: List[Dict[str, float | str | bool]], filepath: str = "results.csv"
) -> None:
    if not results:
        return
    fieldnames = list(results[0].keys())
    with open(filepath, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    task_list = load_tasks_csv("tasks.csv")
    configs = [
        ("FIFO", False, 2.0),
        ("FIFO", True, 2.0),
        ("Priority", False, 2.0),
        ("Priority", True, 2.0),
        ("RoundRobin", False, 2.0),
    ]

    all_results = [
        simulate(
            task_list,
            algorithm=algo,
            total_cpu=4.0,
            total_mem=4096.0,
            quantum=q,
            strict_order=strict,
        )
        for algo, strict, q in configs
    ]

    save_results_csv(all_results, "results.csv")
    for res in all_results:
        print(res)
