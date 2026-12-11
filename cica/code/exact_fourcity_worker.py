"""Cold same-model exact comparisons on complete frozen city networks.

Classical Benders matches exact_algorithm_benchmark, while retaining progress
and the last proven lower bound when a later master exhausts its time budget.
"""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import platform
import sys
from time import perf_counter
import traceback

from exact_fourcity_inputs import ROOT, CITIES, inputs
from exact_algorithm_benchmark import extensive
from projection_decision_validation import Planner, charge, check_plan
from projection_native_backend import MenuMaster
from projection_screen import ProjectionScreen
from certifier import Certifier
from structure import components, subset
import numpy as np
import scipy


LABELS = dict(extensive='Gurobi-MIP', benders='Benders', component_benders='Benders+', native='CICA')
DESTINATION = ROOT / 'results/exact_fourcity_20261130'


def clean(value):
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, np.generic):
        return clean(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def store(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(clean(value), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    temporary.replace(path)


def benders(data, target, base, deadline, component, checkpoint):
    screen = ProjectionScreen(data)
    master = MenuMaster(len(data['cap']), deadline, 'gurobi')
    certifier = None
    parts = []
    if component:
        service_only = dict(data, quotas=np.full(len(data['quotas']), 10**12, dtype=int))
        for block in components(service_only):
            if not block['cells']:
                continue
            local = np.unique(target[:, block['cells']], axis=0)
            local = local[np.argsort(-local.sum(axis=1), kind='stable')]
            parts.append(dict(block=block, rows=local, certifier=Certifier(subset(data, block), cache=False), feasible=set()))
    else:
        certifier = Certifier(data, cache=False)
    pool = {}
    result = dict(status='unfinished', cost=None, lower_bound=0, rounds=0,
                  component_profile_checks=0, exact_profile_hits=0)

    def progress():
        result.update(optimizer_calls=master.calls, optimizer_seconds=master.solver_seconds,
                      generated_rows=len(pool),
                      separation_flows=(sum(p['certifier'].stats['flows'] for p in parts)
                                        if component else certifier.stats['flows']))
        checkpoint(result)

    while perf_counter() < deadline:
        result['rounds'] += 1
        try:
            cost, choices, _ = master.solve(tuple(screen.requirements(target, pool)), data['groups'], data['quotas'])
        except TimeoutError:
            break
        if choices is None:
            result.update(status='infeasible', lower_bound=None)
            progress()
            return result, None
        result['lower_bound'] = cost
        plan = np.zeros_like(base)
        for site, capacity in choices:
            plan[site] = capacity
        if component:
            added = 0
            for part in parts:
                block = part['block']
                local_plan = plan[block['sites']]
                signature = local_plan.tobytes()
                if signature in part['feasible']:
                    result['exact_profile_hits'] += 1
                    continue
                result['component_profile_checks'] += 1
                for index, demand in enumerate(part['rows']):
                    if index % 32 == 0 and perf_counter() >= deadline:
                        result['reason'] = 'time_limit'
                        progress()
                        return result, None
                    loss, witness = part['certifier'].one(local_plan, demand)
                    if loss:
                        cells = tuple(sorted(block['cells'][cell] for cell in witness['demand_cells']))
                        neighbors = tuple(sorted({site for cell in cells for site in data['edges'][cell]}))
                        assert (cells, neighbors) not in pool
                        pool[cells, neighbors] = None
                        added += 1
                        break
                else:
                    part['feasible'].add(signature)
        else:
            cuts, _, _, witnesses = certifier.evaluate(plan, target)
            added = 0
            for witness in witnesses:
                key = tuple(sorted(witness['demand_cells'])), tuple(sorted(witness['supply_indices']))
                if key not in pool:
                    pool[key] = None
                    added += 1
            assert not cuts or added
        if not added:
            result.update(status='optimal', cost=cost)
            progress()
            return result, plan
        progress()
        print('round', result['rounds'], 'lower', cost, 'new_rows', added,
              'flows', result['separation_flows'], flush=True)
    result['reason'] = 'time_limit'
    progress()
    return result, None


def run(args):
    folder = DESTINATION / f'{args.city}_{args.method}_r{args.replica}'
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / 'result.json').exists():
        raise FileExistsError(folder)
    preprocessing_start = perf_counter()
    data, raw, base, metadata = inputs(args.city)
    target = (raw * 120 + 99) // 100
    start = perf_counter()
    record = dict(**metadata, method=args.method, paper_label=LABELS[args.method], replica=args.replica,
                  pressure_percent=120, access_percent=100, policy='joint', cold_start=True,
                  historical_pool_used=False, algorithm_budget_seconds=args.seconds,
                  preprocessing_seconds=start - preprocessing_start,
                  threads=1, seed=0, mip_relative_gap=0, mip_absolute_gap=0, dp_state_limit=180000)
    store(folder / 'started.json', record)
    deadline = start + args.seconds
    plan = None
    try:
        if args.method == 'native':
            planner = Planner(data, base, onsite=False)
            outcome, plan = planner.solve(target, data['quotas'], seconds=max(.01, deadline - perf_counter()))
            outcome.update(operating_oracle=planner.oracle.stats, generated_rows=len(planner.pool))
            if outcome['status'] == 'unfinished':
                outcome['reason'] = ('time_limit' if perf_counter() >= deadline else 'dp_state_limit')
        elif args.method in ('benders', 'component_benders'):
            outcome, plan = benders(data, target, base, deadline, args.method == 'component_benders',
                                    lambda p: store(folder / 'progress.json', p))
        else:
            outcome, plan = extensive(data, target, base, deadline)
            if outcome['status'] == 'unfinished':
                statuses = [block.get('optimizer_status') for block in outcome.get('blocks', [])]
                outcome['reason'] = 'solver_memory_limit' if 17 in statuses else 'time_limit'
    except Exception as error:
        traceback.print_exc()
        outcome = dict(status='error', reason=type(error).__name__, error=str(error))
    solved = perf_counter()
    record.update(outcome)
    record['build_and_search_seconds'] = solved - start
    if plan is not None:
        originals = len(data['cap'])
        assert np.isin(plan[:originals], (0, 2, 4)).all()
        assert np.isin(plan[originals:], (0, 4, 8)).all()
        assert charge(plan, originals) == record['cost']
        validation = check_plan(data, target, data['quotas'], plan)
        assert validation['service_feasible'] and validation['shared_access_feasible']
        validation.update(menu_feasible=True, capital_matches=True)
        record['original_graph_validation'] = validation
        record['plan_sha256'] = sha256(plan.tobytes()).hexdigest()
    verified = perf_counter()
    record.update(verification_seconds=verified - solved, total_seconds=verified - start,
                  optimization_backends_imported=sorted({'gurobipy', 'highspy', 'scipy.optimize'}.intersection(sys.modules)),
                  python=platform.python_version(), numpy=np.__version__, scipy=scipy.__version__)
    if args.method == 'native':
        assert not record['optimization_backends_imported'], record['optimization_backends_imported']
    if 'gurobipy' in sys.modules:
        record['gurobi'] = list(sys.modules['gurobipy'].gurobi.version())
    # Only read archived reference objectives after search and independent validation.
    reference = {'objective': metadata.get('expected_objective', {'shenzhen': 876, 'beijing': 3354, 'shanghai': 2456, 'chongqing': 5889}[args.city])}
    record['archived_reference_objective'] = reference['objective']
    if record['status'] == 'optimal':
        record['matches_archived_optimum'] = reference['objective'] is None or record['cost'] == reference['objective']
        assert record['matches_archived_optimum']
        if reference['objective'] is None:
            record['matches_archived_optimum'] = None
        assert abs(record['cost'] - record['lower_bound']) < 1e-5
        record['relative_gap'] = 0.0
    else:
        record['relative_gap'] = None
    if plan is not None:
        np.save(folder / 'plan.npy', plan)
    store(folder / 'result.json', record)
    print(json.dumps(clean({k: v for k, v in record.items() if k not in ('blocks',)}), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--city', choices=CITIES, required=True)
    parser.add_argument('--method', choices=LABELS, required=True)
    parser.add_argument('--replica', type=int, default=1)
    parser.add_argument('--seconds', type=float, default=120)
    run(parser.parse_args())
