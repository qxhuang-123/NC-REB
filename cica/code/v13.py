"""Shared access projection and policy recovery on the frozen V12 networks."""
import argparse
from collections import defaultdict
from copy import copy
from fractions import Fraction
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "baseline"
sys.path.insert(0, str(BASE / 'code'))
from v12 import (CITIES, NEW, NO_NEW, City, Certifier, LocalOracle, capacity_bound,
                 contract, cut_data, finite, gp, np, recover, set_start, state, write)


def old(city, name):
    return json.loads((BASE / "results" / city.name / f"{name}.json").read_text(encoding="utf-8"))


def old_plan(city, name):
    return np.load(BASE / "results" / city.name / f"{name}.npy")


def prepare(name):
    city = City(name)
    city.path = ROOT / "outputs/management" / name
    city.path.mkdir(exist_ok=True, parents=True)
    import shutil
    for source in (ROOT / "results" / name).iterdir():
        if source.is_file() and source.suffix in (".json", ".npy", ".npz"):
            destination = city.path / source.name
            if not destination.exists():
                shutil.copy2(source, destination)
    witness = old(city, "onsite_envelope_cuts20")
    v12 = old(city, "portfolio")
    city.seeds = sorted(set(city.seeds) | {tuple(x["demand_cells"]) for x in witness}
                        | {tuple(x["cells"]) for x in v12["witnesses"]},
                        key=lambda s: (len(s), s))
    return city


def prepared_rows(city, target, edges, pool):
    return [(s, n, (rhs + 1) // 2, t, rhs) for s, n, rhs, t in cut_data(city, pool, target, edges)
            if rhs > 0]


def solve(city, target, tag, *, menus=None, quota=None, edges=None, pool=None, mode="full",
          objective="new", warm=None, access_price=None, capex_budget=None, floor_plan=None, seconds=60):
    """Modes L0, LA, LC, Llam, LJ, full. LC and Llam eliminate integer original choices."""
    tick = time.perf_counter()
    menus = city.menus() if menus is None else menus
    quota = city.quotas if quota is None else quota
    edges = city.edges if edges is None else edges
    maximum = np.array([m[-1][0] for m in menus], dtype=np.int64)
    assert np.all(maximum % 2 == 0)
    original = np.r_[maximum[:city.n], np.zeros(city.ns - city.n, dtype=np.int64)]
    pool = city.seeds if pool is None else pool
    rows = prepared_rows(city, target, edges, pool)
    oracle = None
    if mode == "full":
        for cells, sites, _, t, rhs in rows:
            limit = int((city.base+maximum)[sites].sum()) if access_price is not None \
                else capacity_bound(city, sites, maximum, quota)[0]
            if target[t, cells].sum() > limit:
                witness = dict(cells=list(cells), sites=sites, time=t, demand=int(target[t, cells].sum()),
                               capacity=int(limit), free_menu_capacity=int((city.base + maximum)[sites].sum()))
                return dict(status="mathematical_infeasible", witness=witness, seconds=time.perf_counter()-tick), None
        oracle = LocalOracle(city.graph(edges), cache=True, prepared_tree=True)
        bad, _, _, evidence = oracle.check(maximum, target, stop_first=True)
        if bad:
            return dict(status="mathematical_infeasible", witness=evidence[0],
                        seconds=time.perf_counter()-tick, reason="unlimited_access_menu_envelope"), None
    model = gp.Model(tag)
    model.Params.OutputFlag = 0
    model.Params.Threads = 1
    model.Params.Seed = 0
    model.Params.MIPGap = 0
    model.Params.MIPGapAbs = 0
    model.Params.FeasibilityTol = 1e-8
    model.Params.IntFeasTol = 1e-8
    model.Params.TimeLimit = seconds
    explicit_original = mode in ("LJ", "full", "LCoin")
    laminar_original = mode == "Llam"
    active_menus = [m if j >= city.n or explicit_original else NO_NEW for j, m in enumerate(menus)]
    gp_sum = gp.quicksum
    decisions = []
    gain = []
    capex = []
    for j, menu in enumerate(active_menus):
        slots = [model.addVar(vtype=gp.GRB.BINARY) for _ in menu[1:]]
        if slots:
            model.addConstr(gp_sum(slots) <= 1)
        decisions.append(slots)
        if laminar_original and j < city.n:
            gain.append(model.addVar(lb=0, ub=int(maximum[j])//2))
        else:
            gain.append(gp_sum(v * (a//2) for (a, _), v in zip(menu[1:], slots)))
        capex.append(gp_sum(v * c for (_, c), v in zip(menu[1:], slots)))
    if floor_plan is not None:
        if mode not in ('LJ', 'full') and any(floor_plan[:city.n]):
            raise ValueError('An original-site retrofit floor needs explicit engineering variables.')
        for j in np.flatnonzero(floor_plan):
            model.addConstr(2*gain[j] >= int(floor_plan[j]))
    r = model.addVars(len(quota), lb=0, vtype=gp.GRB.INTEGER) if access_price is not None else None
    used_new = [gp_sum(gain[j] for j in members if j >= city.n) for members in city.group_members]
    used = [gp_sum(gain[j] for j in members) for members in city.group_members]
    remaining = [int(q)//2 - used_new[g] for g, q in enumerate(quota)]
    if mode != "L0":
        for g, q in enumerate(quota):
            # An odd base quota matters when buying an odd unit of extra access.
            model.addConstr(2*used[g] <= int(q) + (r[g] if r is not None else 0))
    if capex_budget is not None:
        model.addConstr(gp_sum(capex) <= capex_budget)
    if objective == "access":
        model.setObjective(r.sum(), gp.GRB.MINIMIZE)
    else:
        model.setObjective(gp_sum(capex[city.n:] if objective == "new" else capex)
                           + (r.sum()*access_price if r is not None else 0), gp.GRB.MINIMIZE)
    if mode in ("Llam", "Lsep"):
        chosen = laminar_indices([frozenset(j for j in n if original[j]) for _, n, _, _, _ in rows])
    else:
        chosen = set(range(len(rows)))
    original_supports = [frozenset(j for j in n if original[j]) for _,n,_,_,_ in rows]
    if mode == 'Lsep':
        if access_price is not None:
            raise ValueError('Lsep uses fixed access quotas.')
        from laminar_projection import packed_flow
        claimed = []
        physical = [int(a)//2 for a in original[:city.n]]
    for i, (_, n, rhs, _, _) in enumerate(rows):
        b = [j for j in n if j >= city.n and maximum[j]]
        if mode in ("L0", "LA"):
            add = (capacity_bound(city, n, original, quota)[0] - int(city.base[n].sum()))//2
            if rhs > add:
                model.addConstr(gp_sum(gain[j] for j in b) >= rhs-add)
        elif mode in ("LC", "Lsep") or (mode == "Llam" and i not in chosen):
            by_group = defaultdict(int)
            for j in n:
                if original[j]:
                    by_group[int(city.groups[j])] += int(original[j])//2
            aux = []
            for g, m in by_group.items():
                aux.append(model.addVar(lb=0, ub=m))
                model.addConstr(aux[-1] <= remaining[g])
            model.addConstr(gp_sum(aux) + gp_sum(gain[j] for j in b) >= rhs)
        else:
            model.addConstr(gp_sum(gain[j] for j in n if maximum[j]) >= rhs)
    if mode == "full":
        model.addConstr(gp_sum(gain) >= max(0, (int(target.sum(axis=1).max()-city.base.sum())+1)//2))
    if warm is not None:
        set_start(decisions, active_menus, warm)
        if r is not None:
            pre = np.bincount(city.groups, weights=warm, minlength=len(quota))
            for g, add in enumerate(np.maximum(pre-quota, 0)):
                r[g].Start = int(add)
    generated = {}
    failures = []

    def separate(m, where):
        if where != gp.GRB.Callback.MIPSOL:
            return
        try:
            plan = recover(decisions, active_menus, m.cbGetSolution)
            if mode == 'Lsep':
                used_b = np.bincount(city.groups, weights=plan, minlength=len(quota)).astype(int)
                remaining_b = (quota-used_b)//2
                if any(remaining_b < 0):
                    return
                data = [(original_supports[i], rhs-int(plan[n].sum())//2)
                        for i,(_,n,rhs,_,_) in enumerate(rows) if i in chosen]
                result = packed_flow(physical,city.groups,remaining_b,data)
                if not result['feasible']:
                    row_data = []
                    for original_row in result['original_rows']:
                        sites, residual = frozenset(original_row['sites']), original_row['residual']
                        row_data.append(next((cells,n,rhs,period) for i,(cells,n,rhs,period,_) in enumerate(rows)
                                             if i in chosen and original_supports[i]==sites
                                             and rhs-int(plan[n].sum())//2==residual))
                    union = set().union(*(a['sites'] for a in result['original_rows']))
                    groups = {g['group'] for g in result['groups'] if g['residual'] <= g['menu_capacity']}
                    adjustment = sum(physical[j] for j in union if city.groups[j] not in groups)
                    cut_rhs = sum(rhs for _,_,rhs,_ in row_data)-adjustment-sum(int(quota[g])//2 for g in groups)
                    new_counts = defaultdict(int)
                    for _,n,_,_ in row_data:
                        for j in n:
                            if j>=city.n:
                                new_counts[j] += 1
                    for g in groups:
                        for j in city.group_members[g]:
                            if j>=city.n:
                                new_counts[j] -= 1
                    assert sum(a*int(plan[j])//2 for j,a in new_counts.items()) < cut_rhs
                    m.cbLazy(gp_sum(a*gain[j] for j,a in new_counts.items() if a) >= cut_rhs)
                    claimed.append(dict(cells=[list(c) for c,_,_,_ in row_data], groups=sorted(groups),
                                        rhs=cut_rhs, negative_coefficients=sum(a<0 for a in new_counts.values())))
                return
            _, _, _, witnesses = oracle.check(plan, target, stop_first=True)
            for w in witnesses:
                s = tuple(sorted(w["demand_cells"]))
                n = w["supply_indices"]
                rhs = (int(target[:, s].sum(axis=1).max() - city.base[n].sum())+1)//2
                m.cbLazy(gp_sum(gain[j] for j in n) >= rhs)
                generated[s] = rhs
        except Exception as exc:
            failures.append(repr(exc))
            m.terminate()

    model.Params.TimeLimit = max(.1, seconds-(time.perf_counter()-tick))
    if oracle is None and mode != "Lsep":
        model.optimize()
    else:
        model.Params.LazyConstraints = 1
        model.optimize(separate)
    if failures:
        raise RuntimeError(failures)
    result = state(model, tick)
    result.update(mode=mode, n_pool=len(rows), n_laminar=len(chosen) if mode in ("Llam", "Lsep") else None,
                  lazy_supports=[list(s) for s in generated], minutes_limit=seconds/60)
    if mode == 'Lsep':
        result['projected_cuts'] = claimed
    plan = None
    if model.SolCount:
        plan = recover(decisions, active_menus, lambda vs: model.getAttr("X", vs))
        val = city.costs(plan, menus)
        by_quota = np.bincount(city.groups, weights=plan, minlength=len(quota)).astype(int)
        inc = np.maximum(0, by_quota - quota) if r is not None else np.zeros(len(quota), dtype=int)
        result.update(new_capital=float(val[city.n:].sum()), original_capital=float(val[:city.n].sum()),
                      access_units=int(inc.sum()), access_groups={int(g): int(inc[g]) for g in np.flatnonzero(inc)})
        if oracle:
            audit = city.verify(plan, target, menus, quota+inc, edges)
            assert not audit["unmet_periods"] and audit["legal_access"], (tag, audit)
            result["original_graph"] = audit
        np.save(city.path / f"{tag}.npy", plan)
        result["plan"] = f"{tag}.npy"
    model.dispose()
    return result, plan


def laminar_indices(sets):
    """Choose a deterministic laminar subfamily, preserving duplicate sets."""
    family = []
    result = set()
    lookup = set()
    for i in sorted(range(len(sets)), key=lambda k: (len(sets[k]), k)):
        s = sets[i]
        if not s or s in lookup:
            result.add(i)
            continue
        if not any((s & a) and not (s <= a or a <= s) for a in family):
            family.append(s)
            lookup.add(s)
            result.add(i)
    return result


def save(city, name, result):
    write(city.path / f"{name}.json", result)
    print(city.name, name, result.get("status"), result.get("objective"), result.get("bound"), flush=True)


def tight_quota(city):
    rec = old(city, "targeted_access_restoration20")
    a = Fraction(rec["access_floor_multiplier"])
    q = city.quotas*a.numerator//a.denominator
    for key, v in rec["quota_increment_by_group"].items():
        q[int(key)] += v
    return q


def layer_batch(city, seconds):
    target = contract(city.raw, Fraction(6, 5))
    ref = old_plan(city, "reference20")
    must = {r["site"] for r in old(city, "investments_location_necessity20") if r["proven_necessary"]}
    standard = city.menus()
    priced = [m if j < city.n else tuple((a, c*2) for a, c in m) for j, m in enumerate(standard)]
    thin = [m if j < city.n or j in must or j % 2 == 0 else NO_NEW for j, m in enumerate(standard)]
    alt_menu = [((0, 0), (2, 5)) if j < city.n else m for j, m in enumerate(standard)]
    pool_single = [(i,) for i in range(city.nd)]
    low_q = tight_quota(city)
    protocol = [
        ("baseline", standard, city.quotas, city.seeds, ref),
        ("tight_access", standard, low_q, city.seeds, old_plan(city, "capital_at_targeted_restoration20")),
        ("higher_new_cost", priced, low_q, city.seeds, ref),
        ("thinner_candidates", thin, low_q, city.seeds, ref),
        ("onsite_2_limit", alt_menu, city.quotas, city.seeds, None),
        ("singletons_tight", standard, low_q, pool_single, ref),
    ]
    for case, menus, quota, pool, warm in protocol:
        result = {}
        for stage in ("L0", "LA", "LC", "Llam", "LJ", "full"):
            target_file = city.path / f"layers_{case}_{stage}.json"
            if target_file.exists():
                result[stage] = json.loads(target_file.read_text(encoding="utf-8"))
                continue
            tag = f"layers_{case}_{stage}"
            entry, plan = solve(city, target, tag, menus=menus, quota=quota, pool=pool,
                                mode=stage, warm=warm, seconds=seconds)
            save(city, tag, entry)
            result[stage] = entry
        write(city.path / f"layers_{case}.json", result)


def envelope(city, seconds):
    y = contract(city.raw, Fraction(6, 5))
    all_peaks = y.max(axis=0)
    sites = []
    trial = old_plan(city, "reference20")
    cover = city.base + trial
    for cells, n, _, t in cut_data(city, city.seeds, y, city.edges):
        d = int(y[t, cells].sum())
        peak_sum = int(all_peaks[list(cells)].sum())
        sites.append(dict(cells=list(cells), true_peak=d, sum_local_peaks=peak_sum, epoch=t,
                          slack=int(cover[n].sum()-d)))
    nominal = int(y.sum(axis=1).max())
    asynchronous = int(all_peaks.sum())
    result = dict(total_peak=nominal, sum_grid_peaks=asynchronous, n_supports=len(sites),
                  multi_grid_strict=sum(len(x["cells"]) > 1 and x["sum_local_peaks"] > x["true_peak"] for x in sites),
                  n_tight=sum(x["slack"] == 0 for x in sites), supports=sites)
    menus = city.menus()
    cap, plan = solve(city, all_peaks[None, :], "artificial_peak_capital", menus=menus, objective="total",
                      seconds=seconds)
    save(city, "artificial_peak_capital", cap)
    result["artificial_peak_capital"] = cap
    # Independently test the imposed artificial contract on both the observed
    # optimum and an unlimited-access maximum menu engineering envelope.
    graph = Certifier(city.graph(), cache=False)
    result["reference_artificial_deficit"] = int(graph.one(trial, all_peaks)[0])
    result["unlimited_menu_artificial_deficit"] = int(graph.one(
        np.array([m[-1][0] for m in menus], dtype=np.int64), all_peaks)[0])
    write(city.path / "envelope.json", result)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", required=True, choices=CITIES)
    ap.add_argument("--stage", required=True, choices=["layers", "envelope"])
    ap.add_argument("--seconds", type=int, default=60)
    args = ap.parse_args()
    city = prepare(args.city)
    if args.stage == "layers":
        layer_batch(city, args.seconds)
    else:
        envelope(city, args.seconds)


if __name__ == "__main__":
    main()
