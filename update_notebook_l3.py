import shutil
from pathlib import Path
import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell

nb_path = Path("analiza_proiect.ipynb")
if not nb_path.exists():
    raise SystemExit("Nu am găsit analiza_proiect.ipynb în folderul curent.")

backup_path = Path("analiza_proiect.ipynb.bak")
shutil.copy2(nb_path, backup_path)
print(f"Backup creat: {backup_path}")

nb = nbformat.read(nb_path, as_version=4)

l3_start = None
concl_start = None

for idx, cell in enumerate(nb.cells):
    src = (cell.source or "").lower()
    if l3_start is None and ("nivelul 3" in src or "## nivelul 3" in src or "# nivelul 3" in src):
        l3_start = idx
    elif l3_start is not None and concl_start is None and ("concluzii" in src or "## concluzii" in src):
        concl_start = idx

if l3_start is None:
    raise SystemExit("Nu am găsit secțiunea 'Nivelul 3' în notebook. Verifică titlul celulei.")

kept_before = nb.cells[:l3_start]
old_l3_cells = nb.cells[l3_start:concl_start] if concl_start is not None else nb.cells[l3_start:]
kept_after = nb.cells[concl_start:] if concl_start is not None else []

md_intro = new_markdown_cell("""## Nivelul 3: Simulator vs. Kubernetes vs. Kueue

În această etapă evaluăm diferențele dintre:
1. **Simulatorul Python** — referința teoretică, fără latențe reale de infrastructură;
2. **Kubernetes fără Kueue (`K8s default`)** — execuție reală pe cluster, aliniată la aceeași cotă de **4 CPU / 4096 MiB** printr-un *ballast pod* (`k8s/ballast.py`);
3. **Kubernetes + Kueue** — controlul admiterii workload-urilor prin `LocalQueue` și `ClusterQueue` (`4 CPU / 4096 MiB`), comparând strategiile **`BestEffortFIFO`** și **`StrictFIFO`** pe **`FIFO`** și **`Priority`**.

**Configurația rulării actuale:**
- **Set de task-uri:** `tasks_final.csv` (`25` de task-uri, $\\rho \\approx 1.0$, `scale = 1.0`).
- **Repetări și ordine:** `3` repetări per braț (`6` brațe = `18` rulări), în ordine amestecată, cu intervale de încredere de **95%** (`IC 95%`).
- **Overhead calibrat:** măsurat separat pe cluster gol (`0.67 s` pentru scheduler-ul default și `0.69 s` pentru Kueue) și adăugat în varianta **Simulator + overhead calibrat** pentru a separa efectul latenței de pornire de efectul politicii de coadă.""")

code_results = new_code_cell("""from pathlib import Path
import pandas as pd
from IPython.display import Image, display

summary_df = pd.read_csv("results_final_summary.csv")
effects_df = pd.read_csv("results_final_effects.csv")

desired_cols = [
    "arm", "n_reps",
    "avg_waiting_time__sim", "avg_waiting_time__sim_oh", "avg_waiting_time__real", "avg_waiting_time__ci95",
    "deadline_miss_rate_pct__sim", "deadline_miss_rate_pct__sim_oh", "deadline_miss_rate_pct__real", "deadline_miss_rate_pct__ci95",
    "wait_p1__real", "wait_p1__ci95",
    "wait_p5__real", "wait_p5__ci95",
]
cols_show = [c for c in desired_cols if c in summary_df.columns]

print("Rezumat rulări (medie și IC 95%):")
display(summary_df[cols_show].round(2))

print("Efectul Priority - FIFO:")
display(effects_df.round(2))

for img_path in ["plots/final_waiting.png", "plots/final_effects.png"]:
    if Path(img_path).exists():
        display(Image(filename=img_path))
    else:
        print(f"Atenție: lipsește {img_path}")""")

md_conclusions = new_markdown_cell("""### Interpretarea rezultatelor (Nivelul 3)

- **Ierarhia așteptării (`Simulator < Simulator + overhead < Real`):** atât timpul mediu de așteptare, cât și așteptarea pe priorități cresc pe măsură ce trecem de la modelul teoretic la execuția reală în Kubernetes și Kueue. Nici `Simulator + overhead calibrat` nu acoperă integral diferența față de execuția reală, deoarece la calibrare am măsurat latența de pornire (`creare -> start`), în timp ce în execuția reală intervin suplimentar timpii de terminare/eliberare a resurselor pod-urilor și concurența în perioadele de vârf.
- **Kueue nu este un algoritm mai rapid decât K8s simplu, ci un strat de control al admiterii:** având o etapă suplimentară de admitere în cotă (`LocalQueue` → `ClusterQueue`), Kueue introduce un timp mediu de așteptare mai ridicat (~`17.15–24.13`) decât `K8s default` (~`14.40–14.84`), în schimbul unui control explicit asupra admiterii și resurselor.
- **`BestEffortFIFO` vs. `StrictFIFO`:** în Kueue, `BestEffortFIFO` obține sistematic un timp mediu de așteptare mai mic și o rată mai mică de deadline-uri ratate decât `StrictFIFO` (atât pe `FIFO`, cât și pe `Priority`), deoarece permite ocolirea temporară a unui workload care nu încape încă în cota disponibilă, în loc să blocheze întreaga coadă (*head-of-line blocking*).
- **Efectul priorităților (`Priority − FIFO`):** activarea priorităților reduce timpul de așteptare pentru `P1` (prioritate maximă), însă în `StrictFIFO` acest avantaj vine cu o creștere pronunțată a așteptării pentru `P5` (prioritate minimă), ilustrând compromisul dintre protejarea workload-urilor critice și echitatea/evitarea blocării cozii.

### Limite statistice și metodologice
- Cu **25 de task-uri** și **3 repetări** per braț, concluziile privind **timpul mediu de așteptare**, **rata de deadline-uri ratate** și diferența generală **`BestEffortFIFO` vs. `StrictFIFO`** sunt clare și consistente.
- Valorile `wait_p1` și `wait_p5` (și diferențele `Δ așteptare` din `final_effects.png`) se bazează pe un număr mic de task-uri per clasă de prioritate și au intervale de încredere mai largi, având rol orientativ la această dimensiune de eșantion.

### Concluzii generale ale proiectului
1. **Simulatorul Python** este ideal pentru explorarea rapidă și compararea pur algoritmică a politicilor (`FIFO`, `Priority`, `Round Robin`) și a mecanismelor de *backfill* / ordine strictă fără zgomotul infrastructurii.
2. **Kubernetes fără Kueue** arată costul real al orchestrării containerelor și al concurenței directe pe resurse la nivel de pod.
3. **Kueue** completează arhitectura prin **gestionarea cotelor** și **politicile de admitere** (`BestEffortFIFO` vs. `StrictFIFO`), oferind un mecanism concret de control al admiterii workload-urilor pe care simulatorul clasic și scheduler-ul implicit nu îl reproduc direct.""")

new_cells = [md_intro, code_results, md_conclusions]
nb.cells = kept_before + new_cells + kept_after
nbformat.write(nb, nb_path)
print(f"Actualizat {nb_path} (înlocuite {len(old_l3_cells)} celule vechi cu {len(new_cells)} celule noi).")
