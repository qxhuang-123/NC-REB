"""Pre-optimization certificates and controlled changes to engineering options."""
import argparse
import copy
from fractions import Fraction
import json

from growth import find_boundary, replay_seed
from v12 import (CITIES, NEW, NO_NEW, RESEARCH, City, capacity_bound, contract, cut_data,
                 fixed, np, portfolio, record, write)


def presolve_portfolio(city, seconds):
    target = contract(city.raw, Fraction(6, 5))
    _, reference = city.reference()
    audit = json.loads((city.path / "onsite_envelope_cuts20.json").read_text(encoding="utf-8"))
    singleton = {(i,) for i in range(city.nd)}
    before = {tuple(sorted(w["demand_cells"])) for w in audit}
    before.update(tuple(sorted(w["demand_cells"])) for w in city.witnesses if w["lp"] <= 115 and w["demand_cells"])
    for name, pool in [("singletons_no_joint_pool", singleton), ("lower_pressure_and_envelope", before | singleton)]:
        print(city.name, name, flush=True)
        result, _ = portfolio(city, target, reference, seconds, tag=name,
                              support_pool=sorted(pool, key=lambda s: (len(s), s)))
        print(city.name, name, result["cover_access"]["objective"], result["shared_cut_projection"]["objective"],
              flush=True)


def extras_for_blockers(city, boundary):
    blockers = boundary["right"].get("blockers", [])
    cells = sorted({i for b in blockers for i in b.get("cells", b.get("demand_cells", []))})
    if not cells:
        return None, []
    expanded = copy.copy(city)
    # One synthetic additional candidate per blocked demand cell, 125m east
    # of its existing modeled center. Retain frozen network and group caps.
    offsets = city.cells[cells] + np.array([125, 0])
    keys = {tuple(key): int(value) for key, value in
            zip(np.floor(city.coords / 2000).astype(int), city.groups)}
    added_groups = np.array([keys[tuple(key)] for key in np.floor(offsets / 2000).astype(int)])
    expanded.coords = np.vstack([city.coords, offsets])
    expanded.groups = np.r_[city.groups, added_groups]
    expanded.group_members = [np.flatnonzero(expanded.groups == g).tolist() for g in range(len(city.quotas))]
    expanded.ns = len(expanded.coords)
    expanded.base = np.r_[city.base, np.zeros(len(offsets), dtype=int)]
    expanded.edges = city.support(800, extra=offsets)
    return expanded, cells


def right_extra(city, seconds):
    for policy in ("onsite", "joint"):
        source = city.path / f"growth_{policy}.json"
        if not source.exists():
            continue
        boundary = json.loads(source.read_text(encoding="utf-8"))
        if not boundary["exact"]:
            continue
        lam = Fraction(boundary["ratio"])
        target = contract(city.raw, lam, right=True)
        original = np.load(city.path / boundary["endpoint"]["plan"])
        baseline = city.costs(original, city.menus(policy)).sum()
        for leg, alternative in [("build", city.menus("joint")), ("upgrade", city.menus(policy, upgrade=True))]:
            if policy == "joint" and leg == "build":
                continue
            tag = f"right_{policy}_sunk_{leg}"
            result, plan = fixed(city, target, tag, seconds=seconds, menus=alternative, floor=original, initial=original)
            result.update(committed_capital=int(baseline),
                          additional_capital=result["objective"] - baseline if result.get("objective") is not None else None,
                          lambda_endpoint=str(lam), preserves_previous_menu_gains=True)
            record(city, tag, result, plan, target, menus=alternative)
        if policy == "joint":
            expanded, cells = extras_for_blockers(city, boundary)
            if expanded is not None:
                menus = city.menus() + [NEW] * len(cells)
                tag = f"right_{policy}_added_candidate"
                result, plan = fixed(expanded, target, tag, menus=menus, seconds=seconds)
                result.update(added_demand_cell_indices=cells, offset_east_m=125, right_contract=True,
                              extra_synthetic_candidates=len(cells), ratio=str(lam))
                record(expanded, tag, result, plan, target, menus=menus)


def locations(city, seconds):
    source = city.path / "portfolio.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    target = contract(city.raw, Fraction(6, 5))
    _, baseline = city.reference()
    selected = np.load(city.path / "cover_access.npy")
    all_options = city.menus()
    maxima = np.array([m[-1][0] for m in all_options])
    sets = {tuple(w["cells"]) for w in data["witnesses"]}
    rows = list(cut_data(city, sorted(sets), target, city.edges))
    cases = []
    for site in np.flatnonzero(selected):
        without = maxima.copy()
        without[site] = 0
        blocked = []
        possible = 0
        for cells, neighbors, _, t in rows:
            if site not in neighbors:
                continue
            possible += 1
            demand = int(target[t, cells].sum())
            upper, _ = capacity_bound(city, neighbors, without, city.quotas)
            if demand > upper:
                blocked.append(dict(cells=list(cells), demand=demand, capacity_without_site=upper, period=t))
        cases.append(dict(site=int(site), incidence=possible, proven_necessary=bool(blocked), blockers=blocked))
    write(city.path / "investments_location_necessity20.json", cases)
    # Capacity proof can establish mandatory sites without resolving. For the
    # remaining sites challenge a high-incidence selected candidate at equal growth.
    flexible = sorted((c for c in cases if not c["proven_necessary"]),
                      key=lambda entry: (-entry["incidence"], entry["site"]))
    if flexible:
        site = flexible[0]["site"]
        menus = list(all_options)
        menus[site] = NO_NEW
        tag = "highest_incidence_candidate_removed20"
        result, plan = fixed(city, target, tag, menus=menus, seconds=seconds,
                             initial=np.where(np.arange(city.ns) == site, 0, baseline))
        result.update(site=site, certificate_incidence=flexible[0]["incidence"])
        record(city, tag, result, plan, target, menus=menus)


def frontier(city, seconds):
    original = city.path / "growth_onsite.json"
    if not original.exists():
        return
    boundary = json.loads(original.read_text(encoding="utf-8"))
    if not boundary["exact"] or boundary["endpoint"]["status"] != "optimal":
        return
    replay_seed(city)
    lam = Fraction(boundary["ratio"])
    budget = int(boundary["endpoint"]["objective"])
    design = np.load(city.path / boundary["endpoint"]["plan"])
    result = find_boundary(city, "joint", seconds, budget, (lam, Fraction(6, 5), design))
    write(city.path / "frontier_at_existing_saturation.json",
          dict(budget=budget, onsite=str(lam), joint=result["ratio"], exact=result["exact"],
               joint_upper=result["search_upper"]))


def access_restoration(city, seconds):
    historic = RESEARCH / "chapter6_20261114" / "outputs" / city.name
    replay_seed(city)
    source = json.loads((historic / "followup.json").read_text(encoding="utf-8"))["local_access_restoration"]
    lower = int(round(source["infeasible_multiplier"] * 10000))
    upper = int(round(source["feasible_multiplier"] * 10000))
    q = city.quotas * lower // 10000
    tq = contract(city.raw, Fraction(6, 5))
    _, reference = city.reference()
    tag = "targeted_access_restoration20"
    result, plan = fixed(city, tq, tag, quotas=q, restore_access=True, initial=reference, seconds=seconds)
    result.update(access_floor_multiplier=str(Fraction(lower, 10000)),
                  historical_upper_multiplier=str(Fraction(upper, 10000)),
                  objective_definition="Minimum total additional integer units of access proxy, excluding capital")
    actual = q.copy()
    for g, delta in result.get("quota_increment_by_group", {}).items():
        actual[g] += delta
    record(city, tag, result, plan, tq, quotas=actual)
    if plan is not None:
        follow = "capital_at_targeted_restoration20"
        best, used = fixed(city, tq, follow, quotas=actual, initial=plan, seconds=seconds)
        best["restoration_parent"] = tag
        record(city, follow, best, used, tq, quotas=actual)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="+", default=CITIES, choices=CITIES)
    parser.add_argument("--seconds", type=int, default=75)
    parser.add_argument("--stage", choices=("early", "right", "locations", "frontier", "access"), required=True)
    args = parser.parse_args()
    for name in args.cities:
        city = City(name)
        if args.stage == "early":
            presolve_portfolio(city, args.seconds)
        elif args.stage == "right":
            right_extra(city, args.seconds)
        elif args.stage == "locations":
            locations(city, args.seconds)
        elif args.stage == "frontier":
            frontier(city, args.seconds)
        else:
            access_restoration(city, args.seconds)


if __name__ == "__main__":
    main()
