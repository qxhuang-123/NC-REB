"""Growth certificates and classical planning rules on the Shenzhen service graph."""

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from time import perf_counter

from projection_data import ROOT, SHA, inputs

import networkx as nx
import numpy as np

from certifier import Certifier
from oracle import LocalOracle
from projection_native import ComponentSearch, SearchLimit
from projection_screen import ProjectionScreen, exact_group_upper


def charge(plan, originals):
    old, new = plan[:originals], plan[originals:]
    return int(5 * np.count_nonzero(old == 2) + 8 * np.count_nonzero(old == 4)
               + 13 * np.count_nonzero(new == 4) + 23 * np.count_nonzero(new == 8))


def target_at(raw, multiple):
    return (raw * multiple.numerator + multiple.denominator - 1) // multiple.denominator


def pool_from(data, cells):
    return {(tuple(row), tuple(sorted({site for cell in row for site in data['edges'][cell]}))): None
            for row in cells}


def greedy(requirements, data, quota, onsite):
    plan = np.zeros(len(data['groups']), dtype=int)
    missing = np.array([2 * req.half for req in requirements], dtype=int)
    affected = {}
    for index, req in enumerate(requirements):
        for site in req.row.original | req.row.new:
            affected.setdefault(site, []).append(index)
    used = np.zeros(len(quota), dtype=int)
    while np.any(missing > 0):
        best = None
        for site, rows in affected.items():
            if onsite and site >= len(data['cap']):
                continue
            menu = ((0, 0), (2, 5), (4, 8)) if site < len(data['cap']) else ((0, 0), (4, 13), (8, 23))
            current_cost = dict(menu)[int(plan[site])]
            for capacity, capital in menu:
                gain = capacity - plan[site]
                if gain <= 0 or used[data['groups'][site]] + gain > quota[data['groups'][site]]:
                    continue
                benefit = int(np.minimum(missing[rows], gain).sum())
                extra_cost = capital - current_cost
                if benefit <= 0:
                    continue
                score = Fraction(benefit, extra_cost), -extra_cost, -site, capacity
                if best is None or score > best[0]:
                    best = score, site, capacity, gain, rows
        if best is None:
            return None
        _, site, capacity, gain, rows = best
        plan[site] = capacity
        used[data['groups'][site]] += gain
        missing[rows] = np.maximum(0, missing[rows] - gain)
    return plan


class Planner:
    def __init__(self, data, base, onsite, seed=()):
        self.data, self.base, self.onsite = data, base, onsite
        self.screen = ProjectionScreen(data, onsite=onsite)
        self.oracle = LocalOracle(data, cache=True, prepared_tree=True)
        self.pool = pool_from(data, seed)

    def solve(self, target, quota, method='native', seconds=60):
        started = perf_counter()
        stats = Counter()
        record = dict(method=method, status='unfinished', cost=None, rounds=0)
        plan = None
        proof, _, _ = self.screen.screen(target, quota, self.pool, laminar=method == 'native')
        if proof is not None:
            record.update(status='infeasible', origin='spatial_proof', proof=proof)
        else:
            search = ComponentSearch(len(self.data['cap']), 180_000, started + seconds, stats)
            try:
                while True:
                    search.check(0)
                    record['rounds'] += 1
                    required = tuple(self.screen.requirements(target, self.pool))
                    if method == 'native':
                        value, choices, _ = search.solve(required, self.data['groups'], quota)
                        if choices is None:
                            record.update(status='infeasible', origin='finite_master_proof')
                            break
                        candidate = np.zeros(len(self.base), dtype=int)
                        for site, capacity in choices:
                            candidate[site] = capacity
                        record['lower_bound'] = value
                    else:
                        candidate = greedy(required, self.data, quota, self.onsite)
                        if candidate is None:
                            record.update(status='heuristic_stalled', origin='no_admissible_greedy_move')
                            break
                    violations, _, _, witnesses = self.oracle.check(candidate, target, stop_first=True)
                    if not violations:
                        plan = candidate
                        record.update(status='optimal' if method == 'native' else 'feasible',
                                      cost=charge(plan, len(self.data['cap'])))
                        break
                    witness = witnesses[0]
                    cells = tuple(sorted(witness['demand_cells']))
                    neighbors = tuple(sorted(witness['supply_indices']))
                    assert (cells, neighbors) not in self.pool
                    self.pool[cells, neighbors] = None
            except SearchLimit:
                record['origin'] = 'resource_limit'
        record.update(seconds=perf_counter() - started, search=dict(stats))
        return record, plan


def policy_upper(screen, raw, quota):
    peaks = raw.max(axis=0)
    best = None
    for cell, row in enumerate(screen.singles):
        if peaks[cell] == 0:
            continue
        groups = row.original_by_group.keys() | row.new_by_group.keys()
        increment = 2 * sum(exact_group_upper(row.original_by_group.get(group, 0),
                                            row.new_by_group.get(group, 0), 0, int(quota[group]) // 2)
                            for group in groups)
        limit = Fraction(row.base + increment, int(peaks[cell]))
        witness = dict(cell=cell, raw_peak=int(peaks[cell]), maximum_reachable_capacity=row.base + increment,
                       groups=sorted(groups), bound=str(limit))
        if best is None or limit < best[0]:
            best = limit, witness
    return best




def check_plan(data, target, quota, plan):
    used = np.bincount(data['groups'], weights=plan, minlength=len(quota)).astype(int)
    certifier = Certifier(data, cache=False)
    losses = [certifier.one(plan, row)[0] for row in target]
    return dict(capital=charge(plan, len(data['cap'])),
                shared_access_feasible=bool(np.all(used <= quota)),
                excess_access=int(np.maximum(used - quota, 0).sum()),
                access_violations=[int(group) for group in np.flatnonzero(used > quota)],
                service_feasible=not any(losses), violating_periods=sum(loss > 0 for loss in losses),
                total_unserved=int(sum(losses)), worst_unserved=int(max(losses)),
                verified_periods=len(target), original_flows=certifier.stats['flows'])
