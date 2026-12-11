"""Compare access, technology, and extra candidate options on common contracts."""
import argparse
from copy import copy
from fractions import Fraction

from v13 import CITIES, NEW, capacity_bound, contract, cut_data, np, old, old_plan, prepare, save, solve, tight_quota, write


def extras(city, target):
    """Add one scenario site per blocked cell at the baseline joint menu envelope."""
    maximum = np.array([m[-1][0] for m in city.menus()])
    cells = set()
    initial = []
    for s, n, rhs, t in cut_data(city, city.seeds, target, city.edges):
        upper = int((city.base+maximum)[n].sum())
        if rhs > 0 and target[t, s].sum() > upper:
            cells.update(s)
            initial.append(dict(cells=list(s), time=t, demand=int(target[t, s].sum()), upper=upper))
    cells = sorted(cells)
    expanded = copy(city)
    coords = city.cells[cells] + np.array([125, 0])
    mapping = {tuple(k): int(g) for k, g in zip(np.floor(city.coords/2000).astype(int), city.groups)}
    new_groups = np.array([mapping[tuple(k)] for k in np.floor(coords/2000).astype(int)], dtype=int)
    expanded.groups = np.r_[city.groups, new_groups]
    expanded.coords = np.vstack([city.coords, coords])
    expanded.ns = len(expanded.coords)
    expanded.base = np.r_[city.base, np.zeros(len(cells), dtype=int)]
    expanded.group_members = [np.flatnonzero(expanded.groups == g).tolist() for g in range(len(city.quotas))]
    expanded.edges = city.support(800, extra=coords)
    return expanded, cells, initial


def queue(city, seconds):
    boundary = old(city, "growth_joint")
    ratio = Fraction(boundary["ratio"])
    target = contract(city.raw, ratio, right=True)
    bigger, cells, policy_blockers = extras(city, target)
    # At tight access, include policy-wide local access failures as well as
    # capacity failures regardless of access. Both are computed before recovery.
    q = tight_quota(city)
    original = city.menus()
    peak = np.array([m[-1][0] for m in original])
    blocks = []
    for s, n, rhs, t in cut_data(city, city.seeds, target, city.edges):
        if rhs <= 0:
            continue
        upper = capacity_bound(city, n, peak, q)[0]
        if target[t, s].sum() > upper:
            blocks.append((tuple(s), int(target[t, s].sum() - upper)))
    # Four independently priced witnesses, ranked before solving by deficit.
    independently = sorted(blocks, key=lambda v: (-v[1], len(v[0]), v[0]))[:4]
    warm = np.r_[old_plan(city, "endpoint_joint"), np.full(len(cells), 4, dtype=int)]
    upgraded = city.menus(upgrade=True)
    # Cost 2 is a scenario admission charge in the same normalized objective.
    add = [tuple((gain, c + (2 if gain else 0)) for gain, c in NEW)] * len(cells)
    all_menus = upgraded + add
    reports = {}
    for tag, space, menu, price, start in (
        ("access_only", city, original, 4, warm[:city.ns]),
        ("technology_access", city, upgraded, 4, warm[:city.ns]),
        ("candidate_access", bigger, original+add, 4, warm),
        ("joint_weight4", bigger, all_menus, 4, warm),
        ("joint_weight1", bigger, all_menus, 1, warm),
        ("joint_weight10", bigger, all_menus, 10, warm),
    ):
        result, plan = solve(space, target, f"recovery_{tag}", menus=menu, quota=q,
                             objective="total", warm=start, access_price=price, seconds=seconds)
        reports[tag] = result
        save(city, f"recovery_{tag}", result)
        if plan is not None:
            space.seeds = sorted(set(space.seeds) | {tuple(s) for s in result["lazy_supports"]},
                                 key=lambda a: (len(a), a))
    whole = reports["joint_weight4"]
    incumbent = np.load(city.path / whole["plan"]) if "plan" in whole else warm
    joint_certs = [a for a, _ in blocks]
    # The pure blocker pool is a deliberate relaxation. The ordinary seed
    # pool gives a second independent indication of the need for full replay.
    pools = [("blockers", joint_certs), ("historical", city.seeds)]
    for tag, pool in pools:
        res, plan = solve(bigger, target, f"recovery_{tag}", menus=all_menus,
                          pool=pool, mode="LJ", quota=q, warm=incumbent,
                          access_price=4, objective="total", seconds=seconds)
        if plan is not None:
            added = np.bincount(bigger.groups, weights=plan, minlength=len(q)).astype(int)
            res["original_graph_replay"] = bigger.verify(plan, target, all_menus, np.maximum(q, added), bigger.edges)
        reports[tag] = res
        save(city, f"recovery_{tag}", res)
    singles = []
    for k, (support, deficit) in enumerate(independently):
        name = f"recovery_single_{k}"
        res, _ = solve(bigger, target, name, menus=all_menus, pool=[support], mode="LJ", quota=q,
                       warm=incumbent, access_price=4, objective="total", seconds=min(20, seconds))
        res.update(cells=list(support), policy_deficit=deficit)
        singles.append(res)
        save(city, name, res)
    # Compare the original policy at the rational boundary and its exact right.
    original_plan = old_plan(city, "endpoint_joint")
    audits = {}
    for shift in (-1, 0, 1):
        y = target.copy()
        for block in policy_blockers:
            if len(block["cells"]) == 1:
                i, t = block["cells"][0], block["time"]
                y[t, i] = max(0, y[t, i] + shift)
                break
        audits[str(shift)] = city.verify(original_plan, y, original, city.quotas, city.edges)
    plus = original_plan.copy()
    if policy_blockers:
        i = policy_blockers[0]["cells"][0]
        if city.edges[i]:
            plus[city.edges[i][0]] += 1
    from v13 import Certifier
    fictitious = Certifier(city.graph(), cache=False).evaluate(plus, target)[1]
    write(city.path/"recovery.json", dict(
        ratio=str(ratio), original_blocking_sets=policy_blockers, tight_access_blockers=len(blocks),
        synthetic_cells=cells, access_quota=q.tolist(), scenarios=reports, single_certificates=singles,
        demand_delta_one_row=audits, capability_plus_one_flow_only=fictitious))


def crowding(city):
    y = contract(city.raw, Fraction(6, 5))
    plan = old_plan(city, "capital_at_targeted_restoration20")
    q = tight_quota(city)
    maximum = np.array([m[-1][0] for m in city.menus("onsite")])
    only_new = plan.copy()
    only_new[:city.n] = 0
    remaining = q - np.bincount(city.groups, weights=only_new, minlength=len(q)).astype(int)
    audit = {"negative":0, "neutral_inside":0, "new_blockers":0}
    examples = []
    for cells, n, rhs, t in cut_data(city, city.seeds, y, city.edges):
        if rhs <= 0:
            continue
        _, original = capacity_bound(city, n, maximum, remaining)
        limit = int(city.base[n].sum()) + sum(original.values()) + int(only_new[n].sum())
        assert limit >= y[t, cells].sum()
        totals = {}
        for j in n:
            if maximum[j]:
                g = int(city.groups[j])
                totals[g] = totals.get(g, 0) + int(maximum[j])
        for g, limit_before in original.items():
            if remaining[g] < 4:
                continue
            after = min(totals[g], 2*((remaining[g]-4)//2))
            squeeze = limit_before - after
            if not squeeze:
                continue
            for j in city.group_members[g]:
                if j < city.n or only_new[j] != 0:
                    continue
                inside = j in n
                diff = 4*inside - squeeze
                if diff < 0:
                    audit["negative"] += 1
                elif inside and not diff:
                    audit["neutral_inside"] += 1
                if limit+diff < y[t,cells].sum():
                    assert not inside
                    audit["new_blockers"] += 1
                    if len(examples) < 20:
                        examples.append(dict(cells=list(cells), group=g, outside_site=j, demand=int(y[t,cells].sum()),
                                             capacity_before=limit, capacity_after=int(limit+diff), residual_before=int(remaining[g])))
    audit["examples"] = examples
    write(city.path/"crowding.json", audit)
    print(city.name, {k:v for k,v in audit.items() if k != "examples"},flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--city", choices=CITIES, required=True)
    ap.add_argument("--seconds", type=int, default=100)
    args = ap.parse_args()
    c = prepare(args.city)
    crowding(c)
    queue(c, args.seconds)
