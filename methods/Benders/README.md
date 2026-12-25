# Benders: Classical Full-Network Outer-Loop Benders

Classical outer-loop Benders decomposition with a Gurobi integer master and full-network original-graph period separation.

- Core loop: `../../cica/code/exact_fourcity_worker.py` (`benders(..., component=False)`)
- Master MIP: `../../cica/code/projection_native_backend.py` (`MenuMaster`)

```sh
python methods/Benders/shenzhen.py --seconds 600
```
