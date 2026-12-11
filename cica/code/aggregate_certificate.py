"""Exact history reuse in capacity coordinates of the reduced service graph."""
from time import perf_counter

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import breadth_first_order, maximum_flow

from reduced import ReducedCertifier


class AggregateCertifier(ReducedCertifier):
    def one(self, plan, row):
        tick = perf_counter()
        self.stats["requests"] += 1
        plan_key, row_key = plan.tobytes(), row.tobytes()
        key = plan_key, row_key
        if self.cache and key in self.exact:
            self.stats["exact_hits"] += 1
            self.stats["cache_seconds"] += perf_counter() - tick
            return self.exact[key]
        self.stats["cache_seconds"] += perf_counter() - tick

        tick = perf_counter()
        if self.last is None or self.last[0] != plan_key:
            cap = self.base + plan
            private = np.array([cap[sites].sum() for sites in self.private], dtype=np.int64)
            hub = int(cap[self.hub].sum())
            partial = np.array([cap[sites].sum() for _, sites in self.partial], dtype=np.int64)
            self.last = plan_key, cap, private, hub, partial
        _, cap, private, hub, partial = self.last
        self.stats["aggregation_seconds"] += perf_counter() - tick

        tick = perf_counter()
        if self.cache and row_key in self.feasible:
            used_private, used_hub, used_partial = self.feasible[row_key]
            if hub >= used_hub and np.all(private >= used_private) and np.all(partial >= used_partial):
                self.stats["primal_hits"] += 1
                self.stats["cache_seconds"] += perf_counter() - tick
                self.exact[key] = (0, None)
                return self.exact[key]
        self.stats["cache_seconds"] += perf_counter() - tick

        locally_served = np.minimum(row, private)
        residual_demand = row - locally_served
        total = int(residual_demand.sum())
        flow = None
        if self.q and total:
            tick = perf_counter()
            graph = self.flow_graph(partial, residual_demand, total)
            self.stats["graph_seconds"] += perf_counter() - tick
            tick = perf_counter()
            flow = maximum_flow(graph, 0, self.sink)
            served = int(flow.flow_value)
            self.stats["flows"] += 1
            self.stats["flow_seconds"] += perf_counter() - tick
        else:
            served = 0
            self.stats["formula_calls"] += 1

        tick = perf_counter()
        needed_hub = total - served
        loss = max(0, needed_hub - hub)
        witness = None
        if loss:
            if flow is None:
                cells = np.flatnonzero(residual_demand > 0).tolist()
            else:
                residual_graph = graph - flow.flow
                residual_graph.data = (residual_graph.data > 0).astype(np.int32)
                residual_graph.eliminate_zeros()
                reached = set(breadth_first_order(residual_graph, 0, directed=True,
                                                  return_predecessors=False).tolist())
                cells = [i for i in range(self.nd)
                         if residual_demand[i] > 0 and self.q + i + 1 not in reached]
            neighbors = sorted({j for i in cells for j in self.d["edges"][i]})
            need, available = int(row[cells].sum()), int(cap[neighbors].sum())
            assert need - available == loss
            witness = dict(demand_cells=cells, supply_indices=neighbors, demand=need,
                           capacity=available, deficit=loss, rhs=need - int(self.base[neighbors].sum()))
        elif self.cache:
            # Providers within each collapsed class have identical reachable
            # cells. Aggregate injection can be redistributed within a class.
            used_partial = (np.zeros(self.q, dtype=np.int64) if flow is None else
                            flow.flow.getrow(0).toarray().ravel()[1:self.q + 1].copy())
            self.feasible[row_key] = (locally_served, needed_hub, used_partial)
        answer = loss, witness
        if self.cache:
            self.exact[key] = answer
        self.stats["cut_seconds"] += perf_counter() - tick
        return answer


    def flow_graph(self, partial, residual_demand, total):
        values = np.r_[partial, np.full(self.ec, total + 1, dtype=np.int64), residual_demand]
        return csr_matrix((values[self.order], self.indices, self.indptr),
                          shape=(self.sink + 1, self.sink + 1), copy=False)


class ActiveAggregateCertifier(AggregateCertifier):
    """Remove provider arcs whose current aggregate injection capacity is zero."""

    def __init__(self, data, cache=True):
        super().__init__(data, cache=cache)
        row = np.repeat(np.arange(self.sink + 1), np.diff(self.indptr))
        # Partial provider indices start at 1. Assign zero to demand arcs,
        # which are retained regardless of provider activity.
        self.provider = np.where(row == 0, self.indices, np.where(row <= self.q, row, 0))
        self.active_template = None
        self.stats["peak_active_arcs"] = 0

    def flow_graph(self, partial, residual_demand, total):
        active = np.r_[True, partial > 0]
        key = active.tobytes()
        if self.active_template is None or self.active_template[0] != key:
            keep = active[self.provider]
            prefix = np.r_[0, np.cumsum(keep, dtype=self.indptr.dtype)]
            pointer = prefix[self.indptr]
            indices = self.indices[keep]
            sources = indices[:pointer[1]] - 1
            self.active_template = key, indices, pointer, sources
            self.stats["peak_active_arcs"] = max(self.stats["peak_active_arcs"], len(indices))
        _, indices, pointer, sources = self.active_template
        values = np.full(len(indices), total + 1, dtype=np.int64)
        values[:len(sources)] = partial[sources]
        # The last rows with arcs are the demand nodes, each linked to the sink.
        values[-self.nd:] = residual_demand
        return csr_matrix((values, indices, pointer),
                          shape=(self.sink + 1, self.sink + 1), copy=False)
