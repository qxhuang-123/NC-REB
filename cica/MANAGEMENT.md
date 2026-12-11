# Management experiments and historical evidence

All menus, fees, quotas and hypothetical policy changes are standardized scenarios.
They are not calibrated electricity-network costs.

## Runnable structure routines

The portable versions retain the original logic, while writing regenerated results under outputs/management/.
They seed from the archived engineering records in baseline/results/ and baseline/frozen/.

    python cica/code/v13.py --city chongqing --stage layers --seconds 60
    python cica/code/v13.py --city chongqing --stage envelope --seconds 60
    python cica/code/recovery.py --city shenzhen --seconds 60
    python cica/code/portfolio.py --city shenzhen --seconds 60

layers compares coverage bounds, single-row conditions, laminar joint projection and full original-network
certification for the same new-site-capital objective. The total-capital objective is different.
envelope computes the policy diagnostics and controlled scenarios stored with the study.

The original rational-boundary API is exact_growth_certificate.find_boundary().
The command below is the verified historical Shenzhen interface; it does not claim a general multi-city
incremental frontier algorithm:

    python cica/code/exact_growth_certificate.py --budget 876 --anchor 6/5 --seconds 120 --label new_budget876

If resources are exhausted, it returns an unfinished interval; no missing boundary is inferred.

## Main recorded evidence

- baseline/results/{city}/: common engineering, peak/pooled rules, interventions, migration and original flow checks.
- results/{city}/: shared-access projection, controlled re-siting, capital bounds, policy regimes and recovery.
- recorded/exact_growth_certification/: exact rational growth and right-contract records.
- recorded/shenzhen_projection_trial/: engineering backend comparison and management outputs.
- data/figure_tables/: the tables supplied with the final manuscript source.

The final growth-mix figure preserves one historical optimal engineering composition at each sampled target.
Different same-cost optima can have different site counts. Its batch_hash is a cross-reference, not proof
that the recovered figure counts uniquely identify a returned engineering vector.

Controlled re-siting examples freeze the rest of the engineering choices. A switching price between two
fixed repairs is not the switching point of a globally reoptimized city policy.
Holdout rows were examined during the research and are exploratory replay, not an untouched confirmatory set.
