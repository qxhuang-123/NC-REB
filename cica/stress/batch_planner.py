"""Exact component-multicut CICA: one violated row per operating component.

This is distinct from the joint investment projection. It uses the already
proved operational component separation and retains the same menu DP.
"""
from collections import Counter
from time import perf_counter
import numpy as np
from projected_search import InstrumentedSearch,AdaptiveSearch
from projection_native import SearchLimit
from oracle import LocalOracle
from projection_screen import ProjectionScreen
from projection_decision_validation import charge,pool_from

class BatchOracle(LocalOracle):
    def check(self,plan,dem,stop_first=False):
        self.bind(dem);tick=perf_counter();self.stats['requests']+=1
        cap=self.base+plan;cuts={};witnesses=[]
        for e in self.parts:
            p=e['part'];tree=e['tree'];ix=e['index'];pp=plan[p['sites']];c=None
            if tree.laminar:
                c=tree.capacities(cap[p['sites']]);self.stats['capacity_aggregations']+=1;key=tuple(c)
            else:key=pp.tobytes()
            profile=e['profiles'].get(key) if self.cache else None
            if profile is None:
                self.stats['profile_misses']+=1;profile={}
                if self.cache:e['profiles'][key]=profile
            else:self.stats['profile_hits']+=1
            for k,row in enumerate(ix.maximal):
                ans=profile.get(k)
                if ans is None:
                    if tree.laminar:
                        loss,S=tree.evaluate(c,row);self.stats['formula_calls']+=1
                    else:
                        loss,w=e['flow'].one(pp,row);S=w['demand_cells'] if w else []
                    ans=(int(loss),S);profile[k]=ans
                loss,S=ans
                if not loss:continue
                cells=[p['cells'][i] for i in S];neighbors=sorted({j for i in cells for j in self.d['edges'][i]})
                t=int(ix.periods[k]);need=int(dem[t,cells].sum());available=int(cap[neighbors].sum())
                assert need-available==loss
                w=dict(demand_cells=cells,supply_indices=neighbors,demand=need,capacity=available,
                    deficit=loss,rhs=need-int(self.base[neighbors].sum()),period=t)
                cuts[tuple(neighbors)]=max(cuts.get(tuple(neighbors),-10**18),w['rhs']);witnesses.append(w)
                # One failure is enough within this component; continue to the next.
                if stop_first:self.stats['early_failures']+=1;break
        self.stats['flows']=sum(e['flow'].stats['flows'] for e in self.parts if e['flow'] is not None)
        self.stats['certificate_seconds']+=perf_counter()-tick
        metrics=dict(total_deficit=None,feasible=not cuts,kind='exact_component_multicut_feasibility',
            checked_violation_sum=sum(w['deficit'] for w in witnesses),periods=len(dem))
        return cuts,metrics,max(witnesses,key=lambda w:w['deficit']) if witnesses else None,witnesses

class BatchPlanner:
    def __init__(self,data,base,projected=False):
        self.data=data;self.base=base;self.screen=ProjectionScreen(data)
        self.oracle=BatchOracle(data,cache=True,prepared_tree=True);self.pool={}
        self.search_type=AdaptiveSearch if projected else InstrumentedSearch
    def solve(self,target,quota,seconds=600):
        started=perf_counter();stats=Counter();plan=None
        result=dict(status='unfinished',cost=None,rounds=0,batch_spatial_rows_added=0)
        proof,_,_=self.screen.screen(target,quota,self.pool,laminar=True)
        if proof is not None:
            result.update(status='infeasible',origin='spatial_proof',proof=proof)
        else:
            search=self.search_type(len(self.data['cap']),180000,started+seconds,stats)
            try:
                while True:
                    search.check(0);result['rounds']+=1
                    required=tuple(self.screen.requirements(target,self.pool))
                    value,choices,_=search.solve(required,self.data['groups'],quota)
                    if choices is None:
                        result.update(status='infeasible',origin='finite_master_proof');break
                    candidate=np.zeros(len(self.base),dtype=int)
                    for site,capacity in choices:candidate[site]=capacity
                    result['lower_bound']=value
                    violations,_,_,witnesses=self.oracle.check(candidate,target,stop_first=True)
                    if not violations:
                        plan=candidate;result.update(status='optimal',cost=charge(plan,len(self.data['cap'])));break
                    for witness in witnesses:
                        key=tuple(sorted(witness['demand_cells'])),tuple(sorted(witness['supply_indices']))
                        assert key not in self.pool
                        self.pool[key]=None;result['batch_spatial_rows_added']+=1
            except SearchLimit:result['origin']='resource_limit'
        result.update(seconds=perf_counter()-started,search=dict(stats))
        return result,plan
