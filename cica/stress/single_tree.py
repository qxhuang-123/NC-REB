"""Single Gurobi tree, exact lazy spatial separation; optional root user cuts.

Shares the full CICA operating oracle so backend and certification differences
are identifiable. Root separation is optional, bounded, and never needed for
correctness. Every added inequality is an original spatial certificate.
"""
from collections import Counter
from time import perf_counter
import numpy as np
import networkx as nx
import gurobipy as gp
from projection_screen import ProjectionScreen
from oracle import LocalOracle

def solve(data,target,base,deadline,root=True):
    n=len(data['cap']);ns=len(base);groups=data['groups']
    screen=ProjectionScreen(data);oracle=LocalOracle(data,cache=True,prepared_tree=True)
    oracle.bind(target)
    stats=Counter();failures=[];seen=set();root_graphs=[]
    for e in (oracle.parts if root else []):
        part=e['part']
        if len(part['cells'])<=1:continue
        g=nx.DiGraph();g.add_nodes_from(['s','t'])
        local_sites=part['sites'];where={j:i for i,j in enumerate(local_sites)}
        for i,j in enumerate(local_sites):g.add_edge('s',('j',i),capacity=0.)
        for i,cell in enumerate(part['cells']):
            g.add_edge(('i',i),'t',capacity=0.)
            for j in data['edges'][cell]:g.add_edge(('j',where[j]),('i',i),capacity=1e12)
        root_graphs.append((g,part,e['index'].maximal))
    with gp.Env(empty=True) as env:
        env.setParam('OutputFlag',0);env.start()
        with gp.Model(env=env) as m:
            m.Params.Threads=1;m.Params.Seed=0;m.Params.MIPGap=0;m.Params.MIPGapAbs=0
            m.Params.LazyConstraints=1;m.Params.PreCrush=1
            old=np.array([2,4]);new=np.array([4,8])
            capacities=np.vstack([np.tile(old,(n,1)),np.tile(new,(ns-n,1))])
            costs=np.vstack([np.tile([5,8],(n,1)),np.tile([13,23],(ns-n,1))])
            y=m.addMVar(2*ns,vtype=gp.GRB.BINARY,obj=costs.ravel())
            # Scalar expressions make callback certificates straightforward.
            variables=y.tolist()
            gain=[capacities[j,0]*variables[2*j]+capacities[j,1]*variables[2*j+1] for j in range(ns)]
            for j in range(ns):m.addConstr(variables[2*j]+variables[2*j+1]<=1)
            for group in range(len(data['quotas'])):
                m.addConstr(gp.quicksum(gain[j] for j in np.flatnonzero(groups==group))<=int(data['quotas'][group]))
            for req in screen.requirements(target,{}):
                m.addConstr(gp.quicksum(gain[j] for j in req.row.original|req.row.new)>=2*req.half)
                seen.add(req.row.cells)
            def add(m,cells,values,lazy):
                cells=tuple(sorted(cells));neighbors=sorted({j for cell in cells for j in data['edges'][cell]})
                raw_rhs=int(target[:,cells].sum(axis=1).max()-base[neighbors].sum())
                rhs=2*((raw_rhs+1)//2)
                if sum(float(values[j]) for j in neighbors)>=rhs-1e-5:return False
                row=gp.quicksum(gain[j] for j in neighbors)>=rhs
                if lazy:m.cbLazy(row);stats['lazy_cuts']+=1
                else:m.cbCut(row);stats['root_cuts']+=1
                seen.add(cells);return True
            def callback(model,where):
                try:
                    if where==gp.GRB.Callback.MIPSOL:
                        stats['integer_callbacks']+=1;tick=perf_counter()
                        values=np.array(model.cbGetSolution(y)).reshape(ns,2)
                        plan=np.rint((values*capacities).sum(axis=1)).astype(int)
                        bad,_,_,witnesses=oracle.check(plan,target,stop_first=True)
                        if bad:
                            for w in witnesses:
                                assert add(model,w['demand_cells'],plan,True)
                        stats['integer_separation_seconds']+=perf_counter()-tick
                    elif root and where==gp.GRB.Callback.MIPNODE:
                        if model.cbGet(gp.GRB.Callback.MIPNODE_NODCNT)>0:return
                        if model.cbGet(gp.GRB.Callback.MIPNODE_STATUS)!=gp.GRB.OPTIMAL:return
                        if stats['root_passes']>=5 or stats['root_seconds']>=10:return
                        tick=perf_counter();stats['root_passes']+=1
                        values=np.array(model.cbGetNodeRel(y)).reshape(ns,2)
                        increments=(values*capacities).sum(axis=1);cap=base+increments;added=0
                        for graph,part,profiles in root_graphs:
                            for i,j in enumerate(part['sites']):graph['s'][('j',i)]['capacity']=float(cap[j])
                            for demand in profiles:
                                if perf_counter()-tick+stats['root_seconds']>=10 or added>=32:break
                                for i,value in enumerate(demand):graph[('i',i)]['t']['capacity']=int(value)
                                flow,(source_side,sink_side)=nx.minimum_cut(graph,'s','t',flow_func=nx.algorithms.flow.preflow_push)
                                stats['root_flow_calls']+=1
                                if flow<float(demand.sum())-1e-5:
                                    cells=[part['cells'][i] for kind,i in (u for u in sink_side if isinstance(u,tuple)) if kind=='i']
                                    if cells and add(model,cells,increments,False):added+=1
                            if perf_counter()-tick+stats['root_seconds']>=10 or added>=32:break
                        stats['root_seconds']+=perf_counter()-tick
                except Exception as e:
                    failures.append(repr(e));model.terminate()
            m.Params.TimeLimit=max(.1,deadline-perf_counter());m.optimize(callback)
            if failures:raise RuntimeError(failures)
            result=dict(status='unfinished',optimizer_status=int(m.Status),cost=None,
                lower_bound=None if abs(m.ObjBound)>1e50 else float(m.ObjBound),
                branch_nodes=float(m.NodeCount),stats=dict(stats),oracle_stats=oracle.stats,
                generated_rows=len(seen),root_separation_enabled=root,
                root_limits=dict(passes=5,seconds=10,cuts_per_pass=32),single_tree=True)
            plan=None
            if m.Status==gp.GRB.OPTIMAL:
                plan=np.rint((y.X.reshape(ns,2)*capacities).sum(axis=1)).astype(int)
                result.update(status='optimal',cost=int(round(m.ObjVal)))
            elif m.Status==gp.GRB.INFEASIBLE:result.update(status='infeasible',lower_bound=None)
            return result,plan
