# Benders+: Component-Enhanced Outer-Loop Benders

Enhanced outer-loop Benders with operating-component separation, deduplicated local demand rows, and identical local plan reuse.

- Core loop: `../../cica/code/exact_fourcity_worker.py` (`benders(..., component=True)`)
- Master MIP: `../../cica/code/projection_native_backend.py` (`MenuMaster`)

```sh
python methods/Benders-plus/shenzhen.py --seconds 600
```
