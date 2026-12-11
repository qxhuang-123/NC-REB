# Recorded cohorts and stopping rules

| Cohort | Build/search budget | Private memory | System-available guard |
|---|---|---|---|
| exact_fourcity_20261130 | 120 s | 6 GiB | stop below 1.5 GiB |
| exact_fourcity_unlimited_20261130 | none | 6 GiB | stop below 1.5 GiB |
| December 7 Gurobi-MIP retries | none | 6 GiB | disabled |
| Shanghai scaling | 120 s; billion-flow pilots 600 s | 6 GiB | disabled |
| Active-certificate paired tests | 600 s | 6 GiB | disabled |
| M0-M3 ablation | Shenzhen settled under 120 s; remaining unlimited | 6 GiB | disabled |
| Chongqing December 10 trial | 36,000 s planned | 6 GiB | disabled |

The explicit-flow Gurobi implementation additionally sets its recorded soft-memory limit.
The RSS measurement is not the private-memory threshold.

- Shenzhen long reruns: Benders and Gurobi-MIP both certified capital 876.
- Beijing Benders: manually stopped after about 39 h 42 min; completed-round lower bound 3000.
- Shanghai Benders: after about 11 h 45 min, system available memory crossed 1.5 GiB.
- Original Chongqing Benders: system-memory guard during startup, not a 10-hour trial.
- December 10 Chongqing: final heartbeat at 23:51:49, about 13,537.72 s after startup;
  seven completed rounds, lower bound 5049, interrupted in master eight by host power events.
  Its stale queue running field is an original record, not an active-process indicator.
- Beijing/Chongqing explicit-flow retries and Shanghai common-cohort call hit private-memory protection.

An unfinished call is not mathematical infeasibility.
Do not pool times across cohorts without identifying their protocols.
For billion-flow speed comparisons, use paired same-order records. Combining the minimum CICA time
with the maximum Benders-plus time is not one paired run. All original observations remain available.
