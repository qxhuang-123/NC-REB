# CICA: Common-Investment Certification Algorithm (MIP-solver-free)

Resource-block truncated-supply dynamic programming + three-level exact spatial certification.

- Core DP & certification: `../../cica/code/projection_native.py`, `../../cica/code/projection_decision_validation.py`, `../../cica/baseline/frozen/certification_20261101/certifier.py`
- Batch-cut & component-reuse (CICA-B / CICA-R, 16x stress): `../../cica/stress/batch_planner.py`, `../../cica/stress/reusable_search.py`

```sh
python methods/CICA/shenzhen.py --seconds 600
python methods/CICA/beijing.py --variant M3 --seconds 600
```
