"""Return an exact growth endpoint and its minimum-capital engineering certificate."""

import argparse
from bisect import bisect_left
from fractions import Fraction
import json
from time import perf_counter

from projection_data import ROOT, SHA, inputs
from projection_decision_validation import Planner, check_plan, policy_upper, target_at

import numpy as np


def find_boundary(planner, raw, quota, budget=None, seconds=120, anchor=None):
    if budget is not None and budget < 0:
        raise ValueError('Capital budget must be nonnegative.')
    started = perf_counter()
    deadline = started + seconds
    upper, spatial = policy_upper(planner.screen, raw, quota)
    demands = [int(value) for value in np.unique(raw) if value > 0]
    points = sorted({Fraction(numerator, demand) for demand in demands
                     for numerator in range((upper * demand).numerator // (upper * demand).denominator + 1)} | {upper})
    zero = np.zeros(len(planner.base), dtype=int)
    cache = {Fraction(0): (True, dict(status='optimal', cost=0, lower_bound=0, origin='zero_demand'), zero)}
    queries = []

    def assess(multiple):
        if multiple not in cache:
            remaining = deadline - perf_counter()
            if remaining <= 0:
                raise TimeoutError
            record, plan = planner.solve(target_at(raw, multiple), quota, seconds=min(60, remaining))
            record['multiplier'] = str(multiple)
            queries.append(record)
            if record['status'] == 'optimal':
                feasible = budget is None or record['cost'] <= budget
                record['admissible_under_budget'] = feasible
            elif record['status'] == 'infeasible':
                feasible = False
            else:
                raise TimeoutError
            cache[multiple] = feasible, record, plan
            print('growth_query', str(multiple), record['status'], record['cost'], feasible, flush=True)
        return cache[multiple]

    lo, hi = 0, len(points) - 1
    try:
        bracketed = False
        if anchor is not None and 0 < anchor <= upper:
            position = bisect_left(points, anchor)
            if assess(points[position])[0]:
                lo = position
                if lo == hi:
                    bracketed = True
                elif not assess(points[lo + 1])[0]:
                    hi = lo + 1
                    bracketed = True
                else:
                    lo += 1
            else:
                hi = position
                bracketed = True
        if not bracketed and assess(points[hi])[0]:
            lo = hi
        while hi - lo > 1:
            middle = (lo + hi) // 2
            if assess(points[middle])[0]:
                lo = middle
            else:
                hi = middle
        left = points[lo]
        allowed, record, plan = assess(left)
        assert allowed and plan is not None
        if lo + 1 < len(points):
            right = points[lo + 1]
        else:
            right = min(Fraction((left * demand).numerator // (left * demand).denominator + 1, demand)
                        for demand in demands)
        right_allowed, right_record, _ = assess(right)
        assert not right_allowed
        result = dict(status='exact_boundary', maximum_multiplier=str(left), maximum_growth_percent=float(100 * (left - 1)),
                      minimum_boundary_capital=record['cost'], right_contract_multiplier=str(right),
                      right_contract_result=right_record, structural_upper=spatial,
                      budget=budget, candidate_breakpoints=len(points), query_count=len(queries), queries=queries,
                      anchor_multiplier=None if anchor is None else str(anchor), algorithm_seconds=perf_counter() - started)
        return result, plan
    except TimeoutError:
        feasible = [(multiple, values) for multiple, values in cache.items() if values[0]]
        left, values = max(feasible, key=lambda item: item[0])
        rejected = [multiple for multiple, values in cache.items() if not values[0]]
        return dict(status='unfinished_interval', feasible_lower_multiplier=str(left),
                    infeasible_upper_multiplier=None if not rejected else str(min(rejected)),
                    structural_upper=spatial, queries=queries, budget=budget,
                    algorithm_seconds=perf_counter() - started), values[2]


def run(args):
    data, raw, base = inputs()
    label = args.label or ('unlimited' if args.budget is None else f'budget{args.budget}')
    folder = ROOT / 'outputs/exact_growth_certification' / label
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'result.json').exists():
        raise FileExistsError(folder)
    started = perf_counter()
    planner = Planner(data, base, onsite=False)
    requested = Fraction(args.requested)
    request, _ = planner.solve(target_at(raw, requested), data['quotas'], seconds=60)
    request['multiplier'] = str(requested)
    result, plan = find_boundary(planner, raw, data['quotas'], args.budget, args.seconds,
                                 None if args.anchor is None else Fraction(args.anchor))
    result.update(source_sha256=SHA, original_request=request, historical_pool_used=False,
                  optimization_backends_imported=[], requested_multiplier=str(requested))
    if plan is not None:
        endpoint = result.get('maximum_multiplier', result.get('feasible_lower_multiplier'))
        target = target_at(raw, Fraction(endpoint))
        validation = check_plan(data, target, data['quotas'], plan)
        assert validation['service_feasible'] and validation['shared_access_feasible']
        if args.budget is not None:
            assert validation['capital'] <= args.budget
        result['original_graph_validation'] = validation
        np.save(folder / 'boundary_plan.npy', plan)
    result['total_seconds'] = perf_counter() - started
    assert 'gurobipy' not in __import__('sys').modules and 'highspy' not in __import__('sys').modules
    (folder / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({key: value for key, value in result.items() if key != 'queries'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int)
    parser.add_argument('--requested', default='13/10')
    parser.add_argument('--anchor')
    parser.add_argument('--seconds', type=float, default=120)
    parser.add_argument('--label')
    run(parser.parse_args())
