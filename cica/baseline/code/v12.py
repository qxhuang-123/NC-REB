"""Four-city fixed-contract experiments on the frozen NC-REB network."""
import argparse
from collections import defaultdict
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
DESKTOP = ROOT.parent
RESEARCH = ROOT / "frozen"
OLD = ROOT / "growth_seeds"
sys.path.insert(0, str(ROOT.parent / "code"))
import gurobipy as gp
import numpy as np
from scipy.spatial import cKDTree
from oracle import LocalOracle
from certifier import Certifier

CITIES = ("shenzhen", "beijing", "shanghai", "chongqing")
EXPECTED = ((2395, 1475, 14514, 525), (3845, 2654, 20027, 527),
            (4400, 2784, 25156, 526), (4342, 3137, 19250, 525))
ONSITE = ((0, 0), (2, 5), (4, 8))
NEW = ((0, 0), (4, 13), (8, 23))
NO_NEW = ((0, 0),)


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    temporary = path.with_suffix(f"{path.suffix}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(.05 * (attempt + 1))


def finite(x):
    return float(x) if np.isfinite(x) and abs(x) < 1e80 else None


def contract(raw, ratio, right=False):
    scaled = raw * ratio.numerator
    q = ratio.denominator
    return np.where(raw > 0, scaled // q + 1, 0) if right else (scaled + q - 1) // q


class City:
    def __init__(self, name):
        self.name = name
        self.path = ROOT.parent / "outputs/management" / name
        self.path.mkdir(parents=True, exist_ok=True)
        self.archive = ROOT.parent / "data/inputs" / f"{name}.npz"
        with np.load(self.archive, allow_pickle=False) as data:
            days = data["times"].astype("datetime64[D]")
            dates = np.unique(days)
            split = dates[int(len(dates) * .7)]
            mask = days < split
            assert np.all(np.diff(days) >= np.timedelta64(0, "D"))
            demand = data["demand"]
            capacity = data["baseline_capacity"]
            assert np.all(np.isfinite(demand)) and np.all(demand >= 0) and np.all(demand == demand.astype(int))
            assert np.all(np.isfinite(capacity)) and np.all(capacity >= 0) and np.all(capacity == capacity.astype(int))
            self.raw = demand[mask].astype(np.int64)
            self.held = demand[~mask].astype(np.int64)
            self.n = len(data["coordinates_m"])
            self.cells = (data["cell_keys"] + .5) * 500
            self.coords = np.vstack([data["coordinates_m"], self.cells])
            train_capacity = capacity[mask].max(axis=0).astype(np.int64)
            self.meta = {
                "file": str(self.archive), "sha256": hashlib.sha256(self.archive.read_bytes()).hexdigest(),
                "fields": {key: {"shape": list(data[key].shape), "dtype": str(data[key].dtype)}
                           for key in data.files if key not in {"station_labels"}},
                "split_date": str(split), "rows": int(len(demand)), "design_rows": int(mask.sum()),
                "held_rows": int((~mask).sum()), "missing_demand_capacity_coords": 0,
                "solver": list(gp.gurobi.version()), "python": sys.version, "numpy": np.__version__,
            }
        assert np.isfinite(self.coords).all()
        self.nd = len(self.cells)
        self.ns = len(self.coords)
        self.base = np.r_[train_capacity, np.zeros(self.nd, dtype=np.int64)]
        _, self.groups = np.unique(np.floor(self.coords / 2000).astype(int), axis=0, return_inverse=True)
        totals = np.bincount(self.groups, weights=self.base).astype(np.int64)
        self.quotas = np.maximum(8, (totals + 1) // 2)
        self.group_members = [np.flatnonzero(self.groups == g).tolist() for g in range(len(totals))]
        self.edges = self.support(800)
        counts = (self.n, self.nd, sum(map(len, self.edges)), len(self.raw))
        assert counts == EXPECTED[CITIES.index(name)], counts
        self.meta["counts"] = counts
        self.meta["groups"] = len(totals)
        self.history = RESEARCH / f"four_methods_batch_20261109/jobs/{name}_CR-BBC"
        self.records = json.loads((self.history / "result.json").read_text(encoding="utf-8"))["records"]
        self.witnesses = json.loads((self.history / f"{name}_CRBBC/bottlenecks.json").read_text(encoding="utf-8"))
        self.seeds = sorted({tuple(sorted(w["demand_cells"])) for w in self.witnesses if w["demand_cells"]}
                            | {(i,) for i in range(self.nd)}, key=lambda s: (len(s), s))
        self.meta["historical_witnesses"] = len(self.witnesses)
        self.meta["unique_historical_supports_with_singletons"] = len(self.seeds)
        meta_file = self.path / "inputs.json"
        if meta_file.exists():
            assert json.loads(meta_file.read_text(encoding="utf-8"))["sha256"] == self.meta["sha256"]
        else:
            write(meta_file, self.meta)

    def support(self, radius, extra=None):
        coords = self.coords if extra is None else np.vstack([self.coords, extra])
        return cKDTree(coords).query_ball_point(self.cells, radius, return_sorted=True).tolist()

    def graph(self, edges=None):
        return dict(cap=self.base[:self.n], groups=self.groups, quotas=self.quotas,
                    edges=self.edges if edges is None else edges)

    def menus(self, policy="joint", upgrade=False):
        onsite = ONSITE + ((6, 12), (8, 16)) if upgrade else ONSITE
        return [onsite] * self.n + [NEW if policy == "joint" else NO_NEW] * self.nd

    def reference(self, pressure=120, policy="joint"):
        record = next(r for r in self.records if r["policy"] == policy and r["access_percent"] == 100
                      and r["pressure_percent"] == pressure and r["status"] == "optimal")
        return record, np.load(next(self.history.rglob(record["plan"]))).astype(np.int64)

    def costs(self, plan, menus):
        return np.array([dict(menu)[int(x)] for x, menu in zip(plan, menus)])

    def verify(self, plan, target, menus, quotas, edges):
        cost = self.costs(plan, menus)
        usage = np.bincount(self.groups, weights=plan, minlength=len(quotas)).astype(int)
        graph = self.graph(edges)
        _, metrics, worst, _ = Certifier(graph, cache=False).evaluate(plan, target)
        return dict(metrics, legal_access=bool(np.all(usage <= quotas)), total_cost=float(cost.sum()),
                    new_cost=float(cost[self.n:].sum()), onsite_count=int(np.count_nonzero(plan[:self.n])),
                    new_count=int(np.count_nonzero(plan[self.n:])), worst=worst)


def cut_data(city, supports, target, edges):
    for cells in supports:
        neighbors = sorted({j for i in cells for j in edges[i]})
        needs = target[:, cells].sum(axis=1)
        peak = int(np.argmax(needs))
        yield cells, neighbors, int(needs[peak] - city.base[neighbors].sum()), peak


def by_group(city, sites, maxima):
    groups = defaultdict(int)
    step = defaultdict(int)
    for j in sites:
        if maxima[j]:
            g = int(city.groups[j])
            groups[g] += int(maxima[j])
            step[g] = min(step.get(g, 4), 2 if j < city.n else 4)
    return groups, step


def capacity_bound(city, sites, maxima, quotas):
    totals, steps = by_group(city, sites, maxima)
    # With the tested menus each group attains every multiple of its step up to
    # its menu envelope. An existing site fills the 2-unit gaps of new menus.
    gains = {g: min(v, int(quotas[g]) // steps[g] * steps[g]) for g, v in totals.items()}
    return int(city.base[sites].sum()) + sum(gains.values()), gains


def model_setup(city, menus, quotas, seconds, tag, kind="total", budget=None, restore_access=False):
    model = gp.Model(tag)
    model.Params.OutputFlag = 0
    model.Params.Threads = 1
    model.Params.Seed = 0
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0
    model.Params.TimeLimit = seconds
    model.Params.FeasibilityTol = 1e-8
    model.Params.IntFeasTol = 1e-8
    choices = []
    gains = []
    capital = []
    for j, menu in enumerate(menus):
        nonzero = menu[1:]
        variables = [model.addVar(vtype=gp.GRB.BINARY, name=f"x{j}_{a}") for a, _ in nonzero]
        if variables:
            model.addConstr(gp.quicksum(variables) <= 1)
        choices.append(variables)
        gains.append(gp.quicksum(a * v for (a, _), v in zip(nonzero, variables)))
        capital.append(gp.quicksum(c * v for (_, c), v in zip(nonzero, variables)))
    restoration = model.addVars(len(quotas), vtype=gp.GRB.INTEGER, lb=0, name="quota_restoration") if restore_access else None
    for g, (q, members) in enumerate(zip(quotas, city.group_members)):
        model.addConstr(gp.quicksum(gains[j] for j in members) <= int(q) + (restoration[g] if restore_access else 0))
    total = gp.quicksum(capital)
    if budget is not None:
        model.addConstr(total <= budget)
    objective = gp.quicksum(capital[city.n:]) if kind == "new" else total
    model.setObjective(restoration.sum() if restore_access else objective, gp.GRB.MINIMIZE)
    return model, choices, gains


def set_start(choices, menus, plan):
    if plan is not None:
        for j, variables in enumerate(choices):
            for (gain, _), variable in zip(menus[j][1:], variables):
                variable.Start = int(gain == plan[j])


def recover(choices, menus, getter):
    flat = [variable for variables in choices for variable in variables]
    values = iter(getter(flat))
    return np.array([sum(gain for gain, _ in menu[1:] if next(values) > 0.5) for menu in menus], dtype=np.int64)


def state(model, tick):
    return dict(status={gp.GRB.OPTIMAL: "optimal", gp.GRB.INFEASIBLE: "infeasible",
                        gp.GRB.TIME_LIMIT: "time_limit", gp.GRB.SOLUTION_LIMIT: "feasible"}.get(
                            model.Status, f"solver_{model.Status}"),
                solver_status=int(model.Status), seconds=time.perf_counter() - tick,
                bound=finite(model.ObjBound), objective=finite(model.ObjVal) if model.SolCount else None,
                gap=finite(model.MIPGap) if model.SolCount else None, nodes=float(model.NodeCount))


def fixed(city, target, tag, *, menus=None, quotas=None, edges=None, supports=None, seconds=60,
          initial=None, kind="total", mode="full", feasible_only=False, budget=None,
          lock_new=None, floor=None, restore_access=False):
    tick = time.perf_counter()
    menus = city.menus() if menus is None else menus
    quotas = city.quotas if quotas is None else quotas
    edges = city.edges if edges is None else edges
    supports = city.seeds if supports is None else supports
    maximum = np.array([menu[-1][0] for menu in menus], dtype=np.int64)
    graph = city.graph(edges)
    rows = list(cut_data(city, supports, target, edges)) if mode != "pooled" else []
    blockers = []
    for cells, sites, rhs, t in ([] if restore_access else rows):
        if rhs <= 0:
            continue
        bound, study = capacity_bound(city, sites, maximum, quotas)
        demand = int(target[t, cells].sum())
        if demand > bound:
            blockers.append(dict(cells=list(cells), sites=sites, time_index=t, demand=demand, capacity=bound,
                                 deficit=demand - bound, no_access_capacity=int((city.base + maximum)[sites].sum()),
                                 binding_groups=[g for g, v in study.items()
                                                 if v < sum(maximum[j] for j in sites if city.groups[j] == g)]))
    if blockers:
        return dict(status="infeasible", proof="policy_wide_spatial_cut", blockers=blockers,
                    seconds=time.perf_counter() - tick), None
    oracle = LocalOracle(graph, cache=True, prepared_tree=True) if mode == "full" else None
    if oracle:
        bad, _, _, witnesses = oracle.check(maximum, target, stop_first=True)
        if bad:
            w = witnesses[0]
            city.seeds = sorted(set(city.seeds) | {tuple(sorted(w["demand_cells"]))}, key=lambda s: (len(s), s))
            return dict(status="infeasible", proof="maximum_menu_even_without_access", blockers=[w],
                        seconds=time.perf_counter() - tick), None
    model, choices, gains = model_setup(city, menus, quotas, seconds, tag, kind, budget, restore_access)
    if lock_new is not None:
        for j in range(city.n, city.ns):
            model.addConstr(gains[j] == int(lock_new[j]))
    if floor is not None:
        for j in np.flatnonzero(floor):
            model.addConstr(gains[j] >= int(floor[j]))
    model.addConstr(gp.quicksum(gains) >= int(target.sum(axis=1).max() - city.base.sum()))
    seed_rhs = {}
    for _, sites, rhs, _ in rows:
        if rhs > 0:
            key = tuple(j for j in sites if maximum[j])
            seed_rhs[key] = max(rhs, seed_rhs.get(key, 0))
    for sites, rhs in seed_rhs.items():
        model.addConstr(gp.quicksum(gains[j] for j in sites) >= rhs)
    set_start(choices, menus, initial)
    errors = []
    separated = {}

    def separate(model, where):
        if where != gp.GRB.Callback.MIPSOL:
            return
        try:
            plan = recover(choices, menus, model.cbGetSolution)
            _, _, _, witnesses = oracle.check(plan, target, stop_first=True)
            for witness in witnesses:
                cells = tuple(sorted(witness["demand_cells"]))
                sites = witness["supply_indices"]
                rhs = int(target[:, cells].sum(axis=1).max() - city.base[sites].sum())
                model.cbLazy(gp.quicksum(gains[j] for j in sites) >= rhs)
                separated[cells] = rhs
        except Exception as exc:
            errors.append(repr(exc))
            model.terminate()

    if feasible_only:
        model.Params.SolutionLimit = 1
    model.Params.TimeLimit = max(.1, seconds - (time.perf_counter() - tick))
    if oracle:
        model.Params.LazyConstraints = 1
        model.optimize(separate)
    else:
        model.optimize()
    if errors:
        raise RuntimeError(errors)
    result = state(model, tick)
    plan = recover(choices, menus, lambda vs: model.getAttr("X", vs)) if model.SolCount else None
    result.update(tag=tag, seeded_cuts=len(seed_rhs), separated_supports=[list(s) for s in separated],
                  mode=mode, capital_budget=budget)
    if restore_access and plan is not None:
        usage = np.bincount(city.groups, weights=plan, minlength=len(quotas)).astype(int)
        excess = np.maximum(0, usage - quotas)
        result["quota_increment_by_group"] = {int(g): int(excess[g]) for g in np.flatnonzero(excess)}
        result["feasible_quota_total"] = int(excess.sum())
        if result["status"] == "optimal":
            assert abs(result["objective"] - excess.sum()) < 1e-6
    if result["status"] == "infeasible":
        result["proof"] = "infeasible_integer_master_with_valid_original_graph_cuts"
    if plan is not None and oracle:
        assert not oracle.check(plan, target, stop_first=True)[0]
    city.seeds = sorted(set(city.seeds) | separated.keys(), key=lambda s: (len(s), s))
    model.dispose()
    return result, plan


def record(city, tag, result, plan, target=None, menus=None, quotas=None, edges=None):
    if target is not None:
        result["demand_sha256"] = hashlib.sha256(np.asarray(target, dtype="<i8").tobytes()).hexdigest()
        result["contract_periods"] = int(len(target))
    if plan is not None:
        np.save(city.path / f"{tag}.npy", plan)
        result["plan"] = f"{tag}.npy"
        result["plan_sha256"] = hashlib.sha256(np.asarray(plan, dtype="<i8").tobytes()).hexdigest()
        if target is not None:
            result["original_graph_audit"] = city.verify(
                plan, target, city.menus() if menus is None else menus,
                city.quotas if quotas is None else quotas, city.edges if edges is None else edges)
    write(city.path / f"{tag}.json", result)
    audit = result.get("original_graph_audit", {})
    print(city.name, tag, result.get("status", ""), result.get("objective", ""),
          result.get("bound", ""), audit.get("unmet_periods", ""), flush=True)


def portfolio(city, target, reference, seconds, tag="portfolio", support_pool=None):
    tick = time.perf_counter()
    pure = city.menus("onsite")
    max_r = np.array([menu[-1][0] for menu in pure])
    refcost = city.costs(reference, city.menus())
    drows = list(cut_data(city, city.seeds if support_pool is None else support_pool, target, city.edges))
    positive = []
    unique = {}
    for cells, sites, rhs, t in drows:
        cap, group_gain = capacity_bound(city, sites, max_r, city.quotas)
        req = int(target[t, cells].sum())
        deficit = req - cap
        if deficit <= 0:
            continue
        new = [j for j in sites if j >= city.n]
        units = (deficit + 3) // 4
        # The cheaper 8-unit option dominates two separate 4-unit options.
        standalone = (units // 2) * 23 + (units % 2) * 13
        assert reference[new].sum() >= deficit and refcost[new].sum() >= standalone
        positive.append(dict(cells=list(cells), sites=new, period=t, demand=req, upper=cap,
                             deficit=deficit, standalone=standalone, returned_capacity=int(reference[new].sum()),
                             returned_capital=int(refcost[new].sum()),
                             exceedance_periods=np.flatnonzero(target[:, cells].sum(axis=1) > cap).tolist(),
                             group_gain=group_gain, new_site_menu=NEW))
        key = tuple(new)
        unique[key] = max(deficit, unique.get(key, 0))
    result = dict(sampled_supports=len(drows), historical_witnesses=len(city.witnesses),
                  positive_supports=len(positive), unique_new_neighborhoods=len(unique),
                  max_single=max((w["standalone"] for w in positive), default=0),
                  invalid_naive_sum=sum(w["standalone"] for w in positive),
                  reference_new_cost=int(refcost[city.n:].sum()),
                  reference_total=int(refcost.sum()), witnesses=positive,
                  new_support_overlap=sum(map(len, unique)) - len(set().union(*map(set, unique))),
                  selection_scope=tag)
    choices_for_replay = {}
    specifications = (
        ("cover_free", [NO_NEW] * city.n + [NEW] * city.nd, np.full_like(city.quotas, 10**6)),
        ("cover_access", [NO_NEW] * city.n + [NEW] * city.nd, city.quotas),
        ("shared_cut_projection", city.menus(), city.quotas),
    )
    for name, menus, quotas in specifications:
        model, choices, gains = model_setup(city, menus, quotas, seconds, name, "new")
        constraints = []
        if name == "shared_cut_projection":
            for _, sites, rhs, _ in drows:
                if rhs > 0:
                    constraints.append(model.addConstr(gp.quicksum(gains[j] for j in sites) >= rhs))
        else:
            for sites, rhs in unique.items():
                constraints.append(model.addConstr(gp.quicksum(gains[j] for j in sites) >= rhs))
        set_start(choices, menus, reference)
        model.optimize()
        entry = state(model, tick)
        plan = recover(choices, menus, lambda vs: model.getAttr("X", vs)) if model.SolCount else None
        if entry["status"] == "optimal":
            assert entry["objective"] <= result["reference_new_cost"] + 1e-6
        if name == "cover_access" and plan is not None and tag == "portfolio":
            entry["leave_one_out"] = []
            entry["binding_sites"] = np.flatnonzero(plan).tolist()
            used = np.bincount(city.groups, weights=plan, minlength=len(city.quotas))
            entry["binding_groups"] = np.flatnonzero((used > 0) & (used == quotas)).tolist()
            for (sites, rhs), con in zip(unique.items(), constraints):
                if len(unique) > 150:
                    break
                model.remove(con)
                model.Params.TimeLimit = min(seconds, 4)
                model.optimize()
                drop = entry["objective"] - model.ObjVal if model.Status == gp.GRB.OPTIMAL else None
                entry["leave_one_out"].append(dict(sites=list(sites), rhs=rhs, objective_drop=drop))
                model.addConstr(gp.quicksum(gains[j] for j in sites) >= rhs)
        model.dispose()
        if plan is not None:
            choices_for_replay[name] = plan
            entry["audit"] = city.verify(plan, target, city.menus(), city.quotas, city.edges)
            name_on_disk = name if tag == "portfolio" else f"{tag}_{name}"
            np.save(city.path / f"{name_on_disk}.npy", plan)
        result[name] = entry
    write(city.path / f"{tag}.json", result)
    return result, choices_for_replay


def main_capital(city, seconds):
    target = contract(city.raw, Fraction(6, 5))
    source, plan = city.reference()
    audit = city.verify(plan, target, city.menus(), city.quotas, city.edges)
    assert audit["unmet_periods"] == 0 and audit["legal_access"] and audit["total_cost"] == source["cost"]
    record(city, "reference20", {"status": "certified_saved_optimum", "objective": source["cost"],
                                 "source": str(city.history / "result.json"), "source_record": source,
                                 "holdout_audit": city.verify(plan, contract(city.held, Fraction(6, 5)),
                                                             city.menus(), city.quotas, city.edges)}, plan, target)
    # Generate policy-wide original-site diagnostics from every full design period.
    envelope = np.r_[np.full(city.n, 4, dtype=np.int64), np.zeros(city.nd, dtype=np.int64)]
    _, _, _, original_failures = Certifier(city.graph(), cache=False).evaluate(envelope, target)
    city.seeds = sorted(set(city.seeds) | {tuple(sorted(w["demand_cells"])) for w in original_failures},
                        key=lambda s: (len(s), s))
    write(city.path / "onsite_envelope_cuts20.json", original_failures)
    result, covers = portfolio(city, target, plan, seconds)
    print(city.name, "portfolio", result["positive_supports"], result["max_single"],
          result["cover_access"]["objective"], result["shared_cut_projection"]["objective"],
          result["reference_new_cost"], flush=True)
    menus = city.menus()
    for tag, naive_target, mode in (
        ("pooled20", target, "pooled"),
        ("peak20", target[[int(target.sum(axis=1).argmax())]], "full"),
    ):
        result, trial = fixed(city, naive_target, tag, seconds=seconds, initial=plan, mode=mode)
        record(city, tag, result, trial, target)
    # A deterministic local heuristic: cover the currently deficient cells with
    # the largest local gain per cost, then project each choice onto the legal menu.
    trial = np.zeros(city.ns, dtype=np.int64)
    avail = city.quotas.copy()
    maxima = target.max(axis=0)
    for i in sorted(range(city.nd), key=lambda i: (-int(maxima[i]), i)):
        sites = city.edges[i]
        deficit = int(maxima[i] - (city.base + trial)[sites].sum())
        while deficit > 0:
            options = []
            for j in sites:
                current = int(trial[j])
                existing_cost = dict(menus[j])[current]
                for gain, cost in menus[j]:
                    delta = gain - current
                    if 0 < delta <= avail[city.groups[j]]:
                        options.append((Fraction(cost - existing_cost, min(delta, deficit)), j, gain, delta))
            if not options:
                break
            _, j, gain, delta = min(options)
            trial[j] = gain
            avail[city.groups[j]] -= delta
            deficit -= delta
    record(city, "local_greedy20", {"status": "constructed"}, trial, target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="+", default=CITIES, choices=CITIES)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    for name in args.cities:
        print("START", name, flush=True)
        main_capital(City(name), args.seconds)


if __name__ == "__main__":
    main()
