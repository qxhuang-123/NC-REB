# Gurobi-MIP: Explicit Edge-Period Flow MILP

Explicit edge-by-period flow MILP decomposed by independent investment blocks, solved with Gurobi.

- Core formulation: `../../cica/code/exact_algorithm_benchmark.py` (`extensive`)
- Worker harness: `../../cica/code/exact_fourcity_worker.py`

```sh
python methods/Gurobi-MIP/shenzhen.py --seconds 600
```
