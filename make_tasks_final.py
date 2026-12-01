from collections import Counter

from tasks import generate_tasks, save_tasks_csv

N, RHO, CPU = 25, 1.0, 4.0
MEAN_WORK = 9.0                       # E[burst] * E[cpu_req] = 8.0 * 1.125
horizon = MEAN_WORK * N / (CPU * RHO)

best = None
for seed in range(42, 120):
    ts = generate_tasks(N, seed, horizon)
    rho = sum(t.burst_time * t.cpu_req for t in ts) / (CPU * horizon)
    cnt = Counter(t.priority for t in ts)
    if min(cnt.get(p, 0) for p in range(1, 6)) < 3:      # vrem >= 6 task-uri pe fiecare prioritate
        continue
    if best is None or abs(rho - RHO) < abs(best[1] - RHO):
        best = (seed, rho, ts, cnt)

seed, rho, ts, cnt = best
save_tasks_csv(ts, "tasks_final.csv")
print(f"seed={seed}  rho_real={rho:.3f}  horizon={horizon:.1f}  ultima sosire={ts[-1].arrival_time}")
print("task-uri pe prioritate:", dict(sorted(cnt.items())))
