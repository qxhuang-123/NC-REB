# Experiment entry points

Run from repository root. Historical city jobs in baseline/frozen are records.

Tables 4 and 6: python cica/run.py --city shenzhen --method CICA --variant M3 --seconds 600

Use M0 (original flow), M1 (service kernel and laminar recursion), M2 (add maximal contracts), M3 (add cache with counters). Set --seconds 20000 for long ablations. The default 120 seconds is insufficient for several cases. Repeat in separate processes for beijing, shanghai and chongqing.

Table 5: python cica/stress/worker.py --city shenzhen --level shift16 --access 75 --method BBC-multi

Compare with CICA-R using identical inputs. Access 100 and 75. BBC-multi needs Gurobi and a suitable license. CPU affinity and memory guards are external to this worker.

Chapter 6 temporal pricing: see ../pricing/README.md.
