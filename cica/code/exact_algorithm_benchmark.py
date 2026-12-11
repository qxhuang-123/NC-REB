"""Cold same-model comparisons of certificate DP, classical Benders, and flow MILP."""

import argparse
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
from time import perf_counter

from projection_data import ROOT, SHA, inputs
from projection_decision_validation import Planner, charge, check_plan, target_at
from projection_native_backend import MenuMaster
from projection_screen import ProjectionScreen

from certifier import Certifier
import numpy as np
from scipy.sparse import coo_matrix, csr_matrix
from structure import components, subset








def extensive_block(data, target, base, deadline, module):
    before = perf_counter()
    original_count = len(data['cap'])
    site_count, periods, cells = len(base), *target.shape
    capacity = np.array([[2, 4] if site < original_count else [4, 8] for site in range(site_count)], dtype=float)
    fees = np.array([[5, 8] if site < original_count else [13, 23] for site in range(site_count)], dtype=float)
    edge_cells = np.repeat(np.arange(cells), [len(neighbors) for neighbors in data['edges']])
    edge_sites = np.array([site for neighbors in data['edges'] for site in neighbors], dtype=int)
    edge_count = len(edge_sites)
    design = 2 * site_count
    flow_count = periods * edge_count
    row_menu, row_group = site_count, len(data['quotas'])
    row_demand, row_supply = periods * cells, periods * site_count
    count = row_menu + row_group + row_demand + row_supply
    offsets = np.array([0, row_menu, row_menu + row_group, row_menu + row_group + row_demand])
    all_design = np.arange(design)
    flow_cols = design + np.arange(flow_count)
    times = np.repeat(np.arange(periods), edge_count)
    supply_rows = offsets[3] + np.repeat(np.arange(periods) * site_count, design) + np.tile(np.repeat(np.arange(site_count), 2), periods)
    rows = np.concatenate((np.repeat(np.arange(site_count), 2),
                           offsets[1] + np.repeat(data['groups'], 2),
                           offsets[2] + times * cells + np.tile(edge_cells, periods),
                           offsets[3] + times * site_count + np.tile(edge_sites, periods), supply_rows))
    columns = np.concatenate((all_design, all_design, flow_cols, flow_cols, np.tile(all_design, periods)))
    values = np.concatenate((np.ones(design), capacity.ravel(), np.ones(2 * flow_count),
                             -np.tile(capacity.ravel(), periods)))
    matrix = coo_matrix((values, (rows, columns)), shape=(count, design + flow_count)).tocsr()
    bounds = np.r_[np.ones(site_count), data['quotas'], target.ravel(), np.tile(base, periods)]
    senses = np.r_[np.full(row_menu + row_group, '<'), np.full(row_demand, '>'), np.full(row_supply, '<')]
    with module.Env(empty=True) as environment:
        environment.setParam('OutputFlag', 0)
        environment.start()
        with module.Model(env=environment) as optimizer:
            optimizer.Params.Threads = 1
            optimizer.Params.MIPGap = 0
            optimizer.Params.MIPGapAbs = 0
            optimizer.Params.Seed = 0
            optimizer.Params.SoftMemLimit = 5
            variables = optimizer.addMVar(design + flow_count, lb=0,
                ub=np.r_[np.ones(design), np.full(flow_count, np.inf)],
                vtype=np.r_[np.full(design, module.GRB.BINARY), np.full(flow_count, module.GRB.CONTINUOUS)],
                obj=np.r_[fees.ravel(), np.zeros(flow_count)])
            optimizer.addMConstr(matrix, variables, senses, bounds)
            optimizer.update()
            built = perf_counter()
            optimizer.Params.TimeLimit = max(.01, deadline - built)
            optimizer.optimize()
            solved = perf_counter()
            record = dict(status='unfinished', build_seconds=built - before, optimizer_seconds=solved - built,
                          variables=optimizer.NumVars, constraints=optimizer.NumConstrs,
                          integer_variables=design, flow_variables=flow_count, optimizer_status=optimizer.Status,
                          nodes=optimizer.NodeCount, lower_bound=optimizer.ObjBound)
            plan = None
            if optimizer.SolCount:
                design_values = variables.X[:design].reshape(-1, 2)
                plan = np.rint((design_values * capacity).sum(axis=1)).astype(int)
                record['cost'] = charge(plan, original_count)
                assert abs(record['cost'] - optimizer.ObjVal) < 1e-5
            if optimizer.Status == module.GRB.OPTIMAL:
                record['status'] = 'optimal'
            elif optimizer.Status == module.GRB.INFEASIBLE:
                record['status'] = 'infeasible'
            return record, plan


def extensive(data, target, base, deadline):
    module = MenuMaster(len(data['cap']), deadline, 'gurobi').module
    plan = np.zeros_like(base)
    records = []
    lower, cost = 0, 0
    for index, block in enumerate(components(data)):
        if not block['cells']:
            continue
        if perf_counter() >= deadline:
            return dict(status='unfinished', lower_bound=lower, blocks=records), None
        sub = subset(data, block)
        record, local = extensive_block(sub, target[:, block['cells']], base[block['sites']], deadline, module)
        record.update(block=index, sites=len(block['sites']), cells=len(block['cells']))
        records.append(record)
        if record['status'] != 'optimal':
            return dict(status=record['status'], lower_bound=lower + record.get('lower_bound', 0), blocks=records), None
        plan[block['sites']] = local
        cost += record['cost']
        lower += record['lower_bound']
        if index % 12 == 0:
            print('extensive_block', index, 'variables', record['variables'], 'cost_so_far', cost, flush=True)
    return dict(status='optimal', cost=cost, lower_bound=lower, blocks=records,
                optimizer_seconds=sum(record['optimizer_seconds'] for record in records),
                build_seconds=sum(record['build_seconds'] for record in records),
                variables_total=sum(record['variables'] for record in records),
                maximum_block_variables=max(record['variables'] for record in records)), plan
