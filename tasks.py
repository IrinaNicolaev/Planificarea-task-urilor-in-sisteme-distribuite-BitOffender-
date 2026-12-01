import csv
from dataclasses import asdict, dataclass, fields
import random
from typing import List


@dataclass
class Task:
    task_id: int
    arrival_time: float
    burst_time: float
    priority: int        # 1 prioritate maxima, 5 prioritate min
    deadline: float      # arrival_time + slack
    cpu_req: float      
    mem_req: float       


def generate_tasks(
    n_tasks: int = 50,
    seed: int = 42,
    max_arrival: float = 100.0,
) -> List[Task]:
    rng = random.Random(seed)
    tasks: List[Task] = []

    for i in range(1, n_tasks + 1):
        arrival = round(rng.uniform(0.0, max_arrival), 2)
        burst = round(rng.uniform(1.0, 15.0), 2)
        priority = rng.randint(1, 5)
        slack = rng.uniform(burst * 1.2, burst * 3.0)
        deadline = round(arrival + slack, 2)
        cpu_req = round(rng.uniform(0.25, 2.0), 2)
        mem_req = round(rng.uniform(128.0, 1024.0), 1)

        tasks.append(
            Task(
                task_id=i,
                arrival_time=arrival,
                burst_time=burst,
                priority=priority,
                deadline=deadline,
                cpu_req=cpu_req,
                mem_req=mem_req,
            )
        )

    tasks.sort(key=lambda t: (t.arrival_time, t.task_id))
    return tasks


def save_tasks_csv(tasks: List[Task], filepath: str = "tasks.csv") -> None:
    fieldnames = [f.name for f in fields(Task)]
    with open(filepath, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for task in tasks:
            writer.writerow(asdict(task))


if __name__ == "__main__":
    sample_tasks = generate_tasks(n_tasks=50, seed=42)
    save_tasks_csv(sample_tasks, "tasks.csv")
    print(f"Generat {len(sample_tasks)} task-uri în tasks.csv")
