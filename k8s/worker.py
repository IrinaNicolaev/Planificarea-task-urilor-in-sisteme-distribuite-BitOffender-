"""Worker minimal: ține resursele cerute (requests) timp de DURATION secunde.

Scheduler-ul Kubernetes decide doar pe baza `requests`, deci nu avem nevoie
să consumăm real CPU/memorie. Timestamp-urile (start/end) sunt scrise cu
precizie sub-secundă, pentru că API-ul Kubernetes le păstrează doar la secundă.
"""

import json
import os
import time

task_id = int(os.getenv("TASK_ID", "0"))
duration = float(os.getenv("DURATION", "1.0"))

print(json.dumps({"event": "start", "task_id": task_id, "t": time.time()}), flush=True)
time.sleep(duration)
print(json.dumps({"event": "end", "task_id": task_id, "t": time.time()}), flush=True)
