# NC-REB: Common-Investment Planning and CICA

Code, processed four-city planning inputs, and reproducibility records for multi-period urban EV charging infrastructure common-investment planning under discrete engineering menus and shared grid-access quotas.

**[Download four-city databases & Excel-readable planning tables (`cica-inputs-v1`)](https://github.com/qxhuang-123/NC-REB/releases/tag/cica-inputs-v1)** · **[Upstream raw archive (Yu, 2026, CC BY 4.0)](https://doi.org/10.6084/m9.figshare.32917595.v1)**

> No manuscript PDF, LaTeX source, or bibliography file is distributed here. Historical v0.1.0 `CR-BBC` / `D-MIP` / `HR-MIP` / `MILP` 154-contract archives are preserved cleanly under [`archive/v0.1.0_historical/`](archive/v0.1.0_historical/).

---

## Repository Structure at a Glance

| Path | Contents |
|---|---|
| [`methods/CICA/`](methods/CICA/) | **CICA** — dedicated MIP-solver-free exact algorithm (resource-block DP + 3-level certification) |
| [`methods/B-and-BC/`](methods/B-and-BC/) | **B\&BC** — single-tree multi-cut Branch-and-Benders-Cut sharing the CICA batch certification engine |
| [`methods/Benders-plus/`](methods/Benders-plus/) | **Benders+** — component-enhanced outer-loop Benders with local demand deduplication & plan reuse |
| [`methods/Benders/`](methods/Benders/) | **Benders** — classical full-network outer-loop Benders with Gurobi integer master |
| [`methods/Gurobi-MIP/`](methods/Gurobi-MIP/) | **Gurobi-MIP** — explicit edge-by-period flow MILP on investment-closed blocks |
| [`cica/code/`](cica/code/) | Core Python implementations (`projection_native.py`, `exact_algorithm_benchmark.py`, `exact_fourcity_worker.py`, `laminar_projection.py`, etc.) |
| [`cica/stress/`](cica/stress/) | 16x temporal stress tests (`CICA-R`, `CICA-B`, `BBC-multi` / `single_tree.py`, up to 8,432 periods & $2.12\times 10^8$ equiv. explicit flow variables) |
| [`cica/pricing/`](cica/pricing/) | Four-city access-capital frontier verification, critical price audits, and publication-grade Figure 5 scripts (`draw_price_upgraded.py`) |
| [`cica/data/inputs/`](cica/data/inputs/) | Four compact SHA-256 verified planning inputs (`shenzhen.npz`, `beijing.npz`, `shanghai.npz`, `chongqing.npz`) |
| [`cica/recorded/`](cica/recorded/) | Unmodified historical run logs, resource monitors, and stopping rules ([`cica/RECORDED_RUNS.md`](cica/RECORDED_RUNS.md)) |
| [`archive/v0.1.0_historical/`](archive/v0.1.0_historical/) | Archived v0.1.0 `CR-BBC`, `D-MIP`, `HR-MIP`, and `MILP` records (kept for auditability; not relabeled CICA) |

---

## Five Exact Methods (Quick Start)

Use Python 3.12 from the repository root (with assertions enabled). CICA does **not** import `gurobipy`, `highspy`, or `scipy.optimize`; `Gurobi-MIP`, `Benders`, `Benders+`, and `B&BC` require a valid Gurobi license.

```sh
python -m pip install -r cica/requirements.txt
python cica/run.py --check-inputs
```

### 1. Standard Four-City Exact Benchmarks (Table 4)

Replace `shenzhen` with `beijing`, `shanghai`, or `chongqing`. Certified global optimal standardized capitals under the 20% nominal growth joint policy are **876** (Shenzhen), **3,354** (Beijing), **2,456** (Shanghai), and **5,889** (Chongqing).

```sh
python methods/CICA/shenzhen.py --seconds 600
python methods/B-and-BC/shenzhen.py --level observed --access 100 --seconds 600
python methods/Benders-plus/shenzhen.py --seconds 600
python methods/Benders/shenzhen.py --seconds 600
python methods/Gurobi-MIP/shenzhen.py --seconds 600
```

### 2. Three-Level Certification Ablation (Table 5: M0–M3)

```sh
python methods/CICA/beijing.py --variant M0 --seconds 600
python methods/CICA/beijing.py --variant M1 --seconds 600
python methods/CICA/beijing.py --variant M2 --seconds 600
python methods/CICA/beijing.py --variant M3 --seconds 600
```

- `M0`: original-graph max-flow certification
- `M1`: identical-neighborhood service core + laminar linear-time recurrence
- `M2`: add coordinate-wise local maximal contract reduction
- `M3`: add cross-plan historical feasible-load reuse (full 3-level certification)

### 3. 16x Temporal Synchronicity Stress Tests (Table 6: up to $2.12\times 10^8$ equiv. flow variables)

```sh
python cica/stress/worker.py --city shanghai --level shift16 --access 100 --method CICA-R --seconds 600
python cica/stress/worker.py --city shanghai --level shift16 --access 100 --method BBC-multi --seconds 600
```

Use `--level observed | shift4 | shift16` and `--access 100 | 75`. At `shift16`, certified optimal capitals are **936** (Shenzhen), **3,538** (Beijing), **2,670** (Shanghai), and **6,207** (Chongqing) for both 100% and 75% access quotas.

### 4. Access Pricing Frontier & Upgraded Figure 5 (Section 6)

```sh
python cica/pricing/priceaudit.py
python cica/pricing/draw_price_upgraded.py
```

---

## Data Provenance & Licensing

- **Processed planning inputs**: Four compact `.npz` files (`cica/data/inputs/`) with SHA-256 manifest, plus Excel-readable CSV archives (`*_Excel.zip`) and per-city SQLite databases in Release [`cica-inputs-v1`](https://github.com/qxhuang-123/NC-REB/releases/tag/cica-inputs-v1). See [`cica/data/README.md`](cica/data/README.md).
- **Upstream raw observations**: Yu ruotao (2026), *A spatiotemporal dataset of electric vehicle charging station utilization in four major Chinese cities*, Figshare DOI [`10.6084/m9.figshare.32917595.v1`](https://doi.org/10.6084/m9.figshare.32917595.v1), licensed under **CC BY 4.0**. Processed planning inputs aggregate stations onto 500 m demand grids, 800 m service radii, and 2 km shared access groups; engineering menus and access quotas are standardized planning scenarios.
- **License**: Code under MIT License; processed planning data attributed under CC BY 4.0. Solver licenses and credentials are excluded.
