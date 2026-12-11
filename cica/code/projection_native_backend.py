"""Matched finite spatial masters for evaluating the dedicated search backend."""

import importlib
import sys
from time import perf_counter

import numpy as np
from scipy.sparse import csr_matrix

from projection_data import ROOT


class MenuMaster:
    def __init__(self, original_count, deadline, engine):
        self.original_count = original_count
        self.deadline = deadline
        self.engine = engine
        self.calls = 0
        self.solver_seconds = 0.0
        if engine == 'highs':
            self.module = importlib.import_module('highspy')
        elif engine == 'gurobi':
            self.module = importlib.import_module('gurobipy')
        else:
            raise ValueError(engine)

    def check(self, size):
        if perf_counter() >= self.deadline:
            raise TimeoutError

    def matrix(self, requirements, groups, quota):
        sites = sorted({site for req in requirements for site in req.row.original | req.row.new})
        location = {site: index for index, site in enumerate(sites)}
        count = len(sites)
        columns = np.arange(2 * count, dtype=np.int32)
        capacity = np.array([[1, 2] if site < self.original_count else [2, 4] for site in sites], dtype=float)
        costs = np.array([[5, 8] if site < self.original_count else [13, 23] for site in sites], dtype=float)
        rows, cols, values = [], [], []
        for index, site in enumerate(sites):
            for option in range(2):
                column = 2 * index + option
                rows.extend((index, count + int(groups[site])))
                cols.extend((column, column))
                values.extend((1.0, capacity[index, option]))
        lower = [-np.inf] * (count + len(quota))
        upper = [1.0] * count + (np.asarray(quota) // 2).astype(float).tolist()
        for req in requirements:
            row = len(lower)
            lower.append(float(req.half))
            upper.append(np.inf)
            for site in sorted(req.row.original | req.row.new):
                index = location[site]
                rows.extend((row, row))
                cols.extend((2 * index, 2 * index + 1))
                values.extend(capacity[index])
        matrix = csr_matrix((values, (rows, cols)), shape=(len(lower), len(columns)))
        return sites, capacity, costs, matrix, np.asarray(lower), np.asarray(upper)

    def solve(self, requirements, groups, quota):
        if not requirements:
            return 0, [], []
        if any(not req.row.original and not req.row.new for req in requirements):
            return None, None, []
        sites, capacity, costs, matrix, lower, upper = self.matrix(requirements, groups, quota)
        limit = self.deadline - perf_counter()
        if limit <= 0:
            raise TimeoutError
        self.calls += 1
        if self.engine == 'highs':
            module = self.module
            optimizer = module.Highs()
            try:
                for name, value in [('output_flag', False), ('threads', 1), ('random_seed', 0),
                                    ('mip_rel_gap', 0.), ('mip_abs_gap', 0.), ('time_limit', limit)]:
                    assert optimizer.setOptionValue(name, value) != module.HighsStatus.kError
                count = capacity.size
                columns = np.arange(count, dtype=np.int32)
                assert optimizer.addVars(count, np.zeros(count), np.ones(count)) != module.HighsStatus.kError
                assert optimizer.changeColsCost(count, columns, costs.ravel()) != module.HighsStatus.kError
                assert optimizer.changeColsIntegrality(count, columns, np.ones(count, dtype=np.uint8)) != module.HighsStatus.kError
                assert optimizer.addRows(len(lower), lower, upper, matrix.nnz, matrix.indptr, matrix.indices,
                                         matrix.data) != module.HighsStatus.kError
                tick = perf_counter()
                assert optimizer.run() != module.HighsStatus.kError
                self.solver_seconds += perf_counter() - tick
                status = optimizer.getModelStatus()
                if status == module.HighsModelStatus.kInfeasible:
                    return None, None, []
                if status != module.HighsModelStatus.kOptimal:
                    raise TimeoutError
                solution = np.asarray(optimizer.getSolution().col_value)
                reported_cost = optimizer.getObjectiveValue()
            finally:
                optimizer.clear()
        else:
            module = self.module
            with module.Env(empty=True) as environment:
                environment.setParam('OutputFlag', 0)
                environment.start()
                with module.Model(env=environment) as optimizer:
                    optimizer.Params.Threads = 1
                    optimizer.Params.Seed = 0
                    optimizer.Params.MIPGap = 0
                    optimizer.Params.MIPGapAbs = 0
                    optimizer.Params.TimeLimit = limit
                    variables = optimizer.addMVar(capacity.size, vtype=module.GRB.BINARY, obj=costs.ravel())
                    for mask, sense, bound in [(np.isfinite(lower), '>', lower), (np.isfinite(upper), '<', upper)]:
                        optimizer.addMConstr(matrix[mask], variables, sense, bound[mask])
                    tick = perf_counter()
                    optimizer.optimize()
                    self.solver_seconds += perf_counter() - tick
                    if optimizer.Status == module.GRB.INFEASIBLE:
                        return None, None, []
                    if optimizer.Status != module.GRB.OPTIMAL:
                        raise TimeoutError
                    solution = variables.X
                    reported_cost = optimizer.ObjVal
        rounded = np.rint(solution)
        assert np.max(np.abs(solution - rounded), initial=0) < 1e-5
        supplied = matrix @ rounded
        assert np.all(supplied >= lower - 1e-6) and np.all(supplied <= upper + 1e-6)
        paid = int(round(costs.ravel() @ rounded))
        assert abs(paid - reported_cost) < 1e-5
        increments = np.rint(2 * (capacity * rounded.reshape(-1, 2)).sum(axis=1)).astype(int)
        return paid, [(site, int(increment)) for site, increment in zip(sites, increments) if increment], []
