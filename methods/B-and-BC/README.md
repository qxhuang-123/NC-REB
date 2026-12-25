# B&BC: Single-Tree Multi-Cut Branch-and-Benders-Cut (BBC-multi)

Single Gurobi branch-and-bound tree with lazy spatial callbacks sharing the exact CICA batch certification engine (`BatchOracle` + bitset dominance `SkylineIndex`).

- Core single-tree callback solver: `../../cica/stress/single_tree.py`
- Stress worker: `../../cica/stress/worker.py` (`--method BBC-multi`)

```sh
python methods/B-and-BC/shenzhen.py --level observed --access 100 --seconds 600
python methods/B-and-BC/shanghai.py --level shift16 --access 75 --seconds 600
```
