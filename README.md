## Four-city access pricing and temporal contracts

**[Download four city databases and Excel-readable planning tables](https://github.com/qxhuang-123/NC-REB/releases/tag/cica-inputs-v1)** | [Original full archive](https://doi.org/10.6084/m9.figshare.32917595.v1)

[Pricing code, input plans and checks](cica/pricing/README.md) | [Four-city inputs](cica/data/inputs) | [CICA implementation](cica/code) | [Stress cases](cica/stress)

The CR-BBC, D-MIP, HR-MIP and MILP folders in baseline/frozen are archived runs used for plan verification. Use the current entry points below for new runs.

# NC-REB: common-investment planning and CICA

Code and data for multi-period EV charging infrastructure planning.
No manuscript, LaTeX, bibliography or article figure PDF is distributed here.

## CICA reproduction

The four planning inputs and their SHA-256 manifest are in cica/data/inputs.
See [input provenance](cica/data/README.md). Credit: Yu ruotao,
https://doi.org/10.6084/m9.figshare.32917595.v1 (CC BY 4.0).
No historical solutions or release archives are required for these commands.
Use Python 3.12 from the repository root, with assertions enabled.

```sh
python -m pip install -r cica/stress/requirements.txt
python cica/run.py --city shenzhen --method CICA --variant standard --seconds 600
python cica/run.py --city shenzhen --method CICA --variant M3 --seconds 600
python cica/stress/worker.py --city shenzhen --level shift16 --access 75 --method CICA-R
```

Replace shenzhen with beijing, shanghai or chongqing. Standard uses one cut per round.
M3 adds query counters. Expected standard costs in the listed city order
(Shenzhen, Beijing, Shanghai, Chongqing) are 876, 3354, 2456 and 5889.
The stress implementation uses one witness per failing component, bitset dominance
and exact reuse of unchanged investment components (CICA-R). CICA-B disables
investment reuse. Use a fresh Python process for each call. The enhanced worker
changes the contract index for that process. It uses a cooperative search
deadline only. The original external memory and CPU controls are separate.
Use observed, shift4 or shift16 with access 100 or 75 (percentage of quota).
The shifted contracts are synthetic, generated locally with fixed seeds.
At shift16 the corresponding costs are 936, 3538, 2670 and 6207 for both quotas.
Results are written under cica/outputs. Increment --replica for repeated stress runs.
Only status optimal with original graph validation certifies the reported cost.

## Four exact methods

| Method | Four-city entrypoints | Core |
|---|---|---|
| CICA | cica/methods/CICA/{city}.py | Finite-menu DP with exact spatial certification |
| Gurobi-MIP | cica/methods/Gurobi-MIP/{city}.py | Time/edge flow MILP on investment-closed blocks |
| Benders | cica/methods/Benders/{city}.py | Integer master and original-network period cuts |
| Benders-plus | cica/methods/Benders-plus/{city}.py | Component separation and identical-plan reuse |

Cities: shenzhen, beijing, shanghai, chongqing.
All methods enforce the same menus, shared access and complete design demand.

    python -m pip install -r cica/requirements.txt
    python cica/run.py --check-inputs
    python cica/fetch_data.py
    python cica/methods/CICA/shenzhen.py --seconds 120
    python cica/methods/Gurobi-MIP/shenzhen.py --seconds 120
    python cica/methods/Benders/beijing.py --seconds 120
    python cica/methods/Benders-plus/shanghai.py --seconds 120
    python cica/verify.py

Gurobi requires a separate valid license. CICA does not import Gurobi, HiGHS or scipy.optimize.
Menus, fees and access quotas are planning scenarios, not calibrated physical-grid costs.

## Data and records

Four compact inputs are included in cica/data/inputs/. Their manifest contains SHA256s.
Original data: Yu ruotao, DOI 10.6084/m9.figshare.32917595.v1, CC BY 4.0.
See [data provenance](cica/data/README.md). Full raw databases are not required.
Final-figure table data are in cica/data/figure_tables/.

cica/recorded/ preserves actual historical results, returned plans, progress and resources.
Algorithm time excludes preprocessing but includes build/search and final original-network checks.
Process wall time is separate. Memory is peak sampled RSS; private bytes are measured separately.
See [cohort stopping rules](cica/RECORDED_RUNS.md).

## Scaling and ablation

    python cica/run.py --city shanghai --method CICA --radius 2800 --variant active --seconds 600
    python cica/run.py --city shanghai --method Benders-plus --radius 2800 --seconds 600
    python cica/run.py --city beijing --method CICA --variant M0 --seconds 120
    python cica/run.py --city beijing --method CICA --variant M1 --seconds 120
    python cica/run.py --city beijing --method CICA --variant M2 --seconds 120
    python cica/run.py --city beijing --method CICA --variant M3 --seconds 120

M0: original graph; M1: service core plus laminar recurrences;
M2: add maximal contracts; M3: add history certification.
The active variant adds aggregate-load history and removes currently zero-capacity supply classes.
A billion equivalent explicit-flow variables do not mean CICA materializes those variables.

New runs only write cica/outputs/ and never overwrite saved runs.
The portable CLI defaults to 6 GiB private memory and no system-available-memory guard.
Add --minimum-system-free-gib 1.5 to reproduce that guard.
The outer wall guard is algorithm budget plus 60 seconds. Choose a new --output for another run.
Historical cohorts have distinct protocols. Interrupted trials are not relabeled infeasible or TL.

## Historical study

The original CR-BBC/D-MIP/HR-MIP 154-contract study is preserved in
[v0.1.0](https://github.com/qxhuang-123/NC-REB/releases/tag/v0.1.0) and git history.
It is not relabeled CICA. Historical recorded outcomes remain under results/.
Management routines and engineering evidence are in cica/code/, cica/baseline/code/,
cica/results/ and cica/baseline/results/. See cica/MANAGEMENT.md.

Code: MIT. Data: separately attributed CC BY 4.0. Solver licenses and credentials are excluded.

Historical engineering arrays are distributed as checksum-verified data-only release assets.
Run python cica/fetch_data.py before verification or management replay. The four compact planning inputs remain in Git.
