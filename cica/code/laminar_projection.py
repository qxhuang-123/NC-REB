"""Integer service for laminar projected certificates, with a failure witness."""
from collections import defaultdict, deque

import networkx as nx


def prepare_rows(bounds, required):
    rows = {}
    for sites, need in required:
        sites = frozenset(j for j in sites if bounds[j] > 0)
        rows[sites] = max(rows.get(sites, 0), int(need), 0)
    family = sorted(rows, key=lambda s: (len(s), tuple(sorted(s))))
    if any(a & b and not (a <= b or b <= a) for i, a in enumerate(family) for b in family[i+1:]):
        raise ValueError('Projected original-site supports must be laminar.')
    children = defaultdict(list)
    for i, a in enumerate(family):
        if not a:
            continue
        parent = next((k for k in range(i+1,len(family)) if a < family[k]), None)
        children[parent].append(i)
    totals = {}
    density = {}
    for i, a in enumerate(family):
        below = sum(totals[k] for k in children[i])
        totals[i] = max(rows[a], below)
        density[i] = totals[i] - below
    return rows, family, totals, density


def packed_flow(bounds, groups, residual, required):
    """Capacity units are half-menu steps. A cut exposes an antichain of conflicts."""
    if any(q < 0 for q in residual):
        raise ValueError('Fixed new-site engineering already exceeds available access.')
    rows, family, totals, density = prepare_rows(bounds, required)
    graph = nx.DiGraph()
    source, sink = 's', 't'
    graph.add_nodes_from((source,sink))
    if rows.get(frozenset(),0):
        return dict(feasible=False, need=rows[frozenset()], capacity=0, supports=[[]], groups=[])
    total = sum(density.values())
    for i, q in enumerate(residual):
        graph.add_edge(source, ('g',i), capacity=int(q))
    represented = set().union(*(family[k] for k,v in density.items() if v))
    for j in sorted(represented):
        graph.add_edge(('g',int(groups[j])), ('j',j), capacity=int(bounds[j]))
    for k, v in density.items():
        if not v:
            continue
        for j in sorted(family[k]):
            graph.add_edge(('j',j), ('a',k), capacity=total+1)
        graph.add_edge(('a',k), sink, capacity=v)
    network = nx.algorithms.flow.preflow_push(graph, source, sink)
    if network.graph['flow_value'] == total:
        plan = [0] * len(bounds)
        for j in represented:
            plan[j] = network[('g',int(groups[j]))][('j',j)]['flow']
        assert all(sum(plan[j] for j in a) >= need for a,need in rows.items())
        return dict(feasible=True, original=plan)
    # Reverse residual reachability yields a min-cut from the same maximum flow.
    sink_side = {sink}
    pending = deque([sink])
    while pending:
        v = pending.popleft()
        for u, edge in network.pred[v].items():
            if u not in sink_side and edge['flow'] < edge['capacity']:
                sink_side.add(u)
                pending.append(u)
    assert source not in sink_side
    failed = sorted(k for kind,k in (u for u in sink_side if isinstance(u,tuple)) if kind=='a')
    antichain = [k for k in failed if not any(family[k] < family[h] for h in failed)]
    union = set().union(*(family[k] for k in antichain))
    grouped = defaultdict(int)
    for j in union:
        grouped[int(groups[j])] += int(bounds[j])
    limiting = [dict(group=g, sites=sorted(j for j in union if groups[j]==g),
                     menu_capacity=b, residual=int(residual[g]), usable=min(b,int(residual[g])))
                for g,b in sorted(grouped.items())]
    need = sum(totals[k] for k in antichain)
    capacity = sum(g['usable'] for g in limiting)
    assert need > capacity
    # Identify the original rows that attain each recursively aggregated demand.
    original_rows = []
    for k in antichain:
        a = family[k]
        if rows[a] >= totals[k]:
            original_rows.append(dict(sites=sorted(a), residual=rows[a]))
            continue
        pending = [k]
        while pending:
            h = pending.pop()
            if rows[family[h]] == totals[h]:
                original_rows.append(dict(sites=sorted(family[h]), residual=rows[family[h]]))
                continue
            subs = [i for i in range(h) if family[i] and family[i] < family[h]]
            pending.extend(i for i in subs if not any(family[i] < family[j] for j in subs))
    assert sum(a['residual'] for a in original_rows) == need
    return dict(feasible=False, need=need, capacity=capacity, groups=limiting,
                supports=[sorted(family[k]) for k in antichain], original_rows=original_rows)
