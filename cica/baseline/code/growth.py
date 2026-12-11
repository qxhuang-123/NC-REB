"""Exact rational growth queries and counterfactual right-contract capital."""
import argparse
import json
from fractions import Fraction

import numpy as np
from v12 import (CITIES, OLD, RESEARCH, City, capacity_bound, contract, cut_data, fixed,
                 record, write)


def replay_seed(city):
    path = city.path / "onsite_envelope_cuts20.json"
    if path.exists():
        with path.open(encoding="utf-8") as source:
            city.seeds = sorted(set(city.seeds) | {
                tuple(sorted(w["demand_cells"])) for w in json.load(source)
            }, key=lambda s: (len(s), s))


def knots(raw, low, high):
    result = {low, high}
    for a in np.unique(raw):
        if a:
            a = int(a)
            start = low * a
            result.update(Fraction(k, a) for k in range(-(-start.numerator // start.denominator),
                                                       int(high * a) + 1))
    return sorted(result)


def historic_bounds(city, policy):
    directory = RESEARCH / "chapter6_20261114" / "outputs" / city.name
    rows = json.loads((directory / "boundaries.json").read_text(encoding="utf-8"))["pressure_boundaries"]
    rec = next(row for row in rows if row["policy"] == policy and row["access_percent"] == 100)
    archived = [row["pressure_bp"] for row in rec["steps"] if row.get("plan_file")]
    high = min(row["pressure_bp"] for row in rec["steps"] if row["status"] == "infeasible")
    if not archived:
        low = int(round((100 + rec["feasible_growth_percent"]) * 100))
        _, plan = city.reference(low // 100, policy)
        return Fraction(low, 10000), Fraction(high, 10000), plan
    low = max(archived)
    seed_row = next(row for row in rec["steps"] if row["pressure_bp"] == low)
    return Fraction(low, 10000), Fraction(high, 10000), np.load(directory / seed_row["plan_file"])


def spatial_screen(city, target, menus):
    maximum = np.array([menu[-1][0] for menu in menus])
    return [dict(cells=list(cells), sites=sites, period=t, demand=int(target[t, cells].sum()), ub=upper,
                 unconstrained=int((city.base + maximum)[sites].sum()), used=gains)
            for cells, sites, rhs, t in cut_data(city, city.seeds, target, city.edges) if rhs > 0
            for upper, gains in [capacity_bound(city, sites, maximum, city.quotas)]
            if target[t, cells].sum() > upper]


def find_boundary(city, policy, seconds, budget=None, bounded=None):
    menus = city.menus(policy)
    name = policy if budget is None else f"{policy}_W{budget}"
    info = city.path / f"growth_{name}.json"
    if info.exists():
        existing = json.loads(info.read_text(encoding="utf-8"))
        if existing["exact"] and existing["endpoint"]["status"] == "optimal":
            return existing
    if bounded:
        low, high, seed = bounded
    elif city.name == "shenzhen":
        saved = json.loads((OLD / f"shenzhen_{policy}_boundary.json").read_text(encoding="utf-8"))
        low = high = Fraction(saved["ratio"])
        seed = np.array(saved["gains"], dtype=np.int64)
    else:
        low, high, seed = historic_bounds(city, policy)
    lower_target = contract(city.raw, low)
    lower_audit = city.verify(seed, lower_target, menus, city.quotas, city.edges)
    assert lower_audit["unmet_periods"] == 0 and lower_audit["legal_access"]
    if budget is not None:
        assert lower_audit["total_cost"] <= budget
    queries = []
    possibilities = knots(city.raw, low, high)
    left, right = 0, len(possibilities) - 1

    # At any interior x, infeasibility of d(x+) proves that x is an upper
    # bound. Feasibility of d(x+) certifies the next breakpoint as a lower bound.
    while left < right:
        mid = left if not queries else (left + right) // 2
        ratio = possibilities[mid]
        target = contract(city.raw, ratio, right=True)
        tag = f"search_{name}_{ratio.numerator}_{ratio.denominator}"
        result, plan = fixed(city, target, tag, menus=menus, seconds=seconds,
                             initial=seed, feasible_only=True, budget=budget)
        result.update(lambda_endpoint=str(ratio), right_contract=True)
        record(city, tag, result, plan, target, menus=menus)
        queries.append(dict(path=tag, ratio=str(ratio), status=result["status"]))
        if result["status"] == "infeasible":
            right = mid
        elif plan is not None:
            assert np.array_equal(target, contract(city.raw, possibilities[mid + 1]))
            left = mid + 1
            seed = plan
        else:
            break

    ratio = possibilities[left]
    target = contract(city.raw, ratio)
    tag = f"endpoint_{name}"
    endpoint, plan = fixed(city, target, tag, menus=menus, seconds=seconds * 2,
                           initial=seed, budget=budget)
    endpoint.update(ratio=str(ratio), nominal_growth_percent=float(100 * (ratio - 1)))
    if plan is None:
        plan = seed
        endpoint["fallback"] = "independently_rechecked_feasible_lower_endpoint"
    record(city, tag, endpoint, plan, target, menus=menus)
    right_target = contract(city.raw, ratio, right=True)
    tag = f"right_{name}_unchanged"
    upper, upgrade = fixed(city, right_target, tag, menus=menus, seconds=seconds,
                           initial=plan, budget=budget)
    upper.update(ratio=str(ratio), changed_entries=int(np.count_nonzero(right_target - target)),
                 changed_cells=int(np.count_nonzero(np.any(right_target > target, axis=0))),
                 changed_periods=int(np.count_nonzero(np.any(right_target > target, axis=1))),
                 right_contract=True)
    record(city, tag, upper, upgrade, right_target, menus=menus)
    exact = upper["status"] == "infeasible" and endpoint["original_graph_audit"]["unmet_periods"] == 0
    assert endpoint["original_graph_audit"]["legal_access"]
    result = dict(policy=policy, budget=budget, ratio=str(ratio), original_bracket=[str(low), str(high)],
                  search_upper=str(possibilities[right]), exact=exact, queries=queries,
                  endpoint=endpoint, right=upper, all_knots=len(possibilities))
    write(info, result)
    return result


def intervention(city, policy, boundary, seconds):
    if not boundary["exact"]:
        return
    lam = Fraction(boundary["ratio"])
    target = contract(city.raw, lam, right=True)
    default = city.menus(policy)
    no_caps = np.full_like(city.quotas, 10**6)
    group_delta = np.zeros_like(city.quotas)
    witness_groups = set()
    for row in spatial_screen(city, target, default):
        # Menu-only blockers cannot be removed by changing shared access.
        if row["unconstrained"] < row["demand"]:
            continue
        for group, gain in row["used"].items():
            if gain < sum(default[j][-1][0] for j in row["sites"] if city.groups[j] == group):
                witness_groups.add(group)
    for g in witness_groups:
        group_delta[g] = 4
    jobs = [
        ("unconstrained_access", default, no_caps, city.edges),
        ("targeted_access_plus4", default, city.quotas + group_delta, city.edges),
        ("onsite_menu_plus6_plus8", city.menus(policy, upgrade=True), city.quotas, city.edges),
        ("joint_existing_candidates", city.menus("joint"), city.quotas, city.edges),
        ("radius1000", default, city.quotas, city.support(1000)),
    ]
    # Candidate access, support change and grid-manager quotes are scenarios.
    # At the joint boundary, screen adding 8-unit options at the pre-existing
    # on-site coordinates closest to blocking cells by using a same-site menu
    # option separately labelled above; no artificial new ground-truth sites.
    reports = []
    source = boundary["endpoint"]
    initial = np.load(city.path / source["plan"])
    _, joint20 = city.reference()
    for name, menus, quotas, edges in jobs:
        tag = f"right_{policy}_{name}"
        if name == "joint_existing_candidates" and policy == "joint":
            continue
        if name == "targeted_access_plus4" and not witness_groups:
            # Same feasible domain as the unchanged instance.
            result, plan = dict(boundary["right"], derivation="zero isolated access blockers"), None
        else:
            warm = joint20 if policy == "onsite" and name == "joint_existing_candidates" else initial
            result, plan = fixed(city, target, tag, menus=menus, quotas=quotas, edges=edges,
                                 seconds=seconds, initial=warm)
        result.update(intervention=name, baseline_policy=policy, ratio=str(lam), right_contract=True,
                      edited_groups={int(g): int(q) for g, q in enumerate(quotas - city.quotas)
                                     if q and name == "targeted_access_plus4"},
                      intervention_cost_note="Menu capital only; access and reachability change costs unpriced.")
        record(city, tag, result, plan, target, menus=menus, quotas=quotas, edges=edges)
        reports.append(dict(tag=tag, status=result["status"], objective=result.get("objective"),
                            bound=result.get("bound")))
    write(city.path / f"interventions_{policy}.json", reports)


def same_budget(city, onsite, joint, seconds):
    if not (onsite["exact"] and joint["exact"]):
        return
    rec20, plan20 = city.reference()
    budget = int(rec20["cost"])
    # The original-only saturation point is already affordable at this budget.
    if onsite["endpoint"]["original_graph_audit"]["total_cost"] <= budget:
        write(city.path / "budget20_onsite.json", dict(ratio=onsite["ratio"], exact=True,
                                                     budget=budget, parent="growth_onsite.json"))
    else:
        find_boundary(city, "onsite", seconds, budget, (Fraction(1), Fraction(onsite["ratio"]),
                                                       np.zeros(city.ns, dtype=np.int64)))
    if joint["endpoint"]["original_graph_audit"]["total_cost"] <= budget:
        write(city.path / "budget20_joint.json", dict(ratio=joint["ratio"], exact=True,
                                                    budget=budget, parent="growth_joint.json"))
    else:
        find_boundary(city, "joint", seconds, budget, (Fraction(6, 5), Fraction(joint["ratio"]), plan20))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="+", default=CITIES, choices=CITIES)
    parser.add_argument("--seconds", type=int, default=80)
    parser.add_argument("--stage", choices=["growth", "policy", "budget", "all"], default="all")
    args = parser.parse_args()
    for name in args.cities:
        city = City(name)
        replay_seed(city)
        bounds = {policy: find_boundary(city, policy, args.seconds) for policy in ("onsite", "joint")}
        if args.stage in ("policy", "all"):
            for policy, boundary in bounds.items():
                intervention(city, policy, boundary, args.seconds)
        if args.stage in ("budget", "all"):
            same_budget(city, bounds["onsite"], bounds["joint"], args.seconds)


if __name__ == "__main__":
    main()
