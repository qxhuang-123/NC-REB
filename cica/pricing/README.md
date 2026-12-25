# Investment and access pricing

From the repository root install cica/stress/requirements.txt and matplotlib. The investment search scripts also require gurobipy 13.0.3 and an appropriate Gurobi license. Python 3.12, UTF-8. Keep assertions enabled.

    python cica/pricing/priceaudit.py
    python cica/pricing/draw_price.py
    python cica/pricing/localsync.py

The first two commands use archived data. The first checks weighted objective bounds against costs, periods and replay flags, without reoptimizing. The second renders the pricing figure with Microsoft YaHei on Windows. The third measures within-group coincident peaks. Outputs go under pricing/outputs.

    python cica/pricing/pricecheck.py
    python cica/pricing/direct.py
    python cica/pricing/temporal_price.py
    python cica/pricing/shiftproof.py
    python cica/pricing/localprobe.py

These solve observed endpoints, observed weighted checks, shifted endpoints and quotes, Chongqing shift4 intermediate-price checks, and Shenzhen local counterfactuals respectively. Run in separate processes. Outputs may replace earlier generated records. Archived inputs remain separate. Input plans and finite supports are under inputs/runs, with 75% and 100% initial access. Uniform stress quotas use the observed threshold minus one percentage point for each city. Demand shifts are synthetic; planning inputs and attribution are in ../data/README.md. Price is per raw unit, not per two-unit step. The 35 checks are indexed in inputs/certificates.csv. The plot uses archived endpoint data plus the Chongqing intermediate point from the retained frontier CSV.
