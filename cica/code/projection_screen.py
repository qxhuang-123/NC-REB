"""Safe pre-solve bounds and projected group conflicts for persistent CR-BBC."""
from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from time import perf_counter

import numpy as np


@dataclass
class SpatialRow:
    cells: tuple
    original: frozenset
    new: frozenset
    base: int
    original_by_group: dict
    new_by_group: dict


@dataclass
class Requirement:
    row: SpatialRow
    demand: int
    period: int
    half: int


def exact_group_upper(original, new_once, new_twice, quota):
    """Units of 2 service; original blocks have unit size, new blocks size 2."""
    twice = min(new_twice, quota//2*2)
    left = quota-twice
    once = min(new_once, left//2*2)
    return 2*twice+once+min(original,left-once)


class ProjectionScreen:
    def __init__(self, graph, *, onsite=False):
        self.graph = graph
        self.n = len(graph['cap'])
        self.ns = len(graph['groups'])
        self.groups = graph['groups']
        self.ng = len(graph['quotas'])
        self.onsite = onsite
        self.base = np.r_[graph['cap'],np.zeros(self.ns-self.n,dtype=int)]
        self.rows = {}
        self.singles = [self.row((i,), neighbors) for i,neighbors in enumerate(graph['edges'])]
        self.base_single = np.array([r.base for r in self.singles])
        self.original_groups = [np.flatnonzero(self.groups==g) for g in range(self.ng)]
        self.new_groups = [tuple(int(j) for j in js if j>=self.n) for js in self.original_groups]
        self._target = None
        self._requirements = {}

    def row(self, cells, neighbors):
        cells = tuple(sorted(cells))
        if cells not in self.rows:
            old = frozenset(j for j in neighbors if j<self.n)
            new = frozenset(j for j in neighbors if j>=self.n and not self.onsite)
            og,ng=defaultdict(int),defaultdict(int)
            for j in old:
                og[int(self.groups[j])]+=2
            for j in new:
                ng[int(self.groups[j])]+=4
            self.rows[cells]=SpatialRow(cells,old,new,int(self.base[list(neighbors)].sum()),dict(og),dict(ng))
        return self.rows[cells]

    def requirements(self, target, pool):
        if target is not self._target:
            self._target = target
            self._requirements = {}
            peaks = target.max(axis=0)
            epochs = target.argmax(axis=0)
            for i in np.flatnonzero(peaks>self.base_single):
                item=self.singles[i]; peak=int(peaks[i]); period=int(epochs[i]); need=(peak-item.base+1)//2
                self._requirements[item.cells]=Requirement(item,peak,period,need)
        for cells, neighbors in pool:
            item=self.row(cells,neighbors)
            if item.cells in self._requirements:
                continue
            totals=target[:,item.cells].sum(axis=1)
            period=int(np.argmax(totals));peak=int(totals[period]);need=(peak-item.base+1)//2
            if need>0:
                self._requirements[item.cells]=Requirement(item,peak,period,need)
        return self._requirements.values()

    def _single_witness(self, a, q):
        r=a.row
        caps={g:exact_group_upper(r.original_by_group.get(g,0),r.new_by_group.get(g,0),0,int(q[g]))
              for g in r.original_by_group.keys()|r.new_by_group.keys()}
        upper=r.base+2*sum(caps.values())
        if a.demand<=upper:
            return None
        free=r.base+2*(sum(r.original_by_group.values())+sum(r.new_by_group.values()))
        return dict(kind='spatial_policy_cut', cells=list(r.cells), period=a.period, demand=a.demand,
                    upper=upper, free_access_upper=free, deficit=a.demand-upper,
                    bottleneck='menu_or_support' if a.demand>free else 'access',
                    groups=[dict(group=g,legal_increment=2*k,access=2*int(q[g]),
                                 no_access=2*(r.original_by_group.get(g,0)+r.new_by_group.get(g,0)))
                            for g,k in caps.items() if k<r.original_by_group.get(g,0)+r.new_by_group.get(g,0)])

    def _pairs(self, requirements, q, portfolio, max_pairs):
        portfolio = np.array(portfolio,copy=True)
        portfolio[:self.n]=0
        allocation = np.bincount(self.groups,weights=portfolio,minlength=self.ng).astype(int)
        if np.any(allocation > q):
            # The previous quota can be larger. Zero is an admissible probe.
            portfolio = np.zeros_like(portfolio)
            allocation.fill(0)
        residual=q-allocation
        by_group=defaultdict(list)
        for a in requirements:
            r=a.row
            residual_need=a.half-sum(int(portfolio[j]) for j in r.new)
            outside_cap=sum(min(int(residual[g]),m) for g,m in r.original_by_group.items())
            if residual_need<=0 or not r.original or outside_cap<residual_need:
                continue
            entry=(a,residual_need,outside_cap-residual_need)
            for g,m in r.original_by_group.items():
                if residual[g]<2*m:
                    by_group[g].append(entry)
        seen=set(); n_pairs=0
        for g, items in sorted(by_group.items()):
            items.sort(key=lambda p:(p[2],-p[1],p[0].row.cells))
            for (a,ra,_),(b,rb,_) in combinations(items[:10],2):
                key=tuple(sorted((a.row.cells,b.row.cells)))
                if key in seen or a.row.original & b.row.original:
                    continue
                seen.add(key);n_pairs+=1
                if n_pairs>max_pairs:
                    return
                old=defaultdict(int,a.row.original_by_group)
                for k,m in b.row.original_by_group.items():
                    old[k]+=m
                tight={k for k,count in old.items() if residual[k]<count}
                available=sum(min(int(residual[k]),m) for k,m in old.items())
                if not tight or ra+rb<=available:
                    continue
                yield self._project(((a,ra),(b,rb)),old,tight,available,q,portfolio)

    def _project(self, rows, original, tight, available, q, portfolio):
        coefficients=defaultdict(int)
        for req,_ in rows:
            for j in req.row.new:
                coefficients[j]+=1
        for g in tight:
            for j in self.new_groups[g]:
                coefficients[j]-=1
        rhs=sum(a.half for a,_ in rows)-sum(int(q[g]) for g in tight)-sum(m for g,m in original.items() if g not in tight)
        coefficients={j:c for j,c in sorted(coefficients.items()) if c}
        lhs=sum(c*int(portfolio[j]) for j,c in coefficients.items())
        assert lhs<rhs
        by_group=defaultdict(list)
        for j,c in coefficients.items():
            if c>0:
                by_group[int(self.groups[j])].append(c)
        # Each new site can supply two equal 2-step blocks with the same weight.
        # Fill the highest-weight blocks first to maximize this linear row.
        row_max=0
        for g,weights in by_group.items():
            left=int(q[g])//2
            for weight in sorted(weights,reverse=True):
                take=min(left,2)
                row_max+=2*take*weight
                left-=take
                if not left:
                    break
        labels=[dict(cells=list(a.row.cells),period=a.period,demand=a.demand,base=a.row.base,
                     required_original_increment=2*r,original_sites=sorted(a.row.original),
                     reachable_new_sites=sorted(a.row.new)) for a,r in rows]
        evidence=dict(kind='joint_access_conflict',rows=labels,groups=sorted(tight),
                      needed_increment=2*sum(r for _,r in rows),joint_original_upper=2*available,
                      probe_lhs=lhs,rhs=rhs,coefficients=coefficients,policy_cut_upper=row_max,
                      infeasible=row_max<rhs)
        return coefficients,rhs,evidence

    def _laminar(self, requirements, q, portfolio):
        from laminar_projection import packed_flow

        portfolio=np.array(portfolio,copy=True)
        portfolio[:self.n]=0
        used=np.bincount(self.groups,weights=portfolio,minlength=self.ng).astype(int)
        if np.any(used>q):
            portfolio.fill(0)
            used.fill(0)
        residual=q-used
        rows={}
        for a in requirements:
            r=a.row
            need=a.half-sum(int(portfolio[j]) for j in r.new)
            cap=sum(min(int(residual[g]),m) for g,m in r.original_by_group.items())
            if 0<need<=cap and r.original:
                if r.original not in rows or rows[r.original][1]<need:
                    rows[r.original]=(a,need)
        family=[]
        for A in sorted(rows,key=lambda q:(len(q),tuple(sorted(q)))):
            if not any(A & B and not (A<=B or B<=A) for B in family):
                family.append(A)
        if len(family)<2:
            return None,len(family),False
        solved=packed_flow([2]*self.n,self.groups,residual,[(A,rows[A][1]) for A in family])
        if solved['feasible']:
            return None,len(family),True
        involved=[rows[frozenset(e['sites'])] for e in solved['original_rows']]
        all_original=defaultdict(int)
        for req,_ in involved:
            for g,m in req.row.original_by_group.items():
                all_original[g]+=m
        tight={g for g,m in all_original.items() if residual[g]<m}
        available=sum(min(int(residual[g]),m) for g,m in all_original.items())
        assert sum(need for _,need in involved)>available
        return self._project(involved,all_original,tight,available,q,portfolio),len(family),True

    def screen(self, target, quota, pool=(), probe=None, *, joint=False, max_pairs=128, max_cuts=8, laminar=False, telemetry=None):
        requirements=list(self.requirements(target,pool))
        q=quota//2
        strongest=None; n_refuted=0
        for a in requirements:
            witness=self._single_witness(a,q)
            if witness is None:
                continue
            n_refuted+=1
            if strongest is None or witness['deficit']>strongest['deficit']:
                strongest=witness
        if strongest is not None:
            strongest['certificates_refuted']=n_refuted
            return strongest,[],len(requirements)
        cuts=[]
        if joint or laminar:
            probe=np.zeros(self.ns,dtype=int) if probe is None else np.asarray(probe,dtype=int)//2
            if laminar:
                result,n,calls=self._laminar(requirements,q,probe)
                if telemetry is not None:
                    telemetry.update(laminar_rows=n,investment_flows=int(calls))
                if result is not None:
                    if result[2]['infeasible']:
                        return result[2],[],len(requirements)
                    cuts.append(result)
            else:
                for a,b,evidence in self._pairs(requirements,q,probe,max_pairs):
                    if evidence['infeasible']:
                        return evidence,[],len(requirements)
                    cuts.append((a,b,evidence))
                    if len(cuts)>=max_cuts:
                        break
        return None,cuts,len(requirements)
