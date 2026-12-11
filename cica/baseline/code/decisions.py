"""Independent audits of intervention, robustness, and investment baselines."""
import argparse
from fractions import Fraction
import time

from growth import replay_seed
from v12 import (CITIES, City, contract, fixed, record, write, capacity_bound, cut_data,
                 finite, gp, np)
from scipy.sparse import coo_matrix, eye, hstack, vstack


def query(city, target, name, seconds, **options):
    menus = options.get("menus")
    quotas = options.get("quotas")
    edges = options.get("edges")
    result, plan = fixed(city, target, name, seconds=seconds, **options)
    record(city, name, result, plan, target, menus=menus, quotas=quotas, edges=edges)
    return result, plan


def investments(city, target, ref, seconds):
    query(city, target, "minimum_new20", seconds, initial=ref, kind="new")
    raw = city.path / "cover_access.npy"
    if raw.exists():
        cover = np.load(raw)
        query(city, target, "cover_location_completion20", seconds, initial=ref, lock_new=cover)
        query(city, target, "cover_noncancelable_completion20", seconds, initial=ref, floor=cover)
    for base in ("peak20", "local_greedy20"):
        path = city.path / f"{base}.npy"
        if path.exists():
            query(city, target, f"{base}_repair", seconds, initial=ref, floor=np.load(path))


def migration(raw, ratio, hotspot, weight):
    baseline = contract(raw, ratio)
    added = baseline - raw
    w = np.ones(raw.shape[1], dtype=np.int64)
    w[hotspot] = weight.numerator
    w[np.logical_not(np.isin(np.arange(raw.shape[1]), hotspot))] = weight.denominator
    result = raw.copy()
    for t, row in enumerate(added):
        z = row * w
        if not row.sum():
            continue
        numerator = z * row.sum()
        whole, remain = np.divmod(numerator, z.sum())
        rem = int(row.sum() - whole.sum())
        whole[np.argsort(-remain, kind="stable")[:rem]] += 1
        result[t] += whole
    assert np.array_equal(result.sum(axis=1), baseline.sum(axis=1))
    return result


def robustness(city, target, ref, seconds):
    hotspot = np.argsort(-city.raw.sum(axis=0), kind="stable")[:int(np.ceil(.1 * city.nd))]
    for name, weight in [("mild", Fraction(5, 4)), ("strong", Fraction(4))]:
        shifted = migration(city.raw, Fraction(6, 5), hotspot, weight)
        held = migration(city.held, Fraction(6, 5), hotspot, weight)
        np.savez_compressed(city.path / f"migration_{name}_contracts.npz", train=shifted, holdout=held, hotspots=hotspot)
        result, plan = query(city, shifted, f"migration_{name}", seconds, initial=ref)
        both = np.vstack([target, shifted])
        if result["status"] == "infeasible":
            joint, simultaneous = dict(status="infeasible", proof="contains_infeasible_shifted_contract"), None
            record(city, f"migration_{name}_joint", joint, None, both)
        else:
            joint, simultaneous = query(city, both, f"migration_{name}_joint", seconds, initial=ref)
        menus = city.menus()
        checks = {key: {"train_shifted": city.verify(p, shifted, menus, city.quotas, city.edges),
                        "held_shifted": city.verify(p, held, menus, city.quotas, city.edges),
                        "train_proportional": city.verify(p, target, menus, city.quotas, city.edges)}
                  for key, p in (("proportional", ref), ("shifted", plan), ("joint", simultaneous))
                  if p is not None}
        premium = None
        if result["status"] == joint["status"] == "optimal":
            premium = joint["objective"] - max(result["objective"], city.costs(ref, menus).sum())
        write(city.path / f"migration_{name}_summary.json",
              dict(hotspot_weight=str(weight), premium=premium, evaluations=checks))

    for radius in (600, 1000):
        edges = city.support(radius)
        result, _ = query(city, target, f"radius{radius}_20", seconds, edges=edges, initial=ref)
        maximum = np.r_[np.full(city.n, 4), np.zeros(city.nd, dtype=int)]
        positives = []
        for cells, sites, rhs, t in cut_data(city, city.seeds, target, edges):
            if rhs > 0:
                ub, _ = capacity_bound(city, sites, maximum, city.quotas)
                demand = int(target[t, cells].sum())
                if demand > ub:
                    positives.append(dict(cells=list(cells), time_index=t, deficit=demand - ub))
        write(city.path / f"radius{radius}_screen.json", dict(radius=radius, edges=sum(map(len, edges)),
                                                            positive_supports=positives))
    for rho in (Fraction(1, 2), Fraction(3, 4), Fraction(5, 4), Fraction(3, 2)):
        menus = city.menus()
        # Solve with integer fourfold costs. Expose the divisor in raw output.
        menus = [tuple((a, 4 * c if j < city.n else int(4 * rho * c)) for a, c in menu)
                 for j, menu in enumerate(menus)]
        tag = f"price_{rho.numerator}_{rho.denominator}_20"
        result, plan = fixed(city, target, tag, menus=menus, seconds=seconds, initial=ref)
        result.update(capital_scale=4, new_price_multiplier=str(rho))
        record(city, tag, result, plan, target, menus=menus)
    # Temporal blocking establishes candidate stability without treating rows as iid.
    stable = {}
    slices = np.array_split(np.arange(len(target)), 3)
    for k, indices in enumerate(slices):
        tag = f"temporal_block{k + 1}_20"
        result, p = query(city, target[indices], tag, seconds, initial=ref)
        if p is not None:
            stable[tag] = {"design_indices": [int(indices[0]), int(indices[-1])],
                           "other_blocks": [city.verify(p, target[test], city.menus(), city.quotas, city.edges)
                                            for test in slices],
                           "exploratory_held": city.verify(p, contract(city.held, Fraction(6, 5)),
                                                           city.menus(), city.quotas, city.edges)}
    write(city.path / "temporal_evaluation.json", stable)


def individual_hours(city, target, seconds):
    """Solve one explicit link-flow MILP per hour with compatible site menus."""
    start = time.perf_counter()
    plans = []
    details = []
    _, reference = city.reference()
    cached = {}
    for t, row in enumerate(target):
        key = row.tobytes()
        if key not in cached:
            cached[key] = optimize_hour(city, row, reference, seconds)
        result, plan = cached[key]
        details.append(dict(result, t=t))
        plans.append(plan)
        if (t + 1) % 50 == 0:
            print(city.name, f"hours {t + 1}/{len(target)}", flush=True)
    picks = np.vstack(plans)
    np.savez_compressed(city.path / "hourly20_all.npz", gains=picks)
    write(city.path / "hourly20_solver_records.json", details)
    stitched = picks.max(axis=0)
    audit = city.verify(stitched, target, city.menus(), city.quotas, city.edges)
    assert audit["unmet_periods"] == 0
    used = np.bincount(city.groups, weights=stitched, minlength=len(city.quotas)).astype(int)
    note = dict(status="constructed", optimum_hours=sum(r["status"] == "optimal" for r in details),
                distinct_rows=len(cached), seconds=time.perf_counter() - start,
                quota_excess=int(np.maximum(used - city.quotas, 0).sum()),
                exceeding_groups=int(np.sum(used > city.quotas)))
    # Infeasible union is meaningful: it cannot be repaired merely by adding more
    # capacity to the same engineering. Reallocate instead of clipping its menu.
    record(city, "hourly20_stitch", note, stitched, target)


def optimize_hour(city, row, reference, seconds):
    tick = time.perf_counter()
    idx = np.flatnonzero(row)
    sites = np.array(sorted({j for i in idx for j in city.edges[i]}), dtype=np.int64)
    if not len(idx):
        return dict(status="optimal", objective=0, bound=0, gap=0.0, seconds=0.0), np.zeros(city.ns, dtype=np.int64)
    local = {int(j): k for k, j in enumerate(sites)}
    incoming = []
    outgoing = []
    for p, i in enumerate(idx):
        incoming.extend([p] * len(city.edges[i]))
        outgoing.extend(local[j] for j in city.edges[i])
    n = len(sites)
    e = len(outgoing)
    cols = np.arange(e)
    dem_mat = coo_matrix((np.ones(e), (incoming, cols)), shape=(len(idx), e)).tocsr()
    sup_mat = coo_matrix((np.ones(e), (outgoing, cols)), shape=(n, e)).tocsr()
    _, groups = np.unique(city.groups[sites], return_inverse=True)
    ng = int(groups.max()) + 1
    group_mat = coo_matrix((np.ones(n), (groups, np.arange(n))), shape=(ng, n)).tocsr()
    g1 = np.where(sites < city.n, 2, 4)
    g2 = 2 * g1
    prices = np.r_[np.where(sites < city.n, 5, 13), np.where(sites < city.n, 8, 23)]
    identity = eye(n, format="csr")
    quota = city.quotas[np.unique(city.groups[sites])]
    model = gp.Model()
    model.Params.OutputFlag = 0
    model.Params.Threads = 1
    model.Params.Seed = 0
    model.Params.MIPGap = 0
    model.Params.TimeLimit = seconds
    x = model.addMVar(2 * n, vtype=gp.GRB.BINARY, obj=prices)
    f = model.addMVar(e)
    joined = gp.hstack([x, f])
    menu = hstack([identity, identity], format="csr")
    supply = hstack([-identity.multiply(g1[:, None]), -identity.multiply(g2[:, None]), sup_mat], format="csr")
    access = hstack([group_mat.multiply(g1), group_mat.multiply(g2)], format="csr")
    model.addMConstr(vstack([menu, access]), x, "<", np.r_[np.ones(n), quota])
    model.addMConstr(supply, joined, "<", city.base[sites])
    model.addMConstr(dem_mat, f, "=", row[idx])
    x.Start = np.r_[reference[sites] == g1, reference[sites] == g2].astype(float)
    model.optimize()
    plan = np.zeros(city.ns, dtype=np.int64)
    if model.SolCount:
        plan[sites] = (x.X[:n] > .5) * g1 + (x.X[n:] > .5) * g2
    else:
        # This restricted reference is feasible for this hour, but may be suboptimal.
        plan[sites] = reference[sites]
    result = dict(status="optimal" if model.Status == gp.GRB.OPTIMAL else "bounded_or_seed",
                  objective=float(city.costs(plan, city.menus()).sum()), bound=finite(model.ObjBound),
                  gap=finite(model.MIPGap) if model.SolCount else None, seconds=time.perf_counter() - tick)
    model.dispose()
    return result, plan


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="+", default=CITIES, choices=CITIES)
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--stage", choices=["investment", "robustness", "hourly"], required=True)
    args = parser.parse_args()
    for name in args.cities:
        city = City(name)
        replay_seed(city)
        _, ref = city.reference()
        target = contract(city.raw, Fraction(6, 5))
        if args.stage == "investment":
            investments(city, target, ref, args.seconds)
        elif args.stage == "robustness":
            robustness(city, target, ref, args.seconds)
        else:
            individual_hours(city, target, args.seconds)


if __name__ == "__main__":
    main()
