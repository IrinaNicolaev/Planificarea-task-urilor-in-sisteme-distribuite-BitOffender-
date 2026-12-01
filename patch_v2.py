from pathlib import Path

p = Path("schedulers.py")
s = p.read_text(encoding="utf-8")
if "LAST_DETAILS" in s:
    raise SystemExit("Patch-ul e deja aplicat.")

edits = [
    ("from tasks import Task\n",
     "from tasks import Task\n\n"
     "# detalii per task ale ultimei simulări (folosite pentru analiza în regim staționar)\n"
     "LAST_DETAILS: dict = {}\n"),
    ("    priority_waits: Dict[str, float] = {}\n",
     "    LAST_DETAILS.clear()\n"
     "    LAST_DETAILS.update(finish=finish_times, waiting=waiting_by_id, turnaround=turnaround_by_id)\n\n"
     "    priority_waits: Dict[str, float] = {}\n"),
]
for old, new in edits:
    assert s.count(old) == 1, f"Nu găsesc exact o dată în schedulers.py:\n{old}"
    s = s.replace(old, new)
p.write_text(s, encoding="utf-8")
print("Patch aplicat în schedulers.py")
