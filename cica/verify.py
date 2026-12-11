"""Check archived inputs/plans and small exact-method equivalence; no long reruns."""
from pathlib import Path
import itertools
import json
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "code"))
from exact_fourcity_inputs import inputs, CITIES
from projection_decision_validation import Planner, charge, check_plan
from certifier import Certifier
import numpy as np


def small_cases():
    rng = np.random.default_rng(20261211)
    records = []
    for index in range(12):
        base = rng.integers(0, 3, 2)
        data = dict(cap=base, groups=np.array([0, 1, 0, 1]), quotas=np.array([4, 6]),
                    edges=[[0, 2], [0, 1, 3]])
        demand = rng.integers(0, 8, (3, 2))
        reference = None
        evaluator = Certifier(data, cache=False)
        for plan in itertools.product((0, 2, 4), (0, 2, 4), (0, 4, 8), (0, 4, 8)):
            plan = np.array(plan, dtype=np.int64)
            if any(np.bincount(data["groups"], weights=plan, minlength=2) > data["quotas"]):
                continue
            if all(evaluator.one(plan, row)[0] == 0 for row in demand):
                value = charge(plan, 2)
                reference = value if reference is None else min(reference, value)
        result, plan = Planner(data, np.r_[base, [0, 0]], onsite=False).solve(demand, data["quotas"], seconds=10)
        assert result["status"] == ("optimal" if reference is not None else "infeasible"), (index, reference, result)
        if reference is not None:
            assert result["cost"] == reference
        records.append(dict(case=index, exact_capital=reference, status=result["status"]))
    return records


def main():
    report = dict(small_cases=small_cases(), full_plan_checks=[])
    assert not {"gurobipy", "highspy", "scipy.optimize"}.intersection(sys.modules)
    for city in CITIES:
        data, raw, base, meta = inputs(city)
        folder = ROOT / "recorded/exact_fourcity_20261130" / f"{city}_native_r1"
        plan = np.load(folder / "plan.npy", allow_pickle=False)
        archived = json.loads((folder / "result.json").read_text(encoding="utf8"))
        assert archived["source_sha256"] == meta["source_sha256"]
        validation = check_plan(data, (raw * 120 + 99) // 100, data["quotas"], plan)
        assert validation["service_feasible"] and validation["shared_access_feasible"]
        assert validation["capital"] == archived["cost"] == archived["lower_bound"]
        report["full_plan_checks"].append(dict(city=city, periods=len(raw), capital=archived["cost"],
              verified_periods=validation["verified_periods"], source_sha256=meta["source_sha256"]))
    # Compare all classical backends with the same small common-investment model.
    from exact_fourcity_worker import benders
    from exact_algorithm_benchmark import extensive
    data = dict(cap=np.array([1, 1]), groups=np.array([0, 1, 0, 1]), quotas=np.array([4, 6]),
                edges=[[0, 2], [0, 1, 3]])
    demand = np.array([[3, 4], [5, 2], [2, 6]], dtype=np.int64)
    base = np.array([1, 1, 0, 0], dtype=np.int64)
    optimum, _ = Planner(data, base, onsite=False).solve(demand, data["quotas"], seconds=20)
    assert optimum["status"] == "optimal"
    report["classical_small_checks"] = []
    for method, component in (("Benders", False), ("Benders-plus", True)):
        result, plan = benders(data, demand, base, perf_counter() + 20, component, lambda _: None)
        assert result["status"] == "optimal" and result["cost"] == optimum["cost"], result
        report["classical_small_checks"].append(dict(method=method, capital=result["cost"]))
    result, plan = extensive(data, demand, base, perf_counter() + 20)
    assert result["status"] == "optimal" and result["cost"] == optimum["cost"], result
    report["classical_small_checks"].append(dict(method="Gurobi-MIP", capital=result["cost"]))
    destination = ROOT / "outputs/verification.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
